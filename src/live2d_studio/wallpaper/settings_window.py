"""Fluent settings window for the wallpaper process."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    FluentIcon,
    FluentWindow,
    InfoBar,
    InfoBarPosition,
    PrimaryPushButton,
    TransparentPushButton,
)

from .. import __version__
from . import autostart, models
from .animation import choices_for_model
from .config import (
    monitor_entry,
    primary_device,
    resolved_monitor_config,
    update_monitor,
)
from .log import log_path
from .monitor import Monitor, enumerate_monitors
from .about import AboutSettingsPage
from .settings_pages import (
    AudioSettingsPage,
    CONTROL_HEIGHT,
    DisplaySettingsPage,
    ModelAppearancePage,
    ModelSettingsPage,
    PerformanceSettingsPage,
    SystemSettingsPage,
)
from .theme import (
    DEFAULT_THEME,
    WINDOW_BACKGROUND,
    apply_system_scheme,
    apply_theme,
    flatten_content_surface,
)


class WallpaperSettingsWindow(FluentWindow):
    def __init__(self, config, controller, icon=None) -> None:
        super().__init__()
        self.config = config
        self._controller = controller
        self.version = __version__
        self.log_path = str(log_path())
        self._monitors: list[Monitor] = enumerate_monitors()
        self._animation_cache: dict[str, list] = {}
        self._allow_close = False
        self._dirty = False
        QGuiApplication.styleHints().colorSchemeChanged.connect(
            self._follow_system_theme
        )

        if icon is not None:
            self.setWindowIcon(icon)
        self.setWindowTitle("Live2D Wallpaper")
        self.resize(980, 760)
        self.setMinimumSize(860, 640)
        self.setMicaEffectEnabled(False)
        self.navigationInterface.setExpandWidth(160)
        self.setCustomBackgroundColor(*WINDOW_BACKGROUND)
        flatten_content_surface(self.stackedWidget)

        self._build_pages()
        self._build_bottom_bar()
        controller.set_settings_window(self)
        controller.monitorsChanged.connect(self._on_monitors_changed)
        self.refresh_all_controls()

    @property
    def monitors(self) -> list[Monitor]:
        return self._monitors

    @property
    def primary_device(self) -> str:
        return primary_device(self._monitors)

    def _build_pages(self) -> None:
        self.display_page = DisplaySettingsPage(self)
        self.model_page = ModelSettingsPage(self)
        self.model_appearance_page = ModelAppearancePage(self)
        self.performance_page = PerformanceSettingsPage(self)
        self.audio_page = AudioSettingsPage(self)
        self.system_page = SystemSettingsPage(self)
        self.about_page = AboutSettingsPage(self)

        self.addSubInterface(self.display_page, FluentIcon.VIDEO, "显示设置")
        self.addSubInterface(self.model_page, FluentIcon.APPLICATION, "模型设置")
        self.stackedWidget.addWidget(self.model_appearance_page)
        self.addSubInterface(
            self.performance_page, FluentIcon.SPEED_MEDIUM, "性能优化"
        )
        self.addSubInterface(self.audio_page, FluentIcon.MUSIC, "声音设置")
        self.addSubInterface(
            self.system_page, FluentIcon.SETTING, "系统设置"
        )
        self.addSubInterface(self.about_page, FluentIcon.INFO, "关于")

    def _build_bottom_bar(self) -> None:
        bar = QWidget(self)
        bar.setObjectName("bottomBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(36, 10, 24, 12)
        layout.setSpacing(12)
        layout.addStretch(1)

        close_button = TransparentPushButton("关闭", bar)
        close_button.setFixedHeight(CONTROL_HEIGHT)
        close_button.clicked.connect(self.close_to_tray)
        layout.addWidget(close_button)

        apply_button = PrimaryPushButton(FluentIcon.SAVE, "应用", bar)
        apply_button.setFixedHeight(CONTROL_HEIGHT)
        apply_button.clicked.connect(self.apply_settings)
        layout.addWidget(apply_button)

        self.widgetLayout.removeWidget(self.stackedWidget)
        self.bodyLayout = QVBoxLayout()
        self.bodyLayout.setContentsMargins(0, 0, 0, 0)
        self.bodyLayout.setSpacing(0)
        self.bodyLayout.addWidget(self.stackedWidget, 1)
        self.bodyLayout.addWidget(bar)
        self.widgetLayout.addLayout(self.bodyLayout, 1)

        self.bottom_bar = bar
        bar.hide()

    def _set_dirty(self, dirty: bool) -> None:
        """仅在有待应用的设置改动时显示底部操作栏。"""
        self._dirty = bool(dirty)
        self.bottom_bar.setVisible(self._dirty)

    def monitor_entry(self, device: str) -> dict:
        return monitor_entry(
            self.config, device, primary=device == self.primary_device
        )

    def resolved_monitor(self, device: str) -> dict:
        return resolved_monitor_config(self.config, device, self.primary_device)

    def set_monitor_value(self, device: str, key: str, value) -> None:
        update_monitor(self.config, device, **{key: value})
        self._set_dirty(True)

    def model_entries(self) -> list[models.ModelEntry]:
        try:
            return models.list_models()
        except OSError:
            return []

    def model_choices(self) -> list[tuple[str, str]]:
        return [
            (entry.name, str(entry.model_path)) for entry in self.model_entries()
        ]

    def animation_options_for(self, model_path: str):
        if model_path not in self._animation_cache:
            self._animation_cache[model_path] = choices_for_model(model_path)
        return self._animation_cache[model_path]

    def import_model(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "选择模型文件夹")
        if directory:
            self._import_path(Path(directory))

    def import_model_zip(self) -> None:
        archive, _selected = QFileDialog.getOpenFileName(
            self,
            "选择模型压缩包",
            "",
            "Zip 压缩包 (*.zip)",
        )
        if archive:
            self._import_path(Path(archive))

    def _import_path(self, path: Path) -> None:
        try:
            entry = models.import_model(path)
        except (OSError, ValueError, shutil.Error) as exc:
            self._error("导入失败", str(exc))
            return
        self._clear_caches()
        self.model_page.sync_from_config()
        self.display_page.sync_from_config()
        InfoBar.success(
            "已导入",
            entry.name,
            parent=self,
            position=InfoBarPosition.TOP,
            duration=2000,
        )

    def delete_model(self, entry: models.ModelEntry) -> None:
        self._detach_model(entry)
        try:
            models.delete_model(entry)
        except OSError as exc:
            self._error("删除失败", str(exc))
            return
        self._clear_caches()
        self.model_page.sync_from_config()
        self.display_page.sync_from_config()
        self._controller.apply()
        InfoBar.success(
            "已删除",
            entry.name,
            parent=self,
            position=InfoBarPosition.TOP,
            duration=2000,
        )

    def open_model_appearance(self, entry: models.ModelEntry) -> None:
        self.model_appearance_page.show_model(entry)
        self.switchTo(self.model_appearance_page)

    def model_appearance_changed(self) -> None:
        self._controller.refresh_appearance()

    def set_value(self, key: str, value) -> None:
        self.config.set(key, value)
        self._set_dirty(True)

    def set_theme(self, name: str) -> None:
        """Apply immediately; persist now unless other edits await Apply."""
        theme_name = apply_theme(name)
        self.config.set("appearance.theme", theme_name)
        if not self._dirty:
            self.config.save()

    def _follow_system_theme(self, scheme) -> None:
        if str(self.config.get("appearance.theme", DEFAULT_THEME)) == "auto":
            apply_system_scheme(scheme == Qt.ColorScheme.Dark)

    def set_bool(self, key: str, value: bool) -> None:
        self.config.set(key, bool(value))
        self._set_dirty(True)

    def set_autostart(self, enabled: bool) -> None:
        try:
            autostart.set_enabled(bool(enabled))
        except (RuntimeError, OSError) as exc:
            self._error("开机自启", str(exc))
            self.system_page.sync_from_config()

    def autostart_enabled(self) -> bool:
        return autostart.is_enabled()

    def open_logs(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(Path(self.log_path).parent))
        )

    def close_to_tray(self) -> None:
        self.hide()

    def allow_close(self) -> None:
        """退出程序时允许窗口真正关闭，而不是隐藏到托盘。"""
        self._allow_close = True

    def apply_settings(self) -> None:
        for monitor in self._monitors:
            resolved = self.resolved_monitor(monitor.device)
            if not resolved["enabled"]:
                continue
            model = resolved["model"]
            if model and not Path(model).expanduser().is_file():
                self._error("无法应用", f"模型文件不存在：{model}")
                return
        self.config.save()
        self._controller.apply()
        self._set_dirty(False)
        InfoBar.success(
            "已应用",
            "壁纸设置已保存",
            parent=self,
            position=InfoBarPosition.TOP,
            duration=2000,
        )

    def refresh_all_controls(self) -> None:
        self._clear_caches()
        self.display_page.sync_from_config()
        self.model_page.sync_from_config()
        self.performance_page.sync_from_config()
        self.audio_page.sync_from_config()
        self.system_page.sync_from_config()
        self._set_dirty(False)

    def _detach_model(self, entry: models.ModelEntry) -> None:
        target = Path(entry.model_path).expanduser().resolve()
        for monitor in self._monitors:
            configured = self.monitor_entry(monitor.device)["model"]
            if not configured:
                continue
            try:
                matches = Path(configured).expanduser().resolve() == target
            except OSError:
                matches = False
            if matches:
                update_monitor(
                    self.config,
                    monitor.device,
                    model="",
                    animation={"group": "", "index": -1},
                )

    def _clear_caches(self) -> None:
        self._animation_cache.clear()

    def _error(self, title: str, content: str) -> None:
        InfoBar.error(
            title,
            content,
            parent=self,
            position=InfoBarPosition.TOP,
            duration=4000,
        )

    def _on_monitors_changed(self, monitors: list[Monitor]) -> None:
        self._monitors = monitors
        self.display_page.sync_from_config()
        self.system_page.sync_from_config()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._monitors = enumerate_monitors()
        self.display_page.sync_from_config()
        self.system_page.sync_from_config()

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._allow_close:
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)
