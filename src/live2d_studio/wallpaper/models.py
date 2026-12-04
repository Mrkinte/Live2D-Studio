"""Model library and per-model appearance files for the wallpaper."""

from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .config import models_dir

MODEL_SUFFIX = ".model3.json"
ZIP_SUFFIX = ".zip"
APPEARANCE_FILE = ".live2d-wallpaper.json"


@dataclass(frozen=True)
class ModelEntry:
    folder: Path
    model_path: Path
    name: str


def list_models(root: Path | None = None) -> list[ModelEntry]:
    folder = Path(root) if root is not None else models_dir()
    if not folder.is_dir():
        return []
    entries: list[ModelEntry] = []
    for child in folder.iterdir():
        if not child.is_dir():
            continue
        model = find_model_in(child)
        if model is None:
            continue
        entries.append(ModelEntry(folder=child, model_path=model, name=child.name))
    entries.sort(key=lambda item: item.name.lower())
    return entries


def find_model_in(folder: Path) -> Path | None:
    folder = Path(folder)
    if not folder.is_dir():
        return None
    exact = folder / f"{folder.name}{MODEL_SUFFIX}"
    if exact.is_file():
        return exact
    top_level = sorted(folder.glob(f"*{MODEL_SUFFIX}"))
    if top_level:
        return top_level[0]
    nested = sorted(folder.rglob(f"*{MODEL_SUFFIX}"))
    return nested[0] if nested else None


def import_model(source: Path, root: Path | None = None) -> ModelEntry:
    source = Path(source).expanduser().resolve()
    target_root = Path(root) if root is not None else models_dir()
    target_root = target_root.expanduser().resolve()

    if source.is_file() and source.suffix.lower() == ZIP_SUFFIX:
        return _import_zip(source, target_root)

    if not source.is_dir():
        raise ValueError("请选择模型文件夹或 Zip 压缩包")
    model = find_model_in(source)
    if model is None:
        raise ValueError("该文件夹中没有 .model3.json 文件")

    if source == target_root or target_root in source.parents:
        return ModelEntry(folder=source, model_path=model, name=source.name)

    return _copy_into_library(source, source.name, target_root)


def _import_zip(source: Path, target_root: Path) -> ModelEntry:
    """解压到临时目录，找到模型文件夹后再复制进模型库。"""
    with tempfile.TemporaryDirectory(prefix="live2d-model-") as temp:
        staging = Path(temp) / "extract"
        staging.mkdir()
        try:
            with zipfile.ZipFile(source) as archive:
                _extract_safely(archive, staging)
        except (zipfile.BadZipFile, RuntimeError) as exc:
            raise ValueError("压缩包已损坏或无法读取") from exc

        model = find_model_in(staging)
        if model is None:
            raise ValueError("压缩包中没有 .model3.json 文件")
        folder = _model_folder(model, staging)
        name = source.stem if folder == staging else folder.name
        return _copy_into_library(folder, name, target_root)


def _extract_safely(archive: zipfile.ZipFile, destination: Path) -> None:
    root = destination.resolve()
    for member in archive.infolist():
        name = member.filename.replace("\\", "/")
        parts = [part for part in name.split("/") if part not in ("", ".")]
        # 跳过目录项和 macOS 元数据
        if not parts or name.endswith("/"):
            continue
        leaf = parts[-1]
        if "__MACOSX" in parts or leaf == ".DS_Store" or leaf.startswith("._"):
            continue
        target = (root / name).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"压缩包包含非法路径：{member.filename}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(member) as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst)


def _model_folder(model3: Path, staging: Path) -> Path:
    """Zip 通常把模型包在顶层文件夹里，优先导入那一层以保留同级资源。"""
    parent = model3.parent
    if parent == staging:
        return staging
    top = staging / parent.relative_to(staging).parts[0]
    return top if top.is_dir() else parent


def _copy_into_library(folder: Path, name: str, target_root: Path) -> ModelEntry:
    target_root.mkdir(parents=True, exist_ok=True)
    unique = _unique_name(target_root, name)
    target = target_root / unique
    shutil.copytree(folder, target)
    copied = find_model_in(target)
    if copied is None:
        raise ValueError("复制后未找到模型文件")
    return ModelEntry(folder=target, model_path=copied, name=unique)


def delete_model(entry: ModelEntry) -> None:
    folder = Path(entry.folder)
    if folder.is_dir():
        shutil.rmtree(folder)


def appearance_path(model_path: str | Path) -> Path:
    path = Path(model_path).expanduser().resolve()
    return path.parent / APPEARANCE_FILE


def load_appearance(model_path: str | Path) -> dict:
    try:
        data = json.loads(appearance_path(model_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    expression = data.get("expression")
    wardrobe = {
        group: option
        for group, option in _dict(data.get("wardrobe")).items()
        if isinstance(group, str) and isinstance(option, str)
    }
    return {
        "expression": expression if isinstance(expression, str) else "",
        "wardrobe": wardrobe,
    }


def save_appearance(
    model_path: str | Path,
    expression: str | None = None,
    wardrobe: dict[str, str] | None = None,
) -> None:
    saved = load_appearance(model_path)
    if expression is not None:
        saved["expression"] = expression
    if wardrobe is not None:
        saved["wardrobe"] = dict(wardrobe)
    data = {
        "version": 1,
        "expression": saved["expression"],
        "wardrobe": saved["wardrobe"],
    }
    appearance_path(model_path).write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _unique_name(root: Path, name: str) -> str:
    candidate = name
    index = 2
    while (root / candidate).exists():
        candidate = f"{name} ({index})"
        index += 1
    return candidate


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}
