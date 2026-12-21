"""Wave 3 tests: interaction engine and execution verifier."""

from __future__ import annotations

import os

import pytest

from backend.engines.computer_use import elements, interaction, verifier
from backend.engines.computer_use.schemas import ElementInfo, ElementQuery


@pytest.fixture()
def fake_active(monkeypatch):
    monkeypatch.setattr(
        interaction.desktop_vision,
        "active_window",
        lambda: {"ok": True, "title": "WhatsApp", "process_name": "WhatsApp.Root.exe", "pid": 123},
    )


def test_active_window_matches(fake_active):
    assert interaction.active_window_matches("whatsapp") is True
    assert interaction.active_window_matches("notepad") is False


def test_require_active_raises(monkeypatch):
    monkeypatch.setattr(
        interaction.desktop_vision, "active_window", lambda: {"ok": True, "title": "Explorer", "process_name": "explorer.exe"}
    )
    with pytest.raises(interaction.WindowNotReady):
        interaction.require_active("whatsapp")


def test_focus_missing_window_raises():
    with pytest.raises(interaction.WindowNotReady, match="not open"):
        interaction.focus_app("NoSuchApplication")


def test_click_element_refuses_when_not_active(monkeypatch):
    monkeypatch.setattr(interaction, "require_active", lambda app: (_ for _ in ()).throw(interaction.WindowNotReady("nope")))
    monkeypatch.setattr(interaction.input_control, "click", lambda **kwargs: pytest.fail("must not click"))
    with pytest.raises(interaction.WindowNotReady):
        interaction.click_element("whatsapp", ElementQuery(name="Search"))


def test_click_element_uses_element_center(monkeypatch, fake_active):
    monkeypatch.setattr(interaction, "require_active", lambda app: None)
    monkeypatch.setattr(
        elements,
        "find_elements",
        lambda *a, **k: [ElementInfo(name="Search", control_type="EditControl", x=100, y=50, width=40, height=20)],
    )
    clicked = {}
    monkeypatch.setattr(interaction.input_control, "click", lambda **kwargs: clicked.update(kwargs))
    element = interaction.click_element("whatsapp", ElementQuery(name="Search"))
    assert element.name == "Search"
    assert clicked == {"x": 120, "y": 60, "clicks": 1}


def test_click_element_ambiguous(monkeypatch, fake_active):
    monkeypatch.setattr(interaction, "require_active", lambda app: None)
    monkeypatch.setattr(
        elements,
        "find_elements",
        lambda *a, **k: [ElementInfo(name="A", width=1, height=1), ElementInfo(name="B", width=1, height=1)],
    )
    with pytest.raises(LookupError, match="Ambiguous"):
        interaction.click_element("whatsapp", ElementQuery(name="A"))


def test_type_and_keys_delegate(monkeypatch):
    calls = {}
    monkeypatch.setattr(interaction.input_control, "type_text", lambda text, interval=0.0: calls.update(typed=text) or {"ok": True})
    monkeypatch.setattr(interaction.input_control, "press_shortcut", lambda keys: calls.update(keys=keys) or {"ok": True})
    interaction.type_text("hello")
    interaction.press_keys(["ctrl", "a"])
    assert calls == {"typed": "hello", "keys": ["ctrl", "a"]}


def test_cancel_stops_before_action(monkeypatch):
    monkeypatch.setattr(interaction.input_control, "type_text", lambda *a, **k: pytest.fail("must not type"))
    with pytest.raises(interaction.OperationCancelled):
        interaction.type_text("hello", cancel=lambda: True)


def test_wait_for_element_times_out():
    started = __import__("time").monotonic()
    with pytest.raises(LookupError):
        interaction.wait_for_element("NoSuchApplication", ElementQuery(name="x"), timeout_ms=300)
    assert __import__("time").monotonic() - started < 3


def test_verify_window_active(monkeypatch):
    monkeypatch.setattr(interaction, "active_window_matches", lambda app: app == "whatsapp")
    assert verifier.verify_window_active("whatsapp")["ok"] is True
    assert verifier.verify_window_active("notepad")["ok"] is False


def test_verify_element_present(monkeypatch):
    monkeypatch.setattr(
        interaction,
        "wait_for_element",
        lambda *a, **k: ElementInfo(name="Search", control_type="EditControl", width=10, height=10),
    )
    result = verifier.verify_element_present("whatsapp", ElementQuery(name="Search"))
    assert result["ok"] is True
    assert result["element"]["name"] == "Search"


def test_verify_element_text(monkeypatch):
    class FakeControl:
        def GetValuePattern(self):
            class Pattern:
                Value = "hello world"
            return Pattern()

    monkeypatch.setattr(elements, "find_control", lambda *a, **k: FakeControl())
    good = verifier.verify_element_text("notepad", ElementQuery(control_type="Edit"), "hello", timeout_ms=300)
    assert good["ok"] is True
    bad = verifier.verify_element_text("notepad", ElementQuery(control_type="Edit"), "missing", timeout_ms=300)
    assert bad["ok"] is False
    assert bad["actual"] == "hello world"


def test_verify_text_visible(monkeypatch):
    monkeypatch.setattr(
        elements,
        "find_elements",
        lambda *a, **k: [ElementInfo(name="hi", control_type="TextControl", width=5, height=5)],
    )
    assert verifier.verify_text_visible("whatsapp", "hi", timeout_ms=300)["ok"] is True


def test_summarize():
    result = verifier.summarize(
        [{"ok": True, "check": "a"}, None, {"ok": False, "check": "b"}]
    )
    assert result["ok"] is False
    assert result["failed"] == ["b"]
    assert len(result["checks"]) == 2


@pytest.mark.skipif(
    os.environ.get("VORA_LIVE_DESKTOP_TESTS") != "1",
    reason="set VORA_LIVE_DESKTOP_TESTS=1 to drive a real scratch window",
)
def test_live_scratch_window_type_and_verify():
    import uuid

    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    window = QtWidgets.QWidget()
    title = f"VORA CU TEST {uuid.uuid4().hex[:8]}"
    window.setWindowTitle(title)
    layout = QtWidgets.QVBoxLayout(window)
    edit = QtWidgets.QLineEdit()
    edit.setPlaceholderText("scratch")
    layout.addWidget(edit)
    window.resize(360, 90)
    window.show()
    window.raise_()
    window.activateWindow()
    app.processEvents()
    try:
        interaction.focus_app(title)
        query = ElementQuery(control_type="Edit")
        interaction.click_element(title, query)
        app.processEvents()
        marker = "vora-cu-live"
        interaction.type_text(marker)
        app.processEvents()
        assert edit.text() == marker
        check = verifier.verify_element_text(title, query, marker, timeout_ms=3000)
        assert check["ok"], check
    finally:
        window.close()
        app.processEvents()
