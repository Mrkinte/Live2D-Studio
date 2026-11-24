"""Speech bubble shown above the pet window."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QLabel, QWidget

MAX_WIDTH = 320
RADIUS = 12
MARGIN = 14
GAP = 8


class SpeechBubble(QWidget):
    """Frameless, click-through bubble that hides itself after a delay."""

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAutoFillBackground(False)

        self._label = QLabel(self)
        self._label.setWordWrap(True)
        self._label.setFont(QFont("Microsoft YaHei UI", 10))
        self._label.setStyleSheet("color: #20222a; background: transparent;")
        self._label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(QPen(QColor(0, 0, 0, 45), 1))
            painter.setBrush(QColor(255, 255, 255, 235))
            painter.drawRoundedRect(
                self.rect().adjusted(0, 0, -1, -1), RADIUS, RADIUS
            )
        finally:
            painter.end()

    def show_text(self, text: str, anchor: QRect, duration: float) -> None:
        text = text.strip()
        if not text:
            return
        self._timer.stop()
        self._label.setText(text)
        self._resize_to_text(text)
        self.anchor_to(anchor)
        self.show()
        self.raise_()
        self._timer.start(int(max(1.0, float(duration)) * 1000))

    def anchor_to(self, anchor: QRect) -> None:
        screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = anchor.center().x() - self.width() // 2
        y = anchor.top() - self.height() - GAP
        if y < area.top():
            y = anchor.bottom() + GAP
        x = max(area.left(), min(x, area.right() - self.width()))
        y = max(area.top(), min(y, area.bottom() - self.height()))
        self.move(x, y)

    def _resize_to_text(self, text: str) -> None:
        metrics = self._label.fontMetrics()
        natural = max(
            (metrics.horizontalAdvance(line) for line in text.splitlines()),
            default=0,
        )
        screen = QGuiApplication.primaryScreen()
        screen_width = screen.availableGeometry().width() if screen else MAX_WIDTH
        width = max(90, min(MAX_WIDTH, screen_width // 3, natural)) + MARGIN * 2

        label_width = width - MARGIN * 2
        self._label.setFixedWidth(label_width)
        height = self._label.heightForWidth(label_width)
        if height <= 0:
            height = self._label.sizeHint().height()
        self._label.setGeometry(MARGIN, MARGIN, label_width, height)
        self.resize(width, height + MARGIN * 2)
