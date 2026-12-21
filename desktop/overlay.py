"""Optional click-through desktop overlay.

Draws contextual notifications, screenshot previews and highlight/annotation
rectangles on top of the desktop without taking mouse or keyboard input.
"""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass

from PySide6 import QtCore, QtGui, QtWidgets

from .theme import palette


@dataclass
class Annotation:
    """A rectangle or label drawn on the overlay (screen coordinates)."""

    x: int
    y: int
    width: int
    height: int
    text: str = ""
    color: str = "#8B7CFF"
    kind: str = "rect"


@dataclass
class _Timed:
    expires: float
    payload: object


class OverlayWindow(QtWidgets.QWidget):
    """Full-screen translucent layer; disabled by default."""

    def __init__(self, theme: str = "dark", parent=None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.Tool
            | QtCore.Qt.WindowType.WindowTransparentForInput
            | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("VORA Overlay")

        self._theme = theme
        self._enabled = False
        self._notifications: list[_Timed] = []
        self._screenshot: _Timed | None = None
        self._highlights: _Timed | None = None

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._tick)

    # -- lifecycle ---------------------------------------------------
    @property
    def enabled(self) -> bool:
        return self._enabled

    def enable(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if self._enabled:
            self._fit_screen()
            self.show()
            self.raise_()
            self.update()
        else:
            self._timer.stop()
            self.clear()
            self.hide()

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def _fit_screen(self) -> None:
        screen = QtGui.QGuiApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())

    # -- content -----------------------------------------------------
    def notify(self, title: str, body: str = "", seconds: float = 6.0) -> None:
        if not self._enabled:
            return
        self._notifications.append(
            _Timed(time.monotonic() + max(1.0, seconds), (title, body))
        )
        self._timer.start()
        self.update()

    def show_screenshot(self, image_base64: str, seconds: float = 10.0) -> None:
        if not self._enabled or not image_base64:
            return
        try:
            raw = base64.b64decode(image_base64)
        except (ValueError, TypeError):
            return
        pixmap = QtGui.QPixmap()
        if not pixmap.loadFromData(raw, "PNG"):
            return
        self._screenshot = _Timed(time.monotonic() + max(1.0, seconds), pixmap)
        self._timer.start()
        self.update()

    def highlight(self, annotations: list[Annotation], seconds: float = 10.0) -> None:
        if not self._enabled or not annotations:
            return
        self._highlights = _Timed(time.monotonic() + max(1.0, seconds), list(annotations))
        self._timer.start()
        self.update()

    def annotate(self, annotation: Annotation, seconds: float = 10.0) -> None:
        self.highlight([annotation], seconds)

    def clear(self) -> None:
        self._notifications.clear()
        self._screenshot = None
        self._highlights = None
        self.update()

    def _tick(self) -> None:
        now = time.monotonic()
        self._notifications = [item for item in self._notifications if item.expires > now]
        if self._screenshot is not None and self._screenshot.expires <= now:
            self._screenshot = None
        if self._highlights is not None and self._highlights.expires <= now:
            self._highlights = None
        if not self._notifications and self._screenshot is None and self._highlights is None:
            self._timer.stop()
        self.update()

    # -- painting ----------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        if not self._enabled:
            return
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        colors = palette(self._theme)
        self._paint_notifications(painter, colors)
        self._paint_screenshot(painter, colors)
        self._paint_highlights(painter, colors)

    def _paint_notifications(self, painter: QtGui.QPainter, colors: dict[str, str]) -> None:
        if not self._notifications:
            return
        width = 330
        x = self.width() - width - 18
        y = 18
        for item in self._notifications[-4:]:
            title, body = item.payload  # type: ignore[misc]
            metrics = QtGui.QFontMetrics(painter.font())
            body_rect = metrics.boundingRect(
                QtCore.QRect(0, 0, width - 24, 1000),
                int(QtCore.Qt.TextFlag.TextWordWrap),
                body,
            )
            height = 34 + max(metrics.height(), body_rect.height()) + 8
            rect = QtCore.QRect(x, y, width, height)
            painter.setPen(QtGui.QPen(QtGui.QColor(colors["border"]), 1))
            painter.setBrush(QtGui.QColor(colors["bg"]))
            painter.drawRoundedRect(rect, 10, 10)
            painter.setPen(QtGui.QColor(colors["text"]))
            title_font = painter.font()
            title_font.setBold(True)
            painter.setFont(title_font)
            painter.drawText(rect.adjusted(12, 8, -12, 0), QtCore.Qt.AlignmentFlag.AlignTop, title)
            title_font.setBold(False)
            painter.setFont(title_font)
            painter.setPen(QtGui.QColor(colors["muted"]))
            painter.drawText(
                rect.adjusted(12, 26, -12, -6),
                int(QtCore.Qt.TextFlag.TextWordWrap) | int(QtCore.Qt.AlignmentFlag.AlignTop),
                body,
            )
            y += height + 8

    def _paint_screenshot(self, painter: QtGui.QPainter, colors: dict[str, str]) -> None:
        if self._screenshot is None:
            return
        pixmap: QtGui.QPixmap = self._screenshot.payload  # type: ignore[assignment]
        max_width, max_height = 520, 300
        scaled = pixmap.scaled(
            max_width,
            max_height,
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )
        x = self.width() - scaled.width() - 18
        y = self.height() - scaled.height() - 18
        frame = QtCore.QRect(x - 6, y - 26, scaled.width() + 12, scaled.height() + 32)
        painter.setPen(QtGui.QPen(QtGui.QColor(colors["border"]), 1))
        painter.setBrush(QtGui.QColor(colors["bg"]))
        painter.drawRoundedRect(frame, 10, 10)
        painter.setPen(QtGui.QColor(colors["muted"]))
        painter.drawText(frame.adjusted(10, 4, -10, 0), QtCore.Qt.AlignmentFlag.AlignTop, "Screen preview")
        painter.drawPixmap(x, y, scaled)

    def _paint_highlights(self, painter: QtGui.QPainter, colors: dict[str, str]) -> None:
        if self._highlights is None:
            return
        for annotation in self._highlights.payload:  # type: ignore[union-attr]
            color = QtGui.QColor(annotation.color)
            pen = QtGui.QPen(color, 2)
            painter.setPen(pen)
            fill = QtGui.QColor(color)
            fill.setAlpha(28)
            painter.setBrush(fill)
            rect = QtCore.QRect(annotation.x, annotation.y, annotation.width, annotation.height)
            painter.drawRoundedRect(rect, 6, 6)
            if annotation.text:
                metrics = QtGui.QFontMetrics(painter.font())
                label = metrics.elidedText(annotation.text, QtCore.Qt.TextElideMode.ElideRight, max(80, rect.width()))
                label_rect = QtCore.QRect(rect.x(), rect.y() - 20, max(80, min(rect.width(), metrics.horizontalAdvance(label) + 12)), 18)
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawRoundedRect(label_rect, 4, 4)
                painter.setPen(QtGui.QColor("#0B0D12"))
                painter.drawText(label_rect, QtCore.Qt.AlignmentFlag.AlignCenter, label)
