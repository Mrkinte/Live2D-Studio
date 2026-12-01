"""Load model3.json and the Atlas manifest for the runtime apps.

The pet and wallpaper only need read access, so failures degrade to empty
metadata instead of aborting startup.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..core.atlas_manifest import PetManifest, parse_manifest
from ..core.manifest import load_manifest, manifest_path
from ..core.model3 import read_model3


@dataclass(frozen=True)
class ModelMetadata:
    """Parsed model3 data and the runtime manifest for one model folder."""

    data: dict | None
    manifest: PetManifest


def read_model_metadata(model3_path: str | Path) -> ModelMetadata:
    """Best-effort metadata; ``data`` is None when model3.json cannot be read."""
    path = Path(model3_path).expanduser()
    try:
        data: dict | None = read_model3(path)
    except Exception:
        data = None
    try:
        manifest_data = load_manifest(manifest_path(path))
    except Exception:
        manifest_data = None
    return ModelMetadata(data, parse_manifest(manifest_data, data or {}, path))
