"""Own the per-monitor wallpaper windows and their lifecycle."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from .config import primary_device, resolved_monitor_config
from .interaction import DesktopClickWatcher
from .monitor import Monitor, enumerate_monitors, find_screen
from .pause import should_pause
from .window import WallpaperWindow

logger = logging.getLogger(__name__)

TICK_MS = 2000


class WallpaperController(QObject):
    """Create windows, apply settings, pause and recover after Explorer restarts."""

    monitorsChanged = Signal(list)

    def __init__(self, config, audio, parent=None) -> None:
        super().__init__(parent)
        self._config = config
        self._audio = audio
        self._windows: dict[str, WallpaperWindow] = {}
        self._monitors: list[Monitor] = []
        self._signature: tuple = ()
        self._mtimes: dict[str, float] = {}
        self._manual_paused = False
        self._paused = False
        self._settings_window = None

        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)

        self._click_watcher = DesktopClickWatcher(self)
        # 钩子回调里不能读 GL 像素，排队到主线程
        self._click_watcher.clicked.connect(
            self._on_desktop_click, Qt.ConnectionType.QueuedConnection
        )

    @property
    def config(self):
        return self._config

    @property
    def manual_paused(self) -> bool:
        return self._manual_paused

    @property
    def paused(self) -> bool:
        return self._paused

    def set_settings_window(self, window) -> None:
        self._settings_window = window

    def start(self) -> None:
        self._sync_windows(apply_settings=True)
        self._apply_pause()
        self._sync_interaction()
        self._timer.start()

    def apply(self) -> None:
        self._config.save()
        self._mtimes.clear()
        self._sync_windows(apply_settings=True)
        self._apply_pause()
        self._sync_interaction()

    def show_settings(self) -> None:
        window = self._settings_window
        if window is None:
            return
        window.show()
        window.raise_()
        window.activateWindow()

    def toggle_pause(self) -> None:
        self._manual_paused = not self._manual_paused
        self._apply_pause()

    def refresh_appearance(self) -> None:
        for window in self._windows.values():
            window.refresh_appearance()

    def shutdown(self) -> None:
        self._timer.stop()
        self._click_watcher.shutdown()
        for window in self._windows.values():
            window.shutdown()
            window.deleteLater()
        self._windows.clear()

    def _tick(self) -> None:
        monitors = enumerate_monitors()
        if _signature(monitors) != self._signature:
            self._sync_windows(apply_settings=True)
        self._apply_pause()
        self._reload_changed_models()

    def _sync_windows(self, apply_settings: bool) -> None:
        monitors = enumerate_monitors()
        signature = _signature(monitors)
        changed = signature != self._signature
        self._monitors = monitors
        self._signature = signature

        devices = {monitor.device for monitor in monitors}
        for device in list(self._windows):
            if device not in devices:
                self._remove_window(device)

        primary = primary_device(monitors)
        for monitor in monitors:
            resolved = resolved_monitor_config(
                self._config, monitor.device, primary
            )
            if not resolved["enabled"] or not resolved["model"]:
                self._remove_window(monitor.device)
                continue

            window = self._windows.get(monitor.device)
            if window is None:
                window = WallpaperWindow(monitor, self._config, self._audio)
                self._windows[monitor.device] = window
            elif changed:
                window.update_monitor(monitor, find_screen(monitor))
            if apply_settings:
                window.apply_settings(resolved)

        self.monitorsChanged.emit(monitors)

    def _remove_window(self, device: str) -> None:
        window = self._windows.pop(device, None)
        if window is None:
            return
        window.shutdown()
        window.deleteLater()

    def _apply_pause(self) -> None:
        paused = self._manual_paused or should_pause(self._config)
        if paused == self._paused:
            return
        self._paused = paused
        for window in self._windows.values():
            window.set_paused(paused)

    def _sync_interaction(self) -> None:
        self._click_watcher.set_enabled(
            bool(self._config.get("interaction.click", False))
        )

    def _on_desktop_click(self, x: int, y: int) -> None:
        for window in self._windows.values():
            if window.contains_screen_point(x, y):
                window.handle_desktop_click(x, y)
                return

    def _reload_changed_models(self) -> None:
        if not bool(self._config.get("display.auto_reload", False)):
            return
        primary = primary_device(self._monitors)
        for device, window in list(self._windows.items()):
            model = resolved_monitor_config(self._config, device, primary)["model"]
            if not model:
                continue
            try:
                stamp = Path(model).expanduser().stat().st_mtime
            except OSError:
                continue
            previous = self._mtimes.get(device)
            self._mtimes[device] = stamp
            if previous is not None and previous != stamp:
                logger.info("reloading changed model: %s", model)
                window.apply_settings(
                    resolved_monitor_config(self._config, device, primary)
                )


def _signature(monitors: list[Monitor]) -> tuple:
    return tuple(
        (monitor.device, monitor.rect, monitor.primary) for monitor in monitors
    )
