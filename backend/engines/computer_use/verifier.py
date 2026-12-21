"""Execution verification: prove a step actually changed the application state.

A step is never reported as successful just because a call returned without
an exception; these checks query the live UI afterwards.
"""

from __future__ import annotations

from typing import Any, Optional

from . import elements, interaction
from .schemas import ElementQuery


def verify_window_active(app: str) -> dict[str, Any]:
    ok = interaction.active_window_matches(app)
    return {
        "ok": ok,
        "check": "window_active",
        "detail": f"{app} is {'active' if ok else 'not active'}",
    }


def verify_element_present(
    app: str,
    query: ElementQuery,
    timeout_ms: int = 3000,
) -> dict[str, Any]:
    try:
        found = interaction.wait_for_element(app, query, timeout_ms=timeout_ms)
    except LookupError as exc:
        return {"ok": False, "check": "element_present", "detail": str(exc)}
    return {
        "ok": True,
        "check": "element_present",
        "detail": f"{found.control_type} '{found.name}'",
        "element": found.model_dump(),
    }


def verify_element_text(
    app: str,
    query: ElementQuery,
    expected: str,
    timeout_ms: int = 3000,
) -> dict[str, Any]:
    """Wait until the matching control's value contains the expected text."""
    import time

    deadline = time.monotonic() + timeout_ms / 1000.0
    actual = ""
    while time.monotonic() < deadline:
        control = elements.find_control(query, window_title=interaction.window_title(app))
        actual = elements.element_value(control)
        if expected and expected in actual:
            return {"ok": True, "check": "element_text", "expected": expected, "actual": actual[:300]}
        time.sleep(0.2)
    return {
        "ok": False,
        "check": "element_text",
        "expected": expected,
        "actual": actual[:300],
        "detail": "expected text did not appear in the control",
    }


def verify_text_visible(
    app: str,
    text: str,
    timeout_ms: int = 3000,
) -> dict[str, Any]:
    """Check that some visible element exposes the given text (e.g. a sent bubble)."""
    import time

    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        found = elements.find_elements(
            ElementQuery(name=text, match="contains"),
            window_title=interaction.window_title(app),
            first_only=True,
        )
        if found:
            return {
                "ok": True,
                "check": "text_visible",
                "detail": f"{found[0].control_type} at {found[0].center}",
            }
        time.sleep(0.25)
    return {"ok": False, "check": "text_visible", "detail": f"'{text}' not visible"}


def summarize(checks: list[Optional[dict[str, Any]]]) -> dict[str, Any]:
    items = [check for check in checks if check]
    failed = [item for item in items if not item.get("ok")]
    return {
        "ok": not failed,
        "checks": items,
        "failed": [item.get("check") for item in failed],
    }
