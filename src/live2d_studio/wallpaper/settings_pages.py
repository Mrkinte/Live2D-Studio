"""Setting pages for the wallpaper window, built with qfluentwidgets."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QFrame,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    FluentIcon,
    InfoBar,
    InfoBarPosition,
    MessageBox,
    PushButton,
    PushSettingCard,
    ScrollArea,
    SettingCard,
    SettingCardGroup,
    Slider,
    SubtitleLabel,
    SwitchSettingCard,
    qconfig,
)

from ..core.atlas_manifest import PetManifest
from ..runtime.model_session import read_model_metadata
from .models import ModelEntry, load_appearance, save_appearance
from .monitor import Monitor
from .theme import (
    DEFAULT_THEME,
    THEME_OPTIONS,
    FixedDoubleSpinBox,
    FixedSpinBox,
    wallpaper_palette,
)

FIT_OPTIONS = [
    ("填充（覆盖整个屏幕）", "cover"),
    ("适应（完整显示模型）", "contain"),
    ("原始尺寸", "original"),
]

CONTROL_HEIGHT = 32


def _add_control(card: SettingCard, widget: QWidget) -> None:
    card.hBoxLayout.addWidget(widget, 0, Qt.AlignmentFlag.AlignRight)
    card.hBoxLayout.addSpacing(16)


def _combo_card(icon, title: str, content: str, parent) -> tuple[SettingCard, ComboBox]:
    card = SettingCard(icon, title, content, parent)
    combo = ComboBox(card)
    combo.setMinimumWidth(220)
    _add_control(card, combo)
    return card, combo


def _double_card(
    icon,
    title: str,
    content: str,
    minimum: float,
    maximum: float,
    step: float,
    parent,
) -> tuple[SettingCard, FixedDoubleSpinBox]:
    card = SettingCard(icon, title, content, parent)
    spin = FixedDoubleSpinBox(card)
    spin.setRange(minimum, maximum)
    spin.setSingleStep(step)
    spin.setDecimals(2)
    spin.setMinimumWidth(140)
    spin.setFixedHeight(CONTROL_HEIGHT)
    _add_control(card, spin)
    return card, spin


def _int_card(
    icon,
    title: str,
    content: str,
    minimum: int,
    maximum: int,
    parent,
) -> tuple[SettingCard, FixedSpinBox]:
    card = SettingCard(icon, title, content, parent)
    spin = FixedSpinBox(card)
    spin.setRange(minimum, maximum)
    spin.setMinimumWidth(140)
    spin.setFixedHeight(CONTROL_HEIGHT)
    _add_control(card, spin)
    return card, spin


class SettingsPage(ScrollArea):
    def __init__(self, host, object_name: str) -> None:
        super().__init__()
        self._host = host
        self.setObjectName(object_name)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self.view = QWidget()
        self.view.setObjectName(f"{object_name}View")
        self.vBoxLayout = QVBoxLayout(self.view)
        self.vBoxLayout.setContentsMargins(36, 24, 36, 24)
        self.vBoxLayout.setSpacing(18)
        self.vBoxLayout.addStretch(1)
        self.setWidget(self.view)
        self._sync_palette()
        qconfig.themeChangedFinished.connect(self._sync_palette)

    def _sync_palette(self) -> None:
        """QSS 会把继承到的调色板固定住，主题切换后必须显式刷新。"""
        palette = wallpaper_palette()
        self.setPalette(palette)
        self.view.setPalette(palette)
        self.viewport().setPalette(palette)

    def add_group(self, group: QWidget) -> None:
        self.vBoxLayout.insertWidget(self.vBoxLayout.count() - 1, group)

    def sync_from_config(self) -> None:
        pass


class MonitorSection(SettingCardGroup):
    """One monitor's model settings."""

    def __init__(self, host, monitor: Monitor, index: int, primary: bool) -> None:
        suffix = " · 主屏" if primary else ""
        super().__init__(f"显示器{index}{suffix}（{monitor.name}）", host)
        self._host = host
        self._monitor = monitor
        self._primary = primary

        self._build_cards()
        self.sync_from_config()

    def _build_cards(self) -> None:
        self.enable_card = SwitchSettingCard(
            FluentIcon.PLAY,
            "启用模型",
            "关闭后该显示器不显示壁纸模型",
            parent=self,
        )
        self.enable_card.checkedChanged.connect(self._on_enabled_changed)

        self.inherit_card = SwitchSettingCard(
            FluentIcon.ASTERISK,
            "继承主显示器模型",
            "开启后模型、动画、适配与缩放都跟随主显示器",
            parent=self,
        )
        self.inherit_card.checkedChanged.connect(self._on_inherit_changed)

        model_card, self.model_combo = _combo_card(
            FluentIcon.APPLICATION,
            "模型选择",
            "从模型库中选择",
            self,
        )
        self.model_combo.currentIndexChanged.connect(self._on_model_changed)

        animation_card, self.animation_combo = _combo_card(
            FluentIcon.MOVIE,
            "默认动画",
            "空闲时循环播放的动作",
            self,
        )
        self.animation_combo.currentIndexChanged.connect(self._on_animation_changed)

        self.loop_card = SwitchSettingCard(
            FluentIcon.SYNC,
            "是否循环",
            "关闭后动作只播放一次",
            parent=self,
        )
        self.loop_card.checkedChanged.connect(
            lambda value: self._set_value("loop", bool(value))
        )

        fit_card, self.fit_combo = _combo_card(
            FluentIcon.FIT_PAGE,
            "适配模式",
            "决定模型在屏幕中的缩放基准",
            self,
        )
        for label, value in FIT_OPTIONS:
            self.fit_combo.addItem(label, userData=value)
        self.fit_combo.currentIndexChanged.connect(self._on_fit_changed)

        scale_card, self.scale_spin = _double_card(
            FluentIcon.ZOOM,
            "缩放",
            "在适配模式的基础上继续缩放",
            0.1,
            5.0,
            0.05,
            self,
        )
        self.scale_spin.valueChanged.connect(
            lambda value: self._set_value("scale", float(value))
        )

        offset_x_card, self.offset_x_spin = _double_card(
            FluentIcon.MOVE,
            "水平偏移",
            "正值向右移动",
            -1.0,
            1.0,
            0.05,
            self,
        )
        self.offset_x_spin.valueChanged.connect(
            lambda value: self._set_value("offset_x", float(value))
        )

        offset_y_card, self.offset_y_spin = _double_card(
            FluentIcon.MOVE,
            "垂直偏移",
            "正值向上移动",
            -1.0,
            1.0,
            0.05,
            self,
        )
        self.offset_y_spin.valueChanged.connect(
            lambda value: self._set_value("offset_y", float(value))
        )

        cards = [
            self.enable_card,
            model_card,
            animation_card,
            self.loop_card,
            fit_card,
            scale_card,
            offset_x_card,
            offset_y_card,
        ]
        if not self._primary:
            cards.insert(1, self.inherit_card)
        self.addSettingCards(cards)
        if self._primary:
            # 主屏没有“继承主显示器”的概念，这张卡片不会加入布局。必须显式隐藏，
            # 否则 Qt 会按默认尺寸把它画在分组左上角，压住标题。
            self.inherit_card.hide()

    def sync_from_config(self) -> None:
        device = self._monitor.device
        entry = self._host.monitor_entry(device)
        resolved = self._host.resolved_monitor(device)

        self._fill_model_options(resolved["model"])
        self._fill_animation_options(resolved["model"], resolved["animation"])

        blockers = [
            (self.enable_card, entry["enabled"]),
            (self.loop_card, resolved["loop"]),
        ]
        if not self._primary:
            blockers.append((self.inherit_card, entry["inherit"]))
        for card, value in blockers:
            blocker = QSignalBlocker(card)
            card.setChecked(bool(value))
            del blocker

        self._set_combo_data(self.model_combo, resolved["model"])
        self._set_combo_data(
            self.fit_combo, resolved["fit"], default="cover"
        )
        self._set_spin(self.scale_spin, resolved["scale"])
        self._set_spin(self.offset_x_spin, resolved["offset_x"])
        self._set_spin(self.offset_y_spin, resolved["offset_y"])
        self._refresh_enabled_state(entry)

    def _refresh_enabled_state(self, entry: dict | None = None) -> None:
        device = self._monitor.device
        entry = entry if entry is not None else self._host.monitor_entry(device)
        enabled = bool(entry["enabled"])
        inherited = (not self._primary) and bool(entry["inherit"])
        editable = enabled and not inherited

        for card in (
            self.model_combo.parentWidget(),
            self.animation_combo.parentWidget(),
            self.loop_card,
            self.fit_combo.parentWidget(),
            self.scale_spin.parentWidget(),
            self.offset_x_spin.parentWidget(),
            self.offset_y_spin.parentWidget(),
        ):
            card.setEnabled(editable)
        if not self._primary:
            self.inherit_card.setEnabled(enabled)

    def _fill_model_options(self, current: str) -> None:
        blocker = QSignalBlocker(self.model_combo)
        self.model_combo.clear()
        self.model_combo.addItem("未选择模型", userData="")
        for label, path in self._host.model_choices():
            self.model_combo.addItem(label, userData=path)
        if current and self.model_combo.findData(current) < 0:
            folder = Path(current).expanduser().parent.name
            self.model_combo.addItem(f"{folder}（不在模型库）", userData=current)
        del blocker

    def _fill_animation_options(self, model_path: str, animation: dict) -> None:
        choices = (
            self._host.animation_options_for(model_path) if model_path else []
        )
        group = animation.get("group", "") if isinstance(animation, dict) else ""
        index = animation.get("index", -1) if isinstance(animation, dict) else -1

        blocker = QSignalBlocker(self.animation_combo)
        self.animation_combo.clear()
        self.animation_combo.addItem("默认动画", userData=None)
        selected = 0
        for choice in choices:
            self.animation_combo.addItem(
                choice.label, userData=(choice.group, choice.index)
            )
            if choice.group == group and choice.index == int(index):
                selected = self.animation_combo.count() - 1
        self.animation_combo.setCurrentIndex(selected)
        del blocker

    def _set_combo_data(self, combo: ComboBox, value, default=None) -> None:
        blocker = QSignalBlocker(combo)
        index = combo.findData(value)
        if index < 0 and default is not None:
            index = combo.findData(default)
        combo.setCurrentIndex(max(0, index))
        del blocker

    def _set_spin(self, spin, value) -> None:
        blocker = QSignalBlocker(spin)
        spin.setValue(float(value))
        del blocker

    def _set_value(self, key: str, value) -> None:
        self._host.set_monitor_value(self._monitor.device, key, value)

    def _on_enabled_changed(self, enabled: bool) -> None:
        self._set_value("enabled", bool(enabled))
        self._refresh_enabled_state()

    def _on_inherit_changed(self, inherit: bool) -> None:
        self._set_value("inherit", bool(inherit))
        if not inherit:
            inherited = self._host.resolved_monitor(self._host.primary_device)
            for key in (
                "model",
                "animation",
                "loop",
                "fit",
                "scale",
                "offset_x",
                "offset_y",
            ):
                self._set_value(key, inherited[key])
        self.sync_from_config()

    def _on_model_changed(self, _index: int) -> None:
        model = str(self.model_combo.currentData() or "")
        self._set_value("model", model)
        self._set_value("animation", {"group": "", "index": -1})
        self.sync_from_config()

    def _on_animation_changed(self, index: int) -> None:
        data = self.animation_combo.itemData(index)
        animation = (
            {"group": "", "index": -1}
            if data is None
            else {"group": data[0], "index": int(data[1])}
        )
        self._set_value("animation", animation)

    def _on_fit_changed(self, index: int) -> None:
        value = self.fit_combo.itemData(index)
        if value:
            self._set_value("fit", value)


