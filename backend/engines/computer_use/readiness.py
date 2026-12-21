"""Adaptive application readiness detection for computer use."""

from __future__ import annotations

import time
from typing import Any, Callable, Optional

from . import elements, interaction
from .schemas import ElementQuery

READY = "ready"
TIMEOUT = "timeout"
FAILED = "failed"
NOT_RESPONDING = "not_responding"
NOT_READY = "not_ready"
NEEDS_LOGIN = "needs_login"
CANCELLED = "cancelled"

LOGIN_HINTS = ("log in", "login", "sign in", "scan", "link device", "phone number")

DEFAULT_TIMEOUT_S = 60.0
DEFAULT_POLL_S = 0.5

import win32gui


def _responsive(windows: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Return the first non-hung window, or None."""
    for window in windows:
        hwnd = int(window.get("hwnd") or 0)
        if hwnd and not win32gui.IsHungAppWindow(hwnd):
            return window
    return None


def _processes(names: list[str]) -> list[dict[str, Any]]:
    """Find processes whose image name matches any of the given names."""
    import subprocess

    results: list[dict[str, Any]] = []
    try:
        output = subprocess.check_output(
            ["tasklist", "/FO", "CSV", "/NH"], text=True
        )
        for line in output.splitlines():
            line = line.strip().strip('"')
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 2:
                pid = int(parts[1])
                image = parts[0].strip('"')
                if any(name.casefold() in image.casefold() for name in names):
                    results.append({"pid": pid, "image": image})
    except Exception:
        pass
    return results


def _windows(title: str) -> list[dict[str, Any]]:
    """Find visible windows matching the given title (case-insensitive substring)."""
    results: list[dict[str, Any]] = []

    def enum_cb(hwnd, _lparam):
        if win32gui.IsWindowVisible(hwnd):
            wtitle = win32gui.GetWindowText(hwnd)
            if title.casefold() in str(wtitle).casefold():
                results.append(
                    {"hwnd": hwnd, "title": wtitle, "pid": win32gui.GetWindowThreadProcessId(hwnd)[0]}
                )

    win32gui.EnumWindows(enum_cb, None)
    return results


def wait_for_application(
    app: str,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    poll_s: float = DEFAULT_POLL_S,
    expected_elements: Optional[list[Any]] = None,
    process_names: Optional[list[str]] = None,
    progress: Optional[Callable[[str], None]] = None,
    cancel: Optional[Callable[[], bool]] = None,
) -> dict[str, Any]:
    """Wait until an application is actually ready for interaction.

    Uses adaptive polling: checks process start, window creation, responsiveness,
    and expected UI element presence. Does not rely on fixed sleeps.

    Returns a dict with result type and diagnostic info.
    """
    title = interaction.window_title(app)
    names = process_names or [app, f"{app}.exe", title]
    started = time.monotonic()
    deadline = started + max(1.0, float(timeout_s))
    stages: list[str] = []
    attempts = 0
    window: Optional[dict[str, Any]] = None
    pids: list[int] = []

    while time.monotonic() <= deadline:
        if cancel is not None and cancel():
            return {"status": CANCELLED, "app": app, "started": started, "stages": stages, "detail": "cancelled by user", "attempts": attempts, "window": window, "pids": pids}
        attempts += 1
        pids = [item["pid"] for item in _processes(names)]
        windows = _windows(title)
        if windows:
            window = window or windows[0]
        responsive = _responsive(windows) if windows else None
        for stage, condition in (
            ("process", bool(pids)),
            ("window", bool(windows)),
            ("responsive", responsive is not None),
        ):
            if condition and stage not in stages:
                stages.append(stage)
        if progress is not None and attempts == 1:
            progress(f"Starting {app}")
        if responsive is not None:
            if not expected_elements or all(
                _element_found(query, window.get("title", title), windows)
                for query in (expected_elements or [])
            ):
                if progress is not None:
                    progress(f"{app} is ready")
                return {
                    "status": READY,
                    "app": app,
                    "started": started,
                    "stages": stages,
                    "detail": "",
                    "attempts": attempts,
                    "window": window,
                    "pids": pids,
                }
        if progress is not None:
            progress("Waiting for application readiness")
        time.sleep(max(0.05, poll_s))

    if not pids:
        return {
            "status": FAILED,
            "app": app,
            "started": started,
            "stages": stages,
            "detail": f"process did not start within {timeout_s:.0f}s",
            "attempts": attempts,
            "window": window,
            "pids": pids,
        }
    if window is None:
        return {
            "status": TIMEOUT,
            "app": app,
            "started": started,
            "stages": stages,
            "detail": f"process running but no window after {timeout_s:.0f}s",
            "attempts": attempts,
            "window": window,
            "pids": pids,
        }
    if _responsive([window]) is None:
        return {
            "status": NOT_RESPONDING,
            "app": app,
            "started": started,
            "stages": stages,
            "detail": f"window not responding after {timeout_s:.0f}s",
            "attempts": attempts,
            "window": window,
            "pids": pids,
        }
    return {
        "status": NOT_READY,
        "app": app,
        "started": started,
        "stages": stages,
        "detail": f"expected elements missing after {timeout_s:.0f}s",
        "attempts": attempts,
        "window": window,
        "pids": pids,
    }


def _element_found(query: Any, window_title: str, windows: list[dict[str, Any]]) -> bool:
    """Check whether an automation query finds at least one element in the given windows."""
    if query is None:
        return False
    try:
        found = elements.find_elements(
            query, window_title=window_title, first_only=True
        )
        return bool(found)
    except Exception:
        return False