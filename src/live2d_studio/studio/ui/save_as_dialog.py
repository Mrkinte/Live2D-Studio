"""Save-as options dialog."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QVBoxLayout,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    LineEdit,
    MessageBox,
    MessageBoxBase,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    StrongBodyLabel,
    SubtitleLabel,
    SwitchButton,
)

from ..domain.save_as import (
    DEFAULT_TEXTURE_KEY,
    PRESETS_BY_KEY,
    TEXTURE_PRESETS,
    SaveAsOptions,
    SaveAsSource,
)


def suggest_target(model3_path: Path, output_type: str, base_dir: Path) -> Path:
    stem = model3_path.name
    if stem.endswith(".model3.json"):
        stem = stem[: -len(".model3.json")]
    elif stem.endswith(".json"):
        stem = stem[: -len(".json")]
    target = base_dir / stem
    return Path(str(target) + ".zip") if output_type == "zip" else target


def format_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    return f"{size / 1024:.0f} KB"


class SaveAsDialog(QDialog):
    def __init__(
        self,
        source: SaveAsSource,
        initial_dir: Path,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._source = source
        self._initial_dir = Path(initial_dir)
        self._options: SaveAsOptions | None = None
        self._target: Path | None = None
        self.setWindowTitle("另存为")
        self.resize(720, 640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)
        layout.addWidget(SubtitleLabel("另存为模型副本", self))
        layout.addWidget(
            CaptionLabel(
                f"当前模型：{source.model3_path.name}　"
                f"{source.file_count} 个文件　贴图 {format_size(source.texture_bytes)}",
                self,
            )
        )

        layout.addWidget(StrongBodyLabel("输出类型", self))
        self.type_combo = ComboBox(self)
        self.type_combo.addItem("文件夹", userData="folder")
        self.type_combo.addItem("ZIP 压缩包", userData="zip")
        layout.addWidget(self.type_combo)

        layout.addWidget(StrongBodyLabel("保存位置", self))
        target_row = QHBoxLayout()
        self.target_edit = LineEdit(self)
        self.target_edit.setReadOnly(True)
        self.target_edit.setPlaceholderText("请选择保存位置")
        self.browse_button = PushButton("选择", self)
        target_row.addWidget(self.target_edit, 1)
        target_row.addWidget(self.browse_button)
        layout.addLayout(target_row)

        layout.addWidget(StrongBodyLabel("贴图", self))
        self.texture_combo = ComboBox(self)
        for preset in TEXTURE_PRESETS:
            self.texture_combo.addItem(preset.label, userData=preset.key)
        self.texture_combo.setCurrentIndex(
            self.texture_combo.findData(DEFAULT_TEXTURE_KEY)
        )
        layout.addWidget(self.texture_combo)
        self.damage_label = BodyLabel("", self)
        self.damage_label.setWordWrap(True)
        layout.addWidget(self.damage_label)
        layout.addWidget(
            CaptionLabel(
                "Atlas 建议使用 WebP 降低带宽占用，壁纸和桌宠建议保持原图。",
                self,
            )
        )

        self.clean_switch = self._switch_row(
            layout,
            "清理未使用文件",
            "另存时，未引用的文件、失效的 HitArea 以及失效的清单动作将被移除。",
            checked=False,
        )
        self.motion_switch = self._switch_row(
            layout,
            "只保留清单 / HitArea 用到的动作",
            "另存时，不被清单和 HitArea 使用的.motion文件将被移除。",
            checked=False,
        )
        if not source.has_manifest and not source.has_hit_areas:
            self.motion_switch.setEnabled(False)
            self.motion_switch.setToolTip(
                "没有 Atlas 清单或 HitArea，无法判断要保留哪些动作"
            )
        self.audio_switch = self._switch_row(
            layout,
            "包含音频",
            "关闭后不复制音频，并移除动作里的 Sound 引用。",
            checked=True,
        )
        self.minify_switch = self._switch_row(
            layout,
            "压缩 JSON",
            "去掉 JSON 缩进与换行，不改变数据。",
            checked=True,
        )
        self.open_switch = self._switch_row(
            layout,
            "完成后打开输出位置",
            "",
            checked=True,
        )

        self.summary_label = CaptionLabel("", self)
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)
        layout.addStretch(1)

        buttons = QHBoxLayout()
        self.cancel_button = PushButton("取消", self)
        self.primary_button = PrimaryPushButton("开始另存为", self)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.primary_button)
        layout.addLayout(buttons)

        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        self.texture_combo.currentIndexChanged.connect(self._refresh_hint)
        self.browse_button.clicked.connect(self._choose_target)
        self.cancel_button.clicked.connect(self.reject)
        self.primary_button.clicked.connect(self._accept)
        self.primary_button.setEnabled(False)

        self._refresh_hint()

    def _switch_row(
        self,
        layout: QVBoxLayout,
        title: str,
        description: str,
        *,
        checked: bool,
    ) -> SwitchButton:
        row = QHBoxLayout()
        row.addWidget(StrongBodyLabel(title, self), 1)
        switch = SwitchButton(self)
        switch.setChecked(checked)
        row.addWidget(switch)
        layout.addLayout(row)
        if description:
            caption = CaptionLabel(description, self)
            caption.setWordWrap(True)
            layout.addWidget(caption)
        return switch

    def _current_preset(self):
        return PRESETS_BY_KEY[self.texture_combo.currentData()]

    def _refresh_hint(self) -> None:
        preset = self._current_preset()
        estimated = int(self._source.texture_bytes * preset.ratio)
        self.damage_label.setText(
            f"画质：{preset.damage}。预计贴图体积约为原图的 "
            f"{preset.ratio:.0%}（{format_size(estimated)}）。"
        )
        output = str(self._target) if self._target is not None else "未选择"
        self.summary_label.setText(
            f"输出：{output}　贴图 {self._source.texture_count} 张"
        )

    def _on_type_changed(self) -> None:
        if self._target is not None:
            self._set_target(self._target)
        else:
            self._refresh_hint()

    def _choose_target(self) -> bool:
        output_type = self.type_combo.currentData()
        suggested = self._target or suggest_target(
            self._source.model3_path, output_type, self._initial_dir
        )
        if output_type == "folder":
            directory = QFileDialog.getExistingDirectory(
                self, "选择保存位置", str(suggested.parent)
            )
            if not directory:
                return False
            chosen = Path(directory) / suggested.name
        else:
            file_name, _ = QFileDialog.getSaveFileName(
                self, "另存为 ZIP", str(suggested), "ZIP 压缩包 (*.zip)"
            )
            if not file_name:
                return False
            chosen = Path(file_name)
        self._set_target(chosen)
        return True

    def _set_target(self, target: Path) -> None:
        output_type = self.type_combo.currentData()
        text = str(target)
        if output_type == "zip":
            if not text.lower().endswith(".zip"):
                text += ".zip"
        elif text.lower().endswith(".zip"):
            text = text[:-4]
        self._target = Path(text)
        self.target_edit.setText(text)
        self.primary_button.setEnabled(True)
        self._refresh_hint()

    def _warn(self, message: str) -> None:
        QMessageBox.warning(self, "无法另存为", message)

    def _accept(self) -> None:
        if self._target is None and not self._choose_target():
            return
        target = self._target
        if target is None:
            self._warn("请选择保存位置。")
            return

        output_type = self.type_combo.currentData()
        source_root = self._source.model3_path.parent.resolve()
        resolved = target.resolve()
        if resolved == source_root or resolved.is_relative_to(source_root):
            self._warn("输出位置不能位于原模型目录内。")
            return
        if output_type == "folder" and target.exists() and not target.is_dir():
            self._warn("同名文件已存在，请换一个位置。")
            return
        if output_type == "zip" and target.exists() and target.is_dir():
            self._warn("同名文件夹已存在，请换一个位置。")
            return

        self._options = SaveAsOptions(
            target=target,
            output_type=output_type,
            texture=self._current_preset(),
            clean_unused=self.clean_switch.isChecked(),
            keep_only_used_motions=self.motion_switch.isChecked(),
            include_audio=self.audio_switch.isChecked(),
            minify_json=self.minify_switch.isChecked(),
            open_after=self.open_switch.isChecked(),
        )
        super().accept()

    def options(self) -> SaveAsOptions | None:
        return self._options


class SaveAsProgressDialog(MessageBoxBase):
    cancel_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._done = False
        self._cancelling = False

        self.viewLayout.addWidget(SubtitleLabel("正在另存为", self))
        self.status_label = BodyLabel("准备中…", self)
        self.status_label.setWordWrap(True)
        self.viewLayout.addWidget(self.status_label)

        self.percent_label = CaptionLabel("0%", self)
        self.viewLayout.addWidget(self.percent_label)
        self.progress_bar = ProgressBar(self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.viewLayout.addWidget(self.progress_bar)

        self.yesButton.hide()
        self.cancelButton.setText("取消")
        self.widget.setFixedWidth(440)

    def set_progress(self, value: int, text: str) -> None:
        value = max(0, min(100, int(value)))
        self.progress_bar.setValue(value)
        self.percent_label.setText(f"{value}%")
        if text:
            self.status_label.setText(text)

    def mark_finished(self) -> None:
        self._done = True
        self.accept()

    def reject(self) -> None:
        if self._done:
            super().reject()
            return
        if self._cancelling:
            return
        self._cancelling = True
        self.cancelButton.setEnabled(False)
        self.status_label.setText("正在取消…")
        self.cancel_requested.emit()


def show_save_as_report(parent, report) -> None:
    lines = [
        f"输出：{report.output}",
        f"文件：{report.copied_files} 个，贴图 {report.texture_count} 张",
        f"体积：{format_size(report.source_bytes)} → {format_size(report.output_bytes)}",
    ]
    if report.removed_files:
        lines.append(f"未复制/清理：{len(report.removed_files)} 个文件")
    if report.removed_hit_areas:
        lines.append(f"移除失效 HitArea：{report.removed_hit_areas} 个")
    if report.removed_manifest_motions:
        lines.append(f"移除清单失效动作：{report.removed_manifest_motions} 个")
    if report.warnings:
        lines.append("")
        lines.extend(f"提示：{warning}" for warning in report.warnings[:5])
    MessageBox("另存为完成", "\n".join(lines), parent).exec()