class DisplaySettingsPage(SettingsPage):
    def __init__(self, host) -> None:
        super().__init__(host, "displayPage")
        self._sections: list[MonitorSection] = []
        self.sync_from_config()

    def sync_from_config(self) -> None:
        self._clear_sections()
        for index, monitor in enumerate(self._host.monitors, start=1):
            section = MonitorSection(
                self._host,
                monitor,
                index,
                monitor.device == self._host.primary_device,
            )
            self._sections.append(section)
            self.add_group(section)

    def _clear_sections(self) -> None:
        for section in self._sections:
            self.vBoxLayout.removeWidget(section)
            section.setParent(None)
            section.deleteLater()
        self._sections = []


class ModelSettingsPage(SettingsPage):
    def __init__(self, host) -> None:
        super().__init__(host, "modelPage")
        self._container = QWidget(self)
        self._container_layout = QVBoxLayout(self._container)
        self._container_layout.setContentsMargins(0, 0, 0, 0)
        self._container_layout.setSpacing(18)
        self.add_group(self._container)
        self.sync_from_config()

    def sync_from_config(self) -> None:
        while self._container_layout.count():
            item = self._container_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        import_group = SettingCardGroup("导入", self._container)
        import_card = SettingCard(
            FluentIcon.FOLDER,
            "导入模型",
            "将模型文件夹或 Zip 压缩包导入模型库，之后统一在库中选择",
            import_group,
        )
        import_button = PushButton(FluentIcon.FOLDER, "选择文件夹", import_card)
        import_button.clicked.connect(self._host.import_model)
        _add_control(import_card, import_button)
        archive_button = PushButton(FluentIcon.ZIP_FOLDER, "选择压缩包", import_card)
        archive_button.clicked.connect(self._host.import_model_zip)
        _add_control(import_card, archive_button)
        import_group.addSettingCard(import_card)
        self._container_layout.addWidget(import_group)

        list_group = SettingCardGroup("模型列表", self._container)
        entries = self._host.model_entries()
        if not entries:
            hint = CaptionLabel(
                "模型库为空，请先导入模型文件夹或 Zip 压缩包。", list_group
            )
            hint.setWordWrap(True)
            list_group.addSettingCard(hint)
        else:
            for entry in entries:
                list_group.addSettingCard(self._model_card(entry, list_group))
        self._container_layout.addWidget(list_group)

    def _model_card(self, entry: ModelEntry, parent) -> SettingCard:
        card = SettingCard(
            FluentIcon.APPLICATION,
            entry.name,
            str(entry.model_path),
            parent,
        )
        settings_button = PushButton(FluentIcon.SETTING, "设置", card)
        settings_button.clicked.connect(
            lambda _checked=False, item=entry: self._host.open_model_appearance(item)
        )
        delete_button = PushButton(FluentIcon.DELETE, "删除", card)
        delete_button.clicked.connect(
            lambda _checked=False, item=entry: self._confirm_delete(item)
        )
        _add_control(card, settings_button)
        card.hBoxLayout.addWidget(delete_button, 0, Qt.AlignmentFlag.AlignRight)
        card.hBoxLayout.addSpacing(16)
        return card

    def _confirm_delete(self, entry: ModelEntry) -> None:
        box = MessageBox(
            "删除模型",
            f"将删除「{entry.name}」目录下的所有文件，且无法恢复。",
            self,
        )
        box.yesButton.setText("删除")
        box.cancelButton.setText("取消")
        if box.exec():
            self._host.delete_model(entry)


