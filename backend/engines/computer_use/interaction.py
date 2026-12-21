"""Controlled mouse/keyboard interaction targeted at semantic elements.

Every mutating primitive (click, type, shortcut) is executed by
``input_control``, which enforces screen bounds and the emergency stop.
Operations are cancellable between steps and never rely on hard-coded
coordinates: positions come from live UI Automation bounds.
"""

from __future__ import annotations

import time
from typing import Callable, Optional

from backend.engines import desktop_vision, input_control

from . import elements
from .schemas import ElementInfo, ElementQuery

Cancelled = Callable[[], bool]

WINDOW_TITLES = {
    "whatsapp": "WhatsApp",
    "notepad": "Notepad",
    "calculator": "Calculator",
    "explorer": "File Explorer",
}


class InteractionError(RuntimeError):
    """Interaction could not be performed safely."""


class WindowNotReady(InteractionError):
    """The target application window is missing or not focused."""


class OperationCancelled(InteractionError):
    """The user cancelled the operation."""


def window_title(app: str) -> str:
    return WINDOW_TITLES.get(app.casefold(), app)


def check_cancel(cancel: Optional[Cancelled]) -> None:
    if cancel is not None and cancel():
        raise OperationCancelled("Operation cancelled by user.")


def active_window_matches(app: str) -> bool:
    info = desktop_vision.active_window()
    if not isinstance(info, dict) or not info.get("ok"):
        return False
    haystack = f"{info.get('title') or ''} {info.get('process_name') or ''}".casefold()
    return app.casefold() in haystack


def _force_foreground(hwnd: int) -> None:
    import win32api
    import win32con
    import win32gui
    import win32process

    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    except Exception:  # noqa: BLE001 - already restored
        pass
    foreground = win32gui.GetForegroundWindow()
    if foreground == hwnd:
        return

    current_thread = win32api.GetCurrentThreadId()
    foreground_thread = win32process.GetWindowThreadProcessId(foreground)[0]
    target_thread = win32process.GetWindowThreadProcessId(hwnd)[0]
    attached: list[tuple[int, int]] = []
    try:
        for other in {foreground_thread, target_thread}:
            if other and other != current_thread:
                win32process.AttachThreadInput(other, current_thread, True)
                attached.append((other, current_thread))
        win32gui.SetForegroundWindow(hwnd)
        win32gui.SetFocus(hwnd)
    except Exception:  # noqa: BLE001 - fall back to the plain call
        win32gui.SetForegroundWindow(hwnd)
    finally:
        for other, current in attached:
            win32process.AttachThreadInput(other, current, False)


def focus_app(app: str, timeout: float = 5.0) -> dict:
    """Focus an already-running application window and verify it became active."""
    import win32gui

    title = window_title(app)
    handles: list[int] = []

    def callback(hwnd: int, _extra) -> bool:
        if win32gui.IsWindowVisible(hwnd) and title.casefold() in (
            win32gui.GetWindowText(hwnd) or ""
        ).casefold():
            handles.append(hwnd)
        return True

    win32gui.EnumWindows(callback, None)
    if not handles:
        raise WindowNotReady(f"{app} window is not open.")
    hwnd = handles[0]
    _force_foreground(hwnd)

    # Use readiness detection to wait for the window to be fully responsive
    from . import readiness

    # Minimal wait: just verify the window is responsive and has content
    # by checking it's still there and active after a short period
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if active_window_matches(app):
            return {"ok": True, "hwnd": hwnd, "title": win32gui.GetWindowText(hwnd)}
        time.sleep(0.1)

    raise WindowNotReady(f"{app} window did not become active.")


def require_active(app: str) -> None:
    if not active_window_matches(app):
        raise WindowNotReady(f"{app} is not the active window; refusing to interact.")


def click_element(
    app: str,
    query: ElementQuery,
    double: bool = False,
    cancel: Optional[Cancelled] = None,
) -> ElementInfo:
    """Click the centre of the single matching element (never a fixed position)."""
    check_cancel(cancel)
    require_active(app)
    matches = elements.find_elements(
        query, window_title=window_title(app), max_results=8
    )
    target = elements.require_single(
        matches, f"element {query.name or query.automation_id or query.control_type}"
    )
    x, y = target.center
    check_cancel(cancel)
    input_control.click(x=x, y=y, clicks=2 if double else 1)
    # Give the target control a moment to finish taking focus before typing.
    time.sleep(0.15)
    return target


def type_text(text: str, interval: float = 0.01, cancel: Optional[Cancelled] = None) -> dict:
    check_cancel(cancel)
    return input_control.type_text(text, interval=interval)


def press_keys(keys: list[str], cancel: Optional[Cancelled] = None) -> dict:
    check_cancel(cancel)
    return input_control.press_shortcut(keys)


def clear_focused_text() -> None:
    """Select all and delete, using the standard shortcut path."""
    input_control.press_shortcut(["ctrl", "a"])
    input_control.press_shortcut(["delete"])


def wait_for_element(
    app: str,
    query: ElementQuery,
    timeout_ms: int = 5000,
    cancel: Optional[Cancelled] = None,
) -> ElementInfo:
    """Bounded wait for an element to appear (only during an explicit operation)."""
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        check_cancel(cancel)
        found = elements.find_elements(
            query, window_title=window_title(app), first_only=True
        )
        if found:
            return found[0]
        time.sleep(0.25)
    raise LookupError(f"Element not found within {timeout_ms} ms: {query}")
