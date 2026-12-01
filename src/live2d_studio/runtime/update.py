"""GitHub Release 检查：共享的 Qt 网络层。"""

from __future__ import annotations

import json

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .. import __version__
from ..core.update import (
    LATEST_RELEASE_API,
    ReleaseInfo,
    UpdateError,
    release_from_json,
)


class UpdateChecker(QObject):
    """异步获取最新 Release；同一时间只允许一个请求。"""

    finished = Signal(object)  # ReleaseInfo
    failed = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._manager = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None

    @property
    def busy(self) -> bool:
        return self._reply is not None

    def check(self) -> None:
        if self._reply is not None:
            return
        request = QNetworkRequest(QUrl(LATEST_RELEASE_API))
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setRawHeader(
            b"User-Agent", f"Live2D-Studio/{__version__}".encode()
        )
        request.setTransferTimeout(10000)

        reply = self._manager.get(request)
        self._reply = reply
        reply.finished.connect(lambda: self._finish(reply))

    def cancel(self) -> None:
        if self._reply is None:
            return
        reply, self._reply = self._reply, None
        reply.abort()
        reply.deleteLater()

    def _finish(self, reply: QNetworkReply) -> None:
        if reply is not self._reply:
            reply.deleteLater()
            return
        self._reply = None

        raw = bytes(reply.readAll())
        detail = reply.errorString()
        failed = reply.error() != QNetworkReply.NetworkError.NoError
        reply.deleteLater()

        try:
            payload = json.loads(raw.decode("utf-8")) if raw else None
        except (UnicodeDecodeError, ValueError):
            payload = None

        if failed:
            if isinstance(payload, dict) and payload.get("message"):
                detail = f"{payload['message']}（{detail}）"
            self.failed.emit(f"无法获取最新版本：{detail}")
            return

        try:
            release = release_from_json(payload)
        except UpdateError as exc:
            self.failed.emit(str(exc))
            return
        self.finished.emit(release)