class ModelAppearancePage(SettingsPage):
    """Edit one model's expression and wardrobe inside the main window."""

    def __init__(self, host) -> None:
        super().__init__(host, "modelAppearancePage")
        self._entry: ModelEntry | None = None
        self._expression_combo: ComboBox | None = None
        self._wardrobe_combos: list[tuple[str, ComboBox]] = []
        self._container = QWidget(self)
        self._container_layout = QVBoxLayout(self._container)
        self._container_layout.setContentsMargins(0, 0, 0, 0)
        self._container_layout.setSpacing(18)
        self.add_group(self._container)

    def show_model(self, entry: ModelEntry) -> None:
        self._entry = entry
        self._rebuild()

    def _rebuild(self) -> None:
        while self._container_layout.count():
            item = self._container_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._expression_combo = None
        self._wardrobe_combos = []

        entry = self._entry
        if entry is None:
            return

        manifest = _parse_manifest(entry.model_path)
        saved = load_appearance(entry.model_path)

        self._container_layout.addWidget(
            SubtitleLabel(f"{entry.name} · 外观", self._container)
        )
        self._container_layout.addWidget(
            CaptionLabel("修改后立即保存，并同步到壁纸。", self._container)
        )

        if not manifest.expressions and not manifest.wardrobe:
            hint = CaptionLabel("该模型没有可用的表情或换装信息。", self._container)
            hint.setWordWrap(True)
            self._container_layout.addWidget(hint)
            return

        if manifest.expressions:
            group = SettingCardGroup("表情", self._container)
            card = SettingCard(
                FluentIcon.EMOJI_TAB_SYMBOLS,
                "默认表情",
                "模型加载后自动播放的表情",
                group,
            )
            self._expression_combo = ComboBox(card)
            self._expression_combo.setMinimumWidth(220)
            self._expression_combo.addItem("默认表情", userData="")
            for expression in manifest.expressions:
                self._expression_combo.addItem(
                    expression.name, userData=expression.runtime_name
                )
            blocker = QSignalBlocker(self._expression_combo)
            self._expression_combo.setCurrentIndex(
                max(0, self._expression_combo.findData(saved["expression"]))
            )
            del blocker
            self._expression_combo.currentIndexChanged.connect(self._save)
            _add_control(card, self._expression_combo)
            group.addSettingCard(card)
            self._container_layout.addWidget(group)

        if manifest.wardrobe:
            group = SettingCardGroup("换装", self._container)
            for wardrobe_group in manifest.wardrobe:
                card = SettingCard(
                    FluentIcon.PALETTE,
                    wardrobe_group.name,
                    None,
                    group,
                )
                combo = ComboBox(card)
                combo.setMinimumWidth(220)
                combo.addItem("默认（不覆盖）", userData="")
                for option in wardrobe_group.options:
                    combo.addItem(option.name, userData=option.id)
                blocker = QSignalBlocker(combo)
                combo.setCurrentIndex(
                    max(
                        0,
                        combo.findData(
                            saved["wardrobe"].get(wardrobe_group.id, "")
                        ),
                    )
                )
                del blocker
                combo.currentIndexChanged.connect(self._save)
                self._wardrobe_combos.append((wardrobe_group.id, combo))
                _add_control(card, combo)
                group.addSettingCard(card)
            self._container_layout.addWidget(group)

    def _save(self, *_args) -> None:
        entry = self._entry
        if entry is None:
            return
        expression = (
            str(self._expression_combo.currentData() or "")
            if self._expression_combo is not None
            else ""
        )
        wardrobe = {
            group_id: str(combo.currentData() or "")
            for group_id, combo in self._wardrobe_combos
            if combo.currentData()
        }
        try:
            save_appearance(
                entry.model_path, expression=expression, wardrobe=wardrobe
            )
        except OSError as exc:
            InfoBar.error(
                "保存失败",
                str(exc),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=4000,
            )
            return
        self._host.model_appearance_changed()


