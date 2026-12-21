"""Expandable conversation panel: messages, history, task progress, approvals."""

from __future__ import annotations

from typing import Any

from PySide6 import QtCore, QtWidgets


class MessageBubble(QtWidgets.QFrame):
    """One chat message; streaming appends to the same bubble."""

    def __init__(self, role: str, text: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("bubble")
        self.setProperty("role", role)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(3)
        self.body = QtWidgets.QLabel(text)
        self.body.setObjectName("bubbleText")
        self.body.setWordWrap(True)
        self.body.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.body)
        self.meta = QtWidgets.QLabel("")
        self.meta.setObjectName("bubbleMeta")
        self.meta.hide()
        layout.addWidget(self.meta)

    def append(self, chunk: str) -> None:
        self.body.setText(self.body.text() + chunk)

    def set_text(self, text: str) -> None:
        self.body.setText(text)

    def text(self) -> str:
        return self.body.text()

    def set_meta(self, meta: str) -> None:
        self.meta.setText(meta)
        self.meta.setVisible(bool(meta))

    def set_error(self, error: bool = True) -> None:
        self.setProperty("error", "true" if error else "false")
        self.style().unpolish(self)
        self.style().polish(self)


class TaskPanel(QtWidgets.QFrame):
    """Live progress for the current multi-step task."""

    approve_requested = QtCore.Signal(str, bool)
    cancel_requested = QtCore.Signal(str)
    pause_requested = QtCore.Signal()
    resume_requested = QtCore.Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("taskPanel")
        self._task: dict[str, Any] = {}
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(5)

        header = QtWidgets.QHBoxLayout()
        self.title = QtWidgets.QLabel("Task")
        self.title.setObjectName("bubbleText")
        header.addWidget(self.title, 1)
        self.badge = QtWidgets.QLabel("")
        self.badge.setObjectName("bubbleMeta")
        header.addWidget(self.badge)
        layout.addLayout(header)

        self.progress = QtWidgets.QProgressBar()
        self.progress.setObjectName("taskProgress")
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        layout.addWidget(self.progress)

        self.steps = QtWidgets.QLabel("")
        self.steps.setObjectName("bubbleMeta")
        self.steps.setWordWrap(True)
        layout.addWidget(self.steps)

        self.detail = QtWidgets.QLabel("")
        self.detail.setObjectName("bubbleMeta")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)

        buttons = QtWidgets.QHBoxLayout()
        buttons.setSpacing(6)
        self.approve_btn = self._button("Approve", "mini")
        self.decline_btn = self._button("Decline", "mini")
        self.pause_btn = self._button("Pause", "mini")
        self.resume_btn = self._button("Resume", "mini")
        self.cancel_btn = self._button("Cancel", "dangerMini")
        for widget in (
            self.approve_btn,
            self.decline_btn,
            self.pause_btn,
            self.resume_btn,
            self.cancel_btn,
        ):
            buttons.addWidget(widget)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.approve_btn.clicked.connect(lambda: self.approve_requested.emit(self.task_id(), True))
        self.decline_btn.clicked.connect(lambda: self.approve_requested.emit(self.task_id(), False))
        self.pause_btn.clicked.connect(self.pause_requested.emit)
        self.resume_btn.clicked.connect(self.resume_requested.emit)
        self.cancel_btn.clicked.connect(lambda: self.cancel_requested.emit(self.task_id()))
        self.hide()

    @staticmethod
    def _button(label: str, kind: str) -> QtWidgets.QPushButton:
        button = QtWidgets.QPushButton(label)
        button.setObjectName(kind)
        button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        return button

    def task_id(self) -> str:
        return str(self._task.get("task_id") or "")

    def update_task(self, task: dict[str, Any] | None) -> None:
        self._task = task or {}
        if not self._task:
            self.hide()
            return
        self.show()
        self.title.setText(str(self._task.get("title") or "Task"))
        status = str(self._task.get("status") or "")
        self.badge.setText(status)
        self.progress.setValue(int(self._task.get("progress") or 0))

        steps = self._task.get("steps") or []
        marks = {
            "done": "✓",
            "failed": "✗",
            "cancelled": "–",
            "running": "▶",
            "awaiting_approval": "!",
        }
        lines = []
        for index, step in enumerate(steps[:6], 1):
            mark = marks.get(str(step.get("status")), "·")
            lines.append(f"{mark} {index}. {step.get('description') or step.get('action_id')}")
        if len(steps) > 6:
            lines.append(f"… {len(steps) - 6} more")
        self.steps.setText("\n".join(lines))
        self.steps.setVisible(bool(lines))

        pending = self._task.get("pending_approval")
        detail = str((pending or {}).get("description") or self._task.get("error") or "")
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))

        active = status in ("queued", "running", "awaiting_approval")
        self.approve_btn.setVisible(bool(pending))
        self.decline_btn.setVisible(bool(pending))
        self.pause_btn.setVisible(status == "running")
        self.resume_btn.setVisible(status == "running")
        self.cancel_btn.setVisible(active)


