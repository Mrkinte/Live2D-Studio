from __future__ import annotations

import hashlib
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _cache_dir() -> Path:
    d = Path(tempfile.gettempdir()) / "live2d-webp-cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _convert_webp(webp_path: Path) -> Path:
    dest = _cache_dir() / (
        hashlib.sha256(
            f"{webp_path.resolve()}|{webp_path.stat().st_mtime}".encode()
        ).hexdigest()
        + ".png"
    )
    if dest.exists() and dest.stat().st_size > 0:
        return dest

    from PIL import Image

    with Image.open(webp_path) as img:
        img.load()
        img.convert("RGBA").save(dest, "PNG", optimize=True)
    return dest


@dataclass(frozen=True)
class ModelResolution:
    json_str: str
    root_path: str
    needs_load_from_string: bool


def resolve_model_for_live2d(model3_path: str | Path) -> ModelResolution:
    path = Path(model3_path).expanduser().resolve()
    root = path.parent

    data = _read_json(path)
    refs = data.get("FileReferences") if isinstance(data, dict) else None
    textures = refs.get("Textures") if isinstance(refs, dict) else None
    if not isinstance(textures, list):
        return ModelResolution("", str(root), False)

    needs_patch = False
    patched: list[str] = []
    for rel in textures:
        rel_str = str(rel).replace("\\", "/")
        if Path(rel_str).suffix.lower() == ".webp":
            abs_path = (root / rel_str).resolve()
            if abs_path.is_file():
                patched.append(_convert_webp(abs_path).as_posix())
                needs_patch = True
                continue
        patched.append(rel_str)

    if not needs_patch:
        return ModelResolution("", str(root), False)

    refs["Textures"] = patched
    json_str = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    return ModelResolution(json_str, str(root), True)
