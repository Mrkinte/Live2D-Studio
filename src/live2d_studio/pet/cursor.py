"""Global cursor polling so the model keeps looking at the mouse."""

from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QRect, QTimer
from PySide6.QtGui import QCursor, QGuiApplication


def screen_point_to_canvas(
    cursor: QPoint, area: QRect, width: int, height: int, dpr: float
) -> tuple[float, float]:
    """Map the whole screen onto the canvas viewport (screen center = neutral gaze)."""
    if area.width() <= 0 or area.height() <= 0:
        return 0.0, 0.0
    nx = (cursor.x() - area.x()) / area.width()
    ny = (cursor.y() - area.y()) / area.height()
    nx = min(1.0, max(0.0, nx))
    ny = min(1.0, max(0.0, ny))
    return nx * width * dpr, ny * height * dpr


class GlobalCursorTracker(QObject):
    """Drive ``Drag`` from the pointer's position on the pet's screen."""

    INTERVAL_MS = 33

    def __init__(self, canvas, parent=None) -> None:
        super().__init__(parent)
        self._canvas = canvas
        self._enabled = True
        self._timer = QTimer(self)
        self._timer.setInterval(self.INTERVAL_MS)
        self._timer.timeout.connect(self._tick)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if self._enabled:
            self.start()
        else:
            self.stop()

    def start(self) -> None:
        if self._enabled:
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        canvas = self._canvas
        model = canvas.model
        if model is None or not canvas.isVisible():
            return
        screen = canvas.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        x, y = screen_point_to_canvas(
            QCursor.pos(),
            screen.availableGeometry(),
            canvas.width(),
            canvas.height(),
            canvas.devicePixelRatioF(),
        )
        try:
            model.Drag(x, y)
        except Exception:
            pass
