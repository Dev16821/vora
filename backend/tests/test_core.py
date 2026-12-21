"""Unit tests for VORA Core (models, db, security, nlu, orchestrator, FastAPI)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.db import Database
from backend.app.main import create_app
from backend.app.models import PermissionLevel, SettingsUpdate, TaskState
from backend.app.nlu import HybridNLU
from backend.app.orchestrator import TaskOrchestrator
from backend.app.security import EmergencyStopError, SecurityError, SecurityManager


# ---------------------------------------------------------------------------
# Database Tests
# ---------------------------------------------------------------------------


def test_db_crud_and_memory_search() -> None:
    db = Database(":memory:")
    conv = db.create_conversation(title="Study Session", topic="cs")
    msg = db.add_message(conv["id"], "user", "open notepad", intent="open_app", tokens=3)
    assert msg["conversation_id"] == conv["id"]

    site = db.upsert_website("Python Docs", "https://docs.python.org", category="dev", description="Official docs")
    app_row = db.upsert_app("Notepad", "notepad.exe", category="work", aliases=["np"])
    doc = db.record_document("Notes", "pdf", "backend/outputs/notes.pdf", mode="fast", size_bytes=1234)
    db.set_preference("custom_key", {"enabled": True})

    # Search across all categories
    all_items = db.search_memory()
    assert len(all_items) >= 6

    filtered = db.search_memory(query="Python")
    assert any(i.id == site["id"] for i in filtered)

    # Delete controls
    assert db.delete_memory("website_registry", site["id"]) is True
    assert db.delete_memory("app_registry", app_row["id"]) is True
    assert db.delete_memory("generated_documents", doc["id"]) is True
    assert db.delete_memory("preferences", "custom_key") is True
    assert db.delete_memory("messages", msg["id"]) is True
    assert db.delete_memory("conversations", conv["id"]) is True
    assert db.delete_memory("conversations", "nonexistent") is False

    # Settings persistence
    s1 = db.get_settings()
    assert s1.performance_mode == "balanced"
    s2 = db.update_settings(SettingsUpdate(performance_mode="efficiency", num_ctx=4096))
    assert s2.performance_mode == "efficiency"
    assert s2.num_ctx == 4096
    db.close()


# ---------------------------------------------------------------------------
# Security Tests
# ---------------------------------------------------------------------------


def test_security_allowlist_and_emergency_stop() -> None:
    sec = SecurityManager()

    # Valid safe action
    spec = sec.validate_action("open_app", {"app_name": "notepad"})
    assert spec.permission == PermissionLevel.SAFE

    # Unallowlisted action
    with pytest.raises(SecurityError):
        sec.validate_action("arbitrary_shell", {"cmd": "whoami"})

    # Explicitly blocked action
    with pytest.raises(SecurityError):
        sec.validate_action("shell_exec", {})

    # Shell injection in app_name
    with pytest.raises(SecurityError):
        sec.validate_action("open_app", {"app_name": "notepad && calc"})

    # Protected system path for destructive op
    with pytest.raises(SecurityError):
        sec.validate_action("delete_file", {"path": r"C:\Windows\System32\notepad.exe"})

    # Disallowed extra parameter
    with pytest.raises(SecurityError):
        sec.validate_action("open_app", {"app_name": "notepad", "evil": "1"})

    # Emergency stop blocks all execution
    sec.trigger_emergency_stop()
    assert sec.is_emergency_stopped() is True
    with pytest.raises(EmergencyStopError):
        sec.validate_action("open_app", {"app_name": "notepad"})

    sec.reset_emergency_stop()
    assert sec.is_emergency_stopped() is False


# ---------------------------------------------------------------------------
# Hybrid NLU Tests (all 18 intents + AI fallback)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "expected_intent"),
    [
        ("open notepad", "open_app"),
        ("close notepad", "close_app"),
        ("open C:\\temp\\notes.txt", "open_file"),
        ("find report.pdf in C:\\temp", "search_files"),
        ("create folder projects", "create_dir"),
        ("rename old.txt to new.txt", "rename_file"),
        ("move a.txt to C:\\archive", "move_file"),
        ("copy a.txt to C:\\backup", "copy_file"),
        ("delete temp.txt", "delete_file"),
        ("create pdf report on Quantum Computing", "create_doc"),
        ("visit https://example.com", "browse_web"),
        ("scrape https://example.com", "scrape_web"),
        ("summarize Artificial intelligence is transforming software.", "summarize"),
        ("take a screenshot with ocr", "screenshot"),
        ("type hello world", "keyboard_op"),
        ("click at 100 200", "mouse_op"),
        ("search memory for python", "search_memory"),
        ("open notepad and then take a screenshot", "multi_step"),
    ],
)
def test_nlu_all_18_intents(query: str, expected_intent: str) -> None:
    nlu = HybridNLU(SecurityManager())
    plan = nlu.parse(query, use_ai_fallback=False)
    assert plan.intent == expected_intent
    assert plan.source == "deterministic"
    assert len(plan.steps) >= 1
    if expected_intent == "multi_step":
        assert len(plan.steps) == 2


def test_nlu_ai_fallback_and_graceful_chat() -> None:
    def mock_ai(q: str, intents: list[str]) -> dict:
        return {
            "ok": True,
            "intent": "search_memory",
            "reply": "Searching memory via AI plan",
            "steps": [{"action_id": "search_memory", "params": {"query": "meeting"}, "description": "Search memory"}],
        }

    nlu_with_ai = HybridNLU(SecurityManager(), ai_fallback_fn=mock_ai)
    plan = nlu_with_ai.parse("what did we discuss in yesterday's sync?", use_ai_fallback=True)
    assert plan.source == "local_ai"
    assert plan.intent == "search_memory"

    nlu_offline = HybridNLU(SecurityManager(), ai_fallback_fn=None)
    chat_plan = nlu_offline.parse("what is the meaning of life?", use_ai_fallback=True)
    assert plan.steps
    assert chat_plan.intent == "chat"
    assert chat_plan.source == "fallback"


# ---------------------------------------------------------------------------
# Orchestrator Tests (execution, approval gate, cancel, emergency stop)
# ---------------------------------------------------------------------------


def test_orchestrator_approval_gate_and_cancel() -> None:
    db = Database(":memory:")
    sec = SecurityManager()
    executed: list[str] = []
    sec.register_handler("open_app", lambda p: executed.append(p["app_name"]) or {"ok": True, "verified": True})
    sec.register_handler("delete_file", lambda p: executed.append(p["path"]) or {"ok": True})

    orch = TaskOrchestrator(db, sec)
    nlu = HybridNLU(sec)

    # Safe task runs immediately
    safe_plan = nlu.parse("open notepad")
    t1 = orch.submit_plan(safe_plan)
    assert t1.status == TaskState.COMPLETED
    assert t1.progress == 100
    assert executed == ["notepad"]

    # Destructive task pauses at approval gate
    del_plan = nlu.parse("delete C:\\temp\\old.txt")
    t2 = orch.submit_plan(del_plan)
    assert t2.status == TaskState.AWAITING_APPROVAL
    assert t2.pending_approval is not None
    assert executed == ["notepad"]  # not executed yet

    # Approve and resume
    t2_done = orch.approve_task(t2.task_id, approved=True)
    assert t2_done.status == TaskState.COMPLETED
    assert t2_done.progress == 100
    assert executed == ["notepad", "C:\\temp\\old.txt"]

    # Reject another destructive task
    t3 = orch.submit_plan(nlu.parse("delete C:\\temp\\keep.txt"))
    assert t3.status == TaskState.AWAITING_APPROVAL
    t3_rej = orch.approve_task(t3.task_id, approved=False, reason="Nope")
    assert t3_rej.status == TaskState.CANCELLED
    assert executed == ["notepad", "C:\\temp\\old.txt"]

    # Emergency stop cancels pending tasks
    t4 = orch.submit_plan(nlu.parse("delete C:\\temp\\other.txt"))
    assert t4.status == TaskState.AWAITING_APPROVAL
    cancelled_count = orch.emergency_stop_all()
    assert cancelled_count == 1
    assert orch.get_task(t4.task_id).status == TaskState.CANCELLED  # type: ignore[union-attr]
    db.close()


# ---------------------------------------------------------------------------
# FastAPI Endpoint Tests
# ---------------------------------------------------------------------------


def test_fastapi_endpoints() -> None:
    app = create_app(db_path=":memory:", register_default_handlers=False)
    sec: SecurityManager = app.state.security
    sec.register_handler("open_app", lambda p: {"ok": True, "verified": True, "app": p["app_name"]})
    sec.register_handler("delete_file", lambda p: {"ok": True, "deleted": p["path"]})
    sec.register_handler("search_memory", lambda p: {"ok": True, "items": []})

    client = TestClient(app)

    # Health
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    # Chat deterministic safe intent
    r = client.post("/api/chat", json={"message": "open calculator", "use_ai_fallback": False})
    assert r.status_code == 200
    data = r.json()
    assert data["intent"] == "open_app"
    assert data["task"]["status"] == "completed"

    # Chat destructive intent -> approval gate
    r = client.post("/api/chat", json={"message": "delete C:\\temp\\junk.txt", "use_ai_fallback": False})
    assert r.status_code == 200
    data = r.json()
    assert data["requires_approval"] is True
    task_id = data["task"]["task_id"]

    # Approve via endpoint
    r = client.post(f"/api/tasks/{task_id}/approve", json={"approved": True})
    assert r.status_code == 200
    assert r.json()["status"] == "completed"

    # Memory search & settings
    r = client.get("/api/memory?q=calculator")
    assert r.status_code == 200
    assert r.json()["total"] >= 1

    r = client.put("/api/settings", json={"performance_mode": "enhanced", "num_ctx": 4096})
    assert r.status_code == 200
    assert r.json()["performance_mode"] == "enhanced"

    # Emergency stop & reset (both query param and JSON body)
    r = client.post("/api/emergency-stop")
    assert r.status_code == 200
    assert r.json()["emergency_stop"] is True

    r = client.post("/api/emergency-stop", json={"reset": True})
    assert r.status_code == 200
    assert r.json()["emergency_stop"] is False

    r = client.post("/api/emergency-stop")
    assert r.status_code == 200
    assert r.json()["emergency_stop"] is True

    r = client.post("/api/emergency-stop?reset=true")
    assert r.status_code == 200
    assert r.json()["emergency_stop"] is False

    # Control status & transitions
    r = client.get("/api/control/status")
    assert r.status_code == 200
    assert r.json()["mode"] == "USER_CONTROL"

    r = client.post("/api/control/start")
    assert r.status_code == 200
    assert r.json()["mode"] == "ASSISTANT_CONTROL"

    r = client.post("/api/control/pause")
    assert r.status_code == 200
    assert r.json()["mode"] == "PAUSED"

    r = client.post("/api/control/stop")
    assert r.status_code == 200
    assert r.json()["mode"] == "USER_CONTROL"

    # Activities (real SQLite events recorded above)
    r = client.get("/api/activities")
    assert r.status_code == 200
    acts = r.json()
    assert acts["total"] >= 4
    assert len(acts["activities"]) >= 4

    # Active window & installed apps
    r = client.get("/api/system/active-window")
    assert r.status_code == 200
    assert "ok" in r.json()

    r = client.get("/api/apps/installed?include_uwp=false")
    assert r.status_code == 200
    assert "apps" in r.json()
    assert "total" in r.json()

    # System metrics REST & WebSocket
    r = client.get("/api/system/metrics")
    assert r.status_code == 200
    metrics = r.json()
    assert metrics["ok"] is True
    assert "cpu_percent" in metrics
    assert "ram_percent" in metrics
    assert "disk_percent" in metrics
    assert "net_upload_kbps" in metrics
    assert "net_download_kbps" in metrics
    assert "active_window_title" in metrics

    with client.websocket_connect("/ws/system?interval=0.5") as ws:
        msg = ws.receive_json()
        assert msg["ok"] is True
        assert "cpu_percent" in msg
        assert "ram_used_gb" in msg
        assert "timestamp" in msg
