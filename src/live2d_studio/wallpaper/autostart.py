"""壁纸开机自启，注册表逻辑在 runtime.autostart。"""

from __future__ import annotations

from ..runtime.autostart import AutostartEntry

_entry = AutostartEntry("Live2D Wallpaper", "live2d_studio.wallpaper")

SUPPORTED = _entry.supported


def is_enabled() -> bool:
    return _entry.is_enabled()


def set_enabled(enabled: bool) -> None:
    _entry.set_enabled(enabled)


def command() -> str:
    return _entry.command()
