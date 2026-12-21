"""VORA FastAPI backend entrypoint — wires NLU, Security, Orchestrator, SQLite DB, and Engines."""

from __future__ import annotations

import json
import asyncio
import importlib
import subprocess
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import psutil
from fastapi import Body, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.app.db import DEFAULT_DB_PATH, Database
from backend.app.models import (
    ActivityItem,
    AppCloseRequest,
    AppLaunchRequest,
    AppRegisterRequest,
    ApprovalDecision,
    ChatRequest,
    ChatResponse,
    ComputerElementRequest,
    ComputerInstruction,
    ComputerSendRequest,
    ControlStatus,
    DocGenerateRequest,
    EmergencyStopRequest,
    FileOpRequest,
    FileOrganizeRequest,
    FileSearchRequest,
    InputActionRequest,
    MemorySearchResponse,
    Settings,
    SettingsUpdate,
    SystemMetrics,
    SystemStatus,
    TaskState,
    TaskStatus,
    VisionScreenshotRequest,
    VoiceSpeakRequest,
    VoiceTranscribeRequest,
    WebRequest,
    utc_now_iso,
)
from backend.app.nlu import HybridNLU
from backend.app.orchestrator import TaskOrchestrator
from backend.app.security import EmergencyStopError, SecurityError, SecurityManager

_START_TIME = time.time()


def _load_engine(name: str) -> Any:
    try:
        return importlib.import_module(f"backend.engines.{name}")
    except ImportError as exc:
        raise RuntimeError(f"Engine 'backend.engines.{name}' is not available: {exc}") from exc


def _try_load_engine(name: str) -> Optional[Any]:
    try:
        return importlib.import_module(f"backend.engines.{name}")
    except ImportError:
        return None


