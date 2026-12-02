"""Fluent palette, theme switching and themed spin boxes for desktop windows."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication
from qfluentwidgets import (
    DoubleSpinBox,
    SpinBox,
    Theme,
    isDarkTheme,
    qconfig,
    setTheme,
)

THEMES = {
    "light": Theme.LIGHT,
    "dark": Theme.DARK,
    "auto": Theme.AUTO,
}
THEME_OPTIONS = (
    ("light", "浅色"),
    ("dark", "深色"),
    ("auto", "跟随系统"),
)
DEFAULT_THEME = "dark"
# (light, dark)
COLORS = {
    "surface0": ("#f3f3f3", "#202020"),
    "surface1": ("#fafafa", "#272727"),
    "surface2": ("#ffffff", "#2d2d2d"),
    "border": ("rgba(0, 0, 0, 20)", "rgba(255, 255, 255, 26)"),
    "text": ("#1a1a1a", "#e6e6e6"),
    "textMuted": ("#6b6b6b", "#9a9a9a"),
    "accent": ("#0067c0", "#6f7bf7"),
    "success": ("#0f7b0f", "#6ccb5f"),
    "warning": ("#9d5d00", "#fce100"),
    "error": ("#c42b1c", "#ff99a4"),
}
WINDOW_BACKGROUND = COLORS["surface0"]


def token(name: str) -> QColor:
    light, dark = COLORS[name]
    return QColor(dark if isDarkTheme() else light)


def build_palette() -> QPalette:
    offset = 1 if isDarkTheme() else 0
    text = QColor(COLORS["text"][offset])
    muted = QColor(COLORS["textMuted"][offset])
    accent = QColor(COLORS["accent"][offset])
    surface0 = QColor(COLORS["surface0"][offset])
    surface1 = QColor(COLORS["surface1"][offset])
    surface2 = QColor(COLORS["surface2"][offset])

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, surface0)
    palette.setColor(QPalette.ColorRole.WindowText, text)
    palette.setColor(QPalette.ColorRole.Base, surface2)
    palette.setColor(QPalette.ColorRole.AlternateBase, surface1)
    palette.setColor(QPalette.ColorRole.Text, text)
    palette.setColor(QPalette.ColorRole.Button, surface1)
    palette.setColor(QPalette.ColorRole.ButtonText, text)
    palette.setColor(QPalette.ColorRole.ToolTipBase, surface1)
    palette.setColor(QPalette.ColorRole.ToolTipText, text)
    palette.setColor(QPalette.ColorRole.PlaceholderText, muted)
    palette.setColor(QPalette.ColorRole.Highlight, accent)
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.Link, accent)
    palette.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, muted
    )
    palette.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, muted
    )
    palette.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, muted
    )
    return palette


def sync_app_palette() -> None:
    app = QApplication.instance()
    if app is not None:
        app.setPalette(build_palette())


def normalize_theme(name: object) -> str:
    text = str(name) if name is not None else ""
    return text if text in THEMES else DEFAULT_THEME


_palette_connected = False


def apply_theme(name: object) -> str:
    global _palette_connected
    theme_name = normalize_theme(name)
    setTheme(THEMES[theme_name])
    sync_app_palette()
    if not _palette_connected:
        qconfig.themeChangedFinished.connect(sync_app_palette)
        _palette_connected = True
    return theme_name


def apply_scheme(is_dark: bool) -> None:
    setTheme(Theme.DARK if is_dark else Theme.LIGHT)
    sync_app_palette()


class _SpinEditGeometryFix:
    """qfluentwidgets 1.11.3 + Qt 6.12: the line edit collapses to 1px.

    ``SpinBoxBase`` disables the native buttons and applies a stylesheet with
    ``padding: 0px 80px 0 10px``. Qt 6.12 then reports a degenerate
    ``SC_SpinBoxEditField``, so the internal ``QLineEdit`` is laid out at 1px.
    Restore its geometry after layout, resize and style changes.
    """

    def _sync_edit_geometry(self) -> None:
        edit = self.lineEdit()
        if edit is None:
            return
        left = 10
        right = 10
        if self.property("symbolVisible") is not False:
            up = getattr(self, "upButton", None)
            if up is not None:
                x = up.x() if up.x() > 0 else self.width() - 80
                right = max(4, self.width() - x)
        width = max(1, self.width() - left - right)
        height = max(1, self.height() - 2)
        edit.setGeometry(QRect(left, 1, width, height))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_edit_geometry()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_edit_geometry()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self._sync_edit_geometry()


class FixedSpinBox(_SpinEditGeometryFix, SpinBox):
    """Fluent spin box with the line edit width workaround."""


class FixedDoubleSpinBox(_SpinEditGeometryFix, DoubleSpinBox):
    """Fluent double spin box with the same workaround."""
