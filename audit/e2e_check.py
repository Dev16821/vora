"""End-to-end probe of the running VORA backend.

Run from the repository root while the backend listens on 127.0.0.1:8000:
    py audit/e2e_check.py
"""

from __future__ import annotations

import json
import time

import psutil
import requests

BASE = "http://127.0.0.1:8000"


def call(method: str, path: str, timeout: float = 60, **kwargs):
    started = time.perf_counter()
    response = requests.request(method, BASE + path, timeout=timeout, **kwargs)
    elapsed = (time.perf_counter() - started) * 1000
    return response, elapsed


def show(label: str, response: requests.Response, elapsed: float, extra: str = "") -> dict:
    try:
        body = response.json()
    except ValueError:
        body = {"text": response.text[:120]}
    detail = extra or json.dumps(body)[:170]
    print(f"{label:<38} {response.status_code:>3} {elapsed:8.1f} ms  {detail}")
    return body if isinstance(body, dict) else {}


def main() -> int:
    print(f"{'check':<38} {'code':>3} {'latency':>11}  detail")

    response, elapsed = call("GET", "/api/health")
    health = show("health", response, elapsed, f"ollama={response.json().get('ollama_available')} voice={response.json().get('voice_available')}")
    response, elapsed = call("GET", "/api/health")
    show("health (cached probe)", response, elapsed)

    response, elapsed = call("GET", "/api/system/metrics")
    show("system metrics", response, elapsed)

    response, elapsed = call("GET", "/api/applications")
    show("applications", response, elapsed, f"total={response.json().get('total')}")
    response, elapsed = call("GET", "/api/applications")
    show("applications (sync throttled)", response, elapsed, f"total={response.json().get('total')}")

    response, elapsed = call("GET", "/api/apps/running")
    show("apps/running", response, elapsed, f"count={len(response.json().get('apps', []))}")
    response, elapsed = call("GET", "/api/apps/running")
    show("apps/running (cached)", response, elapsed)

    response, elapsed = call("POST", "/api/files/search", json={"directory": ".", "query": "README", "max_results": 10})
    show("files/search", response, elapsed, f"results={len(response.json().get('results', []))}")

    response, elapsed = call("GET", "/api/activities?limit=3")
    show("activities", response, elapsed, f"total={response.json().get('total')}")

    response, elapsed = call("POST", "/api/web/scrape", json={"url": "https://example.com", "save": False}, timeout=30)
    body = show("web/scrape example.com", response, elapsed, f"title={body_title(response)}")
    response, elapsed = call("POST", "/api/web/scrape", json={"url": "not a url", "save": False})
    show("web/scrape invalid URL (error path)", response, elapsed)

    response, elapsed = call("POST", "/api/apps/open", json={"app_name": "calculator"}, timeout=30)
    show("apps/open calculator", response, elapsed, f"verified={response.json().get('verified')} pid={response.json().get('pid')}")
    response, elapsed = call("POST", "/api/apps/close", json={"app_name": "calculator", "confirm": True}, timeout=30)
    show("apps/close calculator", response, elapsed, f"verified={response.json().get('verified')} status={response.json().get('verification_status')}")

    response, elapsed = call("POST", "/api/apps/open", json={"app_name": "DefinitelyNotAnApp123"})
    show("apps/open missing app (error path)", response, elapsed)

    response, elapsed = call(
        "POST",
        "/api/chat",
        json={"message": "Explain in one sentence why the sky is blue.", "execute": True, "use_ai_fallback": True},
        timeout=180,
    )
    body = show("chat general question (Ollama)", response, elapsed, f"intent={response.json().get('intent')} source={response.json().get('source')}")
    print(f"{'   reply':<38} {str(body.get('reply', ''))[:150]}")

    started = time.perf_counter()
    events: list[str] = []
    with requests.post(
        BASE + "/api/chat/stream",
        json={"message": "Say hello in exactly five words.", "execute": True, "use_ai_fallback": True},
        stream=True,
        timeout=180,
    ) as stream:
        event = None
        for line in stream.iter_lines(decode_unicode=True):
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: ") and event:
                events.append(event)
    print(f"{'chat/stream':<38} {stream.status_code:>3} {(time.perf_counter() - started) * 1000:8.1f} ms  events={events}")

    response, elapsed = call("GET", "/api/conversations?limit=5")
    conversations = response.json().get("conversations", [])
    show("conversations", response, elapsed, f"count={len(conversations)}")
    if conversations:
        conv_id = conversations[0]["id"]
        response, elapsed = call("GET", f"/api/conversations/{conv_id}/messages")
        show("conversation messages", response, elapsed, f"count={response.json().get('total')}")

    response, elapsed = call("GET", "/api/settings")
    original = response.json()
    response, elapsed = call("PUT", "/api/settings", json={"performance_mode": "efficiency"})
    show("settings -> efficiency", response, elapsed)
    response, elapsed = call("PUT", "/api/settings", json={"performance_mode": original["performance_mode"]})
    show("settings restored", response, elapsed)

    response, elapsed = call("POST", "/api/emergency-stop")
    show("emergency stop", response, elapsed)
    response, elapsed = call("POST", "/api/chat", json={"message": "open notepad", "execute": True})
    show("chat during E-stop (no crash)", response, elapsed, f"task={response.json().get('task')}")
    response, elapsed = call("POST", "/api/emergency-stop?reset=true")
    show("emergency reset", response, elapsed)

    # Full orchestrator path: NLU -> plan -> engine -> verification -> approval gate.
    response, elapsed = call("POST", "/api/chat", json={"message": "open calculator", "execute": True}, timeout=120)
    task = response.json().get("task") or {}
    show("chat open calculator (orchestrator)", response, elapsed, f"intent={response.json().get('intent')} task={task.get('status')}")
    response, elapsed = call("POST", "/api/chat", json={"message": "close calculator", "execute": True}, timeout=120)
    task = response.json().get("task") or {}
    show("chat close calculator (approval gate)", response, elapsed, f"requires_approval={response.json().get('requires_approval')} task={task.get('status')}")
    if task.get("task_id"):
        response, elapsed = call("POST", f"/api/tasks/{task['task_id']}/approve", json={"approved": True}, timeout=120)
        show("approve close task", response, elapsed, f"status={response.json().get('status')}")

    try:
        listeners = [c for c in psutil.net_connections(kind="inet") if c.laddr and c.laddr.port == 8000 and c.status == "LISTEN"]
        process = psutil.Process(listeners[0].pid)
        print(f"\nbackend pid={process.pid} rss={process.memory_info().rss / 1024 / 1024:.1f} MB cpu={process.cpu_percent(interval=1.0):.1f} %")
    except Exception as exc:  # noqa: BLE001 - diagnostics only
        print(f"\nbackend resource probe unavailable: {exc}")
    return 0


def body_title(response: requests.Response) -> str:
    try:
        return repr(response.json().get("title"))
    except ValueError:
        return "?"


if __name__ == "__main__":
    raise SystemExit(main())
