"""Markdown rendering for release notes."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QTextBrowser


class MarkdownBrowser(QTextBrowser):
    """Render Markdown release notes and open external links in the browser."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.anchorClicked.connect(self._open_external)
        self.setStyleSheet(
            "QTextBrowser { background: transparent; border: none; "
            "color: palette(text); }"
        )

    def set_markdown_text(self, text: str) -> None:
        raw = (text or "").strip()
        if not raw:
            self.setPlainText("")
            return
        try:
            self.setMarkdown(raw)
        except Exception:
            self.setPlainText(raw)
            return
        if self.document().isEmpty():
            self.setPlainText(raw)

    def _open_external(self, url: QUrl) -> None:
        if url.scheme().lower() in ("http", "https"):
            QDesktopServices.openUrl(url)
