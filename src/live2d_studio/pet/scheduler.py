"""Random-interval idle line scheduler."""

from __future__ import annotations

import random
from typing import Sequence

from PySide6.QtCore import QObject, QTimer, Signal

from .lines import LineEntry, pick_idle_line

DEFAULT_MIN_SECONDS = 20.0
DEFAULT_MAX_SECONDS = 45.0


class LineScheduler(QObject):
    """Emit one line at random intervals whenever the pet is idle."""

    line_requested = Signal(object)

    def __init__(self, lines: Sequence[LineEntry], config, parent=None) -> None:
        super().__init__(parent)
        self._lines = list(lines)
        self._config = config
        self._rng = random.Random()
        self._running = False
        self._busy = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._emit_line)

    def set_lines(self, lines: Sequence[LineEntry]) -> None:
        self._lines = list(lines)

    def start(self) -> None:
        self._running = True
        self._schedule()

    def pause(self) -> None:
        self._running = False
        self._timer.stop()

    def note_motion_finished(self) -> None:
        self._busy = False
        self._schedule()

    def _interval_ms(self) -> int:
        try:
            low = float(self._config.get("line.min_seconds", DEFAULT_MIN_SECONDS))
            high = float(self._config.get("line.max_seconds", DEFAULT_MAX_SECONDS))
        except (TypeError, ValueError):
            low, high = DEFAULT_MIN_SECONDS, DEFAULT_MAX_SECONDS
        low, high = max(1.0, min(low, high)), max(1.0, max(low, high))
        return int(self._rng.uniform(low, high) * 1000)

    def _schedule(self) -> None:
        if self._running and not self._busy:
            self._timer.start(self._interval_ms())

    def _emit_line(self) -> None:
        if not self._running:
            return
        line = pick_idle_line(self._lines, self._rng)
        if line is None:
            self._schedule()
            return
        self._busy = True
        self.line_requested.emit(line)
