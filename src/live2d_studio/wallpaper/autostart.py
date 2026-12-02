"""壁纸开机自启，注册表逻辑在 runtime.autostart。"""

from __future__ import annotations

from ..runtime.autostart import AutostartEntry, read_command

_entry = AutostartEntry(
    "Live2D Wallpaper", "live2d_studio.wallpaper", ("--autostart",)
)

SUPPORTED = _entry.supported


def is_enabled() -> bool:
    return _entry.is_enabled()


def set_enabled(enabled: bool) -> None:
    _entry.set_enabled(enabled)


def command() -> str:
    return _entry.command()


def ensure_current() -> None:
    """启动项存在但命令与当前期望不一致（如旧版缺少 --autostart）时重写。"""
    if not _entry.is_enabled():
        return
    if read_command(_entry.value_name) != _entry.command():
        _entry.set_enabled(True)
