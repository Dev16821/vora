"""Turn natural-language requests into validated ComputerPlan objects.

Only a small, explicit set of instruction shapes is recognized, and every
generated step uses the structured StepKind vocabulary. Unrecognized text
returns None; the caller must not guess.
"""

from __future__ import annotations

import re
from typing import Optional

from .schemas import ComputerPlan, ElementQuery, PlanStep, StepKind

_WHATSAPP_PATTERNS = (
    re.compile(
        r"\bsend\s+(?P<contact>.+?)\s+(?:a\s+)?whatsapp\s+(?:message|msg)\s+"
        r"(?:saying|that\s+says|with(?:\s+the)?\s+text)\s+(?P<message>.+)$",
        re.I,
    ),
    re.compile(
        r"\bwhatsapp\s+(?:message\s+)?to\s+(?P<contact>.+?)\s+"
        r"(?:saying|that\s+says|with(?:\s+the)?\s+text)\s+(?P<message>.+)$",
        re.I,
    ),
    re.compile(
        r"\bmessage\s+(?P<contact>.+?)\s+on\s+whatsapp\s+"
        r"(?:saying|that\s+says|with(?:\s+the)?\s+text)\s+(?P<message>.+)$",
        re.I,
    ),
)


_WHATSAPP_SEND_TO = re.compile(
    r"\bsend\s+(?:a\s+)?message\s+to\s+(?P<contact>.+?)\s+"
    r"(?:stating(?:\s+that)?|saying|that\s+says|with(?:\s+the)?\s+text|:)\s+(?P<message>.+)$",
    re.I,
)


def _clean(value: str) -> str:
    return value.strip().strip("\"'`").strip()


def _clean_contact(value: str) -> str:
    """Drop chat qualifiers like 'group' that are not part of the chat title."""
    cleaned = _clean(value)
    cleaned = re.sub(r"\s+(?:group|chat|contact)$", "", cleaned, flags=re.I)
    return cleaned.strip()


def parse_instruction(instruction: str) -> Optional[ComputerPlan]:
    """Map an instruction to a plan, or None when it is not recognized."""
    text = (instruction or "").strip()
    if not text:
        return None
    patterns = list(_WHATSAPP_PATTERNS)
    if re.search(r"\bwhatsapp\b", text, re.I):
        patterns.append(_WHATSAPP_SEND_TO)
    for pattern in patterns:
        match = pattern.search(text)
        if not match:
            continue
        contact = _clean_contact(match.group("contact"))
        message = _clean(match.group("message"))
        if contact and message:
            return build_whatsapp_plan(text, contact, message)
    return None


def build_whatsapp_plan(instruction: str, contact: str, message: str) -> ComputerPlan:
    """Structured WhatsApp send plan: search, open, compose, verify, send."""
    steps = [
        PlanStep(kind=StepKind.OPEN_APP, app="whatsapp", description="Open WhatsApp"),
        PlanStep(kind=StepKind.FOCUS_WINDOW, app="whatsapp", description="Focus WhatsApp"),
        PlanStep(
            kind=StepKind.CLICK,
            app="whatsapp",
            query=ElementQuery(automation_id="_r_u_"),
            description="Focus the search box",
        ),
        PlanStep(kind=StepKind.TYPE_TEXT, text=contact, description=f"Search for {contact}"),
        PlanStep(
            kind=StepKind.FIND_ELEMENT,
            app="whatsapp",
            query=ElementQuery(control_type="DataItem", name=contact),
            timeout_ms=8000,
            description=f"Wait for the chat with {contact}",
        ),
        PlanStep(
            kind=StepKind.CLICK,
            app="whatsapp",
            query=ElementQuery(control_type="DataItem", name=contact),
            description=f"Open the chat with {contact}",
        ),
        PlanStep(
            kind=StepKind.WAIT,
            app="whatsapp",
            query=ElementQuery(control_type="Edit", name="message", match="contains"),
            timeout_ms=3000,
            description="Wait for the message composer",
        ),
        PlanStep(kind=StepKind.TYPE_TEXT, text=message, description="Compose the message"),
        PlanStep(
            kind=StepKind.VERIFY,
            app="whatsapp",
            verify=message,
            description="Verify the composed message",
        ),
        PlanStep(
            kind=StepKind.EXTERNAL_SEND,
            app="whatsapp",
            text=message,
            description=f"Send the message to {contact}",
        ),
    ]
    return ComputerPlan(
        instruction=instruction,
        app="whatsapp",
        steps=steps,
        preview=f"To: {contact}\nMessage: {message}",
        requires_approval=True,
    )
