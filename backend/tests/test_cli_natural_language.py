"""Natural-language CLI routing regression tests."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import pytest

from backend.app.db import Database
from backend.app.nlu import HybridNLU
from backend.app.security import SecurityManager
from backend.cli import VoraCLI


def _sequence_input(commands: list[str]):
    iterator = iter(commands)

    def read(prompt: str = "") -> str:
        return next(iterator)

    return read


@pytest.mark.parametrize(
    ("query", "expected_intent", "expected_app"),
    [
        ("can you open notepad for me?", "open_app", "notepad"),
        ("I need chrome.", "open_app", "chrome"),
        ("would you close brave", "close_app", "brave"),
        ("what can you do?", "capabilities", None),
        ("which applications are currently running?", "list_running_apps", None),
        ("what applications do I have installed?", "list_apps", None),
    ],
)
def test_nlu_conversational_rules(query: str, expected_intent: str, expected_app: str | None) -> None:
    plan = HybridNLU(SecurityManager()).parse(query, use_ai_fallback=False)
    assert plan.intent == expected_intent
    if expected_app is not None:
        assert plan.steps[0].params["app_name"] == expected_app


def test_nlu_i_need_does_not_swallow_other_intents() -> None:
    nlu = HybridNLU(SecurityManager())
    assert nlu.parse("I need to delete a file", use_ai_fallback=False).intent == "chat"
    assert nlu.parse("I need help with math", use_ai_fallback=False).intent == "chat"


def test_cli_capability_and_list_queries(tmp_path: Path) -> None:
    db = Database(tmp_path / "nl.db")
    db.upsert_app("Notepad", r"C:\Windows\System32\notepad.exe", aliases=[], application_type="win32")
    output = io.StringIO()
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(
            [
                "what can you do?",
                "which applications are currently running?",
                "what applications do I have installed?",
                "exit",
            ]
        ),
        output=output,
    )
    try:
        with (
            patch("backend.cli.app_control.list_running_apps", return_value=[]),
            patch("backend.cli.app_control.discover_installed_applications", return_value=[]),
        ):
            assert cli.run() == 0
    finally:
        db.close()

    text = output.getvalue()
    assert "VORA can open and close applications" in text
    assert "No visible running applications found." in text
    assert "1. Notepad" in text
    assert "Unknown command" not in text


def test_cli_conversational_open(tmp_path: Path) -> None:
    db = Database(tmp_path / "nl-open.db")
    db.upsert_app("Notepad", r"C:\Windows\System32\notepad.exe", aliases=[], application_type="win32")
    output = io.StringIO()
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(["can you open notepad for me?", "exit"]),
        output=output,
    )
    try:
        with patch(
            "backend.cli.app_control.open_application",
            return_value={
                "ok": True,
                "verified": True,
                "verification_detail": "new_process",
                "display_name": "Notepad",
                "method": "popen",
                "pid": 1234,
                "process_name": "notepad.exe",
            },
        ) as open_application:
            assert cli.run() == 0
    finally:
        db.close()

    open_application.assert_called_once()
    assert "Successfully launched Notepad." in output.getvalue()


def test_cli_general_question_routes_to_ollama(tmp_path: Path) -> None:
    db = Database(tmp_path / "nl-chat.db")
    output = io.StringIO()
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(["explain how neural networks work.", "exit"]),
        output=output,
    )
    try:
        with (
            patch(
                "backend.cli.OllamaAdapter.generate",
                return_value={"ok": True, "text": "Neural networks learn patterns from data."},
            ),
            patch("backend.cli.app_control.open_application") as open_application,
        ):
            assert cli.run() == 0
    finally:
        db.close()

    assert "Neural networks learn patterns from data." in output.getvalue()
    open_application.assert_not_called()


def test_cli_explicit_commands_take_precedence(tmp_path: Path) -> None:
    db = Database(tmp_path / "nl-precedence.db")
    output = io.StringIO()
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(["show running applications", "exit"]),
        output=output,
    )
    try:
        with (
            patch(
                "backend.cli.app_control.list_running_apps",
                return_value=[
                    {
                        "pid": 99,
                        "name": "notepad.exe",
                        "window_title": "Notes",
                        "has_window": True,
                    }
                ],
            ),
            patch("backend.cli.app_control.open_application") as open_application,
        ):
            assert cli.run() == 0
    finally:
        db.close()

    assert "Notes (PID 99)" in output.getvalue()
    open_application.assert_not_called()


def test_cli_unknown_single_token_still_unknown(tmp_path: Path) -> None:
    db = Database(tmp_path / "nl-unknown.db")
    output = io.StringIO()
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(["not-a-command", "exit"]),
        output=output,
    )
    try:
        assert cli.run() == 0
    finally:
        db.close()

    assert "Unknown command: 'not-a-command'." in output.getvalue()
