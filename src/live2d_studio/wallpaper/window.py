"""One wallpaper window attached below the desktop icon layer."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ..core.atlas_manifest import PetManifest, resolve_outfits, wardrobe_values
from ..core.hit_areas import read_hit_areas
from ..core.model3 import motion_groups
from ..runtime.audio import MotionAudio
from ..runtime.model_session import read_model_metadata
from . import host
from .animation import AnimationChoice, animation_choices, default_choice
from .background import background_for_monitor
from .canvas import WallpaperCanvas
from .models import load_appearance
from .monitor import Monitor, find_screen

logger = logging.getLogger(__name__)

WATCHDOG_MS = 2000
ANIMATION_GAP_MS = 2000


class WallpaperWindow(QWidget):
    """Render one monitor and keep it mounted below SHELLDLL_DefView."""

    def __init__(
        self,
        monitor: Monitor,
        config,
        audio: MotionAudio,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._audio = audio
        self._monitor = monitor
        self._screen = find_screen(monitor)
        self._hwnd = 0
        self._host = 0
        self._attached = False
        self._paused = False
        self._model_path = ""
        self._manifest = PetManifest()
        self._area_groups: dict[str, str] = {}
        self._groups: dict[str, tuple[str, ...]] = {}
        self._choices: list[AnimationChoice] = []
        self._choice: AnimationChoice | None = None
        self._outfits: dict[str, str] = {}
        self._expression = ""
        self._loop = True
        self._wanted_animation: dict = {}
        self._refreshing_background = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self.canvas = WallpaperCanvas(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)

        self._watchdog = QTimer(self)
        self._watchdog.setInterval(WATCHDOG_MS)
        self._watchdog.timeout.connect(self._ensure_attached)

        self._animation_timer = QTimer(self)
        self._animation_timer.setSingleShot(True)
        self._animation_timer.timeout.connect(self._play_animation)

        self.canvas.motion_finished.connect(self._on_motion_finished)
        self.canvas.model_loaded.connect(self._play_animation)
        self.canvas.model_loaded.connect(self._apply_appearance)

        geometry = self._screen.geometry() if self._screen else QRect(
            0, 0, monitor.width, monitor.height
        )
        self.setGeometry(geometry)
        self.show()
        if self.windowHandle() is not None and self._screen is not None:
            self.windowHandle().setScreen(self._screen)
        self._watchdog.start()
        QTimer.singleShot(0, self._ensure_attached)

    @property
    def monitor(self) -> Monitor:
        return self._monitor

    @property
    def attached(self) -> bool:
        return self._attached

    def refresh_appearance(self) -> None:
        """Re-read the saved expression/wardrobe and apply to the live model."""
        path = Path(self._model_path).expanduser()
        if not path.is_file():
            return
        self._load_appearance(path)
        self._apply_appearance()

    def apply_settings(self, settings: dict) -> None:
        model = str(settings.get("model", "") or "")
        if model != self._model_path:
            self._model_path = model
            self._read_metadata()

        self._wanted_animation = settings.get("animation") or {}
        self._choice = self._resolve_choice(self._wanted_animation)
        self._loop = bool(settings.get("loop", True))

        self.canvas.set_fps(int(settings.get("fps", 30)))
        self.canvas.set_view(
            str(settings.get("fit", "cover")),
            float(settings.get("scale", 1.0)),
            float(settings.get("offset_x", 0.0)),
            float(settings.get("offset_y", 0.0)),
        )
        self._refresh_background()

        if self._attached:
            self._load_model()
            self._play_animation()

    def update_monitor(self, monitor: Monitor, screen) -> None:
        changed = monitor != self._monitor or screen is not self._screen
        if not changed:
            return
        self._monitor = monitor
        self._screen = screen
        if screen is not None:
            self.setGeometry(screen.geometry())
            if self.windowHandle() is not None:
                self.windowHandle().setScreen(screen)
        self._refresh_background()
        if self._attached and sys.platform == "win32":
            try:
                host.attach_window(self._hwnd, self._host, monitor.rect)
            except OSError as exc:
                host.log_failure("reattach", f"重新挂载壁纸窗口失败：{exc}")
                self.hide()

    def set_paused(self, paused: bool) -> None:
        paused = bool(paused)
        if paused == self._paused:
            return
        self._paused = paused
        if paused:
            self._animation_timer.stop()
        self.canvas.set_rendering(not paused)
        if not paused:
            self._play_animation()

    def contains_screen_point(self, x: int, y: int) -> bool:
        left, top, width, height = self._monitor.rect
        return left <= x < left + width and top <= y < top + height

    def handle_desktop_click(self, x: int, y: int) -> bool:
        """桌面点击命中模型区域时播放绑定的动作。"""
        if self._paused or not self._attached or self.canvas.model is None:
            return False
        left, top, _width, _height = self._monitor.rect
        group = self._hit_group(int(x - left), int(y - top))
        if group is None:
            return False
        return self._play_tap_motion(group)

    def _hit_group(self, x: int, y: int) -> str | None:
        model = self.canvas.model
        if model is None:
            return None
        if self._area_groups:
            try:
                drawables = model.HitDrawable(x, y, False)
            except Exception:
                drawables = []
            for drawable_id in drawables:
                group = self._area_groups.get(str(drawable_id))
                if group:
                    return group
        try:
            parts = model.HitPart(x, y, True)
        except Exception:
            parts = []
        for part_id in parts:
            if part_id in self._groups:
                return part_id
        return None

    def _play_tap_motion(self, group: str) -> bool:
        index = 0
        for motion in self._manifest.motions:
            if motion.group == group:
                index = motion.motion_index
                break
        if not self.canvas.play_motion(group, index):
            return False
        if bool(self._config.get("interaction.sound", True)):
            sound = self._motion_sound(group, index)
            if sound is not None:
                self._audio.play(sound)
        return True

    def shutdown(self) -> None:
        self._watchdog.stop()
        self._animation_timer.stop()
        host.detach_window(self._hwnd)
        self.canvas.shutdown()
        self.hide()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._attached and not self._refreshing_background:
            self._refresh_background()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.shutdown()
        super().closeEvent(event)

    def _read_metadata(self) -> None:
        self._manifest = PetManifest()
        self._area_groups = {}
        self._groups = {}
        self._choices = []
        self._choice = None
        self._outfits = {}
        self._expression = ""
        path = Path(self._model_path).expanduser()
        if not self._model_path or not path.is_file():
            return
        metadata = read_model_metadata(path)
        data = metadata.data or {}
        self._manifest = metadata.manifest
        self._area_groups = {
            binding.mesh_id: binding.motion_group
            for binding in read_hit_areas(data)
            if binding.motion_group
        }
        self._groups = motion_groups(data)
        self._choices = animation_choices(self._manifest)
        self._load_appearance(path)

    def _load_appearance(self, path: Path) -> None:
        saved = load_appearance(path)
        self._outfits = resolve_outfits(self._manifest, saved["wardrobe"])
        available = {item.runtime_name for item in self._manifest.expressions}
        self._expression = (
            saved["expression"] if saved["expression"] in available else ""
        )
        self.canvas.set_wardrobe(wardrobe_values(self._manifest, self._outfits))

    def _apply_appearance(self) -> None:
        model = self.canvas.model
        if model is None:
            return
        if self._expression:
            self.canvas.set_expression(self._expression)
            return
        try:
            model.ResetExpressions()
        except Exception:
            pass

    def _resolve_choice(self, animation: dict) -> AnimationChoice | None:
        group = animation.get("group", "") if isinstance(animation, dict) else ""
        try:
            index = int(animation.get("index", -1)) if isinstance(animation, dict) else -1
        except (TypeError, ValueError):
            index = -1
        if group:
            for choice in self._choices:
                if choice.group == group and choice.index == index:
                    return choice
            for choice in self._choices:
                if choice.group == group:
                    return choice
        return default_choice(self._manifest)

    def _ensure_attached(self) -> None:
        if sys.platform != "win32":
            return
        hwnd = int(self.winId())
        if hwnd != self._hwnd:
            self._hwnd = hwnd
            self._host = 0
            self._attached = False
            self.canvas.set_rendering(False)

        icon_layer = host.find_icon_layer()
        if self._attached and host.window_healthy(hwnd, self._host, icon_layer):
            return
        if not hwnd:
            return

        if not icon_layer:
            host.log_failure("no-icons", "找不到桌面图标层，壁纸窗口已隐藏")
            self.hide()
            return
        worker = host.find_wallpaper_host(icon_layer)
        if not worker:
            host.log_failure("no-host", "找不到可用的 WorkerW，壁纸窗口已隐藏")
            self.hide()
            return

        try:
            host.attach_window(hwnd, worker, self._monitor.rect)
        except OSError as exc:
            host.log_failure("attach", f"挂载壁纸窗口失败：{exc}")
            self.hide()
            return

        self._host = worker
        self._attached = True
        self.show()
        logger.info(
            "attach monitor=%s host=%s belowIcons=True rect=%s",
            self._monitor.device,
            host.class_name(worker),
            self._monitor.rect,
        )
        self._refresh_background()
        self._load_model()
        self.canvas.set_rendering(not self._paused)
        self._play_animation()

    def _load_model(self) -> None:
        if not self._model_path:
            return
        path = Path(self._model_path).expanduser().resolve()
        if not path.is_file():
            host.log_failure("missing-model", f"模型文件不存在：{path}")
            return
        self._read_metadata()
        self._choice = self._resolve_choice(self._wanted_animation)
        if self.canvas.model_json != path:
            self.canvas.load_model(path)
        else:
            self.canvas.reload_model()
        self._apply_appearance()

    def _refresh_background(self) -> None:
        dpr = self._screen.devicePixelRatio() if self._screen else 1.0
        self._refreshing_background = True
        try:
            self.canvas.set_background(background_for_monitor(self._monitor, dpr))
        finally:
            self._refreshing_background = False

    def _play_animation(self) -> None:
        if self._paused or not self._attached:
            return
        if self._choice is None:
            self._choice = default_choice(self._manifest)
        if self._choice is None:
            return
        if not self.canvas.play_motion(self._choice.group, self._choice.index):
            return
        if bool(self._config.get("interaction.sound", True)):
            sound = self._motion_sound(self._choice.group, self._choice.index)
            if sound is not None:
                self._audio.play(sound)

    def _motion_sound(self, group: str, index: int) -> Path | None:
        model = self.canvas.model
        if model is None:
            return None
        try:
            reference = model.GetMotionSound(group, int(index))
        except Exception:
            return None
        if not reference:
            return None
        candidate = Path(self._model_path).expanduser().resolve().parent / reference
        return candidate if candidate.is_file() else None

    def _on_motion_finished(self, *_args) -> None:
        if self._paused or not self._attached or not self._loop:
            return
        self._animation_timer.start(ANIMATION_GAP_MS)
