"""Hybrid NLU: deterministic regex/rule-based 18-intent classifier with optional local_ai fallback."""

from __future__ import annotations

import re
import uuid
from typing import Any, Callable, Optional

from backend.app.models import ActionPlan, ActionStep, PermissionLevel
from backend.app.security import SecurityManager

ALL_INTENTS: list[str] = [
    "open_app",
    "close_app",
    "open_file",
    "search_files",
    "create_dir",
    "rename_file",
    "move_file",
    "copy_file",
    "delete_file",
    "create_doc",
    "browse_web",
    "scrape_web",
    "summarize",
    "screenshot",
    "keyboard_op",
    "mouse_op",
    "search_memory",
    "multi_step",
]

# CLI-only pseudo-intents: these carry no ActionSpec-backed steps, so they are
# deliberately excluded from ALL_INTENTS (the AI action-fallback intent list).
CONVERSATIONAL_INTENTS: list[str] = ["list_apps", "list_running_apps", "capabilities"]


def _make_step(
    security: SecurityManager,
    action_id: str,
    params: dict[str, Any],
    description: str,
) -> ActionStep:
    spec = security.get_spec(action_id)
    return ActionStep(
        step_id=f"step-{uuid.uuid4().hex[:8]}",
        action_id=action_id,
        params=params,
        description=description,
        permission=spec.permission,
        requires_approval=(spec.permission == PermissionLevel.CONFIRM),
    )


def _clean_arg(val: str) -> str:
    return val.strip().strip("\"'`")


_APP_FILLER_SUFFIX = re.compile(
    r"(?:[\s,]+(?:for\s+me\s+please|for\s+me|please|now))\s*$",
    re.IGNORECASE,
)


def _strip_app_filler(value: str) -> str:
    """Remove conversational filler around an application name.

    Only trailing fillers and one leading "the " are removed. "my" is kept
    everywhere so default-browser canonicalization still receives "my browser".
    """
    cleaned = _clean_arg(value)
    while True:
        stripped = _APP_FILLER_SUFFIX.sub("", cleaned).strip()
        if stripped == cleaned:
            break
        cleaned = stripped
    if cleaned.lower().startswith("the "):
        cleaned = cleaned[4:]
    return cleaned.strip()


