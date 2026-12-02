"""System tray menu for the desktop pet."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QSignalBlocker, QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMessageBox,
    QSystemTrayIcon,
)
from qfluentwidgets import (
    CheckableMenu,
    CheckableSystemTrayMenu,
    MenuIndicatorType,
    RoundMenu,
)

from . import autostart


def _set_item_visible(owner: RoundMenu, item, visible: bool) -> None:
    # RoundMenu 不响应 setVisible，用零高行隐藏
    if item is None:
        return
    hint_key = Qt.ItemDataRole.UserRole + 1
    if visible:
        item.setHidden(False)
        hint = item.data(hint_key)
        if hint is not None:
            item.setSizeHint(hint)
    else:
        if item.data(hint_key) is None:
            item.setData(hint_key, item.sizeHint())
        item.setHidden(True)
        item.setSizeHint(QSize(0, 0))
    owner.view.adjustSize()
    owner.adjustSize()


def _set_action_visible(menu: RoundMenu, action: QAction, visible: bool) -> None:
    _set_item_visible(menu, action.property("item"), visible)


def _set_submenu_visible(menu: RoundMenu, visible: bool) -> None:
    if menu.parentMenu is None:
        return
    _set_item_visible(menu.parentMenu, menu.menuItem, visible)


def studio_command(model_path: str | Path) -> tuple[str, list[str]] | None:
    """Command that opens Live2D Studio with the given model, if it can be found."""
    model = str(Path(model_path).expanduser().resolve())

    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
        candidates = (
            base / "Live2D Studio.exe",
            base / "Studio" / "Live2D Studio.exe",
            base.parent / "Studio" / "Live2D Studio.exe",
            base.parent / "Live2DStudio" / "Live2D Studio.exe",
        )
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate), ["--model", model]
        return None

    runner = shutil.which("live2d-studio")
    if runner:
        return runner, ["--model", model]

    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    interpreter = pythonw if pythonw.is_file() else python
    return str(interpreter), ["-m", "live2d_studio", "--model", model]


def warn(parent, title: str, text: str) -> None:
    """置顶提示框，避免被始终置顶的桌宠窗口遮住。"""
    box = QMessageBox(
        QMessageBox.Icon.Warning,
        title,
        text,
        QMessageBox.StandardButton.Ok,
        parent,
    )
    box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    box.show()
    box.raise_()
    box.activateWindow()
    box.exec()


class PetTray(QSystemTrayIcon):
    def __init__(self, window, scheduler, tracker, config, icon: QIcon) -> None:
        super().__init__(icon)
        self._window = window
        self._scheduler = scheduler
        self._tracker = tracker
        self._config = config
        self._motion_submenus: list[RoundMenu] = []
        self._wardrobe_submenus: list[RoundMenu] = []

        menu = CheckableSystemTrayMenu()
        self._toggle_action = QAction("隐藏桌宠", menu)
        self._toggle_action.triggered.connect(window.toggle_visible)

        self._wardrobe_menu = CheckableMenu(
            "换装", menu, MenuIndicatorType.RADIO
        )
        self._expression_menu = CheckableMenu(
            "表情", menu, MenuIndicatorType.RADIO
        )
        self._motion_menu = RoundMenu("动作", menu)

        self._line_action = QAction("自动播放", menu)
        self._line_action.setCheckable(True)
        self._line_action.setChecked(bool(config.get("line.enabled", True)))
        self._line_action.toggled.connect(self._on_line_toggled)

        self._bubble_action = QAction("台词气泡", menu)
        self._bubble_action.setCheckable(True)
        self._bubble_action.setChecked(bool(config.get("bubble.enabled", True)))
        self._bubble_action.toggled.connect(self._on_bubble_toggled)

        self._voice_action = QAction("播放声音", menu)
        self._voice_action.setCheckable(True)
        self._voice_action.setChecked(bool(config.get("voice.enabled", True)))
        self._voice_action.toggled.connect(self._on_voice_toggled)

        self._cursor_action = QAction("视线跟随", menu)
        self._cursor_action.setCheckable(True)
        self._cursor_action.setChecked(bool(config.get("cursor_tracking", True)))
        self._cursor_action.toggled.connect(self._on_cursor_toggled)

        self._autostart_action = QAction("开机自启", menu)
        self._autostart_action.setCheckable(True)
        self._autostart_action.setChecked(autostart.is_enabled())
        self._autostart_action.toggled.connect(self._on_autostart_toggled)

        self._window_menu = CheckableMenu("窗口", menu)
        self._resize_action = QAction("编辑尺寸", self._window_menu)
        self._resize_action.setCheckable(True)
        self._resize_action.toggled.connect(window.set_resize_mode)
        self._top_action = QAction("窗口置顶", self._window_menu)
        self._top_action.setCheckable(True)
        self._top_action.setChecked(bool(config.get("window.always_on_top", True)))
        self._top_action.toggled.connect(window.set_always_on_top)
        self._snap_action = QAction("边缘吸附", self._window_menu)
        self._snap_action.setCheckable(True)
        self._snap_action.setChecked(bool(config.get("window.edge_snap", True)))
        self._snap_action.toggled.connect(window.set_edge_snap)
        self._window_menu.addAction(self._resize_action)
        self._window_menu.addAction(self._top_action)
        self._window_menu.addAction(self._snap_action)

        open_action = QAction("打开模型…", menu)
        open_action.triggered.connect(self._on_open_model)

        reload_action = QAction("重新加载模型", menu)
        reload_action.triggered.connect(window.reload_model)

        studio_action = QAction("打开 Live2D Studio", menu)
        studio_action.triggered.connect(self._on_open_studio)

        quit_action = QAction("退出", menu)
        quit_action.triggered.connect(QApplication.quit)

        menu.addAction(self._toggle_action)
        menu.addSeparator()
        menu.addMenu(self._wardrobe_menu)
        menu.addMenu(self._expression_menu)
        menu.addMenu(self._motion_menu)
        menu.addSeparator()
        menu.addAction(self._line_action)
        menu.addAction(self._bubble_action)
        menu.addAction(self._voice_action)
        menu.addAction(self._cursor_action)
        menu.addAction(self._autostart_action)
        _set_action_visible(menu, self._autostart_action, autostart.SUPPORTED)
        menu.addSeparator()
        menu.addMenu(self._window_menu)
        menu.addSeparator()
        menu.addAction(open_action)
        menu.addAction(reload_action)
        menu.addAction(studio_action)
        menu.addSeparator()
        menu.addAction(quit_action)

        self._menu = menu
        self.setContextMenu(menu)
        self.setToolTip("Live2D Pet")
        self.activated.connect(self._on_activated)
        menu.aboutToShow.connect(self._sync_labels)
        window.model_changed.connect(self._on_model_changed)

        self._rebuild_model_menus()

    def _sync_labels(self) -> None:
        self._toggle_action.setText(
            "隐藏桌宠" if self._window.isVisible() else "显示桌宠"
        )
        # 状态以注册表为准，用户可能在任务管理器里改过
        with QSignalBlocker(self._autostart_action):
            self._autostart_action.setChecked(autostart.is_enabled())

    def _on_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._window.toggle_visible()

    def _on_model_changed(self, *_args) -> None:
        self._rebuild_model_menus()

    def _rebuild_model_menus(self) -> None:
        self._rebuild_wardrobe()
        self._rebuild_expressions()
        self._rebuild_motions()

    def _rebuild_wardrobe(self) -> None:
        menu = self._wardrobe_menu
        menu.clear()
        for submenu in self._wardrobe_submenus:
            submenu.deleteLater()
        self._wardrobe_submenus.clear()

        for group in self._window.wardrobe_groups:
            submenu = CheckableMenu(
                group.name, menu, MenuIndicatorType.RADIO
            )
            menu.addMenu(submenu)
            self._wardrobe_submenus.append(submenu)
            action_group = QActionGroup(submenu)
            action_group.setExclusive(True)
            current = self._window.outfits.get(group.id)
            for option in group.options:
                action = QAction(option.name, submenu)
                action.setCheckable(True)
                action.setChecked(option.id == current)
                action.triggered.connect(
                    lambda _checked=False, group_id=group.id, option_id=option.id: (
                        self._window.select_outfit(group_id, option_id)
                    )
                )
                action_group.addAction(action)
                submenu.addAction(action)

        _set_submenu_visible(menu, bool(self._window.wardrobe_groups))

    def _rebuild_expressions(self) -> None:
        menu = self._expression_menu
        menu.clear()
        action_group = QActionGroup(menu)
        action_group.setExclusive(True)
        for item in self._window.expressions:
            action = QAction(item.name, menu)
            action.setCheckable(True)
            action.setChecked(item.runtime_name == self._window.current_expression)
            action.triggered.connect(
                lambda _checked=False, runtime=item.runtime_name: (
                    self._window.play_expression(runtime)
                )
            )
            action_group.addAction(action)
            menu.addAction(action)

        _set_submenu_visible(menu, bool(self._window.expressions))

    def _rebuild_motions(self) -> None:
        menu = self._motion_menu
        menu.clear()
        for submenu in self._motion_submenus:
            submenu.deleteLater()
        self._motion_submenus.clear()

        for section in self._window.motion_sections:
            submenu = RoundMenu(section.name or "动作", menu)
            menu.addMenu(submenu)
            self._motion_submenus.append(submenu)
            for item in section.items:
                action = QAction(item.name, submenu)
                action.triggered.connect(
                    lambda _checked=False, motion=item: self._window.play_motion_item(
                        motion
                    )
                )
                submenu.addAction(action)

        _set_submenu_visible(menu, bool(self._window.motion_sections))

    def _on_bubble_toggled(self, enabled: bool) -> None:
        self._config.set("bubble.enabled", bool(enabled))
        self._config.save()
        if not enabled:
            self._window.bubble.hide()

    def _on_line_toggled(self, enabled: bool) -> None:
        self._config.set("line.enabled", bool(enabled))
        self._config.save()
        if enabled:
            self._scheduler.start()
        else:
            self._scheduler.pause()

    def _on_voice_toggled(self, enabled: bool) -> None:
        self._window.set_voice_enabled(bool(enabled))

    def _on_cursor_toggled(self, enabled: bool) -> None:
        self._config.set("cursor_tracking", bool(enabled))
        self._config.save()
        self._tracker.set_enabled(bool(enabled))

    def _on_autostart_toggled(self, enabled: bool) -> None:
        try:
            autostart.set_enabled(bool(enabled))
        except Exception as exc:
            with QSignalBlocker(self._autostart_action):
                self._autostart_action.setChecked(autostart.is_enabled())
            warn(self._window, "开机自启", f"设置失败：{exc}")

    def _on_open_model(self) -> None:
        start = Path(self._window.model3_path).parent
        selected, _ = QFileDialog.getOpenFileName(
            self._window,
            "选择 Live2D 模型",
            str(start),
            "Live2D 模型 (*.model3.json);;所有文件 (*)",
        )
        if not selected:
            return
        self._window.open_model(selected)
        self._config.set("model", str(Path(selected).resolve()))
        self._config.save()

    def _on_open_studio(self) -> None:
        command = studio_command(self._window.model3_path)
        if command is None:
            warn(
                self._window,
                "Live2D Studio",
                "未找到 Live2D Studio 可执行文件，请确认它与桌宠安装在同一目录。",
            )
            return
        program, args = command
        started, _pid = QProcess.startDetached(program, args)
        if not started:
            warn(
                self._window,
                "Live2D Studio",
                f"无法启动 Live2D Studio：\n{program}",
            )
