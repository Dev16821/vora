"""API route tests for the computer-use engine."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.engines.computer_use import executor

INSTRUCTION = "Send Rahul a WhatsApp message saying I'll be 15 minutes late"


@pytest.fixture()
def client(tmp_path) -> TestClient:
    return TestClient(create_app(db_path=tmp_path / "computer.db", register_default_handlers=False))


def test_plan_route(client):
    response = client.post("/api/computer/plan", json={"instruction": INSTRUCTION})
    assert response.status_code == 200
    body = response.json()
    assert body["app"] == "whatsapp"
    assert body["steps"][-1]["kind"] == "external_send"


def test_plan_route_rejects_garbage(client):
    response = client.post("/api/computer/plan", json={"instruction": "make me a sandwich"})
    assert response.status_code == 422


def test_observe_route(client):
    body = client.post("/api/computer/observe").json()
    assert body["ok"] is True
    assert body["screen"]["width"] > 0
    assert "ok" in body["active_window"]


def test_elements_route_unknown_window(client):
    response = client.post(
        "/api/computer/elements",
        json={"window_title": "No Such Window XYZ", "query": {"name": "anything"}},
    )
    assert response.status_code == 200
    assert response.json() == {"elements": [], "total": 0}


def test_status_route(client):
    body = client.get("/api/computer/status").json()
    assert body["available"] is True
    assert isinstance(body["uia_available"], bool)
    assert body["pending_sends"] == []
    assert body["control_mode"] == "USER_CONTROL"


def test_execute_route_uses_prepare_and_logs(client, monkeypatch):
    monkeypatch.setattr(
        executor.PlanExecutor,
        "prepare",
        lambda self, plan: {
            "ok": True,
            "requires_approval": True,
            "preview": plan.preview,
            "token": "t" * 16,
            "steps": [],
        },
    )
    response = client.post("/api/computer/execute", json={"instruction": INSTRUCTION})
    assert response.status_code == 200
    assert response.json()["requires_approval"] is True
    activities = client.get("/api/activities?event_type=COMPUTER_USE_PREPARE").json()
    assert activities["total"] >= 1


def test_send_route_rejects_unknown_token(client):
    response = client.post("/api/computer/send", json={"token": "deadbeefdeadbeef"})
    assert response.status_code == 409


def test_execute_blocked_when_paused(client):
    client.post("/api/control/pause")
    try:
        response = client.post("/api/computer/execute", json={"instruction": INSTRUCTION})
    finally:
        client.post("/api/control/stop")
    assert response.status_code == 423
