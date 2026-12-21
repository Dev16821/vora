"""Interactive CLI flow tests."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

from backend.app.db import Database
from backend.cli import VoraCLI


def _sequence_input(commands: list[str], prompts: list[str] | None = None):
    iterator = iter(commands)

    def read(prompt: str = "") -> str:
        if prompts is not None:
            prompts.append(prompt)
        return next(iterator)

    return read


def test_interactive_open_alias_list_close_and_exit(tmp_path: Path) -> None:
    db = Database(tmp_path / "cli.db")
    db.upsert_app(
        "Notepad",
        r"C:\Windows\System32\notepad.exe",
        aliases=["np", "text editor"],
        application_type="win32",
    )
    output = io.StringIO()
    prompts: list[str] = []
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(
            [
                "open np",
                "list applications",
                "show running applications",
                "close notepad",
                "y",
                "exit",
            ],
            prompts=prompts,
        ),
        output=output,
    )

    with (
        patch(
            "backend.cli.app_control.discover_installed_applications",
            return_value=[],
        ),
        patch(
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
        ),
        patch(
            "backend.cli.app_control.close_application",
            return_value={
                "ok": True,
                "verified": True,
                "verification_status": "process_exited",
                "pid": 1234,
            },
        ),
        patch(
            "backend.cli.app_control.list_running_apps",
            return_value=[
                {
                    "pid": 1234,
                    "name": "notepad.exe",
                    "window_title": "Untitled - Notepad",
                    "has_window": True,
                }
            ],
        ),
    ):
        assert cli.run() == 0

    text = output.getvalue()
    assert "VORA - Voice Operated Assistant" in text
    assert "Successfully launched Notepad." in text
    assert "1. Notepad" in text
    assert "Untitled - Notepad (PID 1234)" in text
    assert any("[y/N]" in prompt for prompt in prompts)
    assert "Notepad closed successfully." in text
    assert "Shutting down VORA." in text

    reopened = Database(tmp_path / "cli.db")
    activities = reopened.list_activities(limit=100)
    assert any(
        item["event_type"] == "CLI_APPLICATION_OPEN" and item["status"] == "success"
        for item in activities
    )
    assert any(
        item["event_type"] == "CLI_APPLICATION_CLOSE" and item["status"] == "success"
        for item in activities
    )
    reopened.close()


def test_close_declined_cancels_action(tmp_path: Path) -> None:
    db = Database(tmp_path / "cli-decline.db")
    db.upsert_app(
        "Notepad",
        r"C:\Windows\System32\notepad.exe",
        aliases=[],
        application_type="win32",
    )
    output = io.StringIO()
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(["close notepad", "n", "exit"]),
        output=output,
    )

    try:
        with patch("backend.cli.app_control.close_application") as close_application:
            assert cli.run() == 0
    finally:
        db.close()

    close_application.assert_not_called()
    text = output.getvalue()
    assert "Close cancelled." in text
    assert "Shutting down VORA." in text


def test_close_query_with_filler_words(tmp_path: Path) -> None:
    db = Database(tmp_path / "cli-filler.db")
    db.upsert_app("Brave", r"C:\Apps\brave.exe", aliases=[], application_type="win32")
    output = io.StringIO()
    prompts: list[str] = []
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(["close brave for me", "y", "exit"], prompts=prompts),
        output=output,
    )

    try:
        with patch(
            "backend.cli.app_control.close_application",
            return_value={
                "ok": True,
                "verified": True,
                "verification_status": "process_exited",
                "pid": 4321,
            },
        ):
            assert cli.run() == 0
    finally:
        db.close()

    assert "Brave closed successfully." in output.getvalue()
    assert any("app_name=Brave" in prompt for prompt in prompts)


def test_close_prompt_includes_action_details(tmp_path: Path) -> None:
    db = Database(tmp_path / "cli-prompt.db")
    db.upsert_app(
        "Notepad",
        r"C:\Windows\System32\notepad.exe",
        aliases=[],
        application_type="win32",
    )
    output = io.StringIO()
    prompts: list[str] = []
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(["close notepad", "y", "exit"], prompts=prompts),
        output=output,
    )

    try:
        with patch(
            "backend.cli.app_control.close_application",
            return_value={
                "ok": True,
                "verified": True,
                "verification_status": "process_exited",
                "pid": 1234,
            },
        ):
            assert cli.run() == 0
    finally:
        db.close()

    assert any(
        "close_app" in prompt and "app_name=Notepad" in prompt and "Approve? [y/N]" in prompt
        for prompt in prompts
    )


def test_unavailable_ambiguous_and_invalid_commands(tmp_path: Path) -> None:
    db = Database(tmp_path / "cli-errors.db")
    db.upsert_app("Alpha Editor", r"C:\Apps\alpha.exe", aliases=[], application_type="win32")
    db.upsert_app("Alpha Viewer", r"C:\Apps\viewer.exe", aliases=[], application_type="win32")
    output = io.StringIO()
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(
            ["open MissingApp", "open alpha", "open shell.exe", "not-a-command", "help", "quit"]
        ),
        output=output,
    )

    with (
        patch(
            "backend.cli.app_control.discover_installed_applications",
            return_value=[],
        ),
        patch("backend.cli.app_control.open_application") as open_application,
    ):
        assert cli.run() == 0

    open_application.assert_not_called()
    text = output.getvalue()
    assert "Application 'MissingApp' was not found." in text
    assert "Ambiguous application name 'alpha'" in text
    assert "Unknown command: 'not-a-command'." in text
    assert "Supported commands:" in text
    assert "Shutting down VORA." in text


def test_interactive_scrape_and_list_saved_scrapes(tmp_path: Path) -> None:
    db = Database(tmp_path / "cli-scrape.db")
    output = io.StringIO()
    cli = VoraCLI(
        db=db,
        input_fn=_sequence_input(
            ["scrape https://example.com", "list scrapes", "scrape", "exit"]
        ),
        output=output,
    )

    with (
        patch(
            "backend.cli.web_bridge.scrape_url",
            return_value={
                "ok": True,
                "url": "https://example.com",
                "title": "Example Domain",
                "summary": "Example summary.",
                "saved_path": r"C:\VORA\backend\web_scrapping\scraped_data.json",
            },
        ),
        patch(
            "backend.cli.web_bridge.get_saved_scrapes",
            return_value=[
                {"url": "https://example.com", "title": "Example Domain"}
            ],
        ),
    ):
        assert cli.run() == 0

    text = output.getvalue()
    assert "Scraped successfully: Example Domain" in text
    assert "Example summary." in text
    assert "1. Example Domain - https://example.com" in text
    assert "Usage: scrape <http:// or https:// URL>" in text
    assert "Shutting down VORA." in text

    reopened = Database(tmp_path / "cli-scrape.db")
    activities = reopened.list_activities(limit=20)
    assert any(
        item["event_type"] == "CLI_WEB_SCRAPE"
        and item["status"] == "success"
        for item in activities
    )
    reopened.close()