def _parse_manifest(model_path) -> PetManifest:
    metadata = read_model_metadata(model_path)
    return metadata.manifest if metadata.data is not None else PetManifest()


class PerformanceSettingsPage(SettingsPage):
    def __init__(self, host) -> None:
        super().__init__(host, "performancePage")

        render_group = SettingCardGroup("渲染策略", self)
        fps_card, self.fps_spin = _int_card(
            FluentIcon.SPEED_MEDIUM,
            "渲染帧率",
            "壁纸窗口的目标 FPS，30 已足够日常使用",
            10,
            120,
            render_group,
        )
        self.fps_spin.valueChanged.connect(
            lambda value: self._host.set_value("fps", int(value))
        )
        self.auto_reload_card = SwitchSettingCard(
            FluentIcon.SYNC,
            "模型文件变化时自动重载",
            "外部修改模型后 2 秒内生效",
            parent=render_group,
        )
        self.auto_reload_card.checkedChanged.connect(
            lambda value: self._host.set_bool("display.auto_reload", value)
        )
        render_group.addSettingCards([fps_card, self.auto_reload_card])
        self.add_group(render_group)

        pause_group = SettingCardGroup("暂停策略", self)
        self.fullscreen_card = SwitchSettingCard(
            FluentIcon.PAUSE,
            "全屏应用时暂停",
            "检测到全屏游戏或演示模式时停止渲染",
            parent=pause_group,
        )
        self.fullscreen_card.checkedChanged.connect(
            lambda value: self._host.set_bool("pause.fullscreen", value)
        )
        self.locked_card = SwitchSettingCard(
            FluentIcon.POWER_BUTTON,
            "锁屏时暂停",
            "锁屏或切换到安全桌面时停止渲染",
            parent=pause_group,
        )
        self.locked_card.checkedChanged.connect(
            lambda value: self._host.set_bool("pause.locked", value)
        )
        self.battery_card = SwitchSettingCard(
            FluentIcon.CALORIES,
            "使用电池时暂停",
            "拔掉电源后停止渲染以节省电量",
            parent=pause_group,
        )
        self.battery_card.checkedChanged.connect(
            lambda value: self._host.set_bool("pause.battery", value)
        )
        pause_group.addSettingCards(
            [self.fullscreen_card, self.locked_card, self.battery_card]
        )
        self.add_group(pause_group)

        interaction_group = SettingCardGroup("交互设置", self)
        self.click_card = SwitchSettingCard(
            FluentIcon.PROJECTOR,
            "鼠标点击交互",
            "在桌面上点击模型区域时播放对应动作；被窗口遮挡时不会触发",
            parent=interaction_group,
        )
        self.click_card.checkedChanged.connect(
            lambda value: self._host.set_bool("interaction.click", value)
        )
        interaction_group.addSettingCard(self.click_card)
        self.add_group(interaction_group)

        note = CaptionLabel(
            "挂载失败时壁纸窗口会自动隐藏，并在下一轮检查中重试；不会退化为全屏置顶窗口。",
            self,
        )
        note.setWordWrap(True)
        self.add_group(note)
        self.sync_from_config()

    def sync_from_config(self) -> None:
        config = self._host.config
        for card, key in (
            (self.auto_reload_card, "display.auto_reload"),
            (self.fullscreen_card, "pause.fullscreen"),
            (self.locked_card, "pause.locked"),
            (self.battery_card, "pause.battery"),
            (self.click_card, "interaction.click"),
        ):
            blocker = QSignalBlocker(card)
            card.setChecked(bool(config.get(key, False)))
            del blocker
        blocker = QSignalBlocker(self.fps_spin)
        self.fps_spin.setValue(int(config.get("fps", 30)))
        del blocker


