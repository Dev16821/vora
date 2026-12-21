"""Standalone interactive command-line interface for VORA application control."""

from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, TextIO
from uuid import uuid4

from backend.app.db import DEFAULT_DB_PATH, Database
from backend.app.models import (
    ActionPlan,
    ActionStep,
    ApprovalRequest,
    PermissionLevel,
    SettingsUpdate,
    TaskState,
)
from backend.app.nlu import HybridNLU
from backend.app.orchestrator import TaskOrchestrator
from backend.app.security import SecurityManager
from backend.engines import app_control, web_bridge
from backend.engines.local_ai import OllamaAdapter


BANNER = """VORA - Voice Operated Assistant

VORA is ready. Type a command or 'help'."""


def _load_engine(name: str) -> Any:
    """Lazily import an engine module so CLI startup stays light."""
    return importlib.import_module(f"backend.engines.{name}")



class VoraCLI:
    def __init__(
        self,
        db: Optional[Database] = None,
        input_fn: Callable[[str], str] = input,
        output: TextIO = sys.stdout,
    ) -> None:
        self.db = db or Database(DEFAULT_DB_PATH)
        self.input_fn = input_fn
        self.output = output
        self.security = SecurityManager()
        self.orchestrator = TaskOrchestrator(self.db, self.security)
        settings = self.db.get_settings()
        configured_model = settings.local_ai_model
        if configured_model == "llama3.2:3b":
            configured_model = OllamaAdapter.DEFAULT_MODEL
        self.llm = OllamaAdapter(
            model=configured_model or OllamaAdapter.DEFAULT_MODEL,
            base_url=settings.local_ai_url,
            num_ctx=settings.num_ctx,
        )
        self._register_handlers()
        # The CLI uses deterministic NLU rules plus the Ollama chat fallback only:
        # there is no AI-to-action fallback, so a model can never synthesize a
        # system action in the terminal.
        self.nlu = HybridNLU(security=self.security, ai_fallback_fn=None)
        self.running = True

    def _register_handlers(self) -> None:
        def open_app(params: dict[str, object]) -> dict[str, object]:
            app_name = str(params["app_name"])
            self.db.record_activity(
                "CLI_APPLICATION_OPEN",
                application=app_name,
                detail=f"Opening application '{app_name}'",
                status="running",
                metadata={"operation": "open", "verified": False},
            )
            record = self.db.find_app(app_name)
            try:
                result = app_control.open_application(
                    app_name,
                    registered_app=record,
                )
            except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
                self.db.record_activity(
                    "CLI_APPLICATION_OPEN",
                    application=app_name,
                    detail=str(exc),
                    status="failed",
                    metadata={"operation": "open", "verified": False, "error": str(exc)},
                )
                raise

            if result.get("verified") and record:
                self.db.mark_app_opened(str(record["id"]), str(result.get("process_name") or ""))
            self.db.record_activity(
                "CLI_APPLICATION_OPEN",
                application=str(result.get("display_name") or app_name),
                detail=(
                    f"Verified launch via {result.get('method', 'unknown')}: "
                    f"{result.get('verification_detail', 'unconfirmed')}"
                ),
                status="success" if result.get("verified") else "failed",
                metadata={
                    "operation": "open",
                    "verified": bool(result.get("verified")),
                    "verification_status": result.get("verification_detail"),
                    "pid": result.get("pid"),
                },
            )
            return result

        def close_app(params: dict[str, object]) -> dict[str, object]:
            app_name = str(params["app_name"])
            record = self.db.find_app(app_name)
            try:
                result = app_control.close_application(
                    app_name,
                    pid=params.get("pid") if isinstance(params.get("pid"), int) else None,
                    target_identifier=str(record["executable"]) if record else None,
                    expected_process_name=str(record["last_process_name"]) if record else None,
                )
            except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
                self.db.record_activity(
                    "CLI_APPLICATION_CLOSE",
                    application=app_name,
                    detail=str(exc),
                    status="failed",
                    metadata={"operation": "close", "verified": False, "error": str(exc)},
                )
                raise

            self.db.record_activity(
                "CLI_APPLICATION_CLOSE",
                application=app_name,
                detail=str(result.get("error") or result.get("verification_status") or ""),
                status="success" if result.get("verified") else "failed",
                metadata={
                    "operation": "close",
                    "verified": bool(result.get("verified")),
                    "verification_status": result.get("verification_status"),
                    "pid": result.get("pid"),
                },
            )
            return result

        def scrape_web(params: dict[str, object]) -> dict[str, object]:
            url = str(params["url"])
            result = web_bridge.scrape_url(url, save=bool(params.get("save", True)))
            self.db.record_activity(
                "CLI_WEB_SCRAPE",
                application="",
                detail=(
                    f"Scraped {result.get('url', url)}"
                    if result.get("ok")
                    else str(result.get("error") or "Web scraping failed")
                ),
                status="success" if result.get("ok") else "failed",
                metadata={
                    "operation": "scrape",
                    "verified": bool(result.get("ok")),
                    "url": url,
                    "saved_path": result.get("saved_path"),
                },
            )
            return result

        def open_file(params: dict[str, object]) -> object:
            return _load_engine("file_manager").open_file(str(params["path"]))

        def search_files(params: dict[str, object]) -> object:
            return _load_engine("file_manager").search_files(
                directory=str(params.get("directory") or "."),
                query=str(params.get("query") or ""),
                extension=params.get("extension"),
                max_results=int(params.get("max_results") or 100),
            )

        def create_dir(params: dict[str, object]) -> object:
            return _load_engine("file_manager").create_directory(str(params["path"]))

        def rename_file(params: dict[str, object]) -> object:
            return _load_engine("file_manager").rename_file(
                str(params["path"]), str(params["new_name"])
            )

        def move_file(params: dict[str, object]) -> object:
            return _load_engine("file_manager").move_file(
                str(params["path"]), str(params["destination"])
            )

        def copy_file(params: dict[str, object]) -> object:
            return _load_engine("file_manager").copy_file(
                str(params["path"]), str(params["destination"])
            )

        def delete_file(params: dict[str, object]) -> object:
            return _load_engine("file_manager").delete_file(str(params["path"]))

        def organize_files(params: dict[str, object]) -> object:
            fm = _load_engine("file_manager")
            plan = fm.build_organize_plan(str(params["directory"]))
            if bool(params.get("execute", True)):
                return fm.execute_organize_plan(plan, approved=True)
            return plan

        def create_doc(params: dict[str, object]) -> object:
            settings = self.db.get_settings()
            result = _load_engine("doc_gen").generate_document(
                title=str(params["title"]),
                content=str(params.get("content") or ""),
                fmt=str(params.get("format") or "pdf"),
                mode=str(params.get("mode") or "fast"),
                topic=params.get("topic"),
                url=params.get("url"),
                output_dir=settings.output_dir,
            )
            if isinstance(result, dict) and result.get("ok"):
                self.db.record_document(
                    title=result.get("title", params["title"]),
                    fmt=result.get("format", params.get("format", "pdf")),
                    path=result.get("path", ""),
                    mode=str(params.get("mode") or "fast"),
                    size_bytes=int(result.get("size_bytes", 0)),
                )
            return result

        def browse_web(params: dict[str, object]) -> object:
            return web_bridge.open_url(str(params["url"]))

        def summarize(params: dict[str, object]) -> object:
            text = str(params.get("text") or params.get("topic") or "")
            result = self.llm.generate(f"Summarize concisely:\n{text}")
            return {
                "ok": bool(result.get("ok")),
                "summary": str(result.get("text") or ""),
                "error": result.get("error"),
            }

        def screenshot(params: dict[str, object]) -> object:
            return _load_engine("desktop_vision").capture_screenshot(
                save_path=params.get("save_path"),
                ocr=bool(params.get("ocr", False)),
            )

        def keyboard_op(params: dict[str, object]) -> object:
            engine = _load_engine("input_control")
            act = str(params.get("action") or "")
            if act == "type_text":
                return engine.type_text(str(params.get("text") or ""))
            if act == "press_shortcut":
                return engine.press_shortcut(list(params.get("keys") or []))
            if act == "select_all":
                return engine.select_all()
            if act == "copy":
                return engine.copy()
            if act == "paste":
                return engine.paste()
            raise ValueError(f"Unsupported keyboard action: {act}")

        def mouse_op(params: dict[str, object]) -> object:
            engine = _load_engine("input_control")
            act = str(params.get("action") or "")
            if act == "move":
                return engine.move_mouse(int(params.get("x") or 0), int(params.get("y") or 0))
            if act in ("click", "double_click", "right_click"):
                clicks = 2 if act == "double_click" else int(params.get("clicks") or 1)
                button = "right" if act == "right_click" else str(params.get("button") or "left")
                return engine.click(x=params.get("x"), y=params.get("y"), clicks=clicks, button=button)
            if act == "scroll":
                return engine.scroll(
                    clicks=int(params.get("clicks") or 1), x=params.get("x"), y=params.get("y")
                )
            if act == "drag":
                return engine.drag(
                    int(params.get("x") or 0),
                    int(params.get("y") or 0),
                    int(params.get("to_x") or 0),
                    int(params.get("to_y") or 0),
                )
            raise ValueError(f"Unsupported mouse action: {act}")

        def search_memory(params: dict[str, object]) -> dict[str, object]:
            items = self.db.search_memory(
                query=str(params.get("query") or ""), category=params.get("category")
            )
            return {
                "ok": True,
                "count": len(items),
                "items": [item.model_dump() for item in items[:25]],
            }

        self.security.register_handler("open_app", open_app)
        self.security.register_handler("close_app", close_app)
        self.security.register_handler("scrape_web", scrape_web)
        self.security.register_handler("open_file", open_file)
        self.security.register_handler("search_files", search_files)
        self.security.register_handler("create_dir", create_dir)
        self.security.register_handler("rename_file", rename_file)
        self.security.register_handler("move_file", move_file)
        self.security.register_handler("copy_file", copy_file)
        self.security.register_handler("delete_file", delete_file)
        self.security.register_handler("organize_files", organize_files)
        self.security.register_handler("create_doc", create_doc)
        self.security.register_handler("browse_web", browse_web)
        self.security.register_handler("summarize", summarize)
        self.security.register_handler("screenshot", screenshot)
        self.security.register_handler("keyboard_op", keyboard_op)
        self.security.register_handler("mouse_op", mouse_op)
        self.security.register_handler("search_memory", search_memory)

    def write(self, message: str = "") -> None:
        print(message, file=self.output)

    def refresh_applications(self) -> list[dict[str, object]]:
        discovered = app_control.discover_installed_applications(include_uwp=True, refresh=True)
        self.db.sync_discovered_apps(discovered)
        applications = self._combined_application_list(discovered)
        self.db.record_activity(
            "CLI_APPLICATION_REFRESH",
            detail=f"Refreshed application registry; found {len(applications)} applications.",
            status="success",
            metadata={
                "operation": "refresh",
                "verified": True,
                "application_count": len(applications),
            },
        )
        return applications

    def _combined_application_list(
        self,
        discovered: Optional[Iterable[dict[str, object]]] = None,
    ) -> list[dict[str, object]]:
        if discovered is None:
            discovered = app_control.discover_installed_applications(include_uwp=True, refresh=False)
            self.db.sync_discovered_apps(list(discovered))

        applications: dict[str, dict[str, object]] = {}
        for app in discovered:
            name = str(app.get("display_name") or "").strip()
            if name:
                applications[name.casefold()] = app
        for row in self.db.list_custom_apps():
            applications[str(row["name"]).casefold()] = {
                "display_name": row["name"],
                "aliases": json.loads(row.get("aliases_json") or "[]"),
                "application_type": row.get("application_type") or "win32",
                "launch_identifier": row.get("executable") or "",
                "discovery_source": row.get("discovery_source") or "custom",
            }
        return sorted(applications.values(), key=lambda item: str(item["display_name"]).casefold())

    def _normalize_app_query(self, query: str) -> str:
        """Strip filler words from a natural-language application query."""
        cleaned = query.strip().strip("\"'").strip()
        while True:
            updated = re.sub(
                r"[\s,]*(?:for me|please|now)$", "", cleaned, flags=re.IGNORECASE
            ).strip()
            if updated == cleaned:
                break
            cleaned = updated
        return re.sub(r"^the\s+", "", cleaned, flags=re.IGNORECASE).strip()

    def resolve_application(self, query: str, refresh: bool = False) -> tuple[Optional[str], Optional[str]]:
        query = self._normalize_app_query(query)
        cleaned = app_control.validate_application_alias(query)
        key = cleaned.casefold()

        # Generic browser phrases resolve to the system default browser before
        # any database or discovery lookup, so unrelated PATH executables
        # (browser_broker, browserexport) can never make 'browser' ambiguous.
        if app_control.is_generic_browser_reference(key):
            try:
                descriptor = app_control.resolve_default_browser()
            except FileNotFoundError as exc:
                return None, str(exc)
            return str(descriptor["display_name"]), None

        exact = self.db.find_app(cleaned)
        if exact:
            return str(exact["name"]), None

        if refresh:
            self.refresh_applications()
            exact = self.db.find_app(cleaned)
            if exact:
                return str(exact["name"]), None
        else:
            exact = self.db.find_app(cleaned)
            if exact:
                return str(exact["name"]), None

        applications = self._combined_application_list()
        matches: list[str] = []
        for app in applications:
            name = str(app["display_name"])
            aliases = [str(alias).casefold() for alias in app.get("aliases", [])]
            if name.casefold() == key or key in aliases:
                matches.append(name)
            elif key in name.casefold():
                matches.append(name)
            elif len(name.casefold()) >= 4 and key.startswith(name.casefold()):
                matches.append(name)
        matches = list(dict.fromkeys(matches))
        if len(matches) == 1:
            return matches[0], None
        if len(matches) > 1:
            return None, f"Ambiguous application name '{cleaned}'. Matches: {', '.join(matches)}"
        return None, f"Application '{cleaned}' was not found."

    def _submit_application_action(
        self,
        action_id: str,
        app_name: str,
        pid: Optional[int] = None,
    ) -> dict[str, object]:
        params: dict[str, object] = {"app_name": app_name}
        if pid is not None:
            params["pid"] = pid
        return self._submit_action(action_id, params)

    def _submit_action(
        self,
        action_id: str,
        params: dict[str, object],
    ) -> dict[str, object]:
        spec = self.security.get_spec(action_id)
        plan = ActionPlan(
            intent=action_id,
            confidence=1.0,
            source="deterministic",
            raw_query=f"{action_id} {params}",
            summary=f"{action_id}",
            steps=[
                ActionStep(
                    step_id=f"step-{uuid4().hex[:8]}",
                    action_id=action_id,
                    params=params,
                    description=f"{action_id}",
                    permission=spec.permission,
                    requires_approval=spec.permission == PermissionLevel.CONFIRM,
                )
            ],
        )
        task = self.orchestrator.submit_plan(plan, auto_run=True)
        if task.status == TaskState.AWAITING_APPROVAL:
            request = task.pending_approval
            prompt = self._approval_prompt(request)
            try:
                answer = self.input_fn(prompt)
            except (EOFError, KeyboardInterrupt):
                # Piped or aborted input must never approve a destructive action.
                answer = ""
            approved = answer.strip().casefold() in {"y", "yes"}
            task = self.orchestrator.approve_task(
                task.task_id,
                approved=approved,
                reason=None if approved else "Cancelled by user",
            )
            if task.status == TaskState.CANCELLED:
                return {"ok": False, "cancelled": True, "message": "Action cancelled."}
        step = task.steps[0] if task.steps else None
        if task.status != TaskState.COMPLETED:
            error = task.error or (step.error if step else "Action could not be completed.")
            raise RuntimeError(error)
        result = step.result if step else {}
        return result if isinstance(result, dict) else {"ok": bool(result), "verified": bool(result)}

    def _approval_prompt(self, request: Optional[ApprovalRequest]) -> str:
        description = request.description if request else "this action"
        params = request.params if request else {}
        details = ", ".join(f"{key}={value}" for key, value in params.items())
        suffix = f" ({details})" if details else ""
        return f"{description}{suffix}. Approve? [y/N] "

    def open_application(self, query: str) -> None:
        if not query.strip():
            self.write("Usage: open <application name>")
            return
        resolved, error = self.resolve_application(query, refresh=True)
        if error:
            self.write(error)
            return
        assert resolved is not None
        self.write(f"Opening {resolved}...")
        try:
            result = self._submit_application_action("open_app", resolved)
        except Exception as exc:
            self.write(f"Failed to open {resolved}: {exc}")
            return
        if result.get("cancelled"):
            self.write("Open cancelled.")
            return
        if result.get("verified"):
            self.write(f"Successfully launched {resolved}.")
        else:
            status = result.get("verification_detail") or result.get("error") or "launch not verified"
            self.write(f"Launch requested for {resolved}, but verification failed: {status}")

    def close_application(self, query: str) -> None:
        if not query.strip():
            self.write("Usage: close <application name>")
            return
        pid_match = re.search(r"\s+(\d+)$", query.strip())
        pid = int(pid_match.group(1)) if pid_match else None
        app_query = query.strip()[:pid_match.start()].strip() if pid_match else query
        resolved, error = self.resolve_application(app_query)
        if error:
            self.write(error)
            return
        assert resolved is not None
        try:
            result = self._submit_application_action("close_app", resolved, pid=pid)
        except Exception as exc:
            self.write(f"Failed to close {resolved}: {exc}")
            return
        if result.get("cancelled"):
            self.write("Close cancelled.")
            return
        if result.get("verified"):
            self.write(f"{resolved} closed successfully.")
        else:
            status = result.get("verification_status") or result.get("error") or "close not verified"
            self.write(f"Close requested for {resolved}, but verification failed: {status}")

    def list_applications(self) -> None:
        applications = self._combined_application_list()
        if not applications:
            self.write("No applications are registered or discovered.")
            return
        for index, app in enumerate(applications, start=1):
            name = str(app["display_name"])
            aliases = app.get("aliases", [])
            alias_text = f" (aliases: {', '.join(map(str, aliases))})" if aliases else ""
            self.write(f"{index}. {name}{alias_text}")

    def list_running_applications(self) -> None:
        running = app_control.list_running_apps(include_background=False)
        visible: dict[str, dict[str, object]] = {}
        for app in running:
            title = str(app.get("window_title") or "").strip()
            name = str(app.get("name") or "").strip()
            label = title or name
            if label and app.get("has_window"):
                visible.setdefault(label.casefold(), {"name": label, "pid": app["pid"]})
        if not visible:
            self.write("No visible running applications found.")
            return
        for index, app in enumerate(visible.values(), start=1):
            self.write(f"{index}. {app['name']} (PID {app['pid']})")

    def scrape_url(self, url: str) -> None:
        if not url.strip():
            self.write("Usage: scrape <http:// or https:// URL>")
            return
        clean_url = url.strip()
        self.write(f"Scraping {clean_url}...")
        try:
            result = self._submit_action(
                "scrape_web",
                {"url": clean_url, "save": True},
            )
        except Exception as exc:
            self.write(f"Failed to scrape {clean_url}: {exc}")
            return
        if not result.get("ok"):
            self.write(f"Scrape failed: {result.get('error') or 'Unknown error'}")
            return
        title = str(result.get("title") or "Untitled")
        summary = str(result.get("summary") or "")
        saved_path = result.get("saved_path")
        self.write(f"Scraped successfully: {title}")
        if summary:
            self.write(summary)
        if saved_path:
            self.write(f"Saved to: {saved_path}")

    def list_saved_scrapes(self) -> None:
        entries = web_bridge.get_saved_scrapes(limit=50)
        if not entries:
            self.write("No saved web scrapes found.")
            return
        for index, entry in enumerate(entries, start=1):
            url = str(entry.get("url") or "")
            title = str(entry.get("title") or "Untitled")
            self.write(f"{index}. {title} - {url}")

    def llm_status(self) -> None:
        status = self.llm.status()
        if not status["available"]:
            self.write(f"Ollama is unavailable: {status['error'] or 'server not reachable'}")
            return
        self.write(f"VORA model: {status['model']}")
        self.write("Downloaded models:")
        for model in status["models"]:
            self.write(f"- {model}")

    def set_llm_model(self, model: str) -> None:
        if not model.strip():
            self.write("Usage: llm model <downloaded Ollama model name>")
            return
        result = self.llm.set_model(model.strip())
        if not result["ok"]:
            self.write(str(result["error"]))
            return
        self.db.update_settings(SettingsUpdate(local_ai_model=result["model"]))
        self.write(f"VORA model set to {result['model']}.")

    def ask_llm(self, prompt: str) -> None:
        if not prompt.strip():
            self.write("Usage: ask <question or instruction>")
            return
        self.write(f"Thinking with {self.llm.model}...")
        result = self.llm.generate(prompt)
        if not result["ok"]:
            self.write(f"LLM failed: {result['error']}")
            return
        text = str(result["text"]).strip()
        self.write(text or "The model returned an empty response.")
        self.db.record_activity(
            "CLI_LLM_RESPONSE",
            detail=f"Generated response with {self.llm.model}",
            status="success",
            metadata={
                "operation": "llm",
                "verified": True,
                "model": self.llm.model,
                "prompt_length": len(prompt),
                "response_length": len(text),
            },
        )

    def capabilities(self) -> None:
        self.write(
            "VORA can open and close applications, manage files (open, search, create, "
            "rename, move, copy, delete, organize), generate documents, browse and scrape "
            "the web, summarize content, take screenshots, control the keyboard and mouse "
            "with confirmation, search its local memory, and answer questions with a local "
            "Ollama model. Type 'help' for supported commands."
        )

    def _looks_conversational(self, text: str) -> bool:
        return bool(re.search(r"\s", text)) or text.rstrip().endswith(("?", ".", "!"))

    def _handle_chat(self, prompt: str) -> None:
        if not prompt.strip():
            return
        # ask_llm prints the model line, handles offline failures, and records activity.
        self.ask_llm(prompt)

    def _report_result(self, action_id: str, result: object) -> None:
        if isinstance(result, dict):
            if result.get("cancelled"):
                self.write("Action cancelled.")
            elif result.get("error"):
                self.write(f"{action_id} failed: {result['error']}")
            elif result.get("summary"):
                self.write(str(result["summary"]))
            elif result.get("path"):
                self.write(f"{action_id}: {result['path']}")
            else:
                self.write(f"{action_id}: {json.dumps(result, default=str)[:500]}")
        else:
            self.write(f"{action_id}: {result}")

    def _dispatch_plan(self, plan: ActionPlan) -> None:
        if plan.intent == "capabilities":
            self.capabilities()
            return
        if plan.intent == "list_apps":
            self.list_applications()
            return
        if plan.intent == "list_running_apps":
            self.list_running_applications()
            return
        if not plan.steps:
            self._handle_chat(plan.raw_query or "")
            return
        if len(plan.steps) == 1 and plan.steps[0].action_id == "open_app":
            self.open_application(str(plan.steps[0].params.get("app_name") or ""))
            return
        if len(plan.steps) == 1 and plan.steps[0].action_id == "close_app":
            step = plan.steps[0]
            query = str(step.params.get("app_name") or "")
            if isinstance(step.params.get("pid"), int):
                query = f"{query} {step.params['pid']}"
            self.close_application(query)
            return
        for step in plan.steps:
            try:
                result = self._submit_action(step.action_id, dict(step.params))
            except Exception as exc:
                self.write(f"{step.action_id} failed: {exc}")
                return
            self._report_result(step.action_id, result)
            if isinstance(result, dict) and result.get("cancelled"):
                break

    def help(self) -> None:
        self.write(
            """Supported commands:
  open <application name>       Open an application (example: open notepad)
  close <application name>      Close an application gracefully (example: close notepad)
  close <application name> <PID> Close a specific instance (example: close notepad 24952)
  show running applications     List visible running applications
  list applications             List registered and discovered applications
  refresh applications          Refresh the application registry
  scrape <URL>                  Scrape and save a webpage
  list scrapes                  List locally saved scrapes
  llm status                    Check Ollama and downloaded models
  llm model <name>              Select a downloaded Ollama model
  ask <prompt>                  Ask the selected local Ollama model
  or just type naturally       e.g. 'can you open notepad?' or 'explain neural networks'
  help                          Show this command list
  exit                          Shut down VORA"""
        )

    def execute(self, command: str) -> bool:
        stripped = command.strip()
        if not stripped:
            return True
        low = stripped.casefold()
        if low in {"exit", "quit"}:
            return False
        if low == "help":
            self.help()
        elif low == "show running applications":
            self.list_running_applications()
        elif low in {"list applications", "applications"}:
            self.list_applications()
        elif low in {"refresh applications", "refresh"}:
            applications = self.refresh_applications()
            self.write(f"Refreshed application registry. Found {len(applications)} applications.")
        elif low in {"list scrapes", "scrapes"}:
            self.list_saved_scrapes()
        elif low == "scrape":
            self.scrape_url("")
        elif low.startswith("scrape "):
            self.scrape_url(stripped[len("scrape "):].strip())
        elif low == "llm status":
            self.llm_status()
        elif low.startswith("llm model "):
            self.set_llm_model(stripped[len("llm model "):].strip())
        elif low == "llm":
            self.write("Usage: llm status or llm model <downloaded model name>")
        elif low.startswith("ask "):
            self.ask_llm(stripped[len("ask "):].strip())
        elif low == "ask":
            self.ask_llm("")
        elif low.startswith("open ") or low.startswith("launch "):
            prefix = "open " if low.startswith("open ") else "launch "
            self.open_application(stripped[len(prefix):].strip())
        elif low.startswith("close ") or low.startswith("quit "):
            prefix = "close " if low.startswith("close ") else "quit "
            self.close_application(stripped[len(prefix):].strip())
        else:
            # Backward compatible: explicit commands above win; only free-form
            # text reaches the NLU/chat path. A single unknown token still gets
            # the classic unknown-command message.
            plan = self.nlu.parse(stripped, use_ai_fallback=False)
            if plan.intent == "chat" and not plan.steps and not self._looks_conversational(stripped):
                self.write(f"Unknown command: '{stripped}'. Type 'help' for supported commands.")
            else:
                self._dispatch_plan(plan)
        return True

    def run(self) -> int:
        self.write(BANNER)
        while self.running:
            try:
                command = self.input_fn("VORA > ")
            except (EOFError, KeyboardInterrupt):
                self.write("\nShutting down VORA.")
                break
            if not self.execute(command):
                self.write("Shutting down VORA.")
                break
        self.db.close()
        return 0


def main() -> int:
    cli = VoraCLI()
    return cli.run()
