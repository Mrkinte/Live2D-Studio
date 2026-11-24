"""Play motion sounds and drive lip-sync from wav data."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

try:  # live2d is a hard dependency, but keep the pet usable without lipsync
    from live2d.utils.lipsync import WavHandler
except Exception:  # pragma: no cover - depends on the native build
    WavHandler = None

MOUTH_SCALE = 3.0
SMOOTHING = 0.4


class MotionAudio(QObject):
    """QMediaPlayer wrapper plus a per-frame mouth-open sampler."""

    def __init__(self, config, parent=None) -> None:
        super().__init__(parent)
        self._config = config
        self._player = QMediaPlayer(self)
        self._output = QAudioOutput(self)
        self._player.setAudioOutput(self._output)
        self._wav = None
        self._mouth = 0.0

    def play(self, path: str | Path) -> None:
        self.stop()
        source = Path(path)
        try:
            self._output.setVolume(float(self._config.get("voice.volume", 0.8)))
        except Exception:
            pass
        self._player.setSource(QUrl.fromLocalFile(str(source)))
        self._player.play()
        if (
            source.suffix.lower() == ".wav"
            and self._config.get("voice.lipsync", True)
            and WavHandler is not None
        ):
            handler = WavHandler()
            try:
                handler.Start(str(source))
            except Exception:
                handler = None
            if handler is not None and handler.pcmData is not None:
                self._wav = handler

    def sample_lipsync(self) -> float:
        """Mouth-open value in 0..1 for the current frame."""
        handler = self._wav
        if handler is None:
            self._mouth = 0.0
            return 0.0
        try:
            if handler.Update():
                level = min(1.0, float(handler.GetRms()) * MOUTH_SCALE)
                self._mouth = self._mouth * (1.0 - SMOOTHING) + level * SMOOTHING
            else:
                self._mouth *= 0.5
        except Exception:
            self._mouth = 0.0
        return self._mouth

    def stop(self) -> None:
        try:
            self._player.stop()
        except Exception:
            pass
        self._release()

    def _release(self) -> None:
        if self._wav is not None:
            try:
                self._wav.ReleasePcmData()
            except Exception:
                pass
            self._wav = None
        self._mouth = 0.0
