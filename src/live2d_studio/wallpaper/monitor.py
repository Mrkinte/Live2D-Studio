"""Physical-pixel monitor enumeration for the wallpaper host windows."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass

from PySide6.QtGui import QGuiApplication, QScreen

MONITORINFOF_PRIMARY = 1


@dataclass(frozen=True)
class Monitor:
    device: str
    name: str
    x: int
    y: int
    width: int
    height: int
    primary: bool

    @property
    def rect(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.width, self.height)

    @property
    def label(self) -> str:
        suffix = " · 主屏" if self.primary else ""
        return f"{self.name}  {self.width}×{self.height}{suffix}"


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


def enumerate_monitors() -> list[Monitor]:
    if sys.platform != "win32":
        return []

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    monitors: list[Monitor] = []
    proc_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    user32.GetMonitorInfoW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_MONITORINFOEXW),
    ]
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    user32.EnumDisplayMonitors.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.RECT),
        proc_type,
        wintypes.LPARAM,
    ]
    user32.EnumDisplayMonitors.restype = wintypes.BOOL

    def callback(hmonitor, _hdc, _rect, _data):
        info = _MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
        if not user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
            return True
        rect = info.rcMonitor
        device = info.szDevice
        monitors.append(
            Monitor(
                device=device,
                name=device.rsplit("\\", 1)[-1],
                x=rect.left,
                y=rect.top,
                width=max(0, rect.right - rect.left),
                height=max(0, rect.bottom - rect.top),
                primary=bool(info.dwFlags & MONITORINFOF_PRIMARY),
            )
        )
        return True

    user32.EnumDisplayMonitors(None, None, proc_type(callback), 0)
    monitors.sort(key=lambda item: (not item.primary, item.x, item.y))
    return monitors


def find_screen(monitor: Monitor) -> QScreen | None:
    screens = QGuiApplication.screens()
    for screen in screens:
        if _same_device(screen.name(), monitor.device):
            return screen
    primary = QGuiApplication.primaryScreen()
    return primary if monitor.primary else (screens[0] if screens else primary)


def _same_device(left: str, right: str) -> bool:
    if left == right:
        return True
    return left.rsplit("\\", 1)[-1] == right.rsplit("\\", 1)[-1]
