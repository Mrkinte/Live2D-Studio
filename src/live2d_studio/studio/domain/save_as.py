"""Save the current model as a processed copy. No Qt imports."""

from __future__ import annotations

import json
import os
import shutil
import uuid
import zipfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from ...core.fileio import read_json_optional
from ...core.hit_areas import group_for_action
from ...core.manifest import manifest_path
from ...core.model3 import motion_entries, motion_groups, read_model3
from .backup import is_backup
from .model_references import (
    AUDIO_SUFFIXES,
    TEXTURE_SUFFIXES,
    build_reference_index,
    model3_references,
)

Progress = Callable[[int, str], None]
EXCLUDED_NAMES = {".live2d-wallpaper.json", ".ds_store", "thumbs.db"}


class SaveAsError(Exception):
    """Invalid source or a failed save."""


class SaveAsConflictError(SaveAsError):
    """The output path already exists and overwrite was not confirmed."""


class SaveAsCancelled(SaveAsError):
    """The user cancelled during the save."""


@dataclass(frozen=True)
class TexturePreset:
    key: str
    label: str
    format: str
    max_size: int | None
    quality: int | None
    damage: str
    ratio: float
    method: int = 5


TEXTURE_PRESETS: tuple[TexturePreset, ...] = (
    TexturePreset("original", "保持原图（PNG）", "png", None, None, "无画质损失，体积最大", 1.0),
    TexturePreset("webp_lossless", "WebP 无损（推荐）", "webp", None, None, "无画质损失，贴图约减半", 0.5),
    TexturePreset("webp_q95", "WebP q95 原尺寸", "webp", None, 95, "肉眼几乎无损，透明边缘可能轻微变化", 0.2),
    TexturePreset("webp_q90", "WebP q90 原尺寸", "webp", None, 90, "近无损（PSNR 约 41–46 dB）", 0.16),
    TexturePreset("webp_q90_2048", "WebP q90 最长边 2048", "webp", 2048, 90, "细节轻微变软，适合桌面看板娘", 0.09),
    TexturePreset("webp_q90_1024", "WebP q90 最长边 1024", "webp", 1024, 90, "明显变软，适合移动端或小尺寸", 0.04),
    TexturePreset("webp_q90_512", "WebP q90 最长边 512", "webp", 512, 90, "明显模糊，仅作低端兜底", 0.015),
)
PRESETS_BY_KEY = {preset.key: preset for preset in TEXTURE_PRESETS}
DEFAULT_TEXTURE_KEY = "webp_lossless"


@dataclass(frozen=True)
class SaveAsOptions:
    target: Path
    output_type: str = "folder"
    texture: TexturePreset = PRESETS_BY_KEY[DEFAULT_TEXTURE_KEY]
    clean_unused: bool = False
    keep_only_used_motions: bool = False
    include_audio: bool = True
    minify_json: bool = True
    overwrite: bool = False
    open_after: bool = True

    def __post_init__(self) -> None:
        if self.output_type not in {"folder", "zip"}:
            raise ValueError("output_type 只支持 folder 或 zip")


@dataclass(frozen=True)
class SaveAsSource:
    model3_path: Path
    moc3_bytes: bytes
    art_mesh_ids: frozenset[str] = frozenset()
    texture_bytes: int = 0
    texture_count: int = 0
    file_count: int = 0
    has_manifest: bool = False
    has_hit_areas: bool = False


@dataclass(frozen=True)
class SourceInfo:
    file_count: int
    texture_count: int
    texture_bytes: int
    has_manifest: bool
    has_hit_areas: bool


@dataclass
class SaveAsReport:
    output: Path
    output_type: str
    copied_files: int
    texture_count: int
    removed_files: tuple[str, ...]
    removed_hit_areas: int
    removed_manifest_motions: int
    warnings: tuple[str, ...]
    source_bytes: int
    output_bytes: int


def inspect_source(model3_path: str | Path) -> SourceInfo:
    path = Path(model3_path).expanduser().resolve()
    data = read_model3(path)
    refs = data.get("FileReferences") or {}
    textures = [str(item).replace("\\", "/") for item in refs.get("Textures") or []]
    files = [
        item
        for item in path.parent.rglob("*")
        if item.is_file()
        and not is_backup(item)
        and item.name.lower() not in EXCLUDED_NAMES
    ]
    texture_bytes = sum(
        (path.parent / rel).stat().st_size
        for rel in textures
        if (path.parent / rel).is_file()
    )
    return SourceInfo(
        file_count=len(files),
        texture_count=len(textures),
        texture_bytes=texture_bytes,
        has_manifest=manifest_path(path).is_file(),
        has_hit_areas=bool(data.get("HitAreas")),
    )


