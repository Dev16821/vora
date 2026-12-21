"""Wave 1 tests: schemas and desktop perception."""

from __future__ import annotations

import pytest

from backend.engines.computer_use import perception
from backend.engines.computer_use.schemas import (
    ALLOWED_APPS,
    ComputerPlan,
    ElementQuery,
    PlanStep,
    StepKind,
)


def test_screen_info_reports_real_geometry():
    info = perception.screen_info()
    assert info["width"] > 0 and info["height"] > 0
    assert info["virtual"]["width"] >= info["width"]
    assert info["dpi"] >= 96
    assert info["scale"] >= 1.0
    assert isinstance(info["dpi_aware"], bool)


def test_observe_returns_active_window_and_windows():
    observation = perception.observe()
    assert observation.ok is True
    assert "ok" in observation.active_window
    assert isinstance(observation.windows, list)
    assert observation.timestamp


def test_screenshot_delegates_on_demand(monkeypatch, tmp_path):
    calls = {}

    def fake_capture(save_path=None, ocr=False, include_base64=False):
        calls.update(save_path=save_path, include_base64=include_base64)
        return {"ok": True, "path": save_path, "width": 10, "height": 10}

    monkeypatch.setattr(perception.desktop_vision, "capture_screenshot", fake_capture)
    target = str(tmp_path / "shot.png")
    result = perception.screenshot(target)
    assert result["ok"] is True
    assert calls == {"save_path": target, "include_base64": False}


def test_plan_step_schema_rejects_bad_app():
    with pytest.raises(ValueError):
        PlanStep(kind=StepKind.OPEN_APP, app="cmd.exe")
    step = PlanStep(kind=StepKind.OPEN_APP, app="WhatsApp")
    assert step.app == "whatsapp"


def test_computer_plan_summary_and_external_effect():
    plan = ComputerPlan(
        instruction="type hello",
        app="notepad",
        steps=[
            PlanStep(kind=StepKind.FOCUS_WINDOW, description="focus notepad"),
            PlanStep(kind=StepKind.TYPE_TEXT, text="hello"),
        ],
    )
    assert plan.has_external_effect() is False
    assert plan.summary()[0].startswith("1. focus_window")
    assert "notepad" in ALLOWED_APPS


def test_element_query_is_stripped():
    query = ElementQuery(name="  Search  ", control_type=" Edit ")
    assert query.name == "Search"
    assert query.control_type == "Edit"
