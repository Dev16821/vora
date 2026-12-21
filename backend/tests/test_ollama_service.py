"""Tests for the Ollama service lifecycle helper."""

from __future__ import annotations

from backend.engines import ollama_service


class FakeProcess:
    def __init__(self, exit_code: int | None = None) -> None:
        self.pid = 4242
        self.returncode = exit_code
        self.terminated = False
        self.killed = False

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout: float | None = None) -> int | None:
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9


def test_start_returns_already_running(monkeypatch) -> None:
    monkeypatch.setattr(ollama_service, "is_running", lambda *a, **k: True)
    spawned: list[int] = []
    monkeypatch.setattr(ollama_service.subprocess, "Popen", lambda *a, **k: spawned.append(1))

    result = ollama_service.start()

    assert result == {"ok": True, "started": False, "process": None, "reason": "already running"}
    assert spawned == []


def test_start_without_executable(monkeypatch) -> None:
    monkeypatch.setattr(ollama_service, "is_running", lambda *a, **k: False)
    monkeypatch.setattr(ollama_service, "find_executable", lambda: None)

    result = ollama_service.start()

    assert result["ok"] is False
    assert result["started"] is False
    assert "not found" in result["reason"]


def test_start_spawns_and_waits_for_api(monkeypatch) -> None:
    states = iter([False, False, True])
    monkeypatch.setattr(ollama_service, "is_running", lambda *a, **k: next(states))
    monkeypatch.setattr(ollama_service, "find_executable", lambda: r"C:\fake\ollama.exe")
    fake = FakeProcess()
    monkeypatch.setattr(ollama_service.subprocess, "Popen", lambda *a, **k: fake)
    monkeypatch.setattr(ollama_service.time, "sleep", lambda _s: None)

    result = ollama_service.start(wait_seconds=5)

    assert result["ok"] is True
    assert result["started"] is True
    assert result["process"] is fake


def test_start_reports_early_exit(monkeypatch) -> None:
    monkeypatch.setattr(ollama_service, "is_running", lambda *a, **k: False)
    monkeypatch.setattr(ollama_service, "find_executable", lambda: "ollama")
    fake = FakeProcess(exit_code=3)
    monkeypatch.setattr(ollama_service.subprocess, "Popen", lambda *a, **k: fake)
    monkeypatch.setattr(ollama_service.time, "sleep", lambda _s: None)

    result = ollama_service.start(wait_seconds=1)

    assert result["ok"] is False
    assert "exited" in result["reason"]


def test_stop_only_touches_running_processes() -> None:
    running = FakeProcess()
    ollama_service.stop(running)
    assert running.terminated is True

    finished = FakeProcess(exit_code=0)
    ollama_service.stop(finished)
    assert finished.terminated is False

    ollama_service.stop(None)


def test_app_lifespan_starts_and_stops_managed_ollama(tmp_path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from backend.app import main as main_mod

    calls: dict = {}

    class FakeService:
        @staticmethod
        def start(url):
            calls["start"] = url
            return {"ok": True, "started": True, "process": FakeProcess(), "reason": "started"}

        @staticmethod
        def stop(process):
            calls["stop"] = process

    real_try_load = main_mod._try_load_engine

    def fake_try_load(name):
        if name == "ollama_service":
            return FakeService
        return real_try_load(name)

    monkeypatch.setattr(main_mod, "_try_load_engine", fake_try_load)
    app = main_mod.create_app(
        db_path=tmp_path / "life.db",
        register_default_handlers=False,
        manage_ollama=True,
    )
    pid_file = tmp_path / "ollama.pid"

    with TestClient(app):
        assert calls["start"] == "http://127.0.0.1:11434"
        assert pid_file.read_text(encoding="utf-8") == "4242"

    assert "stop" in calls
    assert not pid_file.exists()
