"""Reusable computer-use engine for VORA.

Public API is assembled from the component modules: perception, elements,
interaction, verifier and planner.
"""

from __future__ import annotations

from . import executor, planner, verifier
from .elements import (
    element_value,
    find_control,
    find_elements,
    find_window,
    get_focused_control,
    matches,
    require_single,
    uia_available,
)
from .interaction import (
    InteractionError,
    OperationCancelled,
    WindowNotReady,
    active_window_matches,
    click_element,
    focus_app,
    press_keys,
    require_active,
    type_text,
    wait_for_element,
)
from .perception import observe, screenshot, screen_info
from .schemas import (
    ALLOWED_APPS,
    ComputerPlan,
    ElementInfo,
    ElementQuery,
    Observation,
    PlanStep,
    StepKind,
)

__all__ = [
    "ALLOWED_APPS",
    "ComputerPlan",
    "ElementInfo",
    "ElementQuery",
    "InteractionError",
    "Observation",
    "OperationCancelled",
    "PlanStep",
    "StepKind",
    "WindowNotReady",
    "active_window_matches",
    "click_element",
    "element_value",
    "find_control",
    "find_elements",
    "find_window",
    "focus_app",
    "get_focused_control",
    "matches",
    "observe",
    "press_keys",
    "require_active",
    "require_single",
    "screenshot",
    "screen_info",
    "type_text",
    "uia_available",
    "verifier",
    "wait_for_element",
    "executor",
    "planner",
]
