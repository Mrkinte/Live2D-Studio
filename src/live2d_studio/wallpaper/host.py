"""Win32 desktop host lookup, z-order verification and window mounting.

The wallpaper window has to become a child of the WorkerW that sits below
``SHELLDLL_DefView``; it is not enough to put a normal top-level window at the
bottom.  Everything here is plain ctypes and has no Qt dependency.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

logger = logging.getLogger(__name__)

WM_SPAWN_WORKER = 0x052C
SMTO_NORMAL = 0x0000

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CHILD = 0x40000000
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_CLIPCHILDREN = 0x02000000
WS_CLIPSIBLINGS = 0x04000000
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
LWA_ALPHA = 0x00000002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
HWND_BOTTOM = wintypes.HWND(1)
GW_HWNDNEXT = 2
GW_CHILD = 5

_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32 = None
_get_long = None
_set_long = None
_logged_failures: set[str] = set()


def _bind():
    global _user32, _get_long, _set_long
    if _user32 is not None:
        return _user32
    if sys.platform != "win32":
        raise OSError("Win32 API is only available on Windows")

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
    ]
    user32.FindWindowExW.restype = wintypes.HWND
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    user32.SetParent.restype = wintypes.HWND
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.GetTopWindow.argtypes = [wintypes.HWND]
    user32.GetTopWindow.restype = wintypes.HWND
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.ScreenToClient.restype = wintypes.BOOL
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    user32.SendMessageTimeoutW.restype = wintypes.LPARAM
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.EnumChildWindows.argtypes = [wintypes.HWND, _WNDENUMPROC, wintypes.LPARAM]
    user32.EnumChildWindows.restype = wintypes.BOOL
    user32.SetLayeredWindowAttributes.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        wintypes.BYTE,
        wintypes.DWORD,
    ]
    user32.SetLayeredWindowAttributes.restype = wintypes.BOOL

    _get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    _set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    _get_long.argtypes = [wintypes.HWND, ctypes.c_int]
    _get_long.restype = ctypes.c_ssize_t
    _set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    _set_long.restype = ctypes.c_ssize_t
    _user32 = user32
    return user32


def _hwnd(value) -> int:
    return int(value or 0)


def class_name(hwnd: int) -> str:
    user32 = _bind()
    buffer = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, buffer, 64)
    return buffer.value


def get_rect(hwnd: int) -> tuple[int, int, int, int]:
    user32 = _bind()
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return (
        rect.left,
        rect.top,
        max(0, rect.right - rect.left),
        max(0, rect.bottom - rect.top),
    )


def _children(parent: int) -> list[int]:
    user32 = _bind()
    kids: list[int] = []

    def callback(hwnd, _data):
        kids.append(_hwnd(hwnd))
        return True

    user32.EnumChildWindows(parent, _WNDENUMPROC(callback), 0)
    return kids


def _top_levels() -> list[int]:
    user32 = _bind()
    tops: list[int] = []
    hwnd = _hwnd(user32.GetTopWindow(None))
    while hwnd:
        tops.append(hwnd)
        hwnd = _hwnd(user32.GetWindow(hwnd, GW_HWNDNEXT))
    return tops


def _chain(hwnd: int) -> list[int]:
    user32 = _bind()
    chain: list[int] = []
    while hwnd:
        chain.append(hwnd)
        hwnd = _hwnd(user32.GetParent(hwnd))
    return chain[::-1]


def _sibling_index(parent: int, child: int) -> int:
    user32 = _bind()
    index = 0
    hwnd = _hwnd(user32.GetWindow(parent, GW_CHILD))
    while hwnd:
        if hwnd == child:
            return index
        index += 1
        hwnd = _hwnd(user32.GetWindow(hwnd, GW_HWNDNEXT))
    return -1


def is_below(candidate: int, reference: int) -> bool:
    """True when ``candidate`` is lower in z-order than ``reference``."""
    if not candidate or not reference or candidate == reference:
        return False
    first, second = _chain(candidate), _chain(reference)
    if candidate in second or reference in first:
        return False
    index = 0
    while index < min(len(first), len(second)) and first[index] == second[index]:
        index += 1
    if index == 0:
        tops = _top_levels()
        try:
            return tops.index(first[0]) > tops.index(second[0])
        except ValueError:
            return False
    parent = first[index - 1]
    return _sibling_index(parent, first[index]) > _sibling_index(
        parent, second[index]
    )


def find_icon_layer() -> int:
    user32 = _bind()
    progman = _hwnd(user32.FindWindowW("Progman", None))
    if not progman:
        return 0
    direct = _hwnd(user32.FindWindowExW(progman, None, "SHELLDLL_DefView", None))
    if direct:
        return direct

    found: list[int] = []

    def callback(hwnd, _data):
        if class_name(_hwnd(hwnd)) == "SHELLDLL_DefView":
            found.append(_hwnd(hwnd))
            return False
        return True

    user32.EnumChildWindows(progman, _WNDENUMPROC(callback), 0)
    return found[0] if found else 0


def find_wallpaper_host(icon_layer: int) -> int:
    """Largest visible WorkerW that really sits below the desktop icon layer."""
    user32 = _bind()
    progman = _hwnd(user32.FindWindowW("Progman", None))
    if not progman:
        return 0
    user32.SendMessageTimeoutW(
        progman, WM_SPAWN_WORKER, 0, 0, SMTO_NORMAL, 1000, None
    )

    candidates = [h for h in _children(progman) if class_name(h) == "WorkerW"]
    candidates += [h for h in _top_levels() if class_name(h) == "WorkerW"]

    best, best_area = 0, 0
    for hwnd in candidates:
        if not user32.IsWindowVisible(hwnd):
            continue
        _left, _top, width, height = get_rect(hwnd)
        area = width * height
        if area <= best_area:
            continue
        if icon_layer and not is_below(hwnd, icon_layer):
            continue
        best, best_area = hwnd, area
    return best


def attach_window(
    hwnd: int, host: int, rect: tuple[int, int, int, int]
) -> None:
    user32 = _bind()

    # Qt 窗口在 show 之后仍是 WS_POPUP，先切成 WS_CHILD 再 SetParent，
    # 否则 GetParent 会把它当成顶层窗口并返回空句柄。
    style = _get_long(hwnd, GWL_STYLE)
    style &= ~(
        WS_POPUP
        | WS_CAPTION
        | WS_THICKFRAME
        | WS_SYSMENU
        | WS_MINIMIZEBOX
        | WS_MAXIMIZEBOX
    )
    style |= WS_CHILD | WS_VISIBLE | WS_CLIPCHILDREN | WS_CLIPSIBLINGS
    _set_long(hwnd, GWL_STYLE, style)

    user32.SetParent(hwnd, host)
    if _hwnd(user32.GetParent(hwnd)) != host:
        raise OSError(
            ctypes.get_last_error(),
            "SetParent 失败（常见原因：进程权限比 Explorer 高）",
        )

    ex_style = _get_long(hwnd, GWL_EXSTYLE)
    ex_style = (ex_style & ~WS_EX_APPWINDOW) | (
        WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT | WS_EX_LAYERED
    )
    _set_long(hwnd, GWL_EXSTYLE, ex_style)

    # 新版 Windows 的 Progman 带 WS_EX_NOREDIRECTIONBITMAP，普通子窗口不会被
    # DWM 合成；标成 layered 并给定不透明 alpha 后才会出现在桌面上。
    user32.SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA)

    point = wintypes.POINT(rect[0], rect[1])
    user32.ScreenToClient(host, ctypes.byref(point))
    user32.SetWindowPos(
        hwnd,
        HWND_BOTTOM,
        point.x,
        point.y,
        rect[2],
        rect[3],
        SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW,
    )
    _logged_failures.clear()


def detach_window(hwnd: int) -> None:
    if sys.platform != "win32" or not hwnd:
        return
    try:
        _bind().SetParent(hwnd, None)
    except OSError:
        pass


def window_healthy(hwnd: int, host: int, icon_layer: int) -> bool:
    if not hwnd or not host or sys.platform != "win32":
        return False
    try:
        user32 = _bind()
        if not user32.IsWindow(hwnd):
            return False
        if _hwnd(user32.GetParent(hwnd)) != host:
            return False
        return not icon_layer or is_below(hwnd, icon_layer)
    except OSError:
        return False


def log_failure(key: str, message: str) -> None:
    if key in _logged_failures:
        return
    _logged_failures.add(key)
    logger.warning(message)
