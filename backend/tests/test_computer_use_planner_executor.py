"""Planner and executor tests for the computer-use engine."""

from __future__ import annotations

import pytest

from backend.engines.computer_use import executor, planner
from backend.engines.computer_use.schemas import ComputerPlan, ElementQuery, PlanStep, StepKind

INSTRUCTION = "Send Rahul a WhatsApp message saying I'll be 15 minutes late"


def test_planner_parses_the_whatsapp_instruction():
    plan = planner.parse_instruction(INSTRUCTION)
    assert plan is not None
    assert plan.app == "whatsapp"
    assert "Rahul" in plan.preview
    assert "15 minutes late" in plan.preview
    assert plan.steps[-1].kind == StepKind.EXTERNAL_SEND
    assert plan.has_external_effect() is True
    assert any(step.query and step.query.automation_id == "_r_u_" for step in plan.steps)


@pytest.mark.parametrize(
    "text",
    [
        "whatsapp message to Rahul saying hello there",
        "message Rahul on whatsapp that says running late",
    ],
)
def test_planner_variants(text):
    plan = planner.parse_instruction(text)
    assert plan is not None and plan.app == "whatsapp"


@pytest.mark.parametrize("text", ["", "   ", "open notepad", "send an email to Rahul"])
def test_planner_rejects_unknown(text):
    assert planner.parse_instruction(text) is None


def test_plan_cannot_target_other_executables():
    with pytest.raises(ValueError):
        ComputerPlan(instruction="x", app="cmd")
    step = planner.parse_instruction(INSTRUCTION).steps[-1]
    assert step.app == "whatsapp"


def _safe_plan() -> ComputerPlan:
    return ComputerPlan(
        instruction="test",
        app="whatsapp",
        steps=[
            PlanStep(kind=StepKind.WAIT, timeout_ms=100),
            PlanStep(kind=StepKind.EXTERNAL_SEND, app="whatsapp", text="hello"),
        ],
        preview="To: Someone\nMessage: hello",
    )


def test_prepare_creates_single_use_token(monkeypatch):
    executor._PENDING.clear()
    result = executor.PlanExecutor().prepare(_safe_plan())
    assert result["ok"] is True
    assert result["requires_approval"] is True
    token = result["token"]
    assert executor._PENDING[token].message == "hello"

    sent = {}
    monkeypatch.setattr(executor.interaction, "focus_app", lambda app: sent.setdefault("app", app))
    monkeypatch.setattr(executor.interaction, "press_keys", lambda keys: sent.setdefault("keys", keys))
    monkeypatch.setattr(
        executor.verifier, "verify_text_visible", lambda app, text, timeout_ms=0: {"ok": True, "detail": "seen"}
    )
    outcome = executor.PlanExecutor().send(token)
    assert outcome["ok"] is True and outcome["verified"] is True
    assert sent == {"app": "whatsapp", "keys": ["enter"]}
    with pytest.raises(executor.ExecutionError):
        executor.PlanExecutor().send(token)


def test_expired_token_rejected():
    executor._PENDING.clear()
    token = executor.PlanExecutor().prepare(_safe_plan())["token"]
    executor._PENDING[token].expires = 0
    with pytest.raises(executor.ExecutionError, match="expired"):
        executor.PlanExecutor().send(token)


def test_failed_step_stops_the_plan(monkeypatch):
    def boom(*args, **kwargs):
        raise LookupError("Ambiguous element: 2 matches")

    monkeypatch.setattr(executor.interaction, "click_element", boom)
    plan = ComputerPlan(
        instruction="x",
        app="whatsapp",
        steps=[
            PlanStep(kind=StepKind.CLICK, app="whatsapp", query=ElementQuery(name="Rahul")),
            PlanStep(kind=StepKind.EXTERNAL_SEND, text="hi"),
        ],
    )
    result = executor.PlanExecutor().prepare(plan)
    assert result["ok"] is False
    assert "Ambiguous" in result["error"]
    assert len(result["steps"]) == 1


def test_cancel_stops_prepare():
    from backend.engines.computer_use.interaction import OperationCancelled

    with pytest.raises(OperationCancelled):
        executor.PlanExecutor(cancel=lambda: True).prepare(_safe_plan())


def test_planner_parses_the_reported_instruction():
    text = (
        "Can you open WhatsApp for me and send a message to Projects and Notes group stating "
        "that this is Vora and this message is useful for testing. This is an automated message."
    )
    plan = planner.parse_instruction(text)
    assert plan is not None
    assert plan.app == "whatsapp"
    assert "Projects and Notes" in plan.preview
    assert "this is Vora" in plan.preview


def test_whatsapp_plan_has_no_blind_waits():
    plan = planner.parse_instruction(INSTRUCTION)
    blind = [s for s in plan.steps if s.kind == StepKind.WAIT and not (s.app and s.query)]
    assert blind == [], "planner must not emit fixed sleeps without a UI condition"
    # The chat search result is waited for, not probed once.
    finds = [s for s in plan.steps if s.kind == StepKind.FIND_ELEMENT]
    assert finds and all(s.timeout_ms > 0 for s in finds)


def test_wait_with_query_is_adaptive(monkeypatch):
    calls = {"n": 0}

    def fake_find(query, window_title=None, first_only=False, max_results=0):
        calls["n"] += 1
        return [object()] if calls["n"] >= 2 else []

    monkeypatch.setattr(executor.elements, "find_elements", fake_find)
    step = PlanStep(
        kind=StepKind.WAIT,
        app="whatsapp",
        query=ElementQuery(control_type="Edit"),
        timeout_ms=5000,
    )
    result = executor.PlanExecutor()._run_step(step)
    assert result["ok"] is True
    assert result["data"]["found"] is True
    assert result["data"]["waited_ms"] < 5000


def test_plain_wait_without_query_still_sleeps(monkeypatch):
    slept = {}
    monkeypatch.setattr(executor.time, "sleep", lambda seconds: slept.setdefault("s", seconds))
    step = PlanStep(kind=StepKind.WAIT, timeout_ms=250)
    result = executor.PlanExecutor()._run_step(step)
    assert result["ok"] is True
    assert slept["s"] == 0.25
