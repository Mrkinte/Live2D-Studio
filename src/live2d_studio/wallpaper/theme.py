"""Wallpaper theme built on the shared Fluent palette."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget
from qfluentwidgets import CustomStyleSheet, setStyleSheet

from ..ui_theme import (
    COLORS,
    DEFAULT_THEME,
    THEMES,
    THEME_OPTIONS,
    FixedDoubleSpinBox,
    FixedSpinBox,
    apply_scheme,
    apply_theme,
    build_palette,
    normalize_theme,
)

WINDOW_BACKGROUND = COLORS["surface0"]

_CONTENT_SURFACE_QSS = (
    "StackedWidget {"
    " border: none;"
    " border-radius: 0;"
    " background-color: transparent;"
    "}"
)


def flatten_content_surface(widget: QWidget) -> None:
    """去掉浅色主题内容区自带且会被页面盖住的圆角边框。"""
    sheet = CustomStyleSheet(widget).setCustomStyleSheet(
        _CONTENT_SURFACE_QSS, _CONTENT_SURFACE_QSS
    )
    setStyleSheet(widget, sheet)


def wallpaper_palette():
    return build_palette()


def apply_system_scheme(is_dark: bool) -> None:
    apply_scheme(is_dark)


__all__ = [
    "DEFAULT_THEME",
    "THEMES",
    "THEME_OPTIONS",
    "FixedDoubleSpinBox",
    "FixedSpinBox",
    "WINDOW_BACKGROUND",
    "flatten_content_surface",
    "apply_theme",
    "normalize_theme",
    "wallpaper_palette",
    "apply_system_scheme",
]
