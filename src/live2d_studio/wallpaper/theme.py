"""Wallpaper theme built on the shared Fluent palette."""

from __future__ import annotations

from ..ui_theme import (
    COLORS,
    DEFAULT_THEME,
    THEMES,
    THEME_OPTIONS,
    ThemedDoubleSpinBox,
    ThemedSpinBox,
    apply_scheme,
    apply_theme,
    build_palette,
    normalize_theme,
)

WINDOW_BACKGROUND = COLORS["surface0"]


def wallpaper_palette():
    return build_palette()


def apply_system_scheme(is_dark: bool) -> None:
    apply_scheme(is_dark)


__all__ = [
    "DEFAULT_THEME",
    "THEMES",
    "THEME_OPTIONS",
    "ThemedDoubleSpinBox",
    "ThemedSpinBox",
    "WINDOW_BACKGROUND",
    "apply_theme",
    "normalize_theme",
    "wallpaper_palette",
    "apply_system_scheme",
]
