"""Tests for the SSE chat streaming endpoint and shared chat event pipeline."""

import json

from fastapi.testclient import TestClient

from backend.app.main import create_app


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for frame in raw.split("\n\n"):
        if not frame.strip():
            continue
        event = "message"
        data = ""
        for line in frame.split("\n"):
            if line.startswith("event: "):
                event = line[len("event: "):]
            elif line.startswith("data: "):
                data += line[len("data: "):]
        if data:
            events.append((event, json.loads(data)))
    return events


def _patch_llm(monkeypatch, chunks=("Hello ", "world")):
    from backend.engines import local_ai

    monkeypatch.setattr(
        local_ai, "is_available", lambda *a, **k: {"available": True, "models": ["fake:1"], "error": None}
    )

    def fake_stream(*a, **k):
        for text in chunks:
            yield {"ok": True, "text": text, "done": False, "error": None}
        yield {"ok": True, "text": "", "done": True, "error": None}

    monkeypatch.setattr(local_ai, "generate_text_stream", fake_stream)


def test_chat_stream_emits_intent_tokens_and_done(tmp_path, monkeypatch):
    _patch_llm(monkeypatch)
    client = TestClient(create_app(db_path=str(tmp_path / "stream.db")))
    res = client.post("/api/chat/stream", json={"message": "why is the sky blue?", "execute": False})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(res.text)
    names = [name for name, _ in events]
    assert names[0] == "intent"
    assert "token" in names and names[-1] == "done"
    tokens = [payload["text"] for name, payload in events if name == "token"]
    assert tokens == ["Hello ", "world"]
    done = events[-1][1]
    assert done["reply"] == "Hello world"
    assert done["conversation_id"]


def test_chat_stream_conversation_continuity(tmp_path, monkeypatch):
    _patch_llm(monkeypatch, chunks=("first answer",))
    client = TestClient(create_app(db_path=str(tmp_path / "cont.db")))
    first = _parse_sse(
        client.post("/api/chat/stream", json={"message": "why do cats purr?", "execute": False}).text
    )[-1][1]
    conv_id = first["conversation_id"]
    second = _parse_sse(
        client.post(
            "/api/chat/stream",
            json={"message": "and why do dogs bark?", "execute": False, "conversation_id": conv_id},
        ).text
    )[-1][1]
    assert second["conversation_id"] == conv_id
    messages = client.get(f"/api/conversations/{conv_id}/messages").json()["messages"]
    assert len(messages) == 4


def test_chat_json_endpoint_still_works_without_llm(tmp_path, monkeypatch):
    from backend.engines import local_ai

    monkeypatch.setattr(
        local_ai, "is_available", lambda *a, **k: {"available": False, "models": [], "error": "offline"}
    )
    client = TestClient(create_app(db_path=str(tmp_path / "json.db")))
    res = client.post("/api/chat", json={"message": "why is the sky blue?", "execute": False})
    assert res.status_code == 200
    body = res.json()
    assert body["reply"]
    assert body["conversation_id"]
    assert body["intent"] == "chat"
