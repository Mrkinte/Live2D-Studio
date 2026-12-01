"""Windows 开机自启：写入 HKCU 的 Run 项，注册表即唯一状态来源。"""

from __future__ import annotations

import sys
from pathlib import Path

try:
    import winreg
except ImportError:  # 非 Windows 平台
    winreg = None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
SUPPORTED = winreg is not None


def is_enabled(value_name: str) -> bool:
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, value_name)
    except OSError:
        return False
    return True


def set_enabled(value_name: str, enabled: bool, command: str) -> None:
    if winreg is None:
        raise RuntimeError("开机自启仅支持 Windows")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, command)
            return
        try:
            winreg.DeleteValue(key, value_name)
        except FileNotFoundError:
            pass


def command_for(module: str) -> str:
    """启动命令：打包后直接用 exe，开发环境走模块入口。"""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    runner = pythonw if pythonw.is_file() else python
    return f'"{runner}" -m {module}'


class AutostartEntry:
    """One program's HKCU Run entry."""

    def __init__(self, value_name: str, module: str) -> None:
        self.value_name = value_name
        self.module = module

    @property
    def supported(self) -> bool:
        return SUPPORTED

    def is_enabled(self) -> bool:
        return is_enabled(self.value_name)

    def set_enabled(self, enabled: bool) -> None:
        set_enabled(self.value_name, enabled, self.command())

    def command(self) -> str:
        return command_for(self.module)
