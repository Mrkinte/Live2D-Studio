"""Wallpaper canvas: the desktop background with the Live2D model on top."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap

from ..runtime.canvas import ModelCanvas


class WallpaperCanvas(ModelCanvas):
    """Draw a cached background pixmap, then the model over it."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._background: QPixmap | None = None
        self._fit = "cover"
        self._scale = 1.0
        self._offset_x = 0.0
        self._offset_y = 0.0
        self._base_scale = 1.0
        self.model_loaded.connect(self._update_base_scale)

    def set_background(self, pixmap: QPixmap | None) -> None:
        self._background = pixmap
        self.update()

    def set_view(
        self,
        fit: str,
        scale: float,
        offset_x: float,
        offset_y: float,
    ) -> None:
        self._fit = fit if fit in ("cover", "contain", "original") else "cover"
        self._scale = float(scale)
        self._offset_x = float(offset_x)
        self._offset_y = float(offset_y)
        self._update_base_scale()
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_base_scale()

    def _update_base_scale(self) -> None:
        size = self.canvas_size
        if not size:
            self._base_scale = 1.0
            return
        width, height = size
        if width <= 0 or height <= 0:
            self._base_scale = 1.0
            return
        view_width = max(1, self.width())
        view_height = max(1, self.height())

        # Model.Resize 已把画布按等比缩放进视口，这里的缩放只处理宽高比差异。
        # 直接用 GetCanvasSize 的绝对数值会在 1×1.4 这类模型上放大几百倍。
        canvas_aspect = width / height
        view_aspect = view_width / view_height
        if self._fit == "cover":
            self._base_scale = max(
                view_aspect / canvas_aspect, canvas_aspect / view_aspect
            )
        else:
            self._base_scale = 1.0

    def _paint_frame(self) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            if self._background is not None:
                painter.drawPixmap(self.rect(), self._background)
            else:
                painter.fillRect(self.rect(), QColor("#10131a"))
            if self._model is None:
                return
            painter.beginNativePainting()
            try:
                self._apply_wardrobe()
                self._model.SetScale(self._base_scale * self._scale)
                self._model.SetOffset(self._offset_x, self._offset_y)
                self._model.Update()
                self._model.Draw()
            finally:
                painter.endNativePainting()
        except Exception:
            # A transient GL/driver error should not kill the Qt event loop.
            return
        finally:
            painter.end()
