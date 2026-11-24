"""Settings for the desktop pet, kept apart from the studio config."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from ..config import Config

PET_DEFAULTS: dict[str, Any] = {
    "version": 1,
    "model": "",
    "window": {
        "x": None,
        "y": None,
        "height": 420,
        "always_on_top": True,
        "edge_snap": True,
    },
    "bubble": {"enabled": True},
    "line": {"enabled": True, "min_seconds": 20, "max_seconds": 45},
    "voice": {"enabled": True, "volume": 0.8, "lipsync": True},
    "cursor_tracking": True,
    "outfits": {},
}


def pet_config_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "live2d-pet" / "config.json"


class PetConfig(Config):
    """Dot-path JSON settings for the pet process."""

    def __init__(self, path: Path | None = None) -> None:
        super().__init__(Path(path) if path is not None else pet_config_path(), PET_DEFAULTS)


def load_outfits(config: Config, model_path: str | Path) -> dict[str, str]:
    """Saved wardrobe selection for one model: ``{group id: option id}``."""
    saved = config.get("outfits")
    if not isinstance(saved, dict):
        return {}
    entry = saved.get(_model_key(model_path))
    if not isinstance(entry, dict):
        return {}
    return {
        group: option
        for group, option in entry.items()
        if isinstance(group, str) and isinstance(option, str)
    }


def save_outfits(
    config: Config, model_path: str | Path, selection: dict[str, str]
) -> None:
    saved = config.get("outfits")
    if not isinstance(saved, dict):
        saved = {}
    saved[_model_key(model_path)] = dict(selection)
    config.set("outfits", saved)
    config.save()


def _model_key(model_path: str | Path) -> str:
    return str(Path(model_path).expanduser().resolve())