def execute_save_as(
    source: SaveAsSource,
    options: SaveAsOptions,
    progress: Progress | None = None,
) -> SaveAsReport:
    model3_path = Path(source.model3_path).expanduser().resolve()
    root = model3_path.parent
    target = Path(options.target).expanduser().resolve()

    if not model3_path.is_file():
        raise SaveAsError(f"模型文件不存在：{model3_path}")
    if not source.moc3_bytes:
        raise SaveAsError("MOC3 内容为空")
    if target == root or target.is_relative_to(root):
        raise SaveAsError("输出位置不能位于原模型目录内")
    if options.output_type == "zip" and target.suffix.lower() != ".zip":
        raise SaveAsError("ZIP 输出必须以 .zip 结尾")
    if options.output_type == "folder" and target.exists() and not target.is_dir():
        raise SaveAsError(f"输出位置已存在且不是文件夹：{target}")
    if options.output_type == "zip" and target.exists() and target.is_dir():
        raise SaveAsError(f"输出位置已存在且不是 ZIP：{target}")
    if target.exists() and not options.overwrite:
        raise SaveAsConflictError(f"输出位置已存在：{target}")

    data = read_model3(model3_path)
    manifest_file = manifest_path(model3_path)
    manifest = read_json_optional(manifest_file)
    index = build_reference_index(model3_path, art_mesh_ids=source.art_mesh_ids)
    if index.fatal_missing:
        raise SaveAsError("关键文件缺失：" + "、".join(index.fatal_missing))
    if options.clean_unused and index.model3_count > 1:
        raise SaveAsError("同目录存在多个 .model3.json，无法安全清理")

    warnings: list[str] = []
    drop_motions: set[str] = set()
    if options.keep_only_used_motions:
        used = _used_motion_files(data, manifest)
        all_motions = {
            entry.file.replace("\\", "/")
            for entry in motion_entries(model3_path, data)
        }
        if used:
            drop_motions = all_motions - used
        elif all_motions:
            warnings.append("没有清单或 HitArea 引用动作，已保留全部动作")

    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.parent / f".{target.name}.saveas-{uuid.uuid4().hex}"
    staging.mkdir()
    removed: set[str] = set(index.orphan_files) if options.clean_unused else set()
    removed.update(drop_motions)
    copied = 0
    source_bytes = 0

    try:
        _report(progress, 3, "读取模型")
        refs = data.setdefault("FileReferences", {})
        texture_map = _write_textures(root, staging, refs, options.texture, progress)
        _report(progress, 35, "复制资源")
        copied, source_bytes = _copy_assets(
            root, staging, model3_path, index, options, removed, drop_motions
        )
        _report(progress, 60, "修正引用")
        _rewrite_model3(data, index, options, drop_motions)
        removed_manifest = 0
        if (options.clean_unused or drop_motions) and manifest is not None:
            removed_manifest = _clean_manifest(manifest, data)

        if manifest is not None:
            _write_json(staging / manifest_file.name, manifest, options.minify_json)
        moc3_rel = str(refs.get("Moc") or "").replace("\\", "/")
        if not moc3_rel:
            raise SaveAsError("model3.json 缺少 FileReferences.Moc")
        moc3_dst = staging / moc3_rel
        moc3_dst.parent.mkdir(parents=True, exist_ok=True)
        moc3_dst.write_bytes(source.moc3_bytes)
        _write_json(staging / model3_path.name, data, options.minify_json)

        _report(progress, 80, "校验输出")
        warnings.extend(
            validate_output(
                staging,
                model3_path.name,
                options.texture,
                strict=options.clean_unused or bool(drop_motions),
            )
        )
        _report(progress, 90, "写入目标")
        _publish(staging, target, options)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    output_bytes = (
        _tree_size(target)
        if options.output_type == "folder"
        else target.stat().st_size
    )
    return SaveAsReport(
        output=target,
        output_type=options.output_type,
        copied_files=copied,
        texture_count=len(texture_map),
        removed_files=tuple(sorted(removed)),
        removed_hit_areas=(
            len(index.dangling_hit_areas)
            if options.clean_unused or options.keep_only_used_motions
            else 0
        ),
        removed_manifest_motions=removed_manifest,
        warnings=tuple(warnings),
        source_bytes=source_bytes + sum(
            (root / rel).stat().st_size for rel in texture_map
        ) + len(source.moc3_bytes) + model3_path.stat().st_size,
        output_bytes=output_bytes,
    )


