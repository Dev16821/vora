"""HTTP/SSE client for the VORA backend.

This module contains no assistant logic: it only speaks to the existing
FastAPI surface and parses its responses.
"""

from __future__ import annotations

import json
import os
from typing import Any, Callable, Iterable, Iterator

import requests

DEFAULT_BASE_URL = os.environ.get("VORA_API_URL", "http://127.0.0.1:8000/api")


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


def parse_sse(lines: Iterable[str]) -> Iterator[dict[str, str]]:
    """Turn SSE lines into ``{"event": ..., "data": ...}`` frames."""
    event: str | None = None
    data: list[str] = []
    for raw in lines:
        line = raw.rstrip("\r")
        if not line:
            if data:
                yield {"event": event or "message", "data": "\n".join(data)}
            event = None
            data = []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
    if data:
        yield {"event": event or "message", "data": "\n".join(data)}


class ApiClient:
    def __init__(self, base_url: str | None = None, timeout: float = 10.0) -> None:
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def request(self, method: str, path: str, timeout: float | None = None, **kwargs: Any) -> Any:
        try:
            response = requests.request(
                method, self._url(path), timeout=timeout or self.timeout, **kwargs
            )
        except requests.RequestException as exc:
            raise ApiError(f"Backend unreachable: {exc}") from exc
        if not response.ok:
            detail = f"HTTP {response.status_code}"
            try:
                payload = response.json()
                if isinstance(payload, dict) and payload.get("detail"):
                    detail = str(payload["detail"])
            except ValueError:
                pass
            raise ApiError(detail, response.status_code)
        if not response.content:
            return None
        return response.json()

    # -- read paths -------------------------------------------------
    def health(self) -> dict[str, Any]:
        return self.request("GET", "/health", timeout=15)

    def settings(self) -> dict[str, Any]:
        return self.request("GET", "/settings")

    def models(self) -> dict[str, Any]:
        return self.request("GET", "/models")

    def tasks(self) -> dict[str, Any]:
        return self.request("GET", "/tasks")

    def conversations(self, limit: int = 50) -> dict[str, Any]:
        return self.request("GET", f"/conversations?limit={limit}")

    def messages(self, conversation_id: str, limit: int = 100) -> dict[str, Any]:
        return self.request(
            "GET",
            f"/conversations/{requests.utils.quote(conversation_id, safe='')}/messages?limit={limit}",
        )

    def activities(self, limit: int = 50) -> dict[str, Any]:
        return self.request("GET", f"/activities?limit={limit}")

    def applications(self, refresh: bool = False) -> dict[str, Any]:
        return self.request("GET", f"/applications?refresh={str(refresh).lower()}")

    def running_apps(self) -> dict[str, Any]:
        return self.request("GET", "/apps/running")

    def voice_status(self) -> dict[str, Any]:
        return self.request("GET", "/voice/status")

    # -- write paths ------------------------------------------------
    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        return self.request("PUT", "/settings", json=patch)

    def approve(self, task_id: str, approved: bool, reason: str | None = None) -> dict[str, Any]:
        return self.request(
            "POST", f"/tasks/{task_id}/approve", json={"approved": approved, "reason": reason}
        )

    def cancel(self, task_id: str) -> dict[str, Any]:
        return self.request("POST", f"/tasks/{task_id}/cancel")

    def emergency_stop(self, reset: bool = False) -> dict[str, Any]:
        suffix = "?reset=true" if reset else ""
        return self.request("POST", f"/emergency-stop{suffix}")

    def control(self, action: str) -> dict[str, Any]:
        if action not in {"start", "pause", "stop"}:
            raise ValueError(f"Unknown control action: {action}")
        return self.request("POST", f"/control/{action}")

    def open_app(self, name: str, args: list[str] | None = None) -> dict[str, Any]:
        return self.request("POST", "/apps/open", json={"app_name": name, "args": args or []})

    def close_app(self, name: str, pid: int | None = None, force: bool = False) -> dict[str, Any]:
        body: dict[str, Any] = {"app_name": name, "force": force, "confirm": True}
        if pid is not None:
            body["pid"] = pid
        return self.request("POST", "/apps/close", json=body, timeout=30)

    def speak(self, text: str) -> dict[str, Any]:
        return self.request("POST", "/voice/speak", json={"text": text})

    # -- streaming --------------------------------------------------
    def stream_chat(
        self,
        message: str,
        conversation_id: str | None = None,
        execute: bool = True,
        use_ai_fallback: bool = True,
        cancel: Callable[[], bool] | None = None,
    ) -> Iterator[dict[str, Any]]:
        body = {
            "message": message,
            "conversation_id": conversation_id,
            "execute": execute,
            "use_ai_fallback": use_ai_fallback,
        }
        try:
            response = requests.post(
                self._url("/chat/stream"), json=body, stream=True, timeout=180
            )
        except requests.RequestException as exc:
            raise ApiError(f"Backend unreachable: {exc}") from exc
        with response:
            if not response.ok:
                raise ApiError(f"HTTP {response.status_code}", response.status_code)

            def decoded_lines():
                for raw in response.iter_lines():
                    if cancel is not None and cancel():
                        return
                    yield raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw

            for frame in parse_sse(decoded_lines()):
                try:
                    frame["data"] = json.loads(frame["data"])
                except ValueError as exc:
                    raise ApiError("Malformed stream frame from backend") from exc
                yield frame
