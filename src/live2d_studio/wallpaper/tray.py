"""System tray entry for the wallpaper process."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
from qfluentwidgets import qconfig

from .theme import wallpaper_palette


class WallpaperTray(QSystemTrayIcon):
    def __init__(self, controller, settings_window, icon, parent=None) -> None:
        super().__init__(icon, parent)
        self._controller = controller
        self._settings_window = settings_window

        menu = QMenu()
        self._menu = menu

        self._settings_action = menu.addAction("打开设置")
        self._settings_action.triggered.connect(controller.show_settings)

        self._pause_action = menu.addAction("暂停壁纸")
        self._pause_action.setCheckable(True)
        self._pause_action.toggled.connect(self._toggle_pause)

        self._quit_action = menu.addAction("退出")
        self._quit_action.triggered.connect(self._quit)

        menu.aboutToShow.connect(self._refresh)
        self._sync_palette()
        qconfig.themeChangedFinished.connect(self._sync_palette)
        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)
        self.setToolTip("Live2D Wallpaper")

    def _sync_palette(self) -> None:
        """托盘菜单是独立顶层窗口，主题切换后不会自动继承应用调色板。"""
        self._menu.setPalette(wallpaper_palette())

    def _quit(self) -> None:
        """系统菜单的“退出”始终结束进程，与主界面是否打开无关。"""
        window = self._settings_window
        if window is not None:
            window.allow_close()
            window.close()
        # 延迟到托盘菜单事件处理结束后的下一轮事件循环，避免 quit 被原生菜单循环吞掉
        QTimer.singleShot(0, QApplication.quit)

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._controller.show_settings()

    def _refresh(self) -> None:
        paused = self._controller.manual_paused
        self._pause_action.blockSignals(True)
        self._pause_action.setChecked(paused)
        self._pause_action.setText("继续壁纸" if paused else "暂停壁纸")
        self._pause_action.blockSignals(False)

    def _toggle_pause(self, checked: bool) -> None:
        if checked != self._controller.manual_paused:
            self._controller.toggle_pause()
        self._pause_action.setText("继续壁纸" if checked else "暂停壁纸")
