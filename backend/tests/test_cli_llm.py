"""Tests for local Ollama integration exposed through the VORA CLI."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

from backend.app.db import Database
from backend.cli import VoraCLI


def test_interactive_llm_status_model_selection_and_question(tmp_path: Path) -> None:
    db = Database(tmp_path / "llm.db")
    output = io.StringIO()
    commands = iter(
        [
            "llm status",
            "llm model qwen3-vl:2b-instruct",
            "ask Explain SQLite briefly",
            "exit",
        ]
    )
    cli = VoraCLI(db=db, input_fn=lambda _: next(commands), output=output)

    with (
        patch(
            "backend.cli.OllamaAdapter.status",
            return_value={
                "available": True,
                "model": "qwen3-vl:2b-instruct",
                "configured_model": "qwen3-vl:2b-instruct",
                "models": ["qwen3-vl:2b-instruct"],
                "error": None,
            },
        ),
        patch(
            "backend.cli.OllamaAdapter.set_model",
            return_value={"ok": True, "model": "qwen3-vl:2b-instruct", "error": None},
        ),
        patch(
            "backend.cli.OllamaAdapter.generate",
            return_value={
                "ok": True,
                "text": "SQLite is a local embedded database.",
                "model": "qwen3-vl:2b-instruct",
                "error": None,
            },
        ),
    ):
        assert cli.run() == 0

    text = output.getvalue()
    assert "VORA model: qwen3-vl:2b-instruct" in text
    assert "VORA model set to qwen3-vl:2b-instruct." in text
    assert "SQLite is a local embedded database." in text

    reopened = Database(tmp_path / "llm.db")
    settings = reopened.get_settings()
    assert settings.local_ai_model == "qwen3-vl:2b-instruct"
    activities = reopened.list_activities(limit=20)
    assert any(
        item["event_type"] == "CLI_LLM_RESPONSE" and item["status"] == "success"
        for item in activities
    )
    reopened.close()
