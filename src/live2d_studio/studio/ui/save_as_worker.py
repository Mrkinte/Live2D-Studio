from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal

from ..domain.save_as import SaveAsCancelled, SaveAsOptions, SaveAsSource, execute_save_as


class SaveAsWorker(QThread):
    progress = Signal(int, str)
    finished_ok = Signal(object)
    error = Signal(object)
    cancelled = Signal()

    def __init__(self, source: SaveAsSource, options: SaveAsOptions, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._source = source
        self._options = options
        self._stop = False

    def request_stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        try:
            report = execute_save_as(self._source, self._options, progress=self._emit_progress)
        except SaveAsCancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.error.emit(exc)
        else:
            self.finished_ok.emit(report)

    def _emit_progress(self, value: int, text: str) -> None:
        if self._stop:
            raise SaveAsCancelled()
        self.progress.emit(value, text)
