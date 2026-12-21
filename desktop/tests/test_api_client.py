import pytest
import requests

from desktop import api_client
from desktop.api_client import ApiClient, ApiError


class FakeResponse:
    def __init__(self, status=200, payload=None, content=b"x"):
        self.status_code = status
        self._payload = payload
        self.content = content
        self.ok = 200 <= status < 400

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def test_base_url_normalized():
    assert ApiClient("http://127.0.0.1:8000/api/").base_url == "http://127.0.0.1:8000/api"


def test_network_failure_maps_to_api_error(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(api_client.requests, "request", boom)
    with pytest.raises(ApiError, match="Backend unreachable"):
        ApiClient().health()


def test_http_error_uses_detail(monkeypatch):
    monkeypatch.setattr(
        api_client.requests, "request", lambda *a, **k: FakeResponse(400, {"detail": "bad input"})
    )
    with pytest.raises(ApiError) as info:
        ApiClient().request("POST", "/x")
    assert str(info.value) == "bad input"
    assert info.value.status == 400


def test_empty_body_returns_none(monkeypatch):
    monkeypatch.setattr(
        api_client.requests, "request", lambda *a, **k: FakeResponse(200, None, content=b"")
    )
    assert ApiClient().request("POST", "/x") is None


class FakeStream:
    ok = True
    status_code = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_lines(self):
        yield b"event: intent"
        yield b'data: {"intent": "open_app"}'
        yield b""
        yield b"event: done"
        yield b'data: {"reply": "hi"}'
        yield b""


def test_stream_chat_parses_frames(monkeypatch):
    monkeypatch.setattr(api_client.requests, "post", lambda *a, **k: FakeStream())
    frames = list(ApiClient().stream_chat("hello"))
    assert [f["event"] for f in frames] == ["intent", "done"]
    assert frames[0]["data"] == {"intent": "open_app"}
    assert frames[1]["data"] == {"reply": "hi"}


def test_stream_chat_cancel(monkeypatch):
    monkeypatch.setattr(api_client.requests, "post", lambda *a, **k: FakeStream())
    frames = list(ApiClient().stream_chat("hello", cancel=lambda: True))
    assert frames == []
