"""Collect model file references and find unused assets. No Qt imports."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ...core.fileio import read_json_optional
from ...core.hit_areas import group_for_action
from ...core.manifest import manifest_path
from ...core.model3 import motion_entries, motion_groups, read_model3
from .backup import is_backup

TEXTURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
AUDIO_SUFFIXES = (".mp3", ".wav", ".ogg", ".m4a", ".aac", ".webm")
ASSET_SUFFIXES = (
    *TEXTURE_SUFFIXES,
    *AUDIO_SUFFIXES,
    ".moc3",
    ".motion3.json",
    ".physics3.json",
    ".exp3.json",
    ".cdi3.json",
    ".pose3.json",
    ".userdata3.json",
)
EXCLUDED_NAMES = {".live2d-wallpaper.json", ".ds_store", "thumbs.db"}


@dataclass
class ReferenceIndex:
    root: Path
    referenced: frozenset[str]
    missing: tuple[str, ...]
    fatal_missing: tuple[str, ...]
    orphan_files: tuple[str, ...]
    dangling_hit_areas: tuple[int, ...]
    stale_manifest_motions: tuple[int, ...]
    motion_files: frozenset[str]
    audio_files: frozenset[str]
    model3_count: int
    manifest: dict | None


def build_reference_index(
    model3_path: str | Path,
    *,
    art_mesh_ids: frozenset[str] = frozenset(),
) -> ReferenceIndex:
    path = Path(model3_path).expanduser().resolve()
    root = path.parent
    data = read_model3(path)
    manifest_file = manifest_path(path)
    manifest = read_json_optional(manifest_file)

    referenced = model3_references(data) | manifest_references(manifest)
    missing: list[str] = []
    fatal: list[str] = []
    for rel in sorted(referenced):
        target = (root / rel).resolve()
        if target.is_file() and target.is_relative_to(root):
            continue
        missing.append(rel)
        if rel.lower().endswith((".moc3", *TEXTURE_SUFFIXES)):
            fatal.append(rel)

    return ReferenceIndex(
        root=root,
        referenced=frozenset(referenced),
        missing=tuple(missing),
        fatal_missing=tuple(fatal),
        orphan_files=_orphan_files(
            root, referenced, path.name, manifest_file.name
        ),
        dangling_hit_areas=_dangling_hit_areas(data, art_mesh_ids),
        stale_manifest_motions=_stale_manifest_motions(path, data, manifest),
        motion_files=frozenset(
            entry.file.replace("\\", "/") for entry in motion_entries(path, data)
        ),
        audio_files=frozenset(
            entry.sound.replace("\\", "/")
            for entry in motion_entries(path, data)
            if entry.sound
        ),
        model3_count=sum(1 for item in root.rglob("*.model3.json") if item.is_file()),
        manifest=manifest,
    )


def model3_references(data: dict) -> set[str]:
    refs: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, str):
            rel = node.replace("\\", "/").strip()
            if rel.lower().endswith(ASSET_SUFFIXES):
                refs.add(rel)

    file_refs = data.get("FileReferences")
    if isinstance(file_refs, dict):
        walk(file_refs)
    return refs


def manifest_references(manifest: dict | None) -> set[str]:
    if not isinstance(manifest, dict):
        return set()
    refs: set[str] = set()
    rows = manifest.get("motions")
    if not isinstance(rows, list):
        return refs
    for row in rows:
        if not isinstance(row, dict):
            continue
        file_name = row.get("file")
        if isinstance(file_name, str) and file_name.strip():
            refs.add(file_name.replace("\\", "/").strip())
    return refs


def _orphan_files(
    root: Path, referenced: set[str], model3_name: str, manifest_name: str
) -> tuple[str, ...]:
    orphans: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file() or is_backup(path):
            continue
        name = path.name.lower()
        if name in EXCLUDED_NAMES:
            continue
        if name.endswith(".model3.json") or name == manifest_name.lower():
            continue
        rel = path.relative_to(root).as_posix()
        if rel in referenced:
            continue
        orphans.append(rel)
    return tuple(sorted(orphans))


def _dangling_hit_areas(
    data: dict, art_mesh_ids: frozenset[str]
) -> tuple[int, ...]:
    groups = motion_groups(data)
    raw = data.get("HitAreas")
    if not isinstance(raw, list):
        return ()
    result: list[int] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            result.append(index)
            continue
        name = str(item.get("Name") or "").strip()
        mesh_id = str(item.get("Id") or "").strip()
        if not name or not mesh_id:
            result.append(index)
            continue
        resolved = name if name in groups else group_for_action(name, groups)
        if resolved is None or (art_mesh_ids and mesh_id not in art_mesh_ids):
            result.append(index)
    return tuple(result)


def _stale_manifest_motions(
    model3_path: Path, data: dict, manifest: dict | None
) -> tuple[int, ...]:
    rows = manifest.get("motions") if isinstance(manifest, dict) else None
    if not isinstance(rows, list):
        return ()
    model_files = {
        entry.file.replace("\\", "/") for entry in motion_entries(model3_path, data)
    }
    result: list[int] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            result.append(index)
            continue
        file_name = row.get("file")
        if not isinstance(file_name, str):
            result.append(index)
            continue
        if file_name.replace("\\", "/") not in model_files:
            result.append(index)
    return tuple(result)