def _report(progress: Progress | None, value: int, text: str) -> None:
    if progress is not None:
        progress(max(0, min(100, value)), text)


def _write_textures(
    root: Path,
    staging: Path,
    refs: dict,
    preset: TexturePreset,
    progress: Progress | None,
) -> dict[str, str]:
    rels = [str(item).replace("\\", "/") for item in refs.get("Textures") or []]
    mapping: dict[str, str] = {}
    used: set[str] = set()
    jobs: list[tuple[Path, Path]] = []
    for rel in rels:
        source = (root / rel).resolve()
        if not source.is_file() or not source.is_relative_to(root):
            raise SaveAsError(f"贴图不存在：{rel}")
        output_rel = _texture_target(rel, preset, used)
        destination = staging / output_rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        jobs.append((source, destination))
        mapping[rel] = output_rel

    if jobs:
        workers = min(6, len(jobs), os.cpu_count() or 1)
        pool = ThreadPoolExecutor(max_workers=workers)
        try:
            futures = [
                pool.submit(_convert_texture, source, destination, preset)
                for source, destination in jobs
            ]
            for done, future in enumerate(as_completed(futures), 1):
                future.result()
                _report(progress, 5 + int(25 * done / len(jobs)), f"转换贴图 {done}/{len(jobs)}")
        finally:
            pool.shutdown(wait=True, cancel_futures=True)

    refs["Textures"] = [mapping[rel] for rel in rels]
    return mapping


def _texture_target(rel: str, preset: TexturePreset, used: set[str]) -> str:
    path = Path(rel)
    suffix = ".webp" if preset.format == "webp" else ".png"
    candidate = path.with_suffix(suffix).as_posix() if path.suffix.lower() != suffix else rel
    counter = 2
    while candidate in used:
        candidate = path.with_name(f"{path.stem}-{counter}{suffix}").as_posix()
        counter += 1
    used.add(candidate)
    return candidate


def _convert_texture(source: Path, destination: Path, preset: TexturePreset) -> None:
    if (
        preset.format == "png"
        and preset.max_size is None
        and source.suffix.lower() == ".png"
    ):
        shutil.copy2(source, destination)
        return

    from PIL import Image

    try:
        with Image.open(source) as opened:
            opened.load()
            image = opened.convert("RGBA")
            if preset.max_size and max(image.size) > preset.max_size:
                scale = preset.max_size / max(image.size)
                image = image.resize(
                    (
                        max(1, round(image.width * scale)),
                        max(1, round(image.height * scale)),
                    ),
                    Image.Resampling.LANCZOS,
                )
            if preset.format == "webp":
                if preset.quality is None:
                    image.save(
                        destination,
                        "WEBP",
                        lossless=True,
                        quality=100,
                        method=preset.method,
                    )
                else:
                    image.save(
                        destination,
                        "WEBP",
                        quality=preset.quality,
                        alpha_quality=100,
                        method=preset.method,
                    )
            else:
                image.save(destination, "PNG", optimize=True)
    except SaveAsError:
        raise
    except Exception as exc:
        raise SaveAsError(f"贴图转换失败：{source}：{exc}") from exc


