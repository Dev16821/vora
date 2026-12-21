from PySide6 import QtCore

from desktop.bar import FloatingBar
from desktop.config import DesktopConfig
from desktop.panel import ConversationPanel, MessageBubble, TaskPanel


def _bar(tmp_path, qapp) -> FloatingBar:
    return FloatingBar(DesktopConfig(tmp_path / "desktop.json"))


def test_message_bubble_streaming(qapp):
    bubble = MessageBubble("assistant", "Hel")
    bubble.append("lo")
    assert bubble.text() == "Hello"
    bubble.set_meta("local_ai · chat")
    assert bubble.meta.text() == "local_ai · chat"
    assert bubble.meta.isHidden() is False
    bubble.set_error()
    assert bubble.property("error") == "true"


def test_panel_add_and_clear(qapp):
    panel = ConversationPanel()
    panel.add_message("user", "hi")
    panel.add_message("assistant", "hello")
    assert panel.messages.count() == 3  # 2 bubbles + stretch
    panel.clear()
    assert panel.messages.count() == 1
    assert panel.phase.text() == ""
    panel.deleteLater()


def test_history_list_and_selection(qapp):
    panel = ConversationPanel()
    selected = []
    panel.conversation_selected.connect(selected.append)
    panel.show_history([{"id": "conv-1", "title": "First"}])
    assert panel.history_list.count() == 1
    assert panel.history_list.isHidden() is False
    item = panel.history_list.item(0)
    panel._history_clicked(item)
    assert selected == ["conv-1"]
    assert panel.history_list.isHidden() is True
    panel.deleteLater()


def test_task_panel_states(qapp):
    task = TaskPanel()
    task.update_task(None)
    assert task.isHidden() is True

    task.update_task(
        {
            "task_id": "task-1",
            "title": "Open Notepad",
            "status": "awaiting_approval",
            "progress": 50,
            "steps": [
                {"description": "Launch Notepad", "status": "awaiting_approval"},
                {"description": "Verify window", "status": "pending"},
            ],
            "pending_approval": {"description": "Approve launch"},
        }
    )
    assert task.isHidden() is False
    assert task.progress.value() == 50
    assert task.approve_btn.isHidden() is False
    assert task.decline_btn.isHidden() is False
    assert task.cancel_btn.isHidden() is False
    assert "Launch Notepad" in task.steps.text()
    assert task.detail.text() == "Approve launch"

    approved = []
    task.approve_requested.connect(lambda task_id, ok: approved.append((task_id, ok)))
    task.approve_btn.click()
    assert approved == [("task-1", True)]

    task.update_task({"task_id": "task-2", "title": "Done", "status": "completed", "progress": 100, "steps": []})
    assert task.approve_btn.isHidden() is True
    assert task.cancel_btn.isHidden() is True
    task.deleteLater()


def test_bar_expand_collapse_and_escape(tmp_path, qapp):
    bar = _bar(tmp_path, qapp)
    bar.show_bar()
    assert bar.is_expanded() is False
    bar.expand()
    assert bar.is_expanded() is True
    bar.escape()
    assert bar.is_expanded() is False
    assert bar.isVisible() is True
    bar.escape()
    assert bar.isVisible() is False
    bar.deleteLater()


def test_stream_frame_wiring(tmp_path, qapp):
    from desktop.app import VoraDesktop

    desktop = VoraDesktop(qapp, DesktopConfig(tmp_path / "desktop.json"))
    panel = desktop.bar.panel
    desktop._pending = panel.add_message("assistant", "")

    desktop._on_frame({"event": "intent", "data": {"intent": "open_app", "confidence": 0.9}})
    assert "open_app" in panel.phase.text() and "90%" in panel.phase.text()

    desktop._on_frame({"event": "status", "data": {"stage": "executing", "steps": 2}})
    assert desktop.bar.state().value == "executing"

    desktop._on_frame({"event": "token", "data": {"text": "Hel"}})
    desktop._on_frame({"event": "token", "data": {"text": "lo"}})
    assert desktop._pending.text() == "Hello"

    task = {
        "task_id": "task-1",
        "title": "Open Notepad",
        "status": "awaiting_approval",
        "progress": 40,
        "steps": [],
        "pending_approval": {"description": "Approve launch"},
    }
    desktop._on_frame({"event": "task", "data": task})
    assert panel.task_panel.approve_btn.isHidden() is False

    desktop._on_frame(
        {
            "event": "done",
            "data": {
                "reply": "Hello",
                "conversation_id": "conv-9",
                "source": "local_ai",
                "intent": "chat",
                "confidence": 0.3,
                "task": None,
            },
        }
    )
    assert desktop._pending is None
    assert desktop._conversation_id == "conv-9"
    assert desktop.bar.state().value == "idle"
    desktop.bar.unregister_hotkey()
    desktop.bar.deleteLater()


def test_stream_failure_sets_error(tmp_path, qapp):
    from desktop.app import VoraDesktop

    desktop = VoraDesktop(qapp, DesktopConfig(tmp_path / "desktop.json"))
    desktop._pending = desktop.bar.panel.add_message("assistant", "")
    desktop._on_stream_failed("boom")
    assert desktop.bar.state().value == "error"
    assert desktop._pending is None
    assert "boom" in desktop.bar.panel.messages.itemAt(0).widget().text()
    desktop.bar.unregister_hotkey()
    desktop.bar.deleteLater()
