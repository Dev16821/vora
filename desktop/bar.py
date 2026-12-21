"""Frameless always-on-top floating command bar."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6 import QtCore, QtGui, QtWidgets

from . import hotkey
from .config import DesktopConfig
from .panel import ConversationPanel
from .state import BarState, BarStateMachine
from .theme import STATUS_COLORS, bar_stylesheet, palette

MAX_REPLY_CHARS = 480


class _Logo(QtWidgets.QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self._accent = QtGui.QColor("#8B7CFF")
        self._dot = QtGui.QColor("#55D6BE")

    def set_colors(self, accent: str, dot: str) -> None:
        self._accent = QtGui.QColor(accent)
        self._dot = QtGui.QColor(dot)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        pen = QtGui.QPen(self._accent, 2.2)
        pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawLine(QtCore.QPointF(2, 3), QtCore.QPointF(9, 15))
        painter.drawLine(QtCore.QPointF(9, 15), QtCore.QPointF(16, 3))
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(self._dot)
        painter.drawEllipse(QtCore.QPointF(9, 15), 1.7, 1.7)


class _Dot(QtWidgets.QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(8, 8)
        self._color = QtGui.QColor("#5C6272")

    def set_color(self, color: str) -> None:
        self._color = QtGui.QColor(color)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(0, 0, 8, 8)


class FloatingBar(QtWidgets.QWidget):
    """Compact pill that expands with an inline reply while the panel is built."""

    submitted = QtCore.Signal(str)
    quit_requested = QtCore.Signal()

    def __init__(
        self,
        config: DesktopConfig,
        on_hotkey: Optional[Callable[[], None]] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self._on_hotkey = on_hotkey
        self._machine = BarStateMachine()
        self._machine.on_change(self._on_state_change)
        self._drag_offset: Optional[QtCore.QPoint] = None
        self._hotkey_registered = False
        self._hwnd = 0

        self.setWindowFlags(
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.Tool
        )
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("VORA")
        self.setFixedWidth(470)
        self._build()
        self.apply_theme(str(config.get("theme", "dark")))

        escape = QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key.Key_Escape), self)
        escape.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        escape.activated.connect(self.escape)
        self.input.installEventFilter(self)

    # -- construction ------------------------------------------------
    def _build(self) -> None:
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.shell = QtWidgets.QFrame()
        self.shell.setObjectName("shell")
        outer.addWidget(self.shell)

        shadow = QtWidgets.QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(34)
        shadow.setOffset(0, 10)
        shadow.setColor(QtGui.QColor(0, 0, 0, 130))
        self.shell.setGraphicsEffect(shadow)

        column = QtWidgets.QVBoxLayout(self.shell)
        column.setContentsMargins(13, 9, 13, 9)
        column.setSpacing(8)

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(8)
        self.logo = _Logo()
        row.addWidget(self.logo)

        self.input = QtWidgets.QLineEdit()
        self.input.setObjectName("prompt")
        self.input.setPlaceholderText("Ask VORA anything, or tell it what to do…")
        self.input.returnPressed.connect(self._submit)
        row.addWidget(self.input, 1)

        self.dot = _Dot()
        row.addWidget(self.dot)
        self.hint = QtWidgets.QLabel("Ctrl+Space")
        self.hint.setObjectName("hint")
        row.addWidget(self.hint)

        self.quit_btn = QtWidgets.QPushButton("×")
        self.quit_btn.setObjectName("quitButton")
        self.quit_btn.setToolTip("Quit VORA")
        self.quit_btn.setFixedSize(20, 20)
        self.quit_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.quit_btn.clicked.connect(self.quit_requested.emit)
        row.addWidget(self.quit_btn)
        column.addLayout(row)

        self.reply = QtWidgets.QLabel()
        self.reply.setObjectName("reply")
        self.reply.setWordWrap(True)
        self.reply.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.reply.hide()
        column.addWidget(self.reply)

        self.panel = ConversationPanel()
        self.panel.hide()
        column.addWidget(self.panel)

        self._fade = QtCore.QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(140)
        self._fade.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)

    # -- theme -------------------------------------------------------
    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        colors = palette(theme)
        self.setStyleSheet(bar_stylesheet(theme))
        self.logo.set_colors(colors["accent"], colors["ok"])
        self._on_state_change(self._machine.state)

    # -- state -------------------------------------------------------
    def state(self) -> BarState:
        return self._machine.state

    def set_state(self, state: BarState) -> None:
        if self._machine.can_transition(state):
            self._machine.transition(state)
        else:
            self._machine.reset()
            self._machine.transition(state)

    def _on_state_change(self, state: BarState) -> None:
        colors = palette(self._theme)
        self.dot.set_color(colors[STATUS_COLORS[state.value]])
        self.input.setEnabled(state not in (BarState.THINKING, BarState.EXECUTING))

    # -- reply -------------------------------------------------------
    def set_reply(self, text: str, error: bool = False) -> None:
        shown = text if len(text) <= MAX_REPLY_CHARS else text[:MAX_REPLY_CHARS].rstrip() + "…"
        self.reply.setObjectName("error" if error else "reply")
        self.reply.style().unpolish(self.reply)
        self.reply.style().polish(self.reply)
        self.reply.setText(shown)
        self.reply.show()
        self.adjustSize()

    def clear_reply(self) -> None:
        self.reply.hide()
        self.adjustSize()

    # -- input -------------------------------------------------------
    def _submit(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        self.input.clear()
        self.clear_reply()
        self.expand()
        self.submitted.emit(text)

    def submit_text(self, text: str) -> None:
        """Fill the prompt and submit it (used by diagnostics and tests)."""
        self.input.setText(text)
        self._submit()

    # -- expand / collapse ------------------------------------------
    def expand(self) -> None:
        if self.panel.isHidden():
            self.panel.show()
            self.adjustSize()

    def collapse(self) -> None:
        if not self.panel.isHidden():
            self.panel.hide()
            self.adjustSize()

    def is_expanded(self) -> bool:
        return not self.panel.isHidden()

    def escape(self) -> None:
        if self.is_expanded():
            self.collapse()
        else:
            self.hide_bar()

    # -- window behavior ---------------------------------------------
    def show_bar(self) -> None:
        self._restore_position()
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        self._fade.stop()
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()

    def hide_bar(self) -> None:
        self.hide()

    def toggle(self) -> None:
        if self.isVisible():
            self.hide_bar()
        else:
            self.show_bar()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        event.ignore()
        self.hide_bar()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt API
        if (
            obj is self.input
            and event.type() == QtCore.QEvent.Type.KeyPress
            and event.key() == QtCore.Qt.Key.Key_Escape
        ):
            self.escape()
            return True
        return super().eventFilter(obj, event)

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().focusInEvent(event)
        self._set_focused(True)

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().focusOutEvent(event)
        self._set_focused(False)

    def _set_focused(self, focused: bool) -> None:
        self.shell.setProperty("focused", "true" if focused else "false")
        self.shell.style().unpolish(self.shell)
        self.shell.style().polish(self.shell)

    def _restore_position(self) -> None:
        screen = QtGui.QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        x, y = self.config.get("bar_x"), self.config.get("bar_y")
        if isinstance(x, int) and isinstance(y, int) and available.contains(
            QtCore.QRect(x, y, self.width(), self.height())
        ):
            self.move(x, y)
        else:
            self.move(available.center().x() - self.width() // 2, available.top() + 48)

    def _save_position(self) -> None:
        self.config.update(bar_x=self.x(), bar_y=self.y())

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._drag_offset is not None and event.buttons() & QtCore.Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._drag_offset is not None:
            self._drag_offset = None
            self._save_position()
            event.accept()

    # -- global hotkey -----------------------------------------------
    def register_hotkey(self) -> bool:
        self._hwnd = int(self.winId())
        self._hotkey_registered = hotkey.register(self._hwnd)
        return self._hotkey_registered

    def unregister_hotkey(self) -> None:
        if self._hotkey_registered:
            hotkey.unregister(self._hwnd)
            self._hotkey_registered = False

    def nativeEvent(self, event_type, message):  # noqa: N802 - Qt API
        try:
            raw = bytes(event_type)
        except TypeError:
            raw = b""
        if b"windows" in raw and hotkey.is_hotkey_message(int(message)):
            if self._on_hotkey is not None:
                self._on_hotkey()
            else:
                self.toggle()
            return True, 0
        return super().nativeEvent(event_type, message)