def _copy_assets(
    root: Path,
    staging: Path,
    model3_path: Path,
    index,
    options: SaveAsOptions,
    removed: set[str],
    drop_motions: set[str],
) -> tuple[int, int]:
    data = read_model3(model3_path)
    refs = data.get("FileReferences") or {}
    texture_rels = {str(item).replace("\\", "/") for item in refs.get("Textures") or []}
    moc3_rel = str(refs.get("Moc") or "").replace("\\", "/")
    manifest_name = manifest_path(model3_path).name
    model3_name = model3_path.name
    if options.clean_unused:
        candidates = sorted(index.referenced)
    else:
        candidates = [
            item.relative_to(root).as_posix()
            for item in root.rglob("*")
            if item.is_file()
            and not item.name.lower().endswith(".model3.json")
            and "__pycache__" not in item.parts
            and item.suffix.lower() != ".tmp"
        ]

    copied = 0
    source_bytes = 0
    for rel in candidates:
        if rel in {model3_name, manifest_name, moc3_rel} or rel in texture_rels:
            continue
        source = (root / rel).resolve()
        if not source.is_file() or not source.is_relative_to(root):
            continue
        if is_backup(source) or source.name.lower() in EXCLUDED_NAMES:
            continue
        if source.name.lower().endswith(".model3.json"):
            continue
        if rel in drop_motions:
            removed.add(rel)
            continue
        if not options.include_audio and source.suffix.lower() in AUDIO_SUFFIXES:
            removed.add(rel)
            continue
        destination = staging / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix.lower() == ".json":
            try:
                payload = json.loads(source.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as exc:
                raise SaveAsError(f"JSON 读取失败：{rel}：{exc}") from exc
            force_indent = _is_cubism_native_json(source)
            _write_json(destination, payload, options.minify_json and not force_indent)
        else:
            shutil.copy2(source, destination)
        copied += 1
        source_bytes += source.stat().st_size
    return copied, source_bytes


def _is_cubism_native_json(path: Path) -> bool:
    name = path.name.lower()
    native_suffixes = (
        ".motion3.json",
        ".physics3.json",
        ".exp3.json",
        ".cdi3.json",
        ".pose3.json",
        ".userdata3.json",
    )
    return name.endswith(native_suffixes)


def _write_json(path: Path, data: dict, minify: bool) -> None:
    if minify:
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")


def _used_motion_files(data: dict, manifest: dict | None) -> set[str]:
    groups = motion_groups(data)
    motions = (data.get("FileReferences") or {}).get("Motions") or {}
    used_groups: set[str] = set()
    for item in data.get("HitAreas") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or "").strip()
        resolved = name if name in groups else group_for_action(name, groups)
        if resolved:
            used_groups.add(resolved)

    used: set[str] = set()
    for group in used_groups:
        for entry in motions.get(group) or []:
            if isinstance(entry, dict):
                rel = str(entry.get("File") or "").replace("\\", "/")
                if rel:
                    used.add(rel)
    if isinstance(manifest, dict):
        for row in manifest.get("motions") or []:
            if isinstance(row, dict):
                rel = str(row.get("file") or "").replace("\\", "/")
                if rel:
                    used.add(rel)
    return used


def _rewrite_model3(
    data: dict,
    index,
    options: SaveAsOptions,
    drop_motions: set[str],
) -> None:
    refs = data.setdefault("FileReferences", {})
    missing = set(index.missing) if options.clean_unused else set()

    motions = refs.get("Motions")
    if isinstance(motions, dict):
        for group in list(motions):
            entries: list[dict] = []
            for entry in motions[group]:
                if not isinstance(entry, dict):
                    continue
                rel = str(entry.get("File") or "").replace("\\", "/")
                if rel in drop_motions:
                    continue
                if not rel and (options.clean_unused or options.keep_only_used_motions):
                    continue
                if options.clean_unused and rel in missing:
                    continue
                sound = str(entry.get("Sound") or "").replace("\\", "/")
                if not options.include_audio:
                    entry.pop("Sound", None)
                elif options.clean_unused and sound and sound in missing:
                    entry.pop("Sound", None)
                entries.append(entry)
            if entries:
                motions[group] = entries
            else:
                motions.pop(group)

    if options.clean_unused:
        expressions = refs.get("Expressions")
        if isinstance(expressions, list):
            refs["Expressions"] = [
                entry
                for entry in expressions
                if isinstance(entry, dict)
                and str(entry.get("File") or "").replace("\\", "/") not in missing
            ]
        for key in ("Physics", "Pose", "DisplayInfo", "UserData"):
            value = refs.get(key)
            if isinstance(value, str) and value.replace("\\", "/") in missing:
                refs.pop(key, None)

    if options.clean_unused or options.keep_only_used_motions:
        hit_areas = data.get("HitAreas")
        if isinstance(hit_areas, list):
            remove = set(index.dangling_hit_areas)
            data["HitAreas"] = [
                item for position, item in enumerate(hit_areas) if position not in remove
            ]


