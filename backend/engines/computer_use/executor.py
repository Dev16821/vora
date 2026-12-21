"""Execute validated ComputerPlan steps with verification and a send token.

``prepare`` runs every step up to (but not including) the external send and
returns a single-use token bound to the recipient/message. ``send`` consumes
that token, presses Enter and verifies the resulting application state.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Optional

from . import readiness

from . import elements, interaction, perception, verifier
from .schemas import ComputerPlan, StepKind

TOKEN_TTL_SECONDS = 120.0
DEFAULT_TIMEOUT_S = 60.0


@dataclass
class PendingSend:
    token: str
    app: str
    message: str
    created: float
    expires: float


_PENDING: dict[str, PendingSend] = {}
_PREPARED: dict[str, str] = {}


def remember_prepared(instruction: str, token: str) -> None:
    """Remember the token created for an instruction so the send step can use it."""
    _PREPARED[instruction.strip()] = token


def take_prepared(instruction: str) -> str | None:
    """Pop the token for an instruction (single use)."""
    return _PREPARED.pop(instruction.strip(), None)


class ExecutionError(RuntimeError):
    """The plan could not be executed safely."""


def pending_sends() -> list[dict[str, Any]]:
    now = time.monotonic()
    return [
        {"token": item.token, "app": item.app, "message": item.message, "expires_in": round(item.expires - now, 1)}
        for item in _PENDING.values()
        if item.expires > now
    ]


class PlanExecutor:
    def __init__(
        self,
        security=None,
        cancel: Optional[Callable[[], bool]] = None,
        progress: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.security = security
        self.cancel = cancel
        self.progress = progress

    def _check(self) -> None:
        interaction.check_cancel(self.cancel)

    def _progress(self, message: str) -> None:
        if self.progress is not None:
            try:
                self.progress(message)
            except Exception:  # noqa: BLE001 - progress display must never break a plan
                pass

    # -- prepare -----------------------------------------------------
    def prepare(self, plan: ComputerPlan) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        for step in plan.steps:
            self._check()
            if step.kind == StepKind.EXTERNAL_SEND:
                token = uuid.uuid4().hex
                now = time.monotonic()
                _PENDING[token] = PendingSend(
                    token=token,
                    app=plan.app,
                    message=step.text or "",
                    created=now,
                    expires=now + TOKEN_TTL_SECONDS,
                )
                return {
                    "ok": True,
                    "requires_approval": True,
                    "preview": plan.preview,
                    "token": token,
                    "message": step.text or "",
                    "steps": results,
                }
            result = self._run_step(step)
            results.append(result)
            if not result["ok"]:
                return {
                    "ok": False,
                    "requires_approval": False,
                    "error": result.get("detail") or "Step failed",
                    "failed_step": result,
                    "steps": results,
                }
        return {"ok": True, "requires_approval": False, "steps": results}

    def _run_step(self, step) -> dict[str, Any]:
        base = {"kind": step.kind.value, "description": step.description}
        extra: dict[str, Any] = {}
        try:
            if step.kind == StepKind.OBSERVE:
                data: Any = perception.observe()
            elif step.kind == StepKind.OPEN_APP:
                data = self._open_app(step.app)
                # Wait for the real application window to exist, respond and
                # expose its UI - never assume it is ready after a fixed delay.
                ready = readiness.wait_for_application(
                    step.app or "",
                    timeout_s=DEFAULT_TIMEOUT_S,
                    progress=self._progress,
                    cancel=self.cancel,
                )
                extra["readiness"] = {
                    "status": ready["status"],
                    "stages": ready["stages"],
                    "attempts": ready.get("attempts"),
                    "elapsed_s": round(time.monotonic() - float(ready.get("started") or time.monotonic()), 2),
                }
                if ready["status"] != readiness.READY:
                    raise ExecutionError(
                        f"{step.app or 'application'} not ready ({ready['status']}): {ready['detail']}"
                    )
                if isinstance(data, dict):
                    data = {**data, "ok": True, "readiness": ready["status"]}
            elif step.kind == StepKind.FOCUS_WINDOW:
                try:
                    data = interaction.focus_app(step.app or "")
                except interaction.WindowNotReady:
                    ready = readiness.wait_for_application(
                        step.app or "",
                        timeout_s=DEFAULT_TIMEOUT_S,
                        progress=self._progress,
                        cancel=self.cancel,
                    )
                    extra["readiness"] = {"status": ready["status"], "stages": ready["stages"]}
                    if ready["status"] != readiness.READY:
                        raise
                    data = interaction.focus_app(step.app or "")
            elif step.kind == StepKind.FIND_ELEMENT:
                # Bounded, cancellable wait instead of a single-shot probe.
                element = interaction.wait_for_element(
                    step.app or "",
                    step.query,
                    timeout_ms=step.timeout_ms,
                    cancel=self.cancel,
                )
                data = {"count": 1, "first": element.model_dump()}
            elif step.kind == StepKind.CLICK:
                data = interaction.click_element(
                    step.app or "", step.query, cancel=self.cancel
                ).model_dump()
            elif step.kind == StepKind.TYPE_TEXT:
                data = interaction.type_text(step.text or "", cancel=self.cancel)
            elif step.kind == StepKind.PRESS_KEYS:
                data = interaction.press_keys(step.keys, cancel=self.cancel)
            elif step.kind == StepKind.WAIT:
                data = self._wait(step)
            elif step.kind == StepKind.VERIFY:
                data = self._verify(step)
            else:
                raise ExecutionError(f"Unsupported step kind: {step.kind}")
            ok = True if not isinstance(data, dict) else bool(data.get("ok", True))
            payload = {"data": data} if isinstance(data, dict) else {}
            return {**base, **extra, **payload, "ok": ok, "detail": "" if ok else str(data)}
        except Exception as exc:  # noqa: BLE001 - reported as a failed step
            return {**base, **extra, "ok": False, "detail": f"{type(exc).__name__}: {exc}"}

    def _wait(self, step) -> dict[str, Any]:
        """Adaptive wait.

        A plain WAIT is a legacy fixed pause. When the step carries an app and
        an element query, poll for that element instead: proceed as soon as it
        appears and never fail the plan - the wait only settles the UI before
        the next step.
        """
        timeout_ms = min(int(step.timeout_ms), 60000)
        if step.query is None or not step.app:
            time.sleep(timeout_ms / 1000.0)
            return {"waited_ms": timeout_ms}
        started = time.monotonic()
        deadline = started + timeout_ms / 1000.0
        found = False
        while time.monotonic() < deadline:
            self._check()
            matches = elements.find_elements(
                step.query, window_title=interaction.window_title(step.app), first_only=True
            )
            if matches:
                found = True
                break
            time.sleep(0.2)
        return {
            "ok": True,
            "found": found,
            "waited_ms": int((time.monotonic() - started) * 1000),
        }

    def _open_app(self, app: Optional[str]) -> Any:
        name = app or ""
        if self.security is not None:
            return self.security.execute_action("open_app", {"app_name": name})
        return app_control.open_application(name)

    def _verify(self, step) -> dict[str, Any]:
        expected = step.verify or ""
        control = elements.get_focused_control()
        actual = elements.element_value(control)
        if expected and expected in actual:
            return {"ok": True, "actual": actual[:200]}
        check = verifier.verify_text_visible(step.app or "whatsapp", expected, timeout_ms=2000)
        return {"ok": check["ok"], "actual": actual[:200], "detail": check.get("detail")}

    # -- send --------------------------------------------------------
    def send(self, token: str) -> dict[str, Any]:
        pending = _PENDING.get(token)
        if pending is None:
            raise ExecutionError("Unknown or already used send token.")
        if time.monotonic() > pending.expires:
            _PENDING.pop(token, None)
            raise ExecutionError("Send token expired; prepare the message again.")
        self._check()
        interaction.focus_app(pending.app)
        interaction.press_keys(["enter"])
        check = verifier.verify_text_visible(pending.app, pending.message, timeout_ms=4000)
        _PENDING.pop(token, None)
        return {
            "ok": bool(check["ok"]),
            "sent": True,
            "verified": bool(check["ok"]),
            "detail": check.get("detail"),
            "message": pending.message,
        }
