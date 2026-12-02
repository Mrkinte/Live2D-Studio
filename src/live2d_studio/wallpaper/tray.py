"""System tray entry for the wallpaper process."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from qfluentwidgets import SystemTrayMenu


class WallpaperTray(QSystemTrayIcon):
    def __init__(self, controller, settings_window, icon, parent=None) -> None:
        super().__init__(icon, parent)
        self._controller = controller
        self._settings_window = settings_window

        menu = SystemTrayMenu()
        self._menu = menu

        self._settings_action = QAction("打开设置", menu)
        self._settings_action.triggered.connect(controller.show_settings)
        menu.addAction(self._settings_action)

        self._pause_action = QAction("暂停壁纸", menu)
        self._pause_action.triggered.connect(self._toggle_pause)
        menu.addAction(self._pause_action)

        self._quit_action = QAction("退出", menu)
        self._quit_action.triggered.connect(self._quit)
        menu.addAction(self._quit_action)

        menu.aboutToShow.connect(self._refresh)
        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)
        self.setToolTip("Live2D Wallpaper")

    def _quit(self) -> None:
        """退出动作始终结束进程，与主界面是否打开无关。"""
        window = self._settings_window
        if window is not None:
            window.allow_close()
            window.close()
        QTimer.singleShot(0, QApplication.quit)

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._controller.show_settings()

    def _refresh(self) -> None:
        self._pause_action.setText(
            "继续壁纸" if self._controller.manual_paused else "暂停壁纸"
        )

    def _toggle_pause(self) -> None:
        self._controller.toggle_pause()
        self._refresh()