def _clean_manifest(manifest: dict, data: dict) -> int:
    rows = manifest.get("motions")
    if not isinstance(rows, list):
        return 0

    refs = data.get("FileReferences") or {}
    remaining: set[str] = set()
    for entries in (refs.get("Motions") or {}).values():
        for entry in entries:
            if isinstance(entry, dict) and entry.get("File"):
                remaining.add(str(entry["File"]).replace("\\", "/"))

    kept: list[dict] = []
    removed_ids: set[object] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        file_name = str(row.get("file") or "").replace("\\", "/")
        if file_name in remaining:
            kept.append(row)
        else:
            removed_ids.add(row.get("id"))
    manifest["motions"] = kept

    groups = manifest.get("motionGroups")
    if isinstance(groups, list):
        new_groups: list[dict] = []
        for group in groups:
            if not isinstance(group, dict):
                continue
            ids = [
                motion_id
                for motion_id in group.get("motions") or []
                if motion_id not in removed_ids
            ]
            if ids:
                group["motions"] = ids
                new_groups.append(group)
        manifest["motionGroups"] = new_groups

    defaults = manifest.get("defaults")
    if isinstance(defaults, dict) and defaults.get("entryMotion") in removed_ids:
        defaults.pop("entryMotion", None)

    excluded = manifest.get("excluded")
    if isinstance(excluded, dict) and isinstance(excluded.get("motions"), list):
        alive = {
            f"{row.get('group', '')}|{row.get('file', '')}"
            for row in kept
        }
        excluded["motions"] = [
            key for key in excluded["motions"] if key in alive
        ]

    return len([motion_id for motion_id in removed_ids if motion_id])


def validate_output(
    root: Path,
    model3_name: str,
    preset: TexturePreset,
    *,
    strict: bool = False,
) -> list[str]:
    from ...core.hit_areas import group_for_action

    root = root.expanduser().resolve()
    model3_path = root / model3_name
    data = read_model3(model3_path)
    refs = data.get("FileReferences") or {}
    warnings: list[str] = []

    for rel in sorted(model3_references(data)):
        path = (root / rel).resolve()
        if not path.is_file() or not path.is_relative_to(root):
            raise SaveAsError(f"输出缺少引用文件：{rel}")

    from PIL import Image

    for rel in refs.get("Textures") or []:
        path = root / str(rel)
        try:
            with Image.open(path) as image:
                if preset.max_size and max(image.size) > preset.max_size:
                    raise SaveAsError(f"贴图尺寸超出预设：{rel}")
                if image.format and image.format.lower() != preset.format:
                    raise SaveAsError(f"贴图格式不符合预设：{rel}")
        except SaveAsError:
            raise
        except Exception as exc:
            raise SaveAsError(f"贴图无法读取：{rel}") from exc

    for path in root.rglob("*"):
        if path.is_file() and is_backup(path):
            raise SaveAsError(f"输出包含备份文件：{path.name}")

    manifest = read_json_optional(manifest_path(model3_path))
    if manifest:
        motion_files = {
            entry.file.replace("\\", "/")
            for entry in motion_entries(model3_path, data)
        }
        for row in manifest.get("motions") or []:
            if not isinstance(row, dict):
                continue
            file_name = str(row.get("file") or "").replace("\\", "/")
            if file_name and file_name not in motion_files:
                message = f"清单引用了不存在的动作：{file_name}"
                if strict:
                    raise SaveAsError(message)
                warnings.append(message)

    groups = motion_groups(data)
    for item in data.get("HitAreas") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or "").strip()
        if name and name not in groups and group_for_action(name, groups) is None:
            message = f"HitArea 引用了不存在的动作组：{name}"
            if strict:
                raise SaveAsError(message)
            warnings.append(message)

    return warnings


def _publish(staging: Path, target: Path, options: SaveAsOptions) -> None:
    if options.output_type == "folder":
        _replace_path(staging, target)
        return

    tmp_zip = target.parent / f".{target.name}.tmp-{uuid.uuid4().hex}"
    try:
        with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(staging.rglob("*")):
                if path.is_file():
                    archive.write(
                        path,
                        f"{target.stem}/{path.relative_to(staging).as_posix()}",
                    )
        with zipfile.ZipFile(tmp_zip) as archive:
            if archive.testzip() is not None:
                raise SaveAsError("ZIP 校验失败")
            for name in archive.namelist():
                if name.startswith("/") or ".." in Path(name).parts:
                    raise SaveAsError(f"ZIP 路径非法：{name}")
        _replace_path(tmp_zip, target)
    finally:
        tmp_zip.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)


def _replace_path(source: Path, target: Path) -> None:
    if not target.exists():
        if source.is_dir():
            source.rename(target)
        else:
            os.replace(source, target)
        return

    old = target.parent / f".{target.name}.saveas-old-{uuid.uuid4().hex}"
    target.rename(old)
    try:
        if source.is_dir():
            source.rename(target)
        else:
            os.replace(source, target)
    except OSError:
        old.rename(target)
        raise
    finally:
        if old.exists():
            if old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
            else:
                old.unlink(missing_ok=True)


def _tree_size(root: Path) -> int:
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file())
