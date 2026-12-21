"""Regression coverage for generic/default browser resolution."""

from __future__ import annotations

import sys
from typing import Any

import pytest

from backend.app.db import Database
from backend.cli import VoraCLI
from backend.engines import app_control


def _fake_default_browser() -> dict[str, Any]:
    return {
        "display_name": "Default Browser",
        "application_type": "win32",
        "launch_identifier": sys.executable,
        "is_shortcut": False,
        "discovery_source": "default_browser",
        "launch_method": "executable",
    }


def test_extract_executable() -> None:
    quoted = r'"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --single-argument %1'
    assert (
        app_control._extract_executable(quoted)
        == r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    )
    assert app_control._extract_executable(r"C:\Tools\chrome.exe --new-window") == r"C:\Tools\chrome.exe"
    assert app_control._extract_executable("") is None


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("browser", True),
        ("my browser", True),
        ("default browser", True),
        ("web browser", True),
        ("the internet browser", True),
        ("chrome", False),
        ("brave browser", False),
        ("browser_broker", False),
    ],
)
def test_normalize_generic_app_key(phrase: str, expected: bool) -> None:
    assert app_control.is_generic_browser_reference(phrase) is expected


def test_app_control_resolve_generic_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _fake_default_browser()
    monkeypatch.setattr("backend.engines.app_control.resolve_default_browser", lambda: fake)

    assert app_control.resolve_application("my browser") == fake

    monkeypatch.setitem(app_control.KNOWN_APP_ALIASES, "faketestapp", [sys.executable])
    resolved = app_control.resolve_application("faketestapp")
    assert resolved["display_name"] == "faketestapp"
    assert resolved["launch_identifier"] == sys.executable


def test_cli_resolve_generic_browser_precedes_substring_matching(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = Database(":memory:")
    try:
        cli = VoraCLI(db=db)
        monkeypatch.setattr("backend.cli.app_control.resolve_default_browser", _fake_default_browser)

        for query in ("my browser", "browser"):
            result = cli.resolve_application(query)
            assert result == ("Default Browser", None)
            combined = " ".join(str(part) for part in result if part)
            assert "browser_broker" not in combined
            assert "browserexport" not in combined
    finally:
        db.close()


class FakeProc:
    def __init__(self) -> None:
        self.info = {"pid": 4242, "name": "msedge.exe", "exe": r"C:\Edge\msedge.exe"}


def test_resolve_running_process_browser_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("backend.engines.app_control.psutil.process_iter", lambda *args, **kwargs: [FakeProc()])
    monkeypatch.setattr(
        "backend.engines.app_control.resolve_default_browser",
        lambda: {"display_name": "Default Browser", "launch_identifier": r"C:\Edge\msedge.exe"},
    )

    assert app_control._resolve_running_process("browser") == ("msedge.exe", 4242)
