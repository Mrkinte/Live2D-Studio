"""Frameless, transparent, always-on-top desktop pet window."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ..core.atlas_manifest import (
    ManifestMotion,
    PetManifest,
    motion_duration_ms,
    resolve_outfits,
    wardrobe_values,
)
from ..core.hit_areas import read_hit_areas
from ..core.model3 import motion_groups
from ..runtime.audio import MotionAudio
from ..runtime.model_session import read_model_metadata
from .bubble import SpeechBubble
from ..runtime.canvas import ModelCanvas
from .config import load_outfits, save_outfits
from .lines import LineEntry, find_line, lines_from

PLACEHOLDER_SIZE = (360, 480)
DRAG_THRESHOLD = 4
SCREEN_MARGIN = 40
RESIZE_MARGIN = 8
MIN_HEIGHT = 120
MIN_WIDTH = 90
FRAME_COLOR = "#3B82F6"

CLICK_THROUGH_ALPHA = 8
CLICK_THROUGH_INTERVAL_MS = 30

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020

_user32 = None


def _win32():
    """Lazily bind the user32 style calls used for click-through."""
    global _user32
    if _user32 is None:
        if sys.platform != "win32":
            raise OSError("Win32 API is only available on Windows")
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        pointer = ctypes.sizeof(ctypes.c_void_p) == 8
        style_type = ctypes.c_longlong if pointer else ctypes.c_long
        user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.GetWindowLongPtrW.restype = style_type
        user32.SetWindowLongPtrW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            style_type,
        ]
        user32.SetWindowLongPtrW.restype = style_type
        _user32 = user32
    return _user32


class _ResizeFrame(QWidget):
    """Dashed border drawn above the canvas while resizing is unlocked."""

    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            pen = QPen(QColor(FRAME_COLOR), 1.5, Qt.PenStyle.DashLine)
            pen.setDashPattern([4.0, 4.0])
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.rect().adjusted(1, 1, -2, -2))
        finally:
            painter.end()



class PetWindow(QWidget):
    """Owns the canvas, the bubble and all desktop input handling."""

    model_changed = Signal(object, object)
    context_menu_requested = Signal(QPoint)

    def __init__(
        self,
        config,
        model3_path: str | Path,
        audio: MotionAudio,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._audio = audio
        self._model3_path = Path(model3_path).expanduser().resolve()
        self._model3_data: dict = {}
        self._bindings = []
        self._groups: dict[str, tuple[str, ...]] = {}
        self._lines: list[LineEntry] = []
        self._manifest = PetManifest()
        self._outfits: dict[str, str] = {}
        self._expression = ""
        self._press_global: QPoint | None = None
        self._press_window: QPoint | None = None
        self._dragged = False
        self._screen_connected = False
        self._resize_mode = False
        self._resize_edge = ""
        self._resize_start: QRect | None = None
        self._resize_ratio = 1.0
        self._edge_snap = bool(config.get("window.edge_snap", True))
        self._click_through = False

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        self._always_on_top = bool(config.get("window.always_on_top", True))
        if self._always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)
        self.setMouseTracking(True)

        self.canvas = ModelCanvas(self)
        self.canvas.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)

        self.bubble = SpeechBubble()
        self._frame = _ResizeFrame(self)
        self._frame.setGeometry(self.rect())
        self._read_metadata()
        self._resize_for_canvas()
        self._restore_position()

        self.canvas.model_loaded.connect(self._on_model_loaded)
        self.canvas.load_model(self._model3_path)

        self._click_timer = QTimer(self)
        self._click_timer.setInterval(CLICK_THROUGH_INTERVAL_MS)
        self._click_timer.timeout.connect(self._refresh_click_through)

    # ---- 数据 ----

    @property
    def lines(self) -> list[LineEntry]:
        return list(self._lines)

    @property
    def model3_path(self) -> Path:
        return self._model3_path

    @property
    def motion_sections(self):
        return self._manifest.sections

    @property
    def expressions(self):
        return self._manifest.expressions

    @property
    def wardrobe_groups(self):
        return self._manifest.wardrobe

    @property
    def outfits(self) -> dict[str, str]:
        return dict(self._outfits)

    @property
    def current_expression(self) -> str:
        return self._expression

    def _read_metadata(self) -> None:
        metadata = read_model_metadata(self._model3_path)
        self._model3_data = metadata.data or {}
        self._bindings = read_hit_areas(self._model3_data) if self._model3_data else []
        self._groups = motion_groups(self._model3_data) if self._model3_data else {}
        self._manifest = metadata.manifest
        self._lines = lines_from(self._manifest, self._model3_path)
        self._outfits = resolve_outfits(
            self._manifest, load_outfits(self._config, self._model3_path)
        )
        self.canvas.set_wardrobe(wardrobe_values(self._manifest, self._outfits))
        self._expression = ""

    # ---- 模型生命周期 ----

    def open_model(self, model3_path: str | Path) -> None:
        path = Path(model3_path).expanduser().resolve()
        self._model3_path = path
        self._read_metadata()
        self.canvas.load_model(path)
        self.model_changed.emit(path, self.lines)

    def reload_model(self) -> None:
        self._read_metadata()
        self.canvas.reload_model()
        self.model_changed.emit(self._model3_path, self.lines)

    def _on_model_loaded(self) -> None:
        self._resize_for_canvas()
        self._keep_on_screen()

    # ---- 尺寸与位置 ----

    def _resize_for_canvas(self) -> None:
        try:
            height = int(self._config.get("window.height", 420))
        except (TypeError, ValueError):
            height = 420
        size = self.canvas.canvas_size or PLACEHOLDER_SIZE
        width = max(120, int(round(height * float(size[0]) / float(size[1]))))
        self.resize(width, max(120, height))

    def _restore_position(self) -> None:
        screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1280, 800)
        x = self._config.get("window.x")
        y = self._config.get("window.y")
        restored = False
        if isinstance(x, int) and isinstance(y, int):
            if area.intersects(QRect(x, y, self.width(), self.height())):
                self.move(x, y)
                restored = True
        if not restored:
            self.move(
                area.right() - self.width() - SCREEN_MARGIN,
                area.bottom() - self.height() - SCREEN_MARGIN,
            )
        if self._edge_snap:
            self.setGeometry(self._clamp_rect(self.geometry()))

    def _screen_area(self) -> QRect | None:
        screen = (
            QGuiApplication.screenAt(self.geometry().center())
            or QGuiApplication.primaryScreen()
        )
        return screen.availableGeometry() if screen is not None else None

    def _clamp_rect(self, rect: QRect) -> QRect:
        """Keep a rect fully inside the current screen, shrinking if oversized."""
        area = self._screen_area()
        if area is None:
            return rect
        width, height = rect.width(), rect.height()
        if width > area.width() or height > area.height():
            ratio = self._aspect_ratio() or 1.0
            height = max(
                MIN_HEIGHT, min(height, area.height(), int(area.width() / ratio))
            )
            width = max(MIN_WIDTH, min(int(round(height * ratio)), area.width()))
        x = max(area.x(), min(rect.x(), area.x() + area.width() - width))
        y = max(area.y(), min(rect.y(), area.y() + area.height() - height))
        return QRect(x, y, width, height)

    def _keep_on_screen(self) -> None:
        if not self._edge_snap:
            return
        bounds = self._clamp_rect(self.geometry())
        if bounds != self.geometry():
            self.setGeometry(bounds)

    def _save_position(self) -> None:
        self._config.set("window.x", self.x())
        self._config.set("window.y", self.y())
        self._config.save()

    # ---- 播放 ----

    def play_line(self, line: LineEntry) -> bool:
        return self.play_motion_with_feedback(
            line.group, line.motion_index, line.text, line.duration
        )

    def play_group(self, group: str) -> bool:
        line = find_line(self._lines, group)
        if line is not None:
            return self.play_line(line)
        return self.play_motion_with_feedback(group, 0, "", 0.0)

    def play_motion_with_feedback(
        self, group: str, number: int, text: str, duration: float
    ) -> bool:
        if not self.canvas.play_motion(group, number):
            return False
        if self._config.get("voice.enabled", True):
            sound = self._motion_sound(group, number)
            if sound is not None:
                self._audio.play(sound)
        if text and self._config.get("bubble.enabled", True):
            self.bubble.show_text(text, self.geometry(), duration)
        return True

    def play_motion_item(self, motion: ManifestMotion) -> bool:
        duration = motion_duration_ms(self._manifest, motion) / 1000.0
        return self.play_motion_with_feedback(
            motion.group, motion.motion_index, motion.text, duration
        )

    def play_expression(self, runtime_name: str) -> bool:
        if not self.canvas.set_expression(runtime_name):
            return False
        self._expression = runtime_name
        return True

    def select_outfit(self, group_id: str, option_id: str) -> bool:
        group = next(
            (item for item in self._manifest.wardrobe if item.id == group_id), None
        )
        if group is None or not any(o.id == option_id for o in group.options):
            return False
        self._outfits[group_id] = option_id
        save_outfits(self._config, self._model3_path, self._outfits)
        self.canvas.set_wardrobe(wardrobe_values(self._manifest, self._outfits))
        return True

    def _motion_sound(self, group: str, number: int) -> Path | None:
        model = self.canvas.model
        if model is None:
            return None
        try:
            reference = model.GetMotionSound(group, int(number))
        except Exception:
            return None
        if not reference:
            return None
        candidate = self._model3_path.parent / reference
        return candidate if candidate.is_file() else None

    # ---- 尺寸编辑 ----

    def set_resize_mode(self, enabled: bool) -> None:
        self._resize_mode = bool(enabled)
        self._resize_edge = ""
        self._resize_start = None
        if self._resize_mode:
            self._frame.setGeometry(self.rect())
            self._frame.show()
            self._frame.raise_()
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self._frame.hide()
            self.unsetCursor()

    def is_resize_mode(self) -> bool:
        return self._resize_mode

    def _aspect_ratio(self) -> float:
        size = self.canvas.canvas_size or PLACEHOLDER_SIZE
        return float(size[0]) / float(size[1]) if size[1] else 1.0

    def _edge_at(self, position) -> str:
        x, y = position.x(), position.y()
        width, height = self.width(), self.height()
        edge = ""
        if x <= RESIZE_MARGIN:
            edge += "l"
        elif x >= width - RESIZE_MARGIN:
            edge += "r"
        if y <= RESIZE_MARGIN:
            edge += "t"
        elif y >= height - RESIZE_MARGIN:
            edge += "b"
        return edge

    @staticmethod
    def _cursor_for_edge(edge: str) -> Qt.CursorShape:
        if edge in ("lt", "rb"):
            return Qt.CursorShape.SizeFDiagCursor
        if edge in ("rt", "lb"):
            return Qt.CursorShape.SizeBDiagCursor
        if edge in ("l", "r"):
            return Qt.CursorShape.SizeHorCursor
        if edge in ("t", "b"):
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor

    def _apply_resize(self, global_pos: QPoint) -> None:
        start = self._resize_start
        if start is None or self._press_global is None:
            return
        edge = self._resize_edge
        delta = global_pos - self._press_global
        ratio = self._resize_ratio or 1.0

        height = start.height()
        if "t" in edge and "b" not in edge:
            height = start.height() - delta.y()
        elif "b" in edge and "t" not in edge:
            height = start.height() + delta.y()

        if "l" in edge or "r" in edge:
            width_delta = delta.x() if "r" in edge else -delta.x()
            height_from_width = (start.width() + width_delta) / ratio
            if not ({"t", "b"} & set(edge)) or abs(width_delta) > abs(delta.y()):
                height = height_from_width

        area = self._screen_area() if self._edge_snap else None
        if area is not None:
            # 按被拖动的边的锚点预留空间，尺寸封顶而不是把窗口推着走。
            if "l" in edge:
                max_width = start.x() + start.width() - area.x()
            else:
                max_width = area.x() + area.width() - start.x()
            if "t" in edge:
                max_height = start.y() + start.height() - area.y()
            else:
                max_height = area.y() + area.height() - start.y()
            max_height = min(
                max_height,
                int(max_width / ratio),
                int(area.width() / ratio),
                area.height(),
            )
            height = min(height, max_height)
        height = max(MIN_HEIGHT, int(round(height)))
        width = max(MIN_WIDTH, int(round(height * ratio)))

        x = start.x()
        y = start.y()
        if "l" in edge:
            x = start.x() + start.width() - width
        if "t" in edge:
            y = start.y() + start.height() - height
        rect = QRect(x, y, width, height)
        if self._edge_snap:
            rect = self._clamp_rect(rect)
        self.setGeometry(rect)

    # ---- 输入 ----

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._press_global = event.globalPosition().toPoint()
        self._press_window = self.pos()
        self._dragged = False
        self._resize_edge = self._edge_at(event.position()) if self._resize_mode else ""
        if self._resize_edge:
            self._resize_start = QRect(self.geometry())
            self._resize_ratio = self._aspect_ratio()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._resize_edge and self._press_global is not None:
            self._apply_resize(event.globalPosition().toPoint())
            return
        if self._press_global is not None and self._press_window is not None:
            delta = event.globalPosition().toPoint() - self._press_global
            if not self._dragged and delta.manhattanLength() <= DRAG_THRESHOLD:
                return
            self._dragged = True
            self.move(self._press_window + delta)
            if self._edge_snap:
                self.setGeometry(self._clamp_rect(self.geometry()))
            return
        if self._resize_mode:
            self.setCursor(self._cursor_for_edge(self._edge_at(event.position())))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._press_global is None:
            return
        if self._resize_edge:
            self._resize_edge = ""
            self._resize_start = None
            self._press_global = None
            self._press_window = None
            self._config.set("window.height", self.height())
            self._save_position()
            self.setCursor(self._cursor_for_edge(self._edge_at(event.position())))
            return
        dragged = self._dragged
        self._press_global = None
        self._press_window = None
        self._dragged = False
        if dragged:
            self._save_position()
        else:
            self._handle_click(event.position())

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self.context_menu_requested.emit(event.globalPos())
        event.accept()

    def _handle_click(self, position) -> None:
        model = self.canvas.model
        if model is None:
            return
        dpr = self.canvas.devicePixelRatioF()
        x = position.x() * dpr
        y = position.y() * dpr

        for binding in self._bindings:
            try:
                hit = model.IsAreaHit(binding.name, x, y)
            except Exception:
                hit = False
            if hit and binding.motion_group:
                self.play_group(binding.motion_group)
                return

        try:
            parts = model.HitPart(x, y, True)
        except Exception:
            parts = []
        for part_id in parts:
            if part_id in self._groups:
                self.play_group(part_id)
                return

    # ---- 显隐 ----

    def set_always_on_top(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._always_on_top:
            return
        self._always_on_top = enabled
        flags = self.windowFlags()
        if enabled:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        visible = self.isVisible()
        # setWindowFlags 会隐藏窗口，可见时重新显示以应用新标志。
        self.setWindowFlags(flags)
        if visible:
            self.show()
            self.raise_()
        self._config.set("window.always_on_top", enabled)
        self._config.save()

    def is_always_on_top(self) -> bool:
        return self._always_on_top

    def set_voice_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self._config.set("voice.enabled", enabled)
        self._config.save()
        if not enabled:
            self._audio.stop()

    def is_voice_enabled(self) -> bool:
        return bool(self._config.get("voice.enabled", True))

    def set_edge_snap(self, enabled: bool) -> None:
        self._edge_snap = bool(enabled)
        self._config.set("window.edge_snap", self._edge_snap)
        self._config.save()
        if self._edge_snap:
            self._keep_on_screen()

    def is_edge_snap(self) -> bool:
        return self._edge_snap

    def set_pet_visible(self, visible: bool) -> None:
        if visible:
            self.show()
            self.raise_()
        else:
            self.bubble.hide()
            self.hide()

    def toggle_visible(self) -> None:
        self.set_pet_visible(not self.isVisible())

    # ---- 鼠标穿透 ----

    def _refresh_click_through(self) -> None:
        """光标压在透明像素上时，让整个窗口对鼠标透明。

        ``WM_NCHITTEST`` 返回 ``HTTRANSPARENT`` 只在同一线程内生效，跨进程
        （桌面、浏览器等）会直接丢掉点击，所以这里按光标位置的 alpha 动态
        切换 ``WS_EX_TRANSPARENT``。
        """
        if sys.platform != "win32" or not self.isVisible():
            return
        if self._resize_mode or self._press_global is not None:
            # 调整尺寸或拖动过程中必须保持可交互。
            self._set_click_through(False)
            return
        local = self.mapFromGlobal(QCursor.pos())
        if not self.rect().contains(local):
            self._set_click_through(False)
            return
        dpr = self.canvas.devicePixelRatioF()
        alpha = self.canvas.alpha_at(int(local.x() * dpr), int(local.y() * dpr))
        self._set_click_through(alpha is not None and alpha <= CLICK_THROUGH_ALPHA)

    def _set_click_through(self, enabled: bool) -> None:
        if enabled == self._click_through:
            return
        self._click_through = enabled
        self._apply_click_through_style()

    def _apply_click_through_style(self) -> None:
        if sys.platform != "win32":
            return
        hwnd = int(self.winId())
        if not hwnd:
            return
        try:
            user32 = _win32()
        except OSError:
            return
        ex_style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        if self._click_through:
            ex_style |= WS_EX_TRANSPARENT
        else:
            ex_style &= ~WS_EX_TRANSPARENT
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex_style)

    # ---- Qt 事件 ----

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and not self._screen_connected:
            handle.screenChanged.connect(self._on_screen_changed)
            self._screen_connected = True
        # 原生窗口可能刚被重建，先清掉穿透样式再由定时器重新判定。
        self._click_through = False
        self._apply_click_through_style()
        self._click_timer.start()
        self._refresh_click_through()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._click_timer.stop()
        self.bubble.hide()
        super().hideEvent(event)

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        if self.bubble.isVisible():
            self.bubble.anchor_to(self.geometry())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._frame.setGeometry(self.rect())
        if self._frame.isVisible():
            self._frame.raise_()
        if self.bubble.isVisible():
            self.bubble.anchor_to(self.geometry())

    def _on_screen_changed(self, _screen) -> None:
        self.canvas.refresh_size()
        self._keep_on_screen()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_position()
        self.shutdown()
        super().closeEvent(event)

    def shutdown(self) -> None:
        self.bubble.hide()
        self.canvas.shutdown()
        self._audio.stop()
