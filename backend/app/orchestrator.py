"""Task Orchestrator: manages task queue, step-by-step execution, approval gates, cancellation, and emergency stop."""

from __future__ import annotations

import threading
import uuid
from typing import Callable, Optional

from backend.app.db import Database
from backend.app.models import (
    ActionPlan,
    ApprovalRequest,
    PermissionLevel,
    StepState,
    TaskState,
    TaskStatus,
    TaskStepStatus,
    utc_now_iso,
)
from backend.app.security import EmergencyStopError, SecurityError, SecurityManager

# Autonomy policy levels
AUTONOMY_SUPERVISED = "supervised"
AUTONOMY_BALANCED = "balanced"
AUTONOMY_TRUSTED = "trusted_autonomy"


class TaskOrchestrator:
    """Executes ActionPlans step-by-step with approval pause/resume and emergency stop."""

    def __init__(
        self,
        db: Database,
        security: SecurityManager,
        control_check: Optional[Callable[[], None]] = None,
        autonomy_policy: str = AUTONOMY_BALANCED,
    ) -> None:
        self.db = db
        self.security = security
        self._control_check = control_check
        self._autonomy_policy = autonomy_policy
        self._lock = threading.RLock()
        self._tasks: dict[str, TaskStatus] = {}
        # Task-level consent bookkeeping:
        # - _pre_authorized: the user explicitly authorized the whole task up front
        # - _task_consented: the user approved one step, granting consent for the rest
        self._pre_authorized: set[str] = set()
        self._task_consented: set[str] = set()

    def _ensure_control(self) -> None:
        if self._control_check is not None:
            self._control_check()

    def set_autonomy_policy(self, policy: str) -> None:
        """Update the policy used for subsequent approval decisions."""
        if policy not in (AUTONOMY_SUPERVISED, AUTONOMY_BALANCED, AUTONOMY_TRUSTED):
            raise ValueError(f"Unknown autonomy policy: {policy}")
        with self._lock:
            self._autonomy_policy = policy

    def autonomy_policy(self) -> str:
        return self._autonomy_policy

    def _task_authorized(self, task_id: str) -> bool:
        return task_id in self._pre_authorized or task_id in self._task_consented

    def _needs_approval(self, task: TaskStatus, step: TaskStepStatus) -> bool:
        """Decide whether this step must pause for human approval.

        supervised      - every CONFIRM step pauses.
        balanced        - CONFIRM steps pause unless the task was explicitly
                          pre-authorized by the user.
        trusted_autonomy- one approval per task: after the user consents once
                          (or pre-authorizes), later CONFIRM steps run without
                          further interruptions.
        """
        if step.permission != PermissionLevel.CONFIRM:
            return False
        if self._autonomy_policy == AUTONOMY_SUPERVISED:
            return True
        if self._autonomy_policy == AUTONOMY_TRUSTED:
            return not self._task_authorized(task.task_id)
        # balanced (and any unknown policy falls back to the safe default)
        return task.task_id not in self._pre_authorized

    def _record_autonomy_decision(self, task: TaskStatus, step: TaskStepStatus, reason: str) -> None:
        """Record why a sensitive step did not interrupt the user (diagnostics)."""
        try:
            self.db.record_activity(
                "AUTONOMY_DECISION",
                title=f"Auto-approved {step.action_id}",
                detail=reason,
                status="ok",
                metadata={
                    "task_id": task.task_id,
                    "action_id": step.action_id,
                    "policy": self._autonomy_policy,
                    "reason": reason,
                },
            )
        except Exception:  # noqa: BLE001 - diagnostics must never break execution
            pass

    def submit_plan(
        self,
        plan: ActionPlan,
        title: Optional[str] = None,
        auto_run: bool = True,
        pre_authorized: bool = False,
    ) -> TaskStatus:
        if self.security.is_emergency_stopped():
            raise EmergencyStopError("Cannot submit task while emergency stop is active.")

        task_id = f"task-{uuid.uuid4().hex[:10]}"
        if pre_authorized:
            self._pre_authorized.add(task_id)
        now = utc_now_iso()
        steps = [
            TaskStepStatus(
                step_id=s.step_id or f"step-{i + 1}",
                action_id=s.action_id,
                params=s.params,
                description=s.description or s.action_id,
                permission=s.permission,
                status=StepState.PENDING,
            )
            for i, s in enumerate(plan.steps)
        ]

        task = TaskStatus(
            task_id=task_id,
            title=title or plan.summary or plan.intent,
            intent=plan.intent,
            status=TaskState.QUEUED,
            progress=0,
            current_step_index=0,
            steps=steps,
            created_at=now,
            updated_at=now,
        )

        with self._lock:
            self._tasks[task_id] = task
            self.db.save_task(task)

        if auto_run:
            return self.run_until_pause_or_done(task_id)
        return task

    def get_task(self, task_id: str) -> Optional[TaskStatus]:
        with self._lock:
            return self._tasks.get(task_id)

    def list_tasks(self) -> list[TaskStatus]:
        with self._lock:
            return sorted(self._tasks.values(), key=lambda t: t.updated_at, reverse=True)

    def run_until_pause_or_done(self, task_id: str, skip_approval_for_current: bool = False) -> TaskStatus:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                raise KeyError(f"Task not found: {task_id}")

            if task.status in (TaskState.COMPLETED, TaskState.CANCELLED, TaskState.FAILED):
                return task

            if not task.steps:
                task.status = TaskState.COMPLETED
                task.progress = 100
                task.updated_at = utc_now_iso()
                self.db.save_task(task)
                return task

            task.status = TaskState.RUNNING
            task.updated_at = utc_now_iso()

        while True:
            with self._lock:
                if task.current_step_index >= len(task.steps):
                    task.status = TaskState.COMPLETED
                    task.progress = 100
                    task.pending_approval = None
                    task.updated_at = utc_now_iso()
                    self._pre_authorized.discard(task.task_id)
                    self._task_consented.discard(task.task_id)
                    self.db.save_task(task)
                    return task

                if self.security.is_emergency_stopped():
                    self._mark_cancelled(task, "Halted by emergency stop")
                    return task

                step = task.steps[task.current_step_index]

                # Check approval gate (the autonomy policy decides whether a
                # sensitive step pauses for human approval or runs on consent).
                needs_approval = self._needs_approval(task, step) and not skip_approval_for_current
                if (
                    step.permission == PermissionLevel.CONFIRM
                    and not needs_approval
                    and not skip_approval_for_current
                ):
                    reason = (
                        "task pre-authorized by user"
                        if task.task_id in self._pre_authorized
                        else "task-level consent already granted"
                    )
                    self._record_autonomy_decision(task, step, reason)

                if needs_approval:
                    step.status = StepState.AWAITING_APPROVAL
                    task.status = TaskState.AWAITING_APPROVAL
                    task.pending_approval = ApprovalRequest(
                        approval_id=f"apr-{uuid.uuid4().hex[:8]}",
                        task_id=task.task_id,
                        step_id=step.step_id,
                        action_id=step.action_id,
                        description=step.description,
                        params=step.params,
                        permission=step.permission,
                    )
                    task.updated_at = utc_now_iso()
                    self.db.save_task(task)
                    return task

                # Reset flag after consuming approval for current step
                skip_approval_for_current = False
                task.pending_approval = None

                step.status = StepState.RUNNING
                step.started_at = utc_now_iso()
                task.updated_at = utc_now_iso()
                self.db.save_task(task)

            # Execute outside the lock so the UI can still list, approve or
            # cancel other tasks while a slow action is running.
            try:
                self._ensure_control()
                result = self.security.execute_action(step.action_id, step.params)
                if step.action_id in {"open_app", "close_app"} and (
                    not isinstance(result, dict) or result.get("verified") is not True
                ):
                    detail = f"Application {step.action_id.removesuffix('_app')} was not verified."
                    if isinstance(result, dict):
                        detail = str(result.get("error") or result.get("verification_status") or detail)
                    raise RuntimeError(str(detail))
            except EmergencyStopError as exc:
                with self._lock:
                    step.status = StepState.CANCELLED
                    step.error = str(exc)
                    step.finished_at = utc_now_iso()
                    self._mark_cancelled(task, str(exc))
                return task
            except Exception as exc:
                with self._lock:
                    step.status = StepState.FAILED
                    step.error = str(exc)
                    step.finished_at = utc_now_iso()
                    task.status = TaskState.FAILED
                    task.error = str(exc)
                    task.updated_at = utc_now_iso()
                    self.db.save_task(task)
                return task

            with self._lock:
                # A concurrent cancel/emergency stop may have landed while the
                # action was executing; never overwrite that decision.
                if task.status in (TaskState.CANCELLED, TaskState.FAILED):
                    return task
                step.result = result
                step.status = StepState.DONE
                step.finished_at = utc_now_iso()
                task.current_step_index += 1
                task.progress = int((task.current_step_index / len(task.steps)) * 100)
                task.updated_at = utc_now_iso()
                self.db.save_task(task)

    def approve_task(self, task_id: str, approved: bool, reason: Optional[str] = None) -> TaskStatus:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                raise KeyError(f"Task not found: {task_id}")
            if task.status != TaskState.AWAITING_APPROVAL:
                raise ValueError(f"Task {task_id} is not awaiting approval (status={task.status.value})")

            if not approved:
                step = task.steps[task.current_step_index]
                step.status = StepState.CANCELLED
                step.error = reason or "Rejected by user"
                step.finished_at = utc_now_iso()
                self._mark_cancelled(task, reason or "Action rejected by user")
                return task

            # Grant task-level consent: in trusted-autonomy mode the remaining
            # sensitive steps of this task no longer interrupt the user.
            self._task_consented.add(task_id)

        return self.run_until_pause_or_done(task_id, skip_approval_for_current=True)

    def cancel_task(self, task_id: str, reason: str = "Cancelled by user") -> TaskStatus:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                raise KeyError(f"Task not found: {task_id}")
            if task.status in (TaskState.COMPLETED, TaskState.CANCELLED, TaskState.FAILED):
                return task
            self._mark_cancelled(task, reason)
            return task

    def emergency_stop_all(self) -> int:
        self.security.trigger_emergency_stop()
        cancelled = 0
        with self._lock:
            for task in self._tasks.values():
                if task.status in (TaskState.QUEUED, TaskState.RUNNING, TaskState.AWAITING_APPROVAL):
                    self._mark_cancelled(task, "Emergency stop triggered")
                    cancelled += 1
        return cancelled

    def _mark_cancelled(self, task: TaskStatus, reason: str) -> None:
        task.status = TaskState.CANCELLED
        task.error = reason
        task.pending_approval = None
        self._pre_authorized.discard(task.task_id)
        self._task_consented.discard(task.task_id)
        for idx in range(task.current_step_index, len(task.steps)):
            if task.steps[idx].status in (StepState.PENDING, StepState.AWAITING_APPROVAL, StepState.RUNNING):
                task.steps[idx].status = StepState.CANCELLED
        task.updated_at = utc_now_iso()
        self.db.save_task(task)