class ConversationPanel(QtWidgets.QWidget):
    """Message list plus history, task controls and bar actions."""

    history_requested = QtCore.Signal()
    new_conversation_requested = QtCore.Signal()
    conversation_selected = QtCore.Signal(str)
    emergency_requested = QtCore.Signal()
    mic_requested = QtCore.Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("conversationPanel")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        header = QtWidgets.QHBoxLayout()
        header.setSpacing(6)
        self.title = QtWidgets.QLabel("Conversation")
        self.title.setObjectName("bubbleMeta")
        header.addWidget(self.title, 1)
        self.history_btn = self._tool("History", "View past conversations")
        self.new_btn = self._tool("New", "Start a new conversation")
        self.mic_btn = self._tool("Mic", "Voice input (5 s)")
        self.stop_btn = self._tool("Stop", "Emergency stop")
        for button in (self.history_btn, self.new_btn, self.mic_btn, self.stop_btn):
            header.addWidget(button)
        layout.addLayout(header)

        self.history_list = QtWidgets.QListWidget()
        self.history_list.setObjectName("history")
        self.history_list.setFixedHeight(112)
        self.history_list.hide()
        self.history_list.itemClicked.connect(self._history_clicked)
        layout.addWidget(self.history_list)

        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setObjectName("conversation")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setMinimumHeight(120)
        self.scroll.setMaximumHeight(300)
        inner = QtWidgets.QWidget()
        inner.setObjectName("conversationInner")
        self.messages = QtWidgets.QVBoxLayout(inner)
        self.messages.setContentsMargins(0, 0, 4, 0)
        self.messages.setSpacing(6)
        self.messages.addStretch(1)
        self.scroll.setWidget(inner)
        layout.addWidget(self.scroll)

        self.task_panel = TaskPanel()
        layout.addWidget(self.task_panel)

        self.phase = QtWidgets.QLabel("")
        self.phase.setObjectName("phase")
        layout.addWidget(self.phase)

        self.history_btn.clicked.connect(self.history_requested.emit)
        self.new_btn.clicked.connect(self.new_conversation_requested.emit)
        self.mic_btn.clicked.connect(self.mic_requested.emit)
        self.stop_btn.clicked.connect(self.emergency_requested.emit)

    @staticmethod
    def _tool(label: str, tip: str) -> QtWidgets.QPushButton:
        button = QtWidgets.QPushButton(label)
        button.setObjectName("mini")
        button.setToolTip(tip)
        button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        return button

    # -- messages ---------------------------------------------------
    def add_message(self, role: str, text: str, meta: str = "") -> MessageBubble:
        bubble = MessageBubble(role, text)
        if meta:
            bubble.set_meta(meta)
        self.messages.insertWidget(self.messages.count() - 1, bubble)
        QtCore.QTimer.singleShot(0, self.scroll_to_bottom)
        return bubble

    def scroll_to_bottom(self) -> None:
        scrollbar = self.scroll.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def clear(self) -> None:
        while self.messages.count() > 1:
            item = self.messages.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.task_panel.update_task(None)
        self.phase.setText("")
        self.title.setText("Conversation")

    def load_conversation(self, conversation: dict[str, Any], messages: list[dict[str, Any]]) -> None:
        self.clear()
        self.title.setText(str(conversation.get("title") or "Conversation"))
        for message in messages:
            role = "user" if message.get("role") == "user" else "assistant"
            meta_parts = [str(message.get("intent") or ""), str(message.get("created_at") or "")[:16].replace("T", " ")]
            self.add_message(role, str(message.get("content") or ""), " · ".join(p for p in meta_parts if p))

    # -- history ----------------------------------------------------
    def show_history(self, conversations: list[dict[str, Any]]) -> None:
        self.history_list.clear()
        for conversation in conversations:
            item = QtWidgets.QListWidgetItem(str(conversation.get("title") or "Untitled"))
            item.setData(QtCore.Qt.ItemDataRole.UserRole, conversation.get("id"))
            self.history_list.addItem(item)
        self.history_list.setVisible(self.history_list.count() > 0)
        if not self.history_list.count():
            self.phase.setText("No saved conversations yet.")

    def _history_clicked(self, item: QtWidgets.QListWidgetItem) -> None:
        conversation_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if conversation_id:
            self.history_list.hide()
            self.conversation_selected.emit(str(conversation_id))

    # -- status -----------------------------------------------------
    def set_phase(self, text: str) -> None:
        self.phase.setText(text)

    def set_title(self, text: str) -> None:
        self.title.setText(text)
