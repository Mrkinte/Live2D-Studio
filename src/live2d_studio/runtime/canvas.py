"""Shared Live2D playback canvas used by the desktop pet and wallpaper."""

from __future__ import annotations

import ctypes
import gc
import sys
from pathlib import Path

import live2d
from PySide6.QtCore import QTimerEvent, Signal
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from .texture_shim import resolve_model_for_live2d

GL_RGBA = 0x1908
GL_UNSIGNED_BYTE = 0x1401
GL_PACK_ALIGNMENT = 0x0D0C

_opengl32 = None


def _opengl():
    """Lazily bind opengl32 (Windows only) for single pixel readback."""
    global _opengl32
    if _opengl32 is None:
        if sys.platform != "win32":
            raise OSError("opengl32 is only available on Windows")
        lib = ctypes.WinDLL("opengl32")
        lib.glPixelStorei.argtypes = [ctypes.c_uint, ctypes.c_int]
        lib.glPixelStorei.restype = None
        lib.glReadPixels.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.c_uint,
            ctypes.c_void_p,
        ]
        lib.glReadPixels.restype = None
        _opengl32 = lib
    return _opengl32


class ModelCanvas(QOpenGLWidget):
    """Render one model; subclasses decide what goes behind the model."""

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
        self._frame_interval_ms = 16
        self._rendering = True
        self._canvas_size: tuple[float, float] | None = None
        self._wardrobe: dict[str, float] = {}

        self.setAutoFillBackground(False)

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
            resolution = resolve_model_for_live2d(path)
            if resolution.needs_load_from_string:
                model.LoadFromJsonString(resolution.json_str, root_path=resolution.root_path)
            else:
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

    def set_fps(self, fps: int) -> None:
        self._frame_interval_ms = max(1, round(1000 / max(1, int(fps))))
        if self._timer_id:
            self.killTimer(self._timer_id)
            self._timer_id = self.startTimer(self._frame_interval_ms)

    def set_rendering(self, enabled: bool) -> None:
        self._rendering = bool(enabled)
        if self._rendering:
            if not self._timer_id:
                self._timer_id = self.startTimer(self._frame_interval_ms)
            self.update()
        elif self._timer_id:
            self.killTimer(self._timer_id)
            self._timer_id = 0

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

    def alpha_at(self, x: int, y: int) -> int | None:
        """已渲染画面在某个设备像素上的 alpha（0-255）。

        返回 ``None`` 表示无法读取（非 Windows、GL 未就绪等），调用方应保持
        原有交互；坐标越界或没有模型时返回 0，即视为完全透明。
        """
        if sys.platform != "win32" or not self._gl_ready:
            return None
        if self._model is None:
            return 0
        width, height = self._framebuffer_size()
        x, y = int(x), int(y)
        if not (0 <= x < width and 0 <= y < height):
            return 0
        try:
            gl = _opengl()
        except OSError:
            return None
        self.makeCurrent()
        try:
            pixel = (ctypes.c_ubyte * 4)()
            gl.glPixelStorei(GL_PACK_ALIGNMENT, 1)
            # GL 的原点在左下角，Qt 传入的坐标原点在左上角。
            gl.glReadPixels(
                x,
                height - 1 - y,
                1,
                1,
                GL_RGBA,
                GL_UNSIGNED_BYTE,
                ctypes.byref(pixel),
            )
        except Exception:
            return None
        finally:
            self.doneCurrent()
        return int(pixel[3])

    def initializeGL(self) -> None:  # noqa: N802
        reinitialized = self._gl_ready
        try:
            live2d.glInit()
            self._gl_ready = True
        except Exception as exc:
            self.load_failed.emit(f"OpenGL 初始化失败：\n{exc}")
            return

        if not self._timer_id and self._rendering:
            self._timer_id = self.startTimer(self._frame_interval_ms)
        if reinitialized and self._model_json is not None:
            # 切换置顶等操作可能重建 GL 上下文，纹理需要重新上传。
            self._pending_model_json = self._model_json
        self._load_pending(context_is_current=True)

    def resizeGL(self, w: int, h: int) -> None:  # noqa: N802
        if self._model is not None:
            self._model.Resize(*self._framebuffer_size())

    def paintGL(self) -> None:  # noqa: N802
        self._paint_frame()

    def _paint_frame(self) -> None:
        live2d.clearBuffer(0.0, 0.0, 0.0, 0.0)
        if self._model is None:
            return
        try:
            self._apply_wardrobe()
            self._model.Update()
            self._model.Draw()
        except Exception:
            # A transient GL/driver error should not kill the Qt event loop.
            return

    def timerEvent(self, event: QTimerEvent) -> None:  # noqa: N802
        if self._rendering and self.isVisible():
            self.update()

    def shutdown(self) -> None:
        if self._timer_id:
            self.killTimer(self._timer_id)
            self._timer_id = 0
        self._model = None
        self._canvas_size = None
        gc.collect()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.shutdown()
        super().closeEvent(event)
