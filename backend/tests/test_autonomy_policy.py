"""Tests for the supervised / balanced / trusted-autonomy approval policies."""

from __future__ import annotations

from backend.app.db import Database
from backend.app.models import (
    ActionPlan,
    ActionStep,
    PermissionLevel,
    TaskState,
)
from backend.app.orchestrator import (
    AUTONOMY_BALANCED,
    AUTONOMY_SUPERVISED,
    AUTONOMY_TRUSTED,
    TaskOrchestrator,
)
from backend.app.security import SecurityManager


def _two_step_plan() -> ActionPlan:
    return ActionPlan(
        intent="multi_delete",
        steps=[
            ActionStep(
                action_id="delete_file",
                params={"path": "a.txt"},
                description="Delete a.txt",
                permission=PermissionLevel.CONFIRM,
            ),
            ActionStep(
                action_id="delete_file",
                params={"path": "b.txt"},
                description="Delete b.txt",
                permission=PermissionLevel.CONFIRM,
            ),
        ],
    )


def _make(policy: str):
    db = Database(":memory:")
    sec = SecurityManager()
    executed: list[str] = []
    sec.register_handler("delete_file", lambda p: executed.append(p["path"]) or {"ok": True})
    sec.register_handler("open_app", lambda p: executed.append(p["app_name"]) or {"ok": True, "verified": True})
    return db, sec, executed, TaskOrchestrator(db, sec, autonomy_policy=policy)


def test_supervised_asks_for_every_sensitive_step():
    db, _sec, executed, orch = _make(AUTONOMY_SUPERVISED)
    task = orch.submit_plan(_two_step_plan())
    assert task.status == TaskState.AWAITING_APPROVAL
    assert executed == []

    task = orch.approve_task(task.task_id, approved=True)
    # First step executed, second step still asks in supervised mode.
    assert task.status == TaskState.AWAITING_APPROVAL
    assert executed == ["a.txt"]

    task = orch.approve_task(task.task_id, approved=True)
    assert task.status == TaskState.COMPLETED
    assert executed == ["a.txt", "b.txt"]
    db.close()


def test_balanced_asks_for_sensitive_step():
    db, _sec, executed, orch = _make(AUTONOMY_BALANCED)
    task = orch.submit_plan(_two_step_plan())
    assert task.status == TaskState.AWAITING_APPROVAL
    assert executed == []

    task = orch.approve_task(task.task_id, approved=True)
    # Balanced does not extend one approval to the rest of the task.
    assert task.status == TaskState.AWAITING_APPROVAL
    assert executed == ["a.txt"]
    db.close()


def test_balanced_pre_authorized_task_runs_through():
    db, _sec, executed, orch = _make(AUTONOMY_BALANCED)
    task = orch.submit_plan(_two_step_plan(), pre_authorized=True)
    assert task.status == TaskState.COMPLETED
    assert executed == ["a.txt", "b.txt"]
    db.close()


def test_trusted_autonomy_one_approval_per_task():
    db, _sec, executed, orch = _make(AUTONOMY_TRUSTED)
    task = orch.submit_plan(_two_step_plan())
    assert task.status == TaskState.AWAITING_APPROVAL

    task = orch.approve_task(task.task_id, approved=True)
    # After task-level consent, no further interruption.
    assert task.status == TaskState.COMPLETED
    assert executed == ["a.txt", "b.txt"]

    decisions = db.list_activities(event_type="AUTONOMY_DECISION")
    assert decisions, "expected an autonomy decision diagnostic entry"
    db.close()


def test_trusted_autonomy_pre_authorized_runs_immediately():
    db, _sec, executed, orch = _make(AUTONOMY_TRUSTED)
    task = orch.submit_plan(_two_step_plan(), pre_authorized=True)
    assert task.status == TaskState.COMPLETED
    assert executed == ["a.txt", "b.txt"]
    db.close()


def test_supervised_ignores_pre_authorization_for_sensitive_steps():
    db, _sec, executed, orch = _make(AUTONOMY_SUPERVISED)
    task = orch.submit_plan(_two_step_plan(), pre_authorized=True)
    assert task.status == TaskState.AWAITING_APPROVAL
    assert executed == []
    db.close()


def test_rejected_task_grants_no_consent():
    db, _sec, executed, orch = _make(AUTONOMY_TRUSTED)
    task = orch.submit_plan(_two_step_plan())
    rejected = orch.approve_task(task.task_id, approved=False, reason="Nope")
    assert rejected.status == TaskState.CANCELLED
    assert executed == []
    db.close()


def test_policy_can_be_changed_at_runtime():
    db, _sec, _executed, orch = _make(AUTONOMY_BALANCED)
    assert orch.autonomy_policy() == AUTONOMY_BALANCED
    orch.set_autonomy_policy(AUTONOMY_TRUSTED)
    assert orch.autonomy_policy() == AUTONOMY_TRUSTED
    try:
        orch.set_autonomy_policy("nonsense")
    except ValueError:
        pass
    else:  # pragma: no cover - explicit failure
        raise AssertionError("unknown policy must be rejected")
    db.close()
