from __future__ import annotations

from live2d_studio.wallpaper.theme import (
    DEFAULT_THEME,
    THEMES,
    THEME_OPTIONS,
    normalize_theme,
)


def test_known_theme_names_are_kept() -> None:
    for name in THEMES:
        assert normalize_theme(name) == name


def test_unknown_theme_falls_back_to_default() -> None:
    assert normalize_theme("sepia") == DEFAULT_THEME
    assert normalize_theme(None) == DEFAULT_THEME


def test_options_cover_all_themes() -> None:
    assert {value for value, _ in THEME_OPTIONS} == set(THEMES)
