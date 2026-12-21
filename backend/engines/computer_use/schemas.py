"""Structured, validated schemas for computer-use plans.

The planner may only produce these shapes; the executor rejects anything else.
No step can express a shell command or an unrestricted action.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

# Applications the engine may target. WhatsApp is the first profile; the
# others are safe scratch targets for tests.
ALLOWED_APPS: frozenset[str] = frozenset({"whatsapp", "notepad", "calculator", "explorer"})

# Step kinds that never mutate anything.
READ_ONLY_STEPS: frozenset[str] = frozenset({"observe", "find_element", "verify", "wait"})


class StepKind(str, Enum):
    OBSERVE = "observe"
    OPEN_APP = "open_app"
    FOCUS_WINDOW = "focus_window"
    FIND_ELEMENT = "find_element"
    CLICK = "click"
    TYPE_TEXT = "type_text"
    PRESS_KEYS = "press_keys"
    WAIT = "wait"
    VERIFY = "verify"
    EXTERNAL_SEND = "external_send"


class ElementQuery(BaseModel):
    """Semantic description of a UI element (never a hard-coded coordinate)."""

    name: Optional[str] = Field(default=None, max_length=200)
    match: Literal["exact", "contains", "regex"] = "contains"
    control_type: Optional[str] = Field(default=None, max_length=64)
    automation_id: Optional[str] = Field(default=None, max_length=200)
    class_name: Optional[str] = Field(default=None, max_length=200)
    index: int = Field(default=0, ge=0, le=100)

    @field_validator("name", "control_type", "automation_id", "class_name")
    @classmethod
    def _strip(cls, value: Optional[str]) -> Optional[str]:
        return value.strip() if isinstance(value, str) else value


class PlanStep(BaseModel):
    kind: StepKind
    description: str = Field(default="", max_length=300)
    app: Optional[str] = Field(default=None, max_length=64)
    query: Optional[ElementQuery] = None
    text: Optional[str] = Field(default=None, max_length=4000)
    keys: list[str] = Field(default_factory=list, max_length=8)
    timeout_ms: int = Field(default=5000, ge=100, le=60000)
    verify: Optional[str] = Field(default=None, max_length=300)

    @field_validator("app")
    @classmethod
    def _allowed_app(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        key = value.strip().casefold()
        if key not in ALLOWED_APPS:
            raise ValueError(f"Application '{value}' is not permitted by the computer-use engine.")
        return key


class ComputerPlan(BaseModel):
    """A validated, reviewable sequence of steps."""

    instruction: str = Field(min_length=1, max_length=2000)
    app: str
    steps: list[PlanStep] = Field(default_factory=list, max_length=40)
    requires_approval: bool = True
    preview: str = Field(default="", max_length=2000)
    plan_id: str = Field(default_factory=lambda: uuid.uuid4().hex)

    @field_validator("app")
    @classmethod
    def _allowed_app(cls, value: str) -> str:
        key = value.strip().casefold()
        if key not in ALLOWED_APPS:
            raise ValueError(f"Application '{value}' is not permitted by the computer-use engine.")
        return key

    def has_external_effect(self) -> bool:
        return any(step.kind == StepKind.EXTERNAL_SEND for step in self.steps)

    def summary(self) -> list[str]:
        return [f"{i + 1}. {step.kind.value}: {step.description or step.verify or step.text or ''}" for i, step in enumerate(self.steps)]


class Observation(BaseModel):
    ok: bool = True
    screen: dict[str, Any] = Field(default_factory=dict)
    active_window: dict[str, Any] = Field(default_factory=dict)
    windows: list[dict[str, Any]] = Field(default_factory=list)
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ElementInfo(BaseModel):
    name: str = ""
    control_type: str = ""
    automation_id: str = ""
    class_name: str = ""
    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0
    enabled: bool = True
    focused: bool = False
    backend: str = "uia"

    @property
    def center(self) -> tuple[int, int]:
        return self.x + self.width // 2, self.y + self.height // 2
