"""Integration: WhatsApp instruction -> NLU -> orchestrator prepare/approval/send."""

from __future__ import annotations

from pathlib import Path

from backend.app.db import Database
from backend.app.models import TaskState
from backend.app.nlu import HybridNLU
from backend.app.orchestrator import TaskOrchestrator
from backend.app.security import SecurityManager

INSTRUCTION = "Send Rahul a WhatsApp message saying I'll be 15 minutes late"


def test_nlu_builds_prepare_then_confirm_send():
    security = SecurityManager()
    plan = HybridNLU(security=security).parse(INSTRUCTION, use_ai_fallback=False)
    assert plan.intent == "computer_use"
    assert [step.action_id for step in plan.steps] == ["computer_prepare", "computer_send"]
    assert plan.steps[0].permission.value == "safe"
    assert plan.steps[1].permission.value == "confirm"


def test_allowlist_contains_computer_actions():
    ids = {action["action_id"] for action in SecurityManager().list_allowlisted_actions()}
    assert {"computer_prepare", "computer_send"} <= ids


def test_orchestrator_prepares_then_waits_for_approval(tmp_path: Path):
    db = Database(tmp_path / "integration.db")
    security = SecurityManager()
    calls: dict[str, list] = {"prepare": [], "send": []}
    security.register_handler(
        "computer_prepare",
        lambda p: calls["prepare"].append(p["instruction"])
        or {"ok": True, "requires_approval": True, "token": "t" * 16, "preview": "To: Rahul"},
    )
    security.register_handler(
        "computer_send",
        lambda p: calls["send"].append(p["instruction"]) or {"ok": True, "sent": True, "verified": True},
    )
    orchestrator = TaskOrchestrator(db, security)
    plan = HybridNLU(security=security).parse(INSTRUCTION, use_ai_fallback=False)

    task = orchestrator.submit_plan(plan)
    assert task.status == TaskState.AWAITING_APPROVAL
    assert calls["prepare"] == [INSTRUCTION]
    assert calls["send"] == []

    finished = orchestrator.approve_task(task.task_id, approved=True)
    assert finished.status == TaskState.COMPLETED
    assert calls["send"] == [INSTRUCTION]
    db.close()


def test_orchestrator_declined_send_does_not_execute(tmp_path: Path):
    db = Database(tmp_path / "decline.db")
    security = SecurityManager()
    sent: list = []
    security.register_handler("computer_prepare", lambda p: {"ok": True, "token": "t" * 16})
    security.register_handler("computer_send", lambda p: sent.append(p) or {"ok": True})
    orchestrator = TaskOrchestrator(db, security)
    plan = HybridNLU(security=security).parse(INSTRUCTION, use_ai_fallback=False)

    task = orchestrator.submit_plan(plan)
    cancelled = orchestrator.approve_task(task.task_id, approved=False)
    assert cancelled.status == TaskState.CANCELLED
    assert sent == []
    db.close()


def test_nlu_routes_only_parseable_whatsapp_instructions():
    security = SecurityManager()
    nlu = HybridNLU(security=security)
    reported = (
        "Can you open WhatsApp for me and send a message to Projects and Notes group stating "
        "that this is Vora and this message is useful for testing. This is an automated message."
    )
    plan = nlu.parse(reported, use_ai_fallback=False)
    assert plan.intent == "computer_use"
    assert [step.action_id for step in plan.steps] == ["computer_prepare", "computer_send"]

    vague = nlu.parse("whatsapp is cool", use_ai_fallback=False)
    assert vague.intent != "computer_use"
