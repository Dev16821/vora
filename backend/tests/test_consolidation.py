"""Regression tests for the consolidation pass.

Covers: chat under emergency stop, reviewed organize plans, normalized
document listing, orchestration control checks, lock scope, and SQLite setup.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.db import DEFAULT_DB_PATH, Database
from backend.app.main import create_app
from backend.app.models import ActionPlan, ActionStep, TaskState
from backend.app.orchestrator import TaskOrchestrator
from backend.app.security import SecurityError, SecurityManager


def _plan(*steps: ActionStep) -> ActionPlan:
    return ActionPlan(intent="test", steps=list(steps), summary="test plan")


def test_chat_under_emergency_stop_returns_clean_response(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "stop.db", register_default_handlers=False)
    app.state.security.register_handler(
        "open_app", lambda p: {"verified": True, "display_name": p["app_name"]}
    )
    client = TestClient(app)

    client.post("/api/emergency-stop")
    res = client.post(
        "/api/chat",
        json={"message": "open calculator", "execute": True, "use_ai_fallback": False},
    )

    assert res.status_code == 200
    body = res.json()
    assert body["task"] is None
    assert "emergency stop" in body["reply"].lower()
    client.post("/api/emergency-stop?reset=true")


def test_paused_control_mode_blocks_direct_actions(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "control.db", register_default_handlers=False)
    app.state.security.register_handler("open_app", lambda p: {"verified": True})
    client = TestClient(app)

    client.post("/api/control/pause")
    blocked = client.post("/api/apps/open", json={"app_name": "notepad"})
    assert blocked.status_code == 423

    client.post("/api/control/stop")
    allowed = client.post("/api/apps/open", json={"app_name": "notepad"})
    assert allowed.status_code == 200


def test_orchestrator_honors_control_check(tmp_path: Path) -> None:
    db = Database(tmp_path / "orch.db")
    security = SecurityManager()
    security.register_handler("open_app", lambda p: {"verified": True})

    def deny() -> None:
        raise SecurityError("Assistant is paused.")

    orch = TaskOrchestrator(db, security, control_check=deny)
    task = orch.submit_plan(_plan(ActionStep(action_id="open_app", params={"app_name": "x"})))

    assert task.status == TaskState.FAILED
    assert "paused" in (task.error or "").lower()
    db.close()


def test_orchestrator_releases_lock_while_executing(tmp_path: Path) -> None:
    db = Database(tmp_path / "lock.db")
    security = SecurityManager()
    started = threading.Event()
    release = threading.Event()

    def slow_handler(_p: dict) -> dict:
        started.set()
        release.wait(5)
        return {"verified": True}

    security.register_handler("open_app", slow_handler)
    orch = TaskOrchestrator(db, security)
    result: list = []
    worker = threading.Thread(
        target=lambda: result.append(
            orch.submit_plan(_plan(ActionStep(action_id="open_app", params={"app_name": "x"})))
        )
    )
    worker.start()
    try:
        assert started.wait(5)
        began = time.monotonic()
        orch.list_tasks()
        elapsed = time.monotonic() - began
        assert elapsed < 1.0, f"list_tasks blocked for {elapsed:.2f}s while a step ran"
    finally:
        release.set()
        worker.join(5)
    assert result and result[0].status == TaskState.COMPLETED
    db.close()


def test_organize_executes_the_reviewed_plan_once(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "org.db")
    client = TestClient(app)
    work = tmp_path / "work"
    work.mkdir()
    (work / "note.txt").write_text("hello", encoding="utf-8")
    (work / "pixel.png").write_bytes(b"png")

    preview = client.post("/api/files/organize", json={"directory": str(work)}).json()
    assert preview["count"] == 2
    plan_id = preview["plan_id"]

    executed = client.post(
        "/api/files/organize",
        json={"directory": str(work), "execute": True, "confirm": True, "plan_id": plan_id},
    ).json()
    assert executed["moved_count"] == 2
    assert (work / "Documents" / "note.txt").is_file()
    assert (work / "Images" / "pixel.png").is_file()

    replay = client.post(
        "/api/files/organize",
        json={"directory": str(work), "execute": True, "confirm": True, "plan_id": plan_id},
    )
    assert replay.status_code == 409


def test_organize_rejects_a_plan_for_another_directory(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "org2.db")
    client = TestClient(app)
    work = tmp_path / "work"
    work.mkdir()
    (work / "a.txt").write_text("a", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()

    plan_id = client.post("/api/files/organize", json={"directory": str(work)}).json()["plan_id"]
    res = client.post(
        "/api/files/organize",
        json={"directory": str(other), "execute": True, "confirm": True, "plan_id": plan_id},
    )
    assert res.status_code == 409


def test_docs_list_normalizes_filesystem_entries(tmp_path: Path, monkeypatch) -> None:
    from backend.engines import doc_gen

    app = create_app(db_path=tmp_path / "docs.db")
    client = TestClient(app)
    monkeypatch.setattr(
        doc_gen,
        "list_documents",
        lambda output_dir="": [
            {
                "name": "weekly-report.txt",
                "path": "C:/out/weekly-report.txt",
                "format": "txt",
                "size_bytes": 42,
                "modified_at": "2026-12-19T10:00:00+00:00",
            }
        ],
    )

    docs = client.get("/api/docs/list").json()["documents"]
    assert docs[0]["title"] == "weekly-report"
    assert docs[0]["created_at"] == "2026-12-19T10:00:00+00:00"
    assert docs[0]["source"] == "filesystem"


def test_database_default_path_is_absolute_and_wal_enabled(tmp_path: Path) -> None:
    assert DEFAULT_DB_PATH.is_absolute()
    db = Database(tmp_path / "wal.db")
    try:
        mode = db._conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
    finally:
        db.close()
