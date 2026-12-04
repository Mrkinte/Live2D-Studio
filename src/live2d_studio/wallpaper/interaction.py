"""全局鼠标钩子：只上报落在桌面本身的点击。"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)

WH_MOUSE_LL = 14
HC_ACTION = 0
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
GA_ROOT = 2
CLICK_SLOP = 4

DESKTOP_ROOTS = frozenset({"Progman", "WorkerW"})

_HOOK_TYPE = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
)


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


_user32 = None
_kernel32 = None


def _bind():
    global _user32, _kernel32
    if _user32 is not None:
        return _user32, _kernel32
    if sys.platform != "win32":
        raise OSError("Win32 API is only available on Windows")

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.SetWindowsHookExW.argtypes = [
        ctypes.c_int,
        _HOOK_TYPE,
        wintypes.HINSTANCE,
        wintypes.DWORD,
    ]
    user32.SetWindowsHookExW.restype = wintypes.HANDLE
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
    user32.UnhookWindowsHookEx.restype = wintypes.BOOL
    user32.CallNextHookEx.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    _user32, _kernel32 = user32, kernel32
    return user32, kernel32


def root_class_at(x: int, y: int) -> str:
    user32, _ = _bind()
    hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    if not hwnd:
        return ""
    root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    buffer = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(root, buffer, 64)
    return buffer.value


def is_desktop_point(x: int, y: int) -> bool:
    """点击是否落在桌面本身。"""
    if sys.platform != "win32":
        return False
    try:
        return root_class_at(x, y) in DESKTOP_ROOTS
    except OSError:
        return False


class DesktopClickWatcher(QObject):
    clicked = Signal(int, int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._hook = None
        self._proc = None
        self._user32 = None
        self._press: tuple[int, int] | None = None

    @property
    def active(self) -> bool:
        return self._hook is not None

    def set_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self.active:
            return
        if enabled:
            self._install()
        else:
            self._uninstall()

    def shutdown(self) -> None:
        self._uninstall()

    def _install(self) -> None:
        if sys.platform != "win32":
            return
        try:
            user32, kernel32 = _bind()
            # 保持回调引用，避免被回收
            self._proc = _HOOK_TYPE(self._on_mouse)
            hook = user32.SetWindowsHookExW(
                WH_MOUSE_LL,
                self._proc,
                kernel32.GetModuleHandleW(None),
                0,
            )
            if not hook:
                raise ctypes.WinError(ctypes.get_last_error())
        except OSError as exc:
            self._proc = None
            logger.warning("安装鼠标钩子失败：%s", exc)
            return
        self._user32 = user32
        self._hook = hook

    def _uninstall(self) -> None:
        if self._hook is not None and self._user32 is not None:
            try:
                self._user32.UnhookWindowsHookEx(self._hook)
            except OSError:
                pass
        self._hook = None
        self._proc = None
        self._user32 = None
        self._press = None

    def _on_mouse(self, code: int, w_param: int, l_param: int) -> int:
        user32 = self._user32
        if user32 is None:
            return 0
        if code == HC_ACTION:
            try:
                info = ctypes.cast(
                    l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)
                ).contents
                x, y = int(info.pt.x), int(info.pt.y)
                if w_param == WM_LBUTTONDOWN:
                    self._press = (x, y) if is_desktop_point(x, y) else None
                elif w_param == WM_LBUTTONUP:
                    press = self._press
                    self._press = None
                    if (
                        press is not None
                        and abs(x - press[0]) <= CLICK_SLOP
                        and abs(y - press[1]) <= CLICK_SLOP
                        and is_desktop_point(x, y)
                    ):
                        self.clicked.emit(x, y)
            except Exception:
                # 钩子内抛异常会截断全局鼠标链
                pass
        return user32.CallNextHookEx(None, code, w_param, l_param)