class HybridNLU:
    """Deterministic-first NLU covering all 18 VORA intents, with optional local_ai fallback."""

    def __init__(
        self,
        security: Optional[SecurityManager] = None,
        ai_fallback_fn: Optional[Callable[[str, list[str]], dict[str, Any]]] = None,
    ) -> None:
        self.security = security or SecurityManager()
        self.ai_fallback_fn = ai_fallback_fn

    def parse(self, query: str, use_ai_fallback: bool = True) -> ActionPlan:
        text = query.strip()
        if not text:
            return ActionPlan(intent="chat", confidence=0.0, source="fallback", raw_query=query, summary="Empty query")

        # 1. Check multi-step compound queries first
        multi_plan = self._try_multi_step(text)
        if multi_plan is not None:
            return multi_plan

        # 2. Try single-intent deterministic rules
        plan = self._classify_single(text)
        if plan is not None:
            return plan

        # 3. Optional local_ai fallback for ambiguous/complex queries
        if use_ai_fallback and self.ai_fallback_fn is not None:
            try:
                ai_res = self.ai_fallback_fn(text, ALL_INTENTS)
                if ai_res and ai_res.get("ok") and ai_res.get("steps"):
                    steps: list[ActionStep] = []
                    for raw_step in ai_res["steps"]:
                        aid = str(raw_step.get("action_id") or raw_step.get("action") or "")
                        params = raw_step.get("params", {}) or {}
                        desc = str(raw_step.get("description", aid))
                        try:
                            steps.append(_make_step(self.security, aid, params, desc))
                        except Exception:
                            continue
                    if steps:
                        return ActionPlan(
                            intent=str(ai_res.get("intent", "multi_step" if len(steps) > 1 else steps[0].action_id)),
                            confidence=0.75,
                            source="local_ai",
                            steps=steps,
                            raw_query=query,
                            summary=str(ai_res.get("reply", "Planned via local AI")),
                        )
            except Exception:
                pass

        # 4. Graceful conversational fallback
        return ActionPlan(
            intent="chat",
            confidence=0.3,
            source="fallback",
            steps=[],
            raw_query=query,
            summary="Conversational query (no system action required)",
        )

    def _try_multi_step(self, text: str) -> Optional[ActionPlan]:
        parts = [p.strip() for p in re.split(r"\s*(?:;\s*|\band then\b|\bthen\b)\s*", text, flags=re.IGNORECASE) if p.strip()]
        if len(parts) < 2:
            # Also check ", and " or " and " if both sides look like distinct commands
            and_parts = [p.strip() for p in re.split(r"\s+and\s+", text, flags=re.IGNORECASE) if p.strip()]
            if len(and_parts) >= 2:
                parts = and_parts
            else:
                return None

        collected_steps: list[ActionStep] = []
        for part in parts:
            sub = self._classify_single(part)
            if sub is None or not sub.steps:
                return None
            collected_steps.extend(sub.steps)

        if len(collected_steps) < 2:
            return None

        return ActionPlan(
            intent="multi_step",
            confidence=0.92,
            source="deterministic",
            steps=collected_steps,
            raw_query=text,
            summary=f"Multi-step plan with {len(collected_steps)} steps",
        )

    def _classify_single(self, text: str) -> Optional[ActionPlan]:
        low = text.lower().strip()

        # 1. screenshot
        if re.search(r"\b(take\s+(a\s+)?screenshot|capture\s+(the\s+)?screen|screenshot)\b", low):
            ocr = bool(re.search(r"\b(ocr|extract\s+text|read\s+text)\b", low))
            step = _make_step(self.security, "screenshot", {"ocr": ocr}, "Capture on-demand screenshot")
            return ActionPlan(
                intent="screenshot",
                confidence=0.98,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary="Capture screenshot" + (" with OCR" if ocr else ""),
            )

        # 1b. CLI conversational pseudo-intents and phrasing (no ActionSpec steps).
        # Ordered so specific questions beat the generic open/close rules below.

        # Capabilities question
        if re.match(
            r"^(?:what\s+can\s+you\s+do|what\s+are\s+your\s+capabilities|what\s+do\s+you\s+do|who\s+are\s+you)\s*[?.!]*$",
            low,
        ):
            return ActionPlan(
                intent="capabilities",
                confidence=0.97,
                source="deterministic",
                steps=[],
                raw_query=text,
                summary="Explain VORA capabilities",
            )

        # Running applications query
        if any(
            re.match(pattern, low)
            for pattern in (
                r"^(?:which|what)\s+(?:applications?|apps?|processes?)\s+(?:are\s+)?(?:currently\s+)?running\s*[?.!]*$",
                r"^(?:show|list)\s+(?:me\s+)?(?:the\s+)?(?:currently\s+)?running\s+(?:applications?|apps?|processes?)\s*[?.!]*$",
                r"^what\s+is\s+running\s*[?.!]*$",
            )
        ):
            return ActionPlan(
                intent="list_running_apps",
                confidence=0.96,
                source="deterministic",
                steps=[],
                raw_query=text,
                summary="List running applications",
            )

        # Installed applications query
        if any(
            re.match(pattern, low)
            for pattern in (
                r"^(?:what|which)\s+(?:applications?|apps?)\s+(?:do\s+i\s+have\s+)?(?:installed|available)\s*[?.!]*$",
                r"^(?:list|show)\s+(?:me\s+)?(?:all\s+|my\s+|the\s+)?(?:installed\s+)?applications?\s*[?.!]*$",
            )
        ):
            return ActionPlan(
                intent="list_apps",
                confidence=0.96,
                source="deterministic",
                steps=[],
                raw_query=text,
                summary="List installed applications",
            )

        # Computer use: route only when the engine can actually build a safe plan.
        if re.search(r"\bwhatsapp\b", low) and re.search(r"\b(?:send|message)\b", low):
            from backend.engines.computer_use.planner import parse_instruction as _parse_computer

            if _parse_computer(text) is not None:
                prepare = _make_step(
                    self.security,
                    "computer_prepare",
                    {"instruction": text},
                    "Prepare WhatsApp message preview",
                )
                send = _make_step(
                    self.security,
                    "computer_send",
                    {"instruction": text},
                    "Send WhatsApp message (requires approval)",
                )
                return ActionPlan(
                    intent="computer_use",
                    confidence=0.95,
                    source="deterministic",
                    steps=[prepare, send],
                    raw_query=text,
                    summary="WhatsApp message: preview first, approval before sending",
                )

        # Conversational close
        m = re.match(
            r"^(?:can|could|would|will)\s+you\s+(?:please\s+)?(?:close|quit|kill|stop)\s+(?:the\s+|my\s+)?(.+?)\s*[?.!]*$",
            low,
        )
        if m:
            target = _strip_app_filler(text[m.start(1) : m.end(1)])
            if target:
                step = _make_step(self.security, "close_app", {"app_name": target}, f"Close {target}")
                return ActionPlan(
                    intent="close_app",
                    confidence=0.92,
                    source="deterministic",
                    steps=[step],
                    raw_query=text,
                    summary=f"Close {target} (requires approval)",
                )

        # Conversational open (early, explicit verbs only)
        open_match = re.match(
            r"^(?:can|could|would|will)\s+you\s+(?:please\s+)?(?:open|launch|start|run)\s+(?:the\s+|my\s+)?(.+?)\s*[?.!]*$",
            low,
        )
        want_verb = ""
        if open_match:
            open_target = _strip_app_filler(text[open_match.start(1) : open_match.end(1)])
        else:
            want_match = re.match(
                r"^i\s+(?:need|want)\s+to\s+(open|launch|start|use|close|quit|kill|stop)\s+(.+?)\s*[.!?]*$",
                low,
            )
            open_target = ""
            if want_match:
                want_verb = want_match.group(1)
                open_target = _strip_app_filler(text[want_match.start(2) : want_match.end(2)])
        if open_target:
            if want_verb in {"close", "quit", "kill", "stop"}:
                step = _make_step(self.security, "close_app", {"app_name": open_target}, f"Close {open_target}")
                return ActionPlan(
                    intent="close_app",
                    confidence=0.92,
                    source="deterministic",
                    steps=[step],
                    raw_query=text,
                    summary=f"Close {open_target} (requires approval)",
                )
            file_extensions = (
                ".txt", ".pdf", ".md", ".json", ".py", ".csv", ".docx", ".doc",
                ".png", ".jpg", ".jpeg", ".log", ".xml", ".html",
            )
            if re.search(r"[\\/]", open_target) or open_target.casefold().endswith(file_extensions):
                step = _make_step(self.security, "open_file", {"path": open_target}, f"Open file {open_target}")
                return ActionPlan(
                    intent="open_file",
                    confidence=0.92,
                    source="deterministic",
                    steps=[step],
                    raw_query=text,
                    summary=f"Open file {open_target}",
                )
            step = _make_step(self.security, "open_app", {"app_name": open_target}, f"Launch {open_target}")
            return ActionPlan(
                intent="open_app",
                confidence=0.92,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Launch {open_target}",
            )

        # 2. organize_files (also maps nicely when user asks to organize a folder)
        m = re.match(r"^(?:please\s+)?organize\s+(?:files\s+in\s+|folder\s+|directory\s+)?(.+)$", low)
        if m:
            raw_dir = text[m.start(1) : m.end(1)]
            directory = _clean_arg(raw_dir)
            step = _make_step(
                self.security,
                "organize_files",
                {"directory": directory, "execute": True},
                f"Organize files in {directory}",
            )
            return ActionPlan(
                intent="organize_files",
                confidence=0.95,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Organize files in {directory} (requires approval)",
            )

        # 3. delete_file
        m = re.match(r"^(?:please\s+)?(?:delete|remove|erase)\s+(?:the\s+)?(?:file\s+|folder\s+)?(.+)$", low)
        if m:
            target = _clean_arg(text[m.start(1) : m.end(1)])
            step = _make_step(self.security, "delete_file", {"path": target}, f"Delete {target}")
            return ActionPlan(
                intent="delete_file",
                confidence=0.96,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Delete {target} (requires approval)",
            )

        # 4. create_dir
        m = re.match(
            r"^(?:please\s+)?(?:create|make|new)\s+(?:a\s+)?(?:directory|folder|dir)\s+(?:named\s+|called\s+|at\s+)?(.+)$",
            low,
        )
        if m:
            target = _clean_arg(text[m.start(1) : m.end(1)])
            step = _make_step(self.security, "create_dir", {"path": target}, f"Create directory {target}")
            return ActionPlan(
                intent="create_dir",
                confidence=0.96,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Create directory {target}",
            )

        # 5. rename_file
        m = re.match(
            r"^(?:please\s+)?rename\s+(?:file\s+)?(.+?)\s+(?:to|as)\s+(.+)$",
            text,
            flags=re.IGNORECASE,
        )
        if m:
            src = _clean_arg(m.group(1))
            new_name = _clean_arg(m.group(2))
            step = _make_step(
                self.security,
                "rename_file",
                {"path": src, "new_name": new_name},
                f"Rename {src} to {new_name}",
            )
            return ActionPlan(
                intent="rename_file",
                confidence=0.96,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Rename {src} to {new_name}",
            )

        # 6. move_file
        m = re.match(
            r"^(?:please\s+)?move\s+(?:file\s+)?(.+?)\s+(?:to|into)\s+(.+)$",
            text,
            flags=re.IGNORECASE,
        )
        if m:
            src = _clean_arg(m.group(1))
            dst = _clean_arg(m.group(2))
            step = _make_step(
                self.security,
                "move_file",
                {"path": src, "destination": dst},
                f"Move {src} to {dst}",
            )
            return ActionPlan(
                intent="move_file",
                confidence=0.96,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Move {src} to {dst}",
            )

        # 7. copy_file
        m = re.match(
            r"^(?:please\s+)?copy\s+(?:file\s+)?(.+?)\s+(?:to|into)\s+(.+)$",
            text,
            flags=re.IGNORECASE,
        )
        if m:
            src = _clean_arg(m.group(1))
            dst = _clean_arg(m.group(2))
            step = _make_step(
                self.security,
                "copy_file",
                {"path": src, "destination": dst},
                f"Copy {src} to {dst}",
            )
            return ActionPlan(
                intent="copy_file",
                confidence=0.96,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Copy {src} to {dst}",
            )

        # 8. search_files
        m = re.match(
            r"^(?:please\s+)?(?:search|find|locate|look\s+for)\s+(?:files?\s+)?(?:matching\s+|named\s+)?(.+?)(?:\s+in\s+(.+))?$",
            text,
            flags=re.IGNORECASE,
        )
        if m and not re.search(r"\b(memory|history|past|conversations?)\b", low):
            q = _clean_arg(m.group(1))
            directory = _clean_arg(m.group(2)) if m.group(2) else "."
            ext_match = re.search(r"\.([a-z0-9]{1,8})\b", q, flags=re.IGNORECASE)
            params: dict[str, Any] = {"directory": directory, "query": q}
            if ext_match and q.startswith("*."):
                params["extension"] = f".{ext_match.group(1)}"
                params["query"] = ""
            step = _make_step(self.security, "search_files", params, f"Search files for '{q}' in {directory}")
            return ActionPlan(
                intent="search_files",
                confidence=0.93,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Search files for '{q}'",
            )

        # 9. search_memory
        m = re.match(
            r"^(?:please\s+)?(?:search|find|recall|check)\s+(?:my\s+)?(?:memory|history|past\s+tasks|conversations?)(?:\s+(?:for|about)\s+(.+))?$",
            text,
            flags=re.IGNORECASE,
        )
        if m:
            q = _clean_arg(m.group(1)) if m.group(1) else ""
            step = _make_step(self.security, "search_memory", {"query": q}, f"Search memory for '{q}'")
            return ActionPlan(
                intent="search_memory",
                confidence=0.95,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Search memory{': ' + q if q else ''}",
            )

        # 10. create_doc
        m = re.match(
            r"^(?:please\s+)?(?:create|generate|write|export|make)\s+(?:a\s+)?(pdf|docx|word|txt|text|document|report|notes?)\s+(?:about|on|titled|called|for)?\s*(.+)$",
            text,
            flags=re.IGNORECASE,
        )
        if m:
            fmt_raw = m.group(1).lower()
            fmt = "docx" if fmt_raw in ("docx", "word") else ("txt" if fmt_raw in ("txt", "text") else "pdf")
            title = _clean_arg(m.group(2)) or "Untitled Document"
            mode = "research" if "research" in low else ("ai" if "ai" in low else "fast")
            step = _make_step(
                self.security,
                "create_doc",
                {"title": title, "format": fmt, "mode": mode, "content": title},
                f"Generate {fmt.upper()} document '{title}'",
            )
            return ActionPlan(
                intent="create_doc",
                confidence=0.94,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Generate {fmt.upper()} document '{title}'",
            )

        # 11. scrape_web
        m = re.match(
            r"^(?:please\s+)?(?:scrape|extract|fetch\s+content\s+from)\s+(https?://\S+|\S+\.\S+)$",
            text,
            flags=re.IGNORECASE,
        )
        if m:
            url = _clean_arg(m.group(1))
            if not url.startswith(("http://", "https://")):
                url = f"https://{url}"
            step = _make_step(self.security, "scrape_web", {"url": url, "save": True}, f"Scrape {url}")
            return ActionPlan(
                intent="scrape_web",
                confidence=0.96,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Scrape {url}",
            )

        # 12. browse_web
        m = re.match(
            r"^(?:please\s+)?(?:browse|visit|open\s+(?:url|website|site|page)|go\s+to)\s+(https?://\S+|[a-z0-9.-]+\.[a-z]{2,}(?:/\S*)?)$",
            text,
            flags=re.IGNORECASE,
        )
        if m:
            url = _clean_arg(m.group(1))
            if not url.startswith(("http://", "https://")):
                url = f"https://{url}"
            step = _make_step(self.security, "browse_web", {"url": url}, f"Open URL {url}")
            return ActionPlan(
                intent="browse_web",
                confidence=0.95,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Open {url} in browser",
            )

        # 13. summarize
        m = re.match(r"^(?:please\s+)?summarize\s+(.+)$", text, flags=re.IGNORECASE)
        if m:
            target = _clean_arg(m.group(1))
            params = {"url": target} if target.startswith(("http://", "https://")) else {"text": target}
            step = _make_step(self.security, "summarize", params, "Summarize content")
            return ActionPlan(
                intent="summarize",
                confidence=0.94,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary="Summarize provided content",
            )

        # 14. keyboard_op
        m = re.match(r"^(?:please\s+)?type\s+[\"']?(.+?)[\"']?$", text, flags=re.IGNORECASE)
        if m:
            to_type = m.group(1)
            step = _make_step(
                self.security,
                "keyboard_op",
                {"action": "type_text", "text": to_type},
                f"Type text ({len(to_type)} chars)",
            )
            return ActionPlan(
                intent="keyboard_op",
                confidence=0.95,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary="Type text via keyboard (requires approval)",
            )
        m = re.match(r"^(?:please\s+)?press\s+(?:shortcut\s+|keys?\s+)?([a-z0-9+\s]+)$", low)
        if m:
            keys = [k.strip() for k in re.split(r"[+\s]+", m.group(1)) if k.strip()]
            if keys:
                step = _make_step(
                    self.security,
                    "keyboard_op",
                    {"action": "press_shortcut", "keys": keys},
                    f"Press shortcut {'+'.join(keys)}",
                )
                return ActionPlan(
                    intent="keyboard_op",
                    confidence=0.94,
                    source="deterministic",
                    steps=[step],
                    raw_query=text,
                    summary=f"Press shortcut {'+'.join(keys)}",
                )

        # 15. mouse_op
        m = re.match(
            r"^(?:please\s+)?(click|double[\s_-]?click|right[\s_-]?click|move\s+mouse)\s*(?:at\s+)?(\d+)?[,\s]*(\d+)?$",
            low,
        )
        if m:
            raw_act = m.group(1).replace("-", "_").replace(" ", "_")
            act = "move" if "move" in raw_act else raw_act
            params = {"action": act}
            if m.group(2) and m.group(3):
                params["x"] = int(m.group(2))
                params["y"] = int(m.group(3))
            step = _make_step(self.security, "mouse_op", params, f"Mouse {act}")
            return ActionPlan(
                intent="mouse_op",
                confidence=0.93,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Mouse {act} (requires approval)",
            )

        # 16. close_app
        m = re.match(r"^(?:please\s+)?(?:close|quit|exit|kill|stop)\s+(?:app\s+|application\s+)?(.+)$", text, flags=re.IGNORECASE)
        if m:
            app_name = _clean_arg(m.group(1))
            step = _make_step(self.security, "close_app", {"app_name": app_name}, f"Close {app_name}")
            return ActionPlan(
                intent="close_app",
                confidence=0.94,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Close {app_name} (requires approval)",
            )

        # 17. open_file (when path has extension or path separator)
        m = re.match(r"^(?:please\s+)?(?:open|view|show)\s+(?:file\s+)?(.+)$", text, flags=re.IGNORECASE)
        if m:
            target = _clean_arg(m.group(1))
            if re.search(r"([\\/]|^[a-zA-Z]:|\.[a-zA-Z0-9]{1,6}$)", target):
                step = _make_step(self.security, "open_file", {"path": target}, f"Open file {target}")
                return ActionPlan(
                    intent="open_file",
                    confidence=0.93,
                    source="deterministic",
                    steps=[step],
                    raw_query=text,
                    summary=f"Open file {target}",
                )
            # 18. open_app
            step = _make_step(self.security, "open_app", {"app_name": target}, f"Launch {target}")
            return ActionPlan(
                intent="open_app",
                confidence=0.93,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Launch {target}",
            )

        m = re.match(r"^(?:please\s+)?(?:launch|start|run)\s+(?:app\s+|application\s+)?(.+)$", text, flags=re.IGNORECASE)
        if m:
            target = _clean_arg(m.group(1))
            step = _make_step(self.security, "open_app", {"app_name": target}, f"Launch {target}")
            return ActionPlan(
                intent="open_app",
                confidence=0.93,
                source="deterministic",
                steps=[step],
                raw_query=text,
                summary=f"Launch {target}",
            )

        # 19. Late bare "I need X" / "I want X". The guards are deliberate:
        # "I need to delete a file" and "I need help with math" must fall through
        # to chat instead of being swallowed into open_app/open_file.
        m = re.match(r"^i\s+(?:need|want)\s+(.+?)\s*[.!?]*$", low)
        if m:
            target = _strip_app_filler(text[m.start(1) : m.end(1)])
            guarded_prefixes = ("to ", "help", "you ", "your ", "some ", "more ", "information", "info")
            if target and not target.casefold().startswith(guarded_prefixes):
                close_match = re.match(r"^(close|quit|kill|stop)\s+(.+)$", target, flags=re.IGNORECASE)
                if close_match:
                    remainder = _strip_app_filler(close_match.group(2))
                    if remainder:
                        step = _make_step(self.security, "close_app", {"app_name": remainder}, f"Close {remainder}")
                        return ActionPlan(
                            intent="close_app",
                            confidence=0.85,
                            source="deterministic",
                            steps=[step],
                            raw_query=text,
                            summary=f"Close {remainder} (requires approval)",
                        )
                else:
                    step = _make_step(self.security, "open_app", {"app_name": target}, f"Launch {target}")
                    return ActionPlan(
                        intent="open_app",
                        confidence=0.85,
                        source="deterministic",
                        steps=[step],
                        raw_query=text,
                        summary=f"Launch {target}",
                    )

        return None
