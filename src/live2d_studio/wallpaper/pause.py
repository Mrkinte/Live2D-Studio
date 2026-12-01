"""Low-frequency pause policy: lock screen, fullscreen apps and battery."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

DESKTOP_SWITCHDESKTOP = 0x0100
QUNS_BUSY = 2
QUNS_RUNNING_D3D_FULL_SCREEN = 3
QUNS_PRESENTATION_MODE = 4


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


def is_locked() -> bool:
    if sys.platform != "win32":
        return False
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.OpenInputDesktop.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    user32.OpenInputDesktop.restype = wintypes.HANDLE
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.CloseDesktop.restype = wintypes.BOOL

    desktop = user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
    if not desktop:
        return True
    user32.CloseDesktop(desktop)
    return False


def is_fullscreen_app() -> bool:
    if sys.platform != "win32":
        return False
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    state = ctypes.c_int()
    shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
    result = shell32.SHQueryUserNotificationState(ctypes.byref(state))
    if result != 0:
        return False
    return state.value in (
        QUNS_BUSY,
        QUNS_RUNNING_D3D_FULL_SCREEN,
        QUNS_PRESENTATION_MODE,
    )


def is_on_battery() -> bool:
    if sys.platform != "win32":
        return False
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    status = _SYSTEM_POWER_STATUS()
    if not kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return False
    if status.ACLineStatus == 1:
        return False
    return status.ACLineStatus == 0 and status.BatteryFlag != 255


def should_pause(config) -> bool:
    if sys.platform != "win32":
        return False
    if bool(config.get("pause.locked", True)) and is_locked():
        return True
    if bool(config.get("pause.fullscreen", True)) and is_fullscreen_app():
        return True
    if bool(config.get("pause.battery", False)) and is_on_battery():
        return True
    return False
