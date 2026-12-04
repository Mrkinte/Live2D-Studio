"""壁纸进程的设置。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import Config, user_config_dir

WALLPAPER_DEFAULTS: dict[str, Any] = {
    "version": 1,
    "appearance": {"theme": "dark"},
    "monitors": {},
    "fps": 30,
    "interaction": {
        "sound": True,
        "volume": 0.8,
        "click": False,
    },
    "pause": {
        "fullscreen": True,
        "locked": True,
        "battery": False,
    },
    "display": {"auto_reload": False},
}


def wallpaper_config_path() -> Path:
    return user_config_dir("live2d-wallpaper") / "config.json"


def models_dir() -> Path:
    folder = wallpaper_config_path().parent / "models"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


class WallpaperConfig(Config):
    """Dot-path JSON settings for the wallpaper process."""

    def __init__(self, path: Path | None = None) -> None:
        super().__init__(
            Path(path) if path is not None else wallpaper_config_path(),
            WALLPAPER_DEFAULTS,
        )


def primary_device(monitors) -> str:
    for monitor in monitors:
        if monitor.primary:
            return monitor.device
    return monitors[0].device if monitors else ""


def monitor_defaults(primary: bool) -> dict:
    return {
        "enabled": bool(primary),
        "inherit": not primary,
        "model": "",
        "animation": {"group": "", "index": -1},
        "loop": True,
        "fit": "cover",
        "scale": 1.0,
        "offset_x": 0.0,
        "offset_y": 0.0,
    }


def monitor_entry(config: Config, device: str, *, primary: bool = False) -> dict:
    """One monitor's settings with stable defaults."""
    defaults = monitor_defaults(primary)
    entry = _dict(_dict(config.get("monitors")).get(device))
    return {
        "enabled": _flag(entry.get("enabled"), defaults["enabled"]),
        "inherit": False if primary else _flag(entry.get("inherit"), True),
        "model": str(entry.get("model", "") or ""),
        "animation": _animation(entry.get("animation")),
        "loop": _flag(entry.get("loop"), True),
        "fit": _fit(entry.get("fit")),
        "scale": _number(entry.get("scale"), 1.0),
        "offset_x": _number(entry.get("offset_x"), 0.0),
        "offset_y": _number(entry.get("offset_y"), 0.0),
    }


def resolved_monitor_config(
    config: Config, device: str, primary: str | None = None
) -> dict:
    """Effective settings for one monitor, following the primary when inheriting."""
    is_primary = bool(primary) and device == primary
    entry = monitor_entry(config, device, primary=is_primary)
    source = entry
    if not is_primary and entry["inherit"] and primary:
        source = monitor_entry(config, primary, primary=True)

    return {
        "enabled": entry["enabled"],
        "model": source["model"],
        "animation": source["animation"],
        "loop": source["loop"],
        "fit": source["fit"],
        "scale": source["scale"],
        "offset_x": source["offset_x"],
        "offset_y": source["offset_y"],
        "fps": max(1, int(_number(config.get("fps"), 30))),
    }


def update_monitor(config: Config, device: str, **values) -> None:
    """Write monitor fields; device names contain dots, so avoid dot-path keys."""
    monitors = dict(_dict(config.get("monitors")))
    entry = dict(_dict(monitors.get(device)))
    entry.update(values)
    monitors[device] = entry
    config.set("monitors", monitors)


def _fit(value: object) -> str:
    return value if isinstance(value, str) and value else "cover"


def _flag(value: object, fallback: bool) -> bool:
    return value if isinstance(value, bool) else bool(fallback)


def _animation(value: object) -> dict:
    raw = _dict(value)
    group = raw.get("group", "")
    try:
        index = int(raw.get("index", -1))
    except (TypeError, ValueError):
        index = -1
    return {"group": group if isinstance(group, str) else "", "index": index}


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _number(value: object, fallback: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return float(fallback)
    return float(value)
