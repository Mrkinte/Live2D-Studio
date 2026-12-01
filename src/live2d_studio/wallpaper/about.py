"""About page and update dialogs for the wallpaper app."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QVBoxLayout
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    FluentIcon,
    MessageBox,
    MessageBoxBase,
    PushSettingCard,
    SettingCard,
    SettingCardGroup,
    SubtitleLabel,
)

from ..core.update import REPO, ReleaseInfo, is_newer
from ..runtime.update import UpdateChecker
from .settings_pages import SettingsPage

PROJECT_URL = f"https://github.com/{REPO}"


def _release_notes(text: str, limit: int = 700) -> str:
    notes = text.strip()
    if len(notes) > limit:
        notes = notes[:limit].rstrip() + "…"
    return notes


class UpdateAvailableDialog(MessageBoxBase):
    """展示 GitHub 最新 Release，并提供下载页面入口。"""

    def __init__(self, current: str, release: ReleaseInfo, parent=None) -> None:
        super().__init__(parent)
        self._page_url = release.page_url

        self.viewLayout.addWidget(SubtitleLabel("发现新版本", self))
        self.viewLayout.addWidget(BodyLabel(f"当前版本：v{current}", self))
        self.viewLayout.addWidget(BodyLabel(f"最新版本：{release.tag}", self))
        if release.published_at:
            self.viewLayout.addWidget(
                BodyLabel(f"发布时间：{release.published_at[:10]}", self)
            )

        notes = _release_notes(release.notes)
        if notes:
            notes_label = BodyLabel(notes, self)
            notes_label.setWordWrap(True)
            self.viewLayout.addWidget(notes_label)

        self.yesButton.setText("打开下载页面")
        self.cancelButton.setText("关闭")
        self.yesButton.clicked.connect(self._open_page)
        self.widget.setFixedWidth(560)

    def _open_page(self) -> None:
        QDesktopServices.openUrl(QUrl(self._page_url))


class AboutSettingsPage(SettingsPage):
    def __init__(self, host) -> None:
        super().__init__(host, "aboutPage")

        self._checker = UpdateChecker(self)
        self._checker.finished.connect(self._on_update_found)
        self._checker.failed.connect(self._on_update_failed)

        header = CardWidget(self)
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(20, 18, 20, 18)
        header_layout.setSpacing(8)
        header_layout.addWidget(SubtitleLabel("关于 Live2D Wallpaper", header))
        header_layout.addWidget(
            BodyLabel(
                "一款渲染 Live2D 模型的壁纸软件",
                header,
            )
        )
        self.add_group(header)

        info_group = SettingCardGroup("应用信息", self)
        info_group.addSettingCard(
            SettingCard(FluentIcon.INFO, "版本", host.version, info_group)
        )
        info_group.addSettingCard(
            SettingCard(FluentIcon.PEOPLE, "作者", "Mrkinte", info_group)
        )
        github_card = PushSettingCard(
            "打开", FluentIcon.GITHUB, "GitHub", PROJECT_URL, info_group
        )
        github_card.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(PROJECT_URL))
        )
        info_group.addSettingCard(github_card)
        info_group.addSettingCard(
            SettingCard(FluentIcon.CERTIFICATE, "许可", "MIT", info_group)
        )
        self.add_group(info_group)

        runtime_group = SettingCardGroup("运行环境", self)
        runtime_group.addSettingCard(
            SettingCard(
                FluentIcon.DEVELOPER_TOOLS,
                "Live2D Runtime",
                self._runtime_text(),
                runtime_group,
            )
        )
        self.add_group(runtime_group)

        update_group = SettingCardGroup("更新", self)
        self.update_card = PushSettingCard(
            "检查",
            FluentIcon.SYNC,
            "检查更新",
            f"当前版本 v{host.version}",
            update_group,
        )
        self.update_card.clicked.connect(self._check_updates)
        update_group.addSettingCard(self.update_card)
        self.add_group(update_group)

    @staticmethod
    def _runtime_text() -> str:
        try:
            import live2d
        except ImportError:
            return "live2d-py 未安装"
        version = getattr(live2d, "__version__", "?")
        sdk = getattr(live2d, "__csm_version__", "?")
        return f"live2d-py {version}（Cubism SDK {sdk}）"

    def _check_updates(self) -> None:
        if self._checker.busy:
            return
        self._set_checking(True)
        self._checker.check()

    def _set_checking(self, checking: bool) -> None:
        self.update_card.button.setEnabled(not checking)
        self.update_card.button.setText("检查中…" if checking else "检查")

    def _on_update_found(self, release: ReleaseInfo) -> None:
        self._set_checking(False)
        if is_newer(release.version, self._host.version):
            UpdateAvailableDialog(self._host.version, release, self).exec()
            return

        box = MessageBox(
            "检查更新",
            f"当前已是最新版本（v{self._host.version}）",
            self,
        )
        box.cancelButton.hide()
        box.yesButton.setText("知道了")
        box.exec()

    def _on_update_failed(self, detail: str) -> None:
        self._set_checking(False)
        box = MessageBox("检查更新失败", detail, self)
        box.cancelButton.hide()
        box.yesButton.setText("知道了")
        box.exec()