class AudioSettingsPage(SettingsPage):
    def __init__(self, host) -> None:
        super().__init__(host, "audioPage")
        group = SettingCardGroup("声音", self)

        self.sound_card = SwitchSettingCard(
            FluentIcon.MUSIC,
            "播放动作声音",
            "动作包含音频时同步播放",
            parent=group,
        )
        self.sound_card.checkedChanged.connect(
            lambda value: self._host.set_bool("interaction.sound", value)
        )

        volume_card = SettingCard(
            FluentIcon.VOLUME,
            "音量",
            "动作音频的播放音量",
            group,
        )
        self.volume_slider = Slider(Qt.Orientation.Horizontal, volume_card)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setMinimumWidth(220)
        self.volume_label = BodyLabel("80%", volume_card)
        self.volume_slider.valueChanged.connect(self._on_volume)
        _add_control(volume_card, self.volume_slider)
        volume_card.hBoxLayout.addWidget(
            self.volume_label, 0, Qt.AlignmentFlag.AlignRight
        )
        volume_card.hBoxLayout.addSpacing(16)

        group.addSettingCards([self.sound_card, volume_card])
        self.add_group(group)
        self.sync_from_config()

    def _on_volume(self, value: int) -> None:
        self.volume_label.setText(f"{value}%")
        self._host.set_value("interaction.volume", value / 100.0)

    def sync_from_config(self) -> None:
        config = self._host.config
        blocker = QSignalBlocker(self.sound_card)
        self.sound_card.setChecked(bool(config.get("interaction.sound", True)))
        del blocker
        volume = int(round(float(config.get("interaction.volume", 0.8)) * 100))
        blocker = QSignalBlocker(self.volume_slider)
        self.volume_slider.setValue(max(0, min(100, volume)))
        del blocker
        self.volume_label.setText(f"{self.volume_slider.value()}%")


