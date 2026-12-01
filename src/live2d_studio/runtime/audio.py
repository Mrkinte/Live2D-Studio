"""Play motion sounds."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer


class MotionAudio(QObject):
    """QMediaPlayer wrapper for motion sounds."""

    def __init__(
        self,
        config,
        *,
        volume_key: str = "voice.volume",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._volume_key = volume_key
        self._player = QMediaPlayer(self)
        self._output = QAudioOutput(self)
        self._player.setAudioOutput(self._output)

    def play(self, path: str | Path) -> None:
        self.stop()
        source = Path(path)
        try:
            self._output.setVolume(float(self._config.get(self._volume_key, 0.8)))
        except Exception:
            pass
        self._player.setSource(QUrl.fromLocalFile(str(source)))
        self._player.play()

    def stop(self) -> None:
        try:
            self._player.stop()
        except Exception:
            pass