def _register_engine_handlers(security: SecurityManager, db: Database) -> None:
    """Bind allowlisted SecurityManager actions to backend/engines/* functions."""

    # Wire emergency stop checker into input_control if available
    ic = _try_load_engine("input_control")
    if ic and hasattr(ic, "set_emergency_stop_checker"):
        ic.set_emergency_stop_checker(security.is_emergency_stopped)

    def _handle_open_app(p: dict[str, Any]) -> Any:
        eng = _load_engine("app_control")
        app_name = p["app_name"]
        db.record_activity(
            event_type="APPLICATION_SEARCH_STARTED",
            status="running",
            application=app_name,
            detail=f"Searching installed applications for '{app_name}'",
            metadata={
                "requested_application": app_name,
                "operation": "launch",
                "result": "started",
                "verified": False,
            },
        )
        registered_app = db.find_app(app_name)
        needs_refresh = registered_app is None or (
            not bool(registered_app.get("is_custom"))
            and registered_app.get("application_type") != "uwp"
            and not Path(str(registered_app.get("executable") or "")).is_file()
        )
        if needs_refresh:
            discovered = eng.discover_installed_applications(include_uwp=True, refresh=True)
            db.sync_discovered_apps(discovered)
            discovery_matches = any(
                app_name.strip().casefold()
                in {
                    str(app.get("display_name") or "").casefold(),
                    *(str(alias).casefold() for alias in app.get("aliases", [])),
                }
                for app in discovered
            )
            registered_app = db.find_app(app_name) if discovery_matches or registered_app is None else None
        try:
            res = eng.open_application(
                app_name,
                p.get("args"),
                registered_app=registered_app,
            )
        except FileNotFoundError as exc:
            db.record_activity(
                event_type="APPLICATION_NOT_FOUND",
                status="failed",
                application=app_name,
                detail=f"Application '{app_name}' was not found",
                error=str(exc),
                metadata={
                    "requested_application": app_name,
                    "resolved_application": None,
                    "operation": "launch",
                    "result": "unavailable",
                    "verified": False,
                    "error": str(exc),
                },
            )
            raise
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            db.record_activity(
                event_type="APPLICATION_LAUNCH_FAILED",
                status="failed",
                application=app_name,
                detail=f"Failed to launch '{app_name}'",
                error=str(exc),
                metadata={
                    "requested_application": app_name,
                    "resolved_application": registered_app.get("name") if registered_app else None,
                    "operation": "launch",
                    "result": "failed",
                    "verified": False,
                    "error": str(exc),
                },
            )
            raise

        if res.get("verified") and registered_app:
            db.mark_app_opened(
                str(registered_app["id"]),
                str(res.get("process_name") or ""),
            )
        db.record_activity(
            event_type="APPLICATION_FOUND",
            status="success",
            application=res.get("display_name") or app_name,
            detail=f"Found {res.get('application_type', 'app')}: {res.get('launch_identifier', '')}",
            metadata={
                "requested_application": app_name,
                "resolved_application": res.get("display_name"),
                "operation": "resolve",
                "result": "found",
                "verified": True,
            },
        )
        if res.get("verified"):
            db.record_activity(
                event_type="APPLICATION_LAUNCH_SUCCESS",
                status="success",
                application=res.get("display_name") or app_name,
                detail=(
                    f"Launched via {res.get('method', 'unknown')} "
                    f"(verified=True, {res.get('verification_detail', '')})"
                ),
                metadata={
                    "requested_application": app_name,
                    "resolved_application": res.get("display_name"),
                    "operation": "launch",
                    "result": "success",
                    "verified": True,
                    "verification_status": res.get("verification_detail"),
                },
            )
        else:
            db.record_activity(
                event_type="APPLICATION_LAUNCH_UNCONFIRMED",
                status="failed",
                application=res.get("display_name") or app_name,
                detail=(
                    f"Launch requested via {res.get('method', 'unknown')} "
                    f"but not confirmed ({res.get('verification_detail', 'unconfirmed')})"
                ),
                error=str(res.get("error") or "Application launch could not be verified."),
                metadata={
                    "requested_application": app_name,
                    "resolved_application": res.get("display_name"),
                    "operation": "launch",
                    "result": "unconfirmed",
                    "verified": False,
                    "verification_status": res.get("verification_detail"),
                    "error": res.get("error"),
                },
            )
        return res

    def _handle_close_app(p: dict[str, Any]) -> Any:
        eng = _load_engine("app_control")
        app_name = p["app_name"]
        record = db.find_app(app_name)
        try:
            result = eng.close_application(
                app_name,
                pid=p.get("pid"),
                target_identifier=record.get("executable") if record else None,
                expected_process_name=record.get("last_process_name") if record else None,
            )
        except (FileNotFoundError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            db.record_activity(
                event_type="APPLICATION_CLOSE",
                status="failed",
                application=app_name,
                detail=f"Failed to close '{app_name}'",
                error=str(exc),
                metadata={
                    "requested_application": app_name,
                    "resolved_application": record.get("name") if record else None,
                    "operation": "close",
                    "result": "failed",
                    "verified": False,
                    "error": str(exc),
                },
            )
            raise

        db.record_activity(
            event_type="APPLICATION_CLOSE",
            status="success" if result.get("verified") else "needs_confirmation",
            application=app_name,
            detail=str(result.get("error") or result.get("verification_status") or ""),
            error=str(result.get("error") or ""),
            metadata={
                "requested_application": app_name,
                "resolved_application": record.get("name") if record else result.get("process_name"),
                "operation": result.get("operation", "close"),
                "result": "success" if result.get("verified") else "needs_confirmation",
                "verified": bool(result.get("verified")),
                "verification_status": result.get("verification_status"),
                "pid": result.get("pid"),
                "forced": bool(result.get("forced")),
            },
        )
        return result

    def _handle_open_file(p: dict[str, Any]) -> Any:
        return _load_engine("file_manager").open_file(p["path"])

    def _handle_search_files(p: dict[str, Any]) -> Any:
        return _load_engine("file_manager").search_files(
            directory=p.get("directory", "."),
            query=p.get("query", ""),
            extension=p.get("extension"),
            max_results=int(p.get("max_results", 100)),
        )

    def _handle_create_dir(p: dict[str, Any]) -> Any:
        return _load_engine("file_manager").create_directory(p["path"])

    def _handle_rename_file(p: dict[str, Any]) -> Any:
        return _load_engine("file_manager").rename_file(p["path"], p["new_name"])

    def _handle_move_file(p: dict[str, Any]) -> Any:
        return _load_engine("file_manager").move_file(p["path"], p["destination"])

    def _handle_copy_file(p: dict[str, Any]) -> Any:
        return _load_engine("file_manager").copy_file(p["path"], p["destination"])

    def _handle_delete_file(p: dict[str, Any]) -> Any:
        return _load_engine("file_manager").delete_file(p["path"])

    def _handle_organize_files(p: dict[str, Any]) -> Any:
        fm = _load_engine("file_manager")
        plan = p.get("plan") or fm.build_organize_plan(p["directory"])
        if p.get("execute", True):
            return fm.execute_organize_plan(plan, approved=True)
        return plan

    def _handle_create_doc(p: dict[str, Any]) -> Any:
        settings = db.get_settings()
        model = settings.local_ai_model
        ai = _try_load_engine("local_ai")
        if ai is not None and settings.local_ai_enabled:
            model = ai.resolve_model(model, settings.local_ai_url)
        res = _load_engine("doc_gen").generate_document(
            title=p["title"],
            content=p.get("content", ""),
            fmt=p.get("format", "pdf"),
            mode=p.get("mode", "fast"),
            topic=p.get("topic"),
            url=p.get("url"),
            output_dir=settings.output_dir,
            model=model,
            num_ctx=settings.num_ctx,
        )
        if isinstance(res, dict) and res.get("ok"):
            db.record_document(
                title=res.get("title", p["title"]),
                fmt=res.get("format", p.get("format", "pdf")),
                path=res.get("path", ""),
                mode=p.get("mode", "fast"),
                size_bytes=int(res.get("size_bytes", 0)),
            )
        return res

    def _handle_browse_web(p: dict[str, Any]) -> Any:
        res = _load_engine("web_bridge").open_url(p["url"])
        db.upsert_website(name=p["url"], url=p["url"], category="browsed")
        return res

    def _handle_scrape_web(p: dict[str, Any]) -> Any:
        res = _load_engine("web_bridge").scrape_url(p["url"], save=bool(p.get("save", True)))
        db.upsert_website(
            name=res.get("title") or p["url"] if isinstance(res, dict) else p["url"],
            url=p["url"],
            category="scraped",
        )
        return res

    def _handle_summarize(p: dict[str, Any]) -> Any:
        text = p.get("text") or p.get("topic") or ""
        if p.get("url") and not text:
            scraped = _load_engine("web_bridge").scrape_url(p["url"], save=False)
            text = scraped.get("summary") or " ".join(scraped.get("paragraphs", [])[:5])
        settings = db.get_settings()
        ai = _try_load_engine("local_ai")
        if settings.local_ai_enabled and ai is not None and _ai_url_allowed(settings):
            avail = ai.is_available(settings.local_ai_url)
            if avail.get("available"):
                out = ai.generate_text(
                    f"Summarize concisely:\n{text}",
                    model=settings.local_ai_model,
                    num_ctx=settings.num_ctx,
                    base_url=settings.local_ai_url,
                )
                if out.get("ok"):
                    return {"ok": True, "summary": out.get("text", ""), "source": "local_ai"}
        # Deterministic extractive fallback
        sentences = [s.strip() for s in text.replace("\n", " ").split(".") if s.strip()]
        summary = ". ".join(sentences[:3]) + ("." if sentences else "")
        return {"ok": True, "summary": summary or "Nothing to summarize.", "source": "extractive"}

    def _handle_screenshot(p: dict[str, Any]) -> Any:
        return _load_engine("desktop_vision").capture_screenshot(
            save_path=p.get("save_path"),
            ocr=bool(p.get("ocr", False)),
        )

    def _handle_keyboard_op(p: dict[str, Any]) -> Any:
        eng = _load_engine("input_control")
        if hasattr(eng, "set_emergency_stop_checker"):
            eng.set_emergency_stop_checker(security.is_emergency_stopped)
        act = p["action"]
        if act == "type_text":
            return eng.type_text(p.get("text", ""))
        if act == "press_shortcut":
            return eng.press_shortcut(p.get("keys", []))
        if act == "select_all":
            return eng.select_all()
        if act == "copy":
            return eng.copy()
        if act == "paste":
            return eng.paste()
        raise SecurityError(f"Unsupported keyboard action: {act}")

    def _handle_mouse_op(p: dict[str, Any]) -> Any:
        eng = _load_engine("input_control")
        if hasattr(eng, "set_emergency_stop_checker"):
            eng.set_emergency_stop_checker(security.is_emergency_stopped)
        act = p["action"]
        if act == "move":
            return eng.move_mouse(int(p.get("x", 0)), int(p.get("y", 0)))
        if act in ("click", "double_click", "right_click"):
            clicks = 2 if act == "double_click" else int(p.get("clicks", 1))
            button = "right" if act == "right_click" else str(p.get("button", "left"))
            return eng.click(x=p.get("x"), y=p.get("y"), clicks=clicks, button=button)
        if act == "scroll":
            return eng.scroll(clicks=int(p.get("clicks", 1)), x=p.get("x"), y=p.get("y"))
        if act == "drag":
            return eng.drag(int(p.get("x", 0)), int(p.get("y", 0)), int(p.get("to_x", 0)), int(p.get("to_y", 0)))
        raise SecurityError(f"Unsupported mouse action: {act}")

    def _handle_search_memory(p: dict[str, Any]) -> Any:
        items = db.search_memory(query=p.get("query", ""), category=p.get("category"))
        return {"ok": True, "count": len(items), "items": [i.model_dump() for i in items[:25]]}

    def _handle_computer_prepare(p: dict[str, Any]) -> Any:
        engine = _load_engine("computer_use")
        instruction = str(p["instruction"])
        plan = engine.planner.parse_instruction(instruction)
        if plan is None:
            raise ValueError("Could not turn the instruction into a safe computer-use plan.")
        result = engine.executor.PlanExecutor(
            security=security, cancel=security.is_emergency_stopped
        ).prepare(plan)
        if not result.get("ok"):
            raise RuntimeError(result.get("error") or "Computer-use preparation failed")
        token = result.get("token")
        if token:
            engine.executor.remember_prepared(instruction, token)
        return result

    def _handle_computer_send(p: dict[str, Any]) -> Any:
        engine = _load_engine("computer_use")
        instruction = str(p["instruction"])
        token = engine.executor.take_prepared(instruction)
        if not token:
            raise ValueError("No prepared message for this instruction; prepare it again.")
        return engine.executor.PlanExecutor(security=security).send(token)

    handlers = {
        "open_app": _handle_open_app,
        "close_app": _handle_close_app,
        "open_file": _handle_open_file,
        "search_files": _handle_search_files,
        "create_dir": _handle_create_dir,
        "rename_file": _handle_rename_file,
        "move_file": _handle_move_file,
        "copy_file": _handle_copy_file,
        "delete_file": _handle_delete_file,
        "organize_files": _handle_organize_files,
        "create_doc": _handle_create_doc,
        "browse_web": _handle_browse_web,
        "scrape_web": _handle_scrape_web,
        "summarize": _handle_summarize,
        "screenshot": _handle_screenshot,
        "keyboard_op": _handle_keyboard_op,
        "mouse_op": _handle_mouse_op,
        "search_memory": _handle_search_memory,
        "computer_prepare": _handle_computer_prepare,
        "computer_send": _handle_computer_send,
    }
    for action_id, fn in handlers.items():
        security.register_handler(action_id, fn)


def create_app(
    db_path: str | Path = DEFAULT_DB_PATH,
    register_default_handlers: bool = True,
    manage_ollama: bool = False,
) -> FastAPI:
    db = Database(db_path=db_path)
    settings = db.get_settings()
    ollama_process: dict[str, Any] = {"proc": None}
    ollama_pid_file = None if db.db_path == ":memory:" else Path(db.db_path).parent / "ollama.pid"

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if manage_ollama:
            settings = db.get_settings()
            service = _try_load_engine("ollama_service")
            if service is not None and settings.local_ai_enabled and _ai_url_allowed(settings):
                result = await asyncio.to_thread(service.start, settings.local_ai_url)
                if result.get("started"):
                    ollama_process["proc"] = result.get("process")
                    if ollama_pid_file is not None and result.get("process") is not None:
                        ollama_pid_file.parent.mkdir(parents=True, exist_ok=True)
                        ollama_pid_file.write_text(str(result["process"].pid), encoding="utf-8")
                db.record_activity(
                    "OLLAMA_SERVICE",
                    "Ollama service ready" if result.get("ok") else "Ollama service unavailable",
                    detail=str(result.get("reason") or ""),
                    status="success" if result.get("ok") else "failed",
                    metadata={"started": bool(result.get("started")), "pid": result["process"].pid if result.get("process") else None},
                )
        yield
        service = _try_load_engine("ollama_service")
        if service is not None and ollama_process["proc"] is not None:
            await asyncio.to_thread(service.stop, ollama_process["proc"])
            if ollama_pid_file is not None:
                ollama_pid_file.unlink(missing_ok=True)
        db.close()

    app = FastAPI(title="VORA Local Core API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    security = SecurityManager()
    if register_default_handlers:
        _register_engine_handlers(security, db)

    _LOCAL_AI_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}

    def _ai_url_allowed(s: Settings) -> bool:
        """In offline-only mode the AI server must be on this machine."""
        if not s.offline_only:
            return True
        host = (urlparse(s.local_ai_url).hostname or "").lower()
        return host in _LOCAL_AI_HOSTS

    def _ai_fallback(query: str, intents: list[str]) -> dict[str, Any]:
        settings = db.get_settings()
        if not settings.local_ai_enabled or not _ai_url_allowed(settings):
            return {"ok": False}
        ai = _try_load_engine("local_ai")
        if ai is None:
            return {"ok": False}
        return ai.generate_action_plan(
            query=query,
            available_intents=intents,
            model=settings.local_ai_model,
            num_ctx=settings.num_ctx,
            base_url=settings.local_ai_url,
        )

    nlu = HybridNLU(security=security, ai_fallback_fn=_ai_fallback)

    def _control_check() -> None:
        if getattr(app.state, "control_mode", "USER_CONTROL") == "PAUSED":
            raise SecurityError("Assistant is paused. Resume control before executing actions.")

    orchestrator = TaskOrchestrator(db=db, security=security, control_check=_control_check, autonomy_policy=settings.autonomy_policy)

    # Expose state for testing & inspection
    app.state.db = db
    app.state.security = security
    app.state.nlu = nlu
    app.state.orchestrator = orchestrator
    app.state.control_mode = "USER_CONTROL"
    app.state.control_updated_at = utc_now_iso()
    app.state.status_cache = {}
    app.state.discovery_synced = {}
    app.state.organize_plans = {}

    def _cached(key: str, producer, ttl: float) -> Any:
        """Small in-process TTL cache for costly probes (Ollama, voice, processes)."""
        now = time.monotonic()
        hit = app.state.status_cache.get(key)
        if hit is not None and (now - hit[0]) < ttl:
            return hit[1]
        value = producer()
        # Timestamp after the work: a slow probe must not expire its own entry.
        app.state.status_cache[key] = (time.monotonic(), value)
        return value

    def _require_control_active() -> None:
        if app.state.control_mode == "PAUSED":
            raise HTTPException(
                status_code=423,
                detail="Assistant is paused. Resume control before executing actions.",
            )

    def _get_control_status() -> ControlStatus:
        tasks = orchestrator.list_tasks()
        active_task = next(
            (t.task_id for t in tasks if t.status in (TaskState.RUNNING, TaskState.AWAITING_APPROVAL)),
            None,
        )
        return ControlStatus(
            mode=app.state.control_mode,
            emergency_stop=security.is_emergency_stopped(),
            active_task_id=active_task,
            updated_at=app.state.control_updated_at,
        )

    # ------------------------------------------------------------------
    # Health & System
    # ------------------------------------------------------------------

    @app.get("/api/health", response_model=SystemStatus)
    def health() -> SystemStatus:
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        batt = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        tasks = orchestrator.list_tasks()
        active = sum(1 for t in tasks if t.status in (TaskState.QUEUED, TaskState.RUNNING))
        pending_apr = sum(1 for t in tasks if t.status == TaskState.AWAITING_APPROVAL)

        def _probe_ollama() -> bool:
            s = db.get_settings()
            ai = _try_load_engine("local_ai")
            if ai is None or not s.local_ai_enabled or not _ai_url_allowed(s):
                return False
            try:
                return bool(ai.is_available(s.local_ai_url).get("available"))
            except Exception:
                return False

        def _probe_voice() -> bool:
            ve = _try_load_engine("voice_engine")
            if ve is None:
                return False
            try:
                vs = ve.get_voice_status()
                return bool(vs.get("stt_available") or vs.get("tts_available"))
            except Exception:
                return False

        ollama_ok = _cached("ollama", _probe_ollama, ttl=30.0)
        voice_ok = _cached("voice", _probe_voice, ttl=60.0)

        stopped = security.is_emergency_stopped()
        return SystemStatus(
            status="emergency_stopped" if stopped else "ok",
            emergency_stop=stopped,
            cpu_percent=psutil.cpu_percent(interval=None),
            ram_used_gb=round(vm.used / (1024**3), 2),
            ram_total_gb=round(vm.total / (1024**3), 2),
            ram_percent=vm.percent,
            disk_used_gb=round(disk.used / (1024**3), 2),
            disk_total_gb=round(disk.total / (1024**3), 2),
            battery_percent=round(batt.percent, 1) if batt else None,
            charging=bool(batt.power_plugged) if batt else None,
            uptime_seconds=round(time.time() - _START_TIME, 1),
            active_tasks=active,
            pending_approvals=pending_apr,
            ollama_available=ollama_ok,
            voice_available=voice_ok,
        )

    # ------------------------------------------------------------------
    # Chat & NLU
    # ------------------------------------------------------------------

    def _chat_events(req: ChatRequest):
        """Single source of truth for chat processing; yields (event, payload) pairs."""
        conv = (
            db.get_conversation(req.conversation_id)
            if req.conversation_id
            else None
        )
        if not conv:
            conv = db.create_conversation(title=req.message[:48].strip() or "New Conversation", conv_id=req.conversation_id)
        conv_id = conv["id"]

        db.add_message(conv_id, "user", req.message)
        db.record_activity(
            event_type="COMMAND_RECEIVED",
            status="running",
            detail=req.message[:200],
        )
        plan = nlu.parse(req.message, use_ai_fallback=req.use_ai_fallback)
        yield ("intent", {"intent": plan.intent, "confidence": plan.confidence, "source": plan.source})

        task: Optional[TaskStatus] = None
        reply = plan.summary or f"Classified intent: {plan.intent}"
        pseudo = not plan.steps and plan.intent in ("capabilities", "list_apps", "list_running_apps")

        if pseudo:
            reply = _pseudo_intent_reply(plan.intent)

        if req.execute and plan.steps:
            yield ("status", {"stage": "executing", "steps": len(plan.steps)})
            try:
                task = orchestrator.submit_plan(plan, title=req.message[:60])
                if task.status == TaskState.AWAITING_APPROVAL and task.pending_approval:
                    reply = f"Approval required: {task.pending_approval.description}"
                elif task.status == TaskState.COMPLETED:
                    reply = f"Completed: {plan.summary}"
                elif task.status == TaskState.FAILED:
                    reply = f"Failed: {task.error}"
            except EmergencyStopError as exc:
                reply = str(exc)
            if task is not None:
                yield ("task", task.model_dump(mode="json"))
        elif not plan.steps and not pseudo:
            settings = db.get_settings()
            ai = _try_load_engine("local_ai")
            if req.use_ai_fallback and settings.local_ai_enabled and ai is not None and _ai_url_allowed(settings):
                parts: list[str] = []
                try:
                    avail = ai.is_available(settings.local_ai_url)
                    if avail.get("available"):
                        installed = [str(m) for m in avail.get("models") or []]
                        model = (
                            settings.local_ai_model
                            if settings.local_ai_model in installed or not installed
                            else installed[0]
                        )
                        yield ("status", {"stage": "generating", "model": model})
                        for chunk in ai.generate_text_stream(
                            req.message,
                            model=model,
                            num_ctx=settings.num_ctx,
                            base_url=settings.local_ai_url,
                        ):
                            text = str(chunk.get("text") or "")
                            if text:
                                parts.append(text)
                                yield ("token", {"text": text})
                except Exception:
                    pass
                if parts:
                    reply = "".join(parts).strip()
                    plan.source = "local_ai"
            if reply == plan.summary:
                reply = (
                    "VORA offline assistant ready. Ask me to open apps, search or organize files, "
                    "create documents, take screenshots, or search memory."
                )

        msg_row = db.add_message(conv_id, "assistant", reply, intent=plan.intent)
        db.record_activity(
            event_type="chat",
            title=f"Intent: {plan.intent}",
            detail=req.message[:120],
            status=task.status.value if task else "ok",
            metadata={"intent": plan.intent, "source": plan.source, "task_id": task.task_id if task else None},
        )
        response = ChatResponse(
            conversation_id=conv_id,
            message_id=msg_row["id"],
            reply=reply,
            intent=plan.intent,
            confidence=plan.confidence,
            source=plan.source,
            plan=plan,
            task=task,
            requires_approval=bool(task and task.status == TaskState.AWAITING_APPROVAL),
        )
        yield ("done", response.model_dump(mode="json"))

    @app.post("/api/chat", response_model=ChatResponse)
    def chat(req: ChatRequest) -> ChatResponse:
        final: dict[str, Any] = {}
        for event, payload in _chat_events(req):
            if event == "done":
                final = payload
        return ChatResponse(**final)

    @app.post("/api/chat/stream")
    def chat_stream(req: ChatRequest) -> StreamingResponse:
        def sse():
            for event, payload in _chat_events(req):
                yield f"event: {event}\ndata: {json.dumps(payload)}\n\n"

        return StreamingResponse(sse(), media_type="text/event-stream")

    def _pseudo_intent_reply(intent: str) -> str:
        """Answer conversational query intents that carry no orchestrator steps."""
        try:
            if intent == "list_running_apps":
                apps = _load_engine("app_control").list_running_apps(include_background=False)
                visible = [a for a in apps if a.get("has_window")]
                if not visible:
                    return "No applications with visible windows are running right now."
                lines = [
                    f"- {a.get('window_title') or a.get('name')} ({a.get('name')}, PID {a.get('pid')})"
                    for a in visible[:25]
                ]
                return f"{len(visible)} running application(s) with visible windows:\n" + "\n".join(lines)
            if intent == "list_apps":
                apps = _load_engine("app_control").discover_installed_applications()
                names = [str(a.get("display_name") or "") for a in apps if a.get("display_name")]
                return f"{len(names)} installed applications discovered:\n" + "\n".join(f"- {n}" for n in names[:40]) + (
                    "\n… open the Applications screen for the full list." if len(names) > 40 else ""
                )
            if intent == "capabilities":
                return (
                    "I can open and close applications, search and manage files, organize directories, "
                    "generate documents (TXT/DOCX/PDF), browse and scrape the web, take screenshots, "
                    "control the keyboard and mouse with confirmation, search my local memory, and answer "
                    "questions with a local Ollama model. Ask naturally - no command prefix needed."
                )
        except Exception as exc:  # engine unavailable
            return f"That capability is unavailable right now: {exc}"
        return ""

    # ------------------------------------------------------------------
    # Conversations (history management)
    # ------------------------------------------------------------------

    @app.get("/api/conversations")
    def conversations_list(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        items = db.list_conversations(limit=limit)
        return {"conversations": items, "total": len(items)}

    @app.get("/api/conversations/{conv_id}/messages")
    def conversation_messages(
        conv_id: str, limit: int = Query(default=100, ge=1, le=500)
    ) -> dict[str, Any]:
        conv = db.get_conversation(conv_id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        items = db.get_messages(conv_id, limit=limit)
        return {"conversation": conv, "messages": items, "total": len(items)}

    @app.delete("/api/conversations/{conv_id}")
    def conversation_delete(conv_id: str) -> dict[str, Any]:
        if not db.delete_conversation(conv_id):
            raise HTTPException(status_code=404, detail="Conversation not found.")
        return {"deleted": True, "conversation_id": conv_id}

    # ------------------------------------------------------------------
    # Tasks, Approvals & Emergency Stop
    # ------------------------------------------------------------------

    @app.get("/api/tasks")
    def list_tasks() -> dict[str, list[TaskStatus]]:
        return {"tasks": orchestrator.list_tasks()}

    @app.get("/api/tasks/{task_id}", response_model=TaskStatus)
    def get_task(task_id: str) -> TaskStatus:
        task = orchestrator.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        return task

    @app.post("/api/tasks/{task_id}/approve", response_model=TaskStatus)
    def approve_task(task_id: str, decision: ApprovalDecision) -> TaskStatus:
        try:
            res = orchestrator.approve_task(task_id, approved=decision.approved, reason=decision.reason)
            db.record_activity(
                event_type="task_approval",
                title=f"Task {'approved' if decision.approved else 'rejected'}: {res.title}",
                detail=decision.reason or res.status.value,
                status=res.status.value,
                metadata={"task_id": task_id, "approved": decision.approved},
            )
            return res
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/tasks/{task_id}/cancel", response_model=TaskStatus)
    def cancel_task(task_id: str) -> TaskStatus:
        try:
            res = orchestrator.cancel_task(task_id)
            db.record_activity(
                event_type="task_cancel",
                title=f"Task cancelled: {res.title}",
                detail=res.error or "Cancelled by user",
                status=res.status.value,
                metadata={"task_id": task_id},
            )
            return res
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/emergency-stop")
    def emergency_stop(
        reset: bool = Query(default=False),
        req: Optional[EmergencyStopRequest] = Body(default=None),
    ) -> dict[str, Any]:
        should_reset = bool(reset or (req is not None and req.reset))
        if should_reset:
            security.reset_emergency_stop()
            app.state.control_mode = "USER_CONTROL"
            app.state.control_updated_at = utc_now_iso()
            db.record_activity("security", "Emergency stop cleared", "Control returned to user", status="ok")
            return {"emergency_stop": False, "cancelled_tasks": 0, "message": "Emergency stop cleared."}
        cancelled = orchestrator.emergency_stop_all()
        app.state.control_mode = "PAUSED"
        app.state.control_updated_at = utc_now_iso()
        db.record_activity(
            "security",
            "Emergency stop triggered",
            f"Cancelled {cancelled} active task(s)",
            status="stopped",
            metadata={"cancelled_tasks": cancelled},
        )
        return {
            "emergency_stop": True,
            "cancelled_tasks": cancelled,
            "message": f"Emergency stop active. Cancelled {cancelled} task(s).",
        }

    @app.get("/api/security/actions")
    def list_security_actions() -> dict[str, Any]:
        return {
            "emergency_stop": security.is_emergency_stopped(),
            "actions": security.list_allowlisted_actions(),
        }

    # ------------------------------------------------------------------
    # Memory & Settings
    # ------------------------------------------------------------------

    @app.get("/api/memory", response_model=MemorySearchResponse)
    def get_memory(q: str = Query(default=""), category: Optional[str] = Query(default=None)) -> MemorySearchResponse:
        items = db.search_memory(query=q, category=category)
        return MemorySearchResponse(query=q, category=category, items=items, total=len(items))

    @app.delete("/api/memory/{category}/{item_id}")
    def delete_memory(category: str, item_id: str) -> dict[str, bool]:
        deleted = db.delete_memory(category, item_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Memory item not found")
        return {"deleted": True}

    @app.get("/api/settings", response_model=Settings)
    def get_settings() -> Settings:
        return db.get_settings()

    @app.put("/api/settings", response_model=Settings)
    def update_settings(patch: SettingsUpdate) -> Settings:
        updated = db.update_settings(patch)
        app.state.status_cache.clear()
        return updated

    @app.get("/api/models")
    def models_list() -> dict[str, Any]:
        settings = db.get_settings()
        ai = _try_load_engine("local_ai")
        if ai is None:
            return {
                "available": False,
                "models": [],
                "selected": settings.local_ai_model,
                "url": settings.local_ai_url,
                "error": "local_ai engine unavailable",
            }
        if not _ai_url_allowed(settings):
            return {
                "available": False,
                "models": [],
                "selected": settings.local_ai_model,
                "url": settings.local_ai_url,
                "error": "offline_only is enabled and the Ollama URL is not local",
            }
        info = ai.is_available(settings.local_ai_url)
        return {
            "available": bool(info.get("available")),
            "models": info.get("models", []),
            "selected": settings.local_ai_model,
            "url": settings.local_ai_url,
            "error": info.get("error"),
        }

    # ------------------------------------------------------------------
    # Direct Engine Routes (guarded by SecurityManager)
    # ------------------------------------------------------------------

    def _run_guarded(action_id: str, params: dict[str, Any], require_confirm: bool = False) -> Any:
        _require_control_active()
        try:
            confirmed = bool(params.get("_confirmed"))
            exec_params = {k: v for k, v in params.items() if k != "_confirmed"}
            spec = security.validate_action(action_id, exec_params)
            if spec.permission.value == "confirm" and require_confirm and not confirmed:
                raise HTTPException(
                    status_code=403,
                    detail=f"Action '{action_id}' requires explicit confirmation.",
                )
            return security.execute_action(action_id, exec_params)
        except HTTPException:
            raise
        except EmergencyStopError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except SecurityError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def _list_application_records(refresh: bool, include_uwp: bool) -> list[dict[str, Any]]:
        eng = _load_engine("app_control")
        discovered = eng.discover_installed_applications(
            include_uwp=include_uwp,
            refresh=refresh,
        )
        now = time.monotonic()
        last_sync = app.state.discovery_synced.get(include_uwp)
        if refresh or last_sync is None or (now - last_sync) >= 60.0:
            db.sync_discovered_apps(discovered)
            app.state.discovery_synced[include_uwp] = now
        applications: dict[str, dict[str, Any]] = {}
        metadata = db.app_metadata_by_name()
        for entry in discovered:
            name = str(entry.get("display_name") or "").strip()
            if not name:
                continue
            row = metadata.get(name.casefold())
            applications[name.casefold()] = {
                **entry,
                "last_opened_at": row.get("last_opened_at") if row else None,
                "is_custom": bool(row.get("is_custom")) if row else False,
            }
        for row in db.list_custom_apps():
            name = str(row["name"])
            applications[name.casefold()] = {
                "display_name": name,
                "aliases": json.loads(row.get("aliases_json") or "[]"),
                "application_type": row.get("application_type") or "win32",
                "launch_identifier": row.get("executable", ""),
                "discovery_source": row.get("discovery_source") or "custom",
                "launch_method": row.get("launch_method") or "executable",
                "last_opened_at": row.get("last_opened_at"),
                "is_custom": True,
            }
        return sorted(applications.values(), key=lambda item: item["display_name"].casefold())

    # Files
    @app.post("/api/files/search")
    def files_search(req: FileSearchRequest) -> dict[str, Any]:
        res = _run_guarded("search_files", req.model_dump())
        return {"results": res}

    @app.post("/api/files/open")
    def files_open(req: FileOpRequest) -> Any:
        return _run_guarded("open_file", {"path": req.path})

    @app.post("/api/files/create-dir")
    def files_create_dir(req: FileOpRequest) -> Any:
        return _run_guarded("create_dir", {"path": req.path})

    @app.post("/api/files/rename")
    def files_rename(req: FileOpRequest) -> Any:
        return _run_guarded("rename_file", {"path": req.path, "new_name": req.new_name, "_confirmed": req.confirm}, require_confirm=True)

    @app.post("/api/files/move")
    def files_move(req: FileOpRequest) -> Any:
        return _run_guarded("move_file", {"path": req.path, "destination": req.destination, "_confirmed": req.confirm}, require_confirm=True)

    @app.post("/api/files/copy")
    def files_copy(req: FileOpRequest) -> Any:
        return _run_guarded("copy_file", {"path": req.path, "destination": req.destination})

    @app.delete("/api/files/delete")
    def files_delete(path: str = Query(...), confirm: bool = Query(default=False)) -> Any:
        return _run_guarded("delete_file", {"path": path, "_confirmed": confirm}, require_confirm=True)

    @app.post("/api/files/organize")
    def files_organize(req: FileOrganizeRequest) -> Any:
        fm = _load_engine("file_manager")
        if not req.execute:
            plan = fm.build_organize_plan(req.directory)
            plans = app.state.organize_plans
            if len(plans) >= 20:
                plans.clear()
            plans[str(plan["plan_id"])] = plan
            return plan
        if req.plan_id:
            plan = app.state.organize_plans.get(req.plan_id)
            if plan is None:
                raise HTTPException(
                    status_code=409,
                    detail="This organize preview has expired. Preview the directory again.",
                )
            if Path(str(plan["directory"])) != Path(req.directory).expanduser().resolve():
                raise HTTPException(
                    status_code=409,
                    detail="The organize plan does not match the requested directory.",
                )
            app.state.organize_plans.pop(req.plan_id, None)
        else:
            plan = fm.build_organize_plan(req.directory)
        return _run_guarded(
            "organize_files",
            {"directory": req.directory, "execute": True, "plan": plan, "_confirmed": req.confirm},
            require_confirm=True,
        )

    # Apps & Applications
    @app.get("/api/applications")
    def applications_list(
        refresh: bool = Query(default=False),
        include_uwp: bool = Query(default=True),
    ) -> dict[str, Any]:
        try:
            apps = _list_application_records(refresh, include_uwp)
            return {"applications": apps, "total": len(apps)}
        except (RuntimeError, OSError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/applications/refresh")
    def applications_refresh(include_uwp: bool = Query(default=True)) -> dict[str, Any]:
        try:
            apps = _list_application_records(refresh=True, include_uwp=include_uwp)
            db.record_activity(
                event_type="APPLICATION_DISCOVERY_REFRESH",
                status="success",
                detail=f"Discovered {len(apps)} applications.",
                metadata={
                    "operation": "refresh_discovery",
                    "result": "success",
                    "verified": True,
                    "application_count": len(apps),
                },
            )
            return {"applications": apps, "total": len(apps)}
        except (RuntimeError, OSError, ValueError) as exc:
            db.record_activity(
                event_type="APPLICATION_DISCOVERY_REFRESH",
                status="failed",
                detail="Application discovery refresh failed.",
                error=str(exc),
                metadata={"operation": "refresh_discovery", "result": "failed", "verified": False, "error": str(exc)},
            )
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/applications/register")
    def applications_register(req: AppRegisterRequest) -> dict[str, Any]:
        eng = _load_engine("app_control")
        try:
            app_type, launch_method = eng.validate_application_registration(
                req.application_type,
                req.executable,
            )
            aliases = list(dict.fromkeys(alias.strip() for alias in req.aliases if alias.strip()))
            for alias in aliases:
                eng.validate_application_alias(alias)
            row = db.upsert_app(
                name=req.name.strip(),
                executable=req.executable.strip(),
                category=req.category.strip() or "custom",
                aliases=aliases,
                application_type=app_type,
                discovery_source="custom",
                launch_method=launch_method,
            )
            verified = db.find_app(req.name) is not None
            db.record_activity(
                event_type="APPLICATION_REGISTER",
                status="success" if verified else "failed",
                application=req.name,
                detail="Custom application registered." if verified else "Custom application registration was not persisted.",
                metadata={
                    "requested_application": req.name,
                    "resolved_application": row["name"],
                    "operation": "register",
                    "result": "success" if verified else "failed",
                    "verified": verified,
                    "launch_identifier": row["executable"],
                    "discovery_source": "custom",
                },
            )
            return {
                "display_name": row["name"],
                "aliases": json.loads(row["aliases_json"]),
                "application_type": row["application_type"],
                "launch_identifier": row["executable"],
                "discovery_source": row["discovery_source"],
                "launch_method": row["launch_method"],
                "last_opened_at": row["last_opened_at"],
                "is_custom": True,
            }
        except (OSError, ValueError) as exc:
            db.record_activity(
                event_type="APPLICATION_REGISTER",
                status="failed",
                application=req.name,
                detail="Custom application registration failed.",
                error=str(exc),
                metadata={
                    "requested_application": req.name,
                    "operation": "register",
                    "result": "failed",
                    "verified": False,
                    "error": str(exc),
                },
            )
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/applications/launch")
    def applications_launch(req: AppLaunchRequest) -> Any:
        return _run_guarded("open_app", {"app_name": req.app_name, "args": req.args})

    @app.get("/api/activities")
    def activities_list(
        limit: int = Query(default=100, ge=1, le=500),
        event_type: Optional[str] = Query(default=None),
    ) -> dict[str, Any]:
        items = db.list_activities(limit=limit, event_type=event_type)
        return {"activities": items, "total": len(items)}

    @app.get("/api/apps/running")
    def apps_running() -> dict[str, Any]:
        try:
            apps = _cached(
                "apps_running",
                lambda: _load_engine("app_control").list_running_apps(),
                ttl=3.0,
            )
            return {"apps": apps}
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/apps/installed")
    def apps_installed(
        q: str = Query(default=""),
        include_uwp: bool = Query(default=True),
        refresh: bool = Query(default=False),
    ) -> dict[str, Any]:
        try:
            apps = _list_application_records(refresh, include_uwp)
            if q.strip():
                ql = q.strip().lower()
                apps = [
                    a
                    for a in apps
                    if ql in str(a.get("display_name", "")).lower()
                    or any(ql in str(al).lower() for al in a.get("aliases", []))
                ]
            return {"apps": apps, "total": len(apps)}
        except (RuntimeError, OSError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/apps/open")
    def apps_open(req: AppLaunchRequest) -> Any:
        return _run_guarded("open_app", {"app_name": req.app_name, "args": req.args})

    @app.post("/api/apps/close")
    def apps_close(req: AppCloseRequest) -> Any:
        if not req.confirm:
            db.record_activity(
                event_type="APPLICATION_CLOSE",
                status="denied",
                application=req.app_name,
                detail="Application closure was not attempted because confirmation was not supplied.",
                error="Explicit confirmation is required to close an application.",
                metadata={
                    "requested_application": req.app_name,
                    "operation": "close",
                    "result": "denied",
                    "verified": False,
                    "forced": req.force,
                    "pid": req.pid,
                },
            )
            raise HTTPException(
                status_code=403,
                detail="Closing an application requires explicit confirmation.",
            )
        try:
            security.validate_action(
                "close_app",
                {"app_name": req.app_name, **({"pid": req.pid} if req.pid is not None else {})},
            )
            result = security.execute_action(
                "close_app",
                {"app_name": req.app_name, **({"pid": req.pid} if req.pid is not None else {})},
            )
            if req.force and not result.get("verified"):
                eng = _load_engine("app_control")
                record = db.find_app(req.app_name)
                result = eng.close_application(
                    req.app_name,
                    force=True,
                    pid=req.pid,
                    target_identifier=record.get("executable") if record else None,
                    expected_process_name=record.get("last_process_name") if record else None,
                    confirmed=req.confirm,
                )
                db.record_activity(
                    event_type="APPLICATION_CLOSE_FORCE",
                    status="success" if result.get("verified") else "failed",
                    application=req.app_name,
                    detail=str(result.get("verification_status") or result.get("error") or ""),
                    error=str(result.get("error") or ""),
                    metadata={
                        "requested_application": req.app_name,
                        "resolved_application": record.get("name") if record else result.get("process_name"),
                        "operation": "force_terminate",
                        "result": "success" if result.get("verified") else "failed",
                        "verified": bool(result.get("verified")),
                        "verification_status": result.get("verification_status"),
                        "pid": result.get("pid"),
                        "forced": True,
                    },
                )
            return result
        except EmergencyStopError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except SecurityError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (FileNotFoundError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # Active Window & Computer Control
    # ------------------------------------------------------------------

    @app.get("/api/system/active-window")
    def system_active_window() -> dict[str, Any]:
        try:
            dv = _load_engine("desktop_vision")
            return dv.active_window()
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/system/metrics", response_model=SystemMetrics)
    def system_metrics() -> Any:
        try:
            sm = _load_engine("system_monitor")
            return sm.get_system_metrics()
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.websocket("/ws/system")
    async def ws_system(websocket: WebSocket, interval: float = Query(default=1.5)) -> None:
        await websocket.accept()
        clamped = max(0.5, min(10.0, float(interval)))
        try:
            sm = _load_engine("system_monitor")
            while True:
                payload = await asyncio.to_thread(sm.get_system_metrics)
                await websocket.send_json(payload)
                await asyncio.sleep(clamped)
        except WebSocketDisconnect:
            return
        except Exception:
            try:
                await websocket.close()
            except Exception:
                pass

    @app.websocket("/ws/events")
    async def ws_events(websocket: WebSocket, interval: float = Query(default=2.0)) -> None:
        """Tail the activity log and push new events to the UI in real time."""
        await websocket.accept()
        poll_interval = max(0.5, min(10.0, float(interval)))
        seen: set[str] = set()
        try:
            primed = await asyncio.to_thread(db.list_activities, 50, None)
            seen.update(item["id"] for item in primed)
            while True:
                items = await asyncio.to_thread(db.list_activities, 50, None)
                fresh = [item for item in items if item["id"] not in seen]
                if fresh:
                    seen.update(item["id"] for item in fresh)
                    keep = {item["id"] for item in items}
                    seen.intersection_update(keep)
                    await websocket.send_json(
                        {"type": "activity", "items": list(reversed(fresh))}
                    )
                await asyncio.sleep(poll_interval)
        except WebSocketDisconnect:
            return
        except Exception:
            try:
                await websocket.close()
            except Exception:
                pass

    @app.get("/api/control/status", response_model=ControlStatus)
    def control_status() -> ControlStatus:
        return _get_control_status()

    @app.post("/api/control/start", response_model=ControlStatus)
    def control_start() -> ControlStatus:
        if security.is_emergency_stopped():
            raise HTTPException(status_code=423, detail="Cannot start assistant control while emergency stop is active.")
        app.state.control_mode = "ASSISTANT_CONTROL"
        app.state.control_updated_at = utc_now_iso()
        db.record_activity("control", "Assistant control started", "Mode: ASSISTANT_CONTROL", status="ok")
        return _get_control_status()

    @app.post("/api/control/pause", response_model=ControlStatus)
    def control_pause() -> ControlStatus:
        app.state.control_mode = "PAUSED"
        app.state.control_updated_at = utc_now_iso()
        db.record_activity("control", "Assistant control paused", "Mode: PAUSED", status="paused")
        return _get_control_status()

    @app.post("/api/control/stop", response_model=ControlStatus)
    def control_stop() -> ControlStatus:
        for t in orchestrator.list_tasks():
            if t.status in (TaskState.QUEUED, TaskState.RUNNING, TaskState.AWAITING_APPROVAL):
                orchestrator.cancel_task(t.task_id, reason="Stopped by user control")
        app.state.control_mode = "USER_CONTROL"
        app.state.control_updated_at = utc_now_iso()
        db.record_activity("control", "Control returned to user", "Mode: USER_CONTROL", status="ok")
        return _get_control_status()

    # Vision & Input
    @app.post("/api/vision/screenshot")
    def vision_screenshot(req: VisionScreenshotRequest) -> Any:
        return _run_guarded("screenshot", req.model_dump())

    @app.get("/api/vision/windows")
    def vision_windows() -> dict[str, Any]:
        try:
            dv = _load_engine("desktop_vision")
            return {"windows": dv.list_windows(), "active": dv.active_window()}
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/vision/input")
    def vision_input(req: InputActionRequest) -> Any:
        kb_actions = {"type_text", "press_shortcut", "select_all", "copy", "paste"}
        action_id = "keyboard_op" if req.action in kb_actions else "mouse_op"
        params = req.model_dump(exclude_none=True)
        if action_id == "keyboard_op":
            params = {k: v for k, v in params.items() if k in ("action", "text", "keys")}
        else:
            params = {k: v for k, v in params.items() if k in ("action", "x", "y", "to_x", "to_y", "clicks")}
        return _run_guarded(action_id, {**params, "_confirmed": req.confirm}, require_confirm=True)

    # Voice
    @app.get("/api/voice/status")
    def voice_status() -> Any:
        try:
            return _load_engine("voice_engine").get_voice_status()
        except RuntimeError as exc:
            return {"stt_available": False, "tts_available": False, "backend": "unavailable", "mics": [], "error": str(exc)}

    @app.post("/api/voice/transcribe")
    def voice_transcribe(req: VoiceTranscribeRequest) -> Any:
        settings = db.get_settings()
        mic_index = int(settings.voice_mic) if settings.voice_mic.strip().isdigit() else None
        try:
            return _load_engine("voice_engine").transcribe_audio(
                duration_seconds=req.duration_seconds,
                audio_path=req.audio_path,
                model_name=settings.voice_model,
                mic_index=mic_index,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/voice/speak")
    def voice_speak(req: VoiceSpeakRequest) -> Any:
        try:
            return _load_engine("voice_engine").speak_text(req.text)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Docs
    @app.get("/api/docs/list")
    def docs_list() -> dict[str, Any]:
        settings = db.get_settings()
        dg = _try_load_engine("doc_gen")
        fs_docs = dg.list_documents(settings.output_dir) if dg else []
        if fs_docs:
            documents = [
                {
                    "id": str(d.get("name") or d.get("path") or ""),
                    "title": Path(str(d.get("name") or "")).stem,
                    "format": d.get("format"),
                    "path": d.get("path"),
                    "size_bytes": d.get("size_bytes", 0),
                    "created_at": d.get("modified_at"),
                    "source": "filesystem",
                }
                for d in fs_docs
            ]
        else:
            documents = [{**d, "source": "database"} for d in db.list_documents()]
        return {"documents": documents}

    @app.post("/api/docs/generate")
    def docs_generate(req: DocGenerateRequest) -> Any:
        return _run_guarded("create_doc", req.model_dump())

    # Web
    @app.get("/api/web/status")
    def web_status() -> Any:
        try:
            return _load_engine("web_bridge").check_connectivity()
        except RuntimeError as exc:
            return {"online": False, "error": str(exc)}

    @app.post("/api/web/open")
    def web_open(req: WebRequest) -> Any:
        return _run_guarded("browse_web", {"url": req.url})

    @app.post("/api/web/scrape")
    def web_scrape(req: WebRequest) -> Any:
        return _run_guarded("scrape_web", {"url": req.url, "save": req.save})

    # ------------------------------------------------------------------
    # Computer Use Engine
    # ------------------------------------------------------------------

    @app.post("/api/computer/observe")
    def computer_observe(include_windows: bool = Query(default=True)) -> Any:
        engine = _load_engine("computer_use")
        return engine.observe(include_windows=include_windows).model_dump(mode="json")

    @app.post("/api/computer/elements")
    def computer_elements(req: ComputerElementRequest) -> dict[str, Any]:
        engine = _load_engine("computer_use")
        try:
            query = engine.ElementQuery(**req.query)
            found = engine.find_elements(
                query, window_title=req.window_title, first_only=req.first_only
            )
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"elements": [element.model_dump() for element in found], "total": len(found)}

    @app.post("/api/computer/plan")
    def computer_plan(req: ComputerInstruction) -> Any:
        engine = _load_engine("computer_use")
        plan = engine.planner.parse_instruction(req.instruction)
        if plan is None:
            raise HTTPException(
                status_code=422,
                detail="Could not turn the instruction into a safe computer-use plan.",
            )
        return plan

    @app.post("/api/computer/execute")
    def computer_execute(req: ComputerInstruction) -> Any:
        _require_control_active()
        engine = _load_engine("computer_use")
        plan = engine.planner.parse_instruction(req.instruction)
        if plan is None:
            raise HTTPException(
                status_code=422,
                detail="Could not turn the instruction into a safe computer-use plan.",
            )
        result = engine.executor.PlanExecutor(
            security=security, cancel=security.is_emergency_stopped
        ).prepare(plan)
        db.record_activity(
            event_type="COMPUTER_USE_PREPARE",
            title=f"Computer use: {plan.preview.splitlines()[0] if plan.preview else plan.instruction[:60]}",
            detail=plan.instruction[:200],
            status="success" if result.get("ok") else "failed",
            metadata={
                "plan_id": plan.plan_id,
                "requires_approval": bool(result.get("requires_approval")),
                "error": result.get("error"),
            },
        )
        return result

    @app.post("/api/computer/send")
    def computer_send(req: ComputerSendRequest) -> Any:
        _require_control_active()
        engine = _load_engine("computer_use")
        try:
            result = engine.executor.PlanExecutor(security=security).send(req.token)
        except engine.executor.ExecutionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        db.record_activity(
            event_type="COMPUTER_USE_SEND",
            title="Computer use: send message",
            detail=str(result.get("detail") or ""),
            status="success" if result.get("ok") else "failed",
            metadata={"verified": bool(result.get("verified"))},
        )
        return result

    @app.get("/api/computer/status")
    def computer_status() -> dict[str, Any]:
        engine = _try_load_engine("computer_use")
        running = _cached(
            "apps_running", lambda: _load_engine("app_control").list_running_apps(), ttl=3.0
        )
        whatsapp_running = any(
            "whatsapp" in f"{item.get('name', '')} {item.get('window_title', '')}".casefold()
            for item in running
        )
        return {
            "available": engine is not None,
            "uia_available": bool(engine.uia_available()) if engine else False,
            "whatsapp_running": whatsapp_running,
            "pending_sends": engine.executor.pending_sends() if engine else [],
            "control_mode": app.state.control_mode,
            "emergency_stop": security.is_emergency_stopped(),
        }

    frontend_dir = Path(__file__).resolve().parents[2] / "frontend"
    if frontend_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")

        dist_dir = frontend_dir / "dist"
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/", include_in_schema=False)
        def serve_frontend() -> FileResponse:
            index_file = dist_dir / "index.html"
            if not index_file.is_file():
                raise HTTPException(
                    status_code=503,
                    detail="Built frontend not found. Run `npm run build` in the frontend directory.",
                )
            return FileResponse(str(index_file))

    return app


app = create_app(manage_ollama=True)