class SystemSettingsPage(SettingsPage):
    def __init__(self, host) -> None:
        super().__init__(host, "systemPage")

        group = SettingCardGroup("系统", self)
        self.autostart_card = SwitchSettingCard(
            FluentIcon.POWER_BUTTON,
            "开机自启动",
            "写入当前用户的启动项",
            parent=group,
        )
        self.autostart_card.checkedChanged.connect(self._host.set_autostart)
        group.addSettingCard(self.autostart_card)

        theme_card, self.theme_combo = _combo_card(
            FluentIcon.PALETTE,
            "主题",
            "浅色、深色或跟随系统",
            group,
        )
        for value, label in THEME_OPTIONS:
            self.theme_combo.addItem(label, userData=value)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        group.addSettingCard(theme_card)

        self.add_group(group)

        diag_group = SettingCardGroup("诊断", self)
        log_card = PushSettingCard(
            "打开目录",
            FluentIcon.FOLDER,
            "日志文件",
            self._host.log_path,
            diag_group,
        )
        log_card.clicked.connect(self._host.open_logs)
        diag_group.addSettingCard(log_card)
        self.add_group(diag_group)
        self.sync_from_config()

    def _on_theme_changed(self, _index: int) -> None:
        theme = self.theme_combo.currentData()
        if theme:
            self._host.set_theme(str(theme))

    def sync_from_config(self) -> None:
        blocker = QSignalBlocker(self.theme_combo)
        index = self.theme_combo.findData(
            str(self._host.config.get("appearance.theme", DEFAULT_THEME))
        )
        self.theme_combo.setCurrentIndex(max(0, index))
        del blocker

        blocker = QSignalBlocker(self.autostart_card)
        self.autostart_card.setChecked(self._host.autostart_enabled())
        del blocker
