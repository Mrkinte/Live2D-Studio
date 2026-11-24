"""Minimal Live2D playback canvas for the desktop pet."""

from __future__ import annotations

import gc
from pathlib import Path
from typing import Callable

import live2d
from PySide6.QtCore import QTimerEvent, Signal
from PySide6.QtOpenGLWidgets import QOpenGLWidget

MOUTH_PARAM = "ParamMouthOpenY"


class PetCanvas(QOpenGLWidget):
    """Render one model with a fully transparent background."""

    model_loaded = Signal()
    load_failed = Signal(str)
    motion_finished = Signal(str, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._model = None
        self._model_json: Path | None = None
        self._pending_model_json: Path | None = None
        self._gl_ready = False
        self._timer_id = 0
        self._canvas_size: tuple[float, float] | None = None
        self._mouth_open = 0.0
        self._lipsync: Callable[[], float] | None = None
        self._wardrobe: dict[str, float] = {}

        self.setAutoFillBackground(False)

    # ---- 模型 ----

    @property
    def model(self):
        return self._model

    @property
    def model_json(self) -> Path | None:
        return self._model_json

    @property
    def canvas_size(self) -> tuple[float, float] | None:
        return self._canvas_size

    def load_model(self, model_json: str | Path) -> None:
        path = Path(model_json).expanduser().resolve()
        self._model_json = path
        self._pending_model_json = path
        if self._gl_ready:
            self._load_pending(context_is_current=False)

    def reload_model(self) -> None:
        if self._model_json is not None:
            self.load_model(self._model_json)

    def _load_pending(self, *, context_is_current: bool) -> bool:
        path = self._pending_model_json
        if path is None:
            return False
        if not context_is_current:
            self.makeCurrent()
        try:
            old = self._model
            self._model = None
            if old is not None:
                del old
                gc.collect()

            model = live2d.Model()
            model.LoadModelJson(str(path))
            model.Resize(*self._framebuffer_size())
            try:
                model.SetAutoBreath(True)
                model.SetAutoBlink(True)
            except Exception:
                pass
            self._canvas_size = self._read_canvas_size(model)
            self._model = model
            self._pending_model_json = None
            self.update()
            self.model_loaded.emit()
            return True
        except Exception as exc:  # live2d raises RuntimeError/ValueError
            self._model = None
            self._canvas_size = None
            self.load_failed.emit(f"加载 Live2D 模型失败：\n{exc}")
            return False
        finally:
            if not context_is_current:
                self.doneCurrent()

    @staticmethod
    def _read_canvas_size(model) -> tuple[float, float] | None:
        try:
            width, height = model.GetCanvasSize()
        except Exception:
            return None
        width, height = float(width), float(height)
        if width <= 0 or height <= 0:
            return None
        return width, height

    def _framebuffer_size(self) -> tuple[int, int]:
        dpr = self.devicePixelRatioF()
        return (
            max(1, int(self.width() * dpr)),
            max(1, int(self.height() * dpr)),
        )

    def refresh_size(self) -> None:
        """Re-apply the framebuffer size after a DPR/screen change."""
        if self._model is None:
            return
        self.makeCurrent()
        try:
            self._model.Resize(*self._framebuffer_size())
        except Exception:
            pass
        finally:
            self.doneCurrent()
        self.update()

    # ---- 播放 ----

    def play_motion(self, group: str, number: int = 0) -> bool:
        if self._model is None:
            return False
        try:
            self._model.StartMotion(
                group,
                int(number),
                live2d.MotionPriority.FORCE,
                onFinish=lambda finished_group, finished_no: self.motion_finished.emit(
                    str(finished_group), int(finished_no)
                ),
            )
        except Exception:
            return False
        return True

    def play_random_motion(self, group: str | None = None) -> bool:
        if self._model is None:
            return False
        try:
            self._model.StartRandomMotion(
                group,
                live2d.MotionPriority.FORCE,
                onFinish=lambda finished_group, finished_no: self.motion_finished.emit(
                    str(finished_group), int(finished_no)
                ),
            )
        except Exception:
            return False
        return True

    def set_expression(self, name: str, fadeout_ms: float = -1.0) -> bool:
        if self._model is None or not name:
            return False
        try:
            self._model.SetExpression(str(name), float(fadeout_ms))
        except Exception:
            return False
        return True

    def stop_motions(self) -> None:
        if self._model is None:
            return
        try:
            self._model.StopAllMotions()
        except Exception:
            pass

    # ---- 口型 ----

    def set_lipsync_source(self, source: Callable[[], float] | None) -> None:
        """Per-frame mouth-open sampler, called from ``paintGL``."""
        self._lipsync = source

    def set_mouth_open(self, value: float) -> None:
        self._mouth_open = max(0.0, min(1.0, float(value)))

    def _apply_mouth_open(self) -> None:
        if self._model is None:
            return
        try:
            # Update() reloads the saved parameter values, so lip-sync must
            # write the saved slot as well as the working value.
            self._model.SetParamById(MOUTH_PARAM, self._mouth_open)
            self._model.SetSaveParamById(MOUTH_PARAM, self._mouth_open)
        except Exception:
            pass

    # ---- 换装 ----

    def set_wardrobe(self, values: dict[str, float] | None) -> None:
        """Pin wardrobe parameters; they are re-applied before every Update."""
        self._wardrobe = {
            str(key): float(value) for key, value in (values or {}).items()
        }
        self.update()

    def _apply_wardrobe(self) -> None:
        if self._model is None:
            return
        for parameter_id, value in self._wardrobe.items():
            try:
                # 每帧覆盖，避免动作/表情改写服装参数
                self._model.SetParamById(parameter_id, value, 1.0)
                self._model.SetSaveParamById(parameter_id, value, 1.0)
            except Exception:
                continue

    # ---- GL ----

    def initializeGL(self) -> None:  # noqa: N802
        reinitialized = self._gl_ready
        try:
            live2d.glInit()
            self._gl_ready = True
        except Exception as exc:
            self.load_failed.emit(f"OpenGL 初始化失败：\n{exc}")
            return

        if not self._timer_id:
            self._timer_id = self.startTimer(16)
        if reinitialized and self._model_json is not None:
            # 切换置顶等操作可能重建 GL 上下文，纹理需要重新上传。
            self._pending_model_json = self._model_json
        self._load_pending(context_is_current=True)

    def resizeGL(self, w: int, h: int) -> None:  # noqa: N802
        if self._model is not None:
            self._model.Resize(*self._framebuffer_size())

    def paintGL(self) -> None:  # noqa: N802
        live2d.clearBuffer(0.0, 0.0, 0.0, 0.0)
        if self._model is None:
            return
        try:
            if self._lipsync is not None:
                self.set_mouth_open(self._lipsync())
            self._apply_mouth_open()
            self._apply_wardrobe()
            self._model.Update()
            self._model.Draw()
        except Exception:
            # A transient GL/driver error should not kill the Qt event loop.
            return

    def timerEvent(self, event: QTimerEvent) -> None:  # noqa: N802
        if self.isVisible():
            self.update()

    # ---- 生命周期 ----

    def shutdown(self) -> None:
        if self._timer_id:
            self.killTimer(self._timer_id)
            self._timer_id = 0
        self._model = None
        self._lipsync = None
        self._canvas_size = None
        gc.collect()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.shutdown()
        super().closeEvent(event)
