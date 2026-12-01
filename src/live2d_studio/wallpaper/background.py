"""Draw the current desktop wallpaper, with a dark gradient fallback."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap

from .monitor import Monitor

SPI_GETDESKWALLPAPER = 0x0073
DESKTOP_KEY = r"Control Panel\Desktop"

try:
    import winreg
except ImportError:  # 非 Windows 平台
    winreg = None


def desktop_wallpaper_path() -> Path | None:
    if sys.platform != "win32":
        return None
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    buffer = ctypes.create_unicode_buffer(1024)
    if not user32.SystemParametersInfoW(
        SPI_GETDESKWALLPAPER, len(buffer), buffer, 0
    ):
        return None
    path = Path(buffer.value)
    return path if path.is_file() else None


def wallpaper_style() -> str:
    if winreg is None:
        return "fill"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, DESKTOP_KEY) as key:
            style = str(winreg.QueryValueEx(key, "WallpaperStyle")[0])
            tile = str(winreg.QueryValueEx(key, "TileWallpaper")[0])
    except OSError:
        return "fill"
    if tile == "1":
        return "tile"
    return {
        "10": "fill",
        "6": "fit",
        "2": "stretch",
        "0": "center",
        "22": "span",
    }.get(style, "fill")


def background_for_monitor(monitor: Monitor, dpr: float) -> QPixmap:
    width = max(1, int(monitor.width))
    height = max(1, int(monitor.height))
    canvas = QPixmap(width, height)
    canvas.fill(QColor("#0b0e16"))

    source = QPixmap(str(desktop_wallpaper_path() or ""))
    if source.isNull():
        _paint_gradient(canvas, width, height)
    else:
        painter = QPainter(canvas)
        try:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            _paint_wallpaper(painter, source, width, height, wallpaper_style())
        finally:
            painter.end()

    canvas.setDevicePixelRatio(max(0.1, float(dpr)))
    return canvas


def _paint_gradient(canvas: QPixmap, width: int, height: int) -> None:
    painter = QPainter(canvas)
    try:
        gradient = QLinearGradient(0, 0, 0, height)
        gradient.setColorAt(0.0, QColor("#11182b"))
        gradient.setColorAt(0.55, QColor("#0b1120"))
        gradient.setColorAt(1.0, QColor("#05070d"))
        painter.fillRect(0, 0, width, height, gradient)
    finally:
        painter.end()


def _paint_wallpaper(
    painter: QPainter, source: QPixmap, width: int, height: int, style: str
) -> None:
    if style == "tile":
        painter.drawTiledPixmap(0, 0, width, height, source)
        return
    if style == "center":
        _paint_gradient_painter(painter, width, height)
        painter.drawPixmap(
            (width - source.width()) // 2,
            (height - source.height()) // 2,
            source,
        )
        return

    if style == "fit":
        mode = Qt.AspectRatioMode.KeepAspectRatio
    elif style == "stretch":
        mode = Qt.AspectRatioMode.IgnoreAspectRatio
    else:
        mode = Qt.AspectRatioMode.KeepAspectRatioByExpanding

    scaled = source.scaled(
        width,
        height,
        mode,
        Qt.TransformationMode.SmoothTransformation,
    )
    if scaled.isNull():
        _paint_gradient_painter(painter, width, height)
        return
    painter.drawPixmap(
        (width - scaled.width()) // 2,
        (height - scaled.height()) // 2,
        scaled,
    )


def _paint_gradient_painter(painter: QPainter, width: int, height: int) -> None:
    gradient = QLinearGradient(0, 0, 0, height)
    gradient.setColorAt(0.0, QColor("#11182b"))
    gradient.setColorAt(0.55, QColor("#0b1120"))
    gradient.setColorAt(1.0, QColor("#05070d"))
    painter.fillRect(0, 0, width, height, gradient)
