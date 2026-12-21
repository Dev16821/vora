"""Semantic UI element discovery through Windows UI Automation.

Elements are identified by name, control type, automation id or class - never
by hard-coded screen coordinates. A Win32 fallback covers environments where
``uiautomation`` is unavailable.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any, Iterator, Optional

from .schemas import ElementInfo, ElementQuery

_MAX_DEPTH = 30
_MAX_NODES = 8000
_MAX_RESULTS = 60


def _uia():
    try:
        import uiautomation as auto

        return auto
    except ImportError:
        return None


def uia_available() -> bool:
    return _uia() is not None


def _rect(control) -> dict[str, int]:
    try:
        rect = control.BoundingRectangle
        return {
            "x": int(rect.left),
            "y": int(rect.top),
            "width": int(rect.right - rect.left),
            "height": int(rect.bottom - rect.top),
        }
    except Exception:  # noqa: BLE001 - element may vanish mid-walk
        return {"x": 0, "y": 0, "width": 0, "height": 0}


def _info(control, backend: str = "uia") -> ElementInfo:
    def safe(attr: str, default: Any) -> Any:
        try:
            return getattr(control, attr)
        except Exception:  # noqa: BLE001
            return default

    return ElementInfo(
        name=str(safe("Name", "") or ""),
        control_type=str(safe("ControlTypeName", "") or ""),
        automation_id=str(safe("AutomationId", "") or ""),
        class_name=str(safe("ClassName", "") or ""),
        enabled=bool(safe("IsEnabled", True)),
        focused=bool(safe("HasKeyboardFocus", False)),
        backend=backend,
        **_rect(control),
    )


def find_window(title_contains: str, timeout: float = 0.0):
    """Return the first top-level UIA control whose name contains the text."""
    auto = _uia()
    if auto is None:
        return None
    key = title_contains.casefold()
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        try:
            children = auto.GetRootControl().GetChildren()
        except Exception:  # noqa: BLE001
            children = []
        for child in children:
            try:
                if key in (child.Name or "").casefold():
                    return child
            except Exception:  # noqa: BLE001
                continue
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.2)


def _walk(root, max_depth: int = _MAX_DEPTH, max_nodes: int = _MAX_NODES) -> Iterator[tuple[Any, int]]:
    stack: list[tuple[Any, int]] = [(root, 0)]
    visited = 0
    while stack and visited < max_nodes:
        control, depth = stack.pop()
        visited += 1
        yield control, depth
        if depth >= max_depth:
            continue
        try:
            children = control.GetChildren()
        except Exception:  # noqa: BLE001
            children = []
        for child in reversed(children):
            stack.append((child, depth + 1))


def _name_matches(name: str, query: ElementQuery) -> bool:
    if not query.name:
        return True
    if query.match == "exact":
        return name.casefold() == query.name.casefold()
    if query.match == "regex":
        try:
            return re.search(query.name, name, re.IGNORECASE) is not None
        except re.error:
            return False
    return query.name.casefold() in name.casefold()


def matches(element: ElementInfo, query: ElementQuery) -> bool:
    if not _name_matches(element.name, query):
        return False
    if query.control_type and query.control_type.casefold() not in element.control_type.casefold():
        return False
    if query.automation_id and query.automation_id.casefold() != element.automation_id.casefold():
        return False
    if query.class_name and query.class_name.casefold() not in element.class_name.casefold():
        return False
    return True


def find_elements(
    query: ElementQuery,
    window_title: Optional[str] = None,
    first_only: bool = False,
    include_hidden: bool = False,
    max_results: int = _MAX_RESULTS,
) -> list[ElementInfo]:
    """Find elements matching a semantic query, optionally scoped to a window."""
    if _uia() is None:
        return _win32_fallback(query, window_title, max_results)

    root = find_window(window_title) if window_title else _uia().GetRootControl()
    if root is None:
        return []

    found: list[ElementInfo] = []
    seen: set[tuple] = set()
    matched = 0
    for control, _depth in _walk(root):
        info = _info(control)
        if not include_hidden and (info.width <= 0 or info.height <= 0):
            continue
        if not matches(info, query):
            continue
        # Chromium/WebView2 sometimes exposes the same logical element twice.
        identity = (
            info.control_type,
            info.name,
            info.automation_id,
            info.class_name,
            info.x,
            info.y,
            info.width,
            info.height,
        )
        if identity in seen:
            continue
        seen.add(identity)
        matched += 1
        if matched <= query.index:
            continue
        found.append(info)
        if first_only or len(found) >= max_results:
            break
    return found


def find_control(
    query: ElementQuery, window_title: Optional[str] = None, index: int = 0
):
    """Return the raw UIA control matching the query (for value patterns)."""
    auto = _uia()
    if auto is None:
        return None
    root = find_window(window_title) if window_title else auto.GetRootControl()
    if root is None:
        return None
    matched = 0
    for control, _depth in _walk(root):
        info = _info(control)
        if info.width <= 0 or info.height <= 0:
            continue
        if not matches(info, query):
            continue
        if matched == index:
            return control
        matched += 1
    return None


def get_focused_control():
    """Return the raw UIA control that currently has keyboard focus."""
    auto = _uia()
    if auto is None:
        return None
    try:
        return auto.GetFocusedControl()
    except Exception:  # noqa: BLE001
        return None


def element_value(control) -> str:
    """Read an element's value pattern, falling back to its accessible name."""
    if control is None:
        return ""
    try:
        pattern = control.GetValuePattern()
        if pattern is not None:
            return str(pattern.Value or "")
    except Exception:  # noqa: BLE001 - pattern unsupported
        pass
    try:
        return str(control.Name or "")
    except Exception:  # noqa: BLE001
        return ""


def require_single(elements: list[ElementInfo], description: str) -> ElementInfo:
    """Return the only match; raise a clear error for none or several.

    Overlapping accessibility nodes for the same visual element (same origin
    and control type) are collapsed before counting.
    """
    collapsed: dict[tuple, ElementInfo] = {}
    for element in elements:
        collapsed.setdefault((element.x, element.y, element.control_type, element.name), element)
    unique = list(collapsed.values())
    if len(unique) > 1:
        def overlaps(a: ElementInfo, b: ElementInfo) -> bool:
            return (
                a.x <= b.x + b.width
                and b.x <= a.x + a.width
                and a.y <= b.y + b.height
                and b.y <= a.y + a.height
            )

        names = [element.name or element.control_type for element in unique]
        common = os.path.commonprefix(names) if all(names) else ""
        if len(common) >= 4 and all(overlaps(unique[0], other) for other in unique[1:]):
            # Nested accessibility nodes for one visual target: keep the outer one.
            unique = [max(unique, key=lambda element: element.width * element.height)]
    if not unique:
        raise LookupError(f"No {description} found.")
    if len(unique) > 1:
        names = ", ".join(sorted({element.name or element.control_type for element in unique[:8]}))
        raise LookupError(f"Ambiguous {description}: {len(unique)} matches ({names}).")
    return unique[0]


def _win32_fallback(
    query: ElementQuery, window_title: Optional[str], max_results: int
) -> list[ElementInfo]:
    """Best-effort discovery through the existing Win32 child-window inspection."""
    if not window_title:
        return []
    try:
        import win32gui

        from backend.engines import desktop_vision
    except ImportError:
        return []

    hwnd: list[int] = []

    def callback(handle: int, _extra) -> bool:
        title = win32gui.GetWindowText(handle) or ""
        if window_title.casefold() in title.casefold():
            hwnd.append(handle)
        return True

    win32gui.EnumWindows(callback, None)
    if not hwnd:
        return []

    results: list[ElementInfo] = []
    for raw in desktop_vision.inspect_ui_elements(hwnd[0], max_elements=200):
        rect = raw.get("rect") or {}
        info = ElementInfo(
            name=str(raw.get("name") or ""),
            control_type=str(raw.get("class_name") or ""),
            class_name=str(raw.get("class_name") or ""),
            x=int(rect.get("left", 0)),
            y=int(rect.get("top", 0)),
            width=max(0, int(rect.get("right", 0)) - int(rect.get("left", 0))),
            height=max(0, int(rect.get("bottom", 0)) - int(rect.get("top", 0))),
            backend="win32",
        )
        if matches(info, query):
            results.append(info)
        if len(results) >= max_results:
            break
    return results
