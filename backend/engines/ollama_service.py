"""Start/stop the local Ollama service on demand.

VORA talks to Ollama over HTTP. This helper makes sure the service is up
when the application starts, without ever downloading models and without
touching an Ollama instance the user already runs.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

import requests

DEFAULT_URL = "http://127.0.0.1:11434"


def is_running(base_url: str = DEFAULT_URL, timeout: float = 0.4) -> bool:
    """Return True when the Ollama HTTP API answers."""
    try:
        response = requests.get(f"{base_url.rstrip('/')}/api/tags", timeout=timeout)
        return response.status_code < 500
    except requests.RequestException:
        return False


def find_executable() -> Optional[str]:
    """Locate ollama.exe on PATH or in the usual Windows install folders."""
    found = shutil.which("ollama")
    if found:
        return found
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Ollama" / "ollama.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def start(base_url: str = DEFAULT_URL, wait_seconds: float = 10.0) -> dict[str, Any]:
    """Start ``ollama serve`` if needed and wait until the API answers.

    Returns a dict with ``ok``, ``started``, an optional ``process`` handle
    (only when this call spawned it) and a human-readable ``reason``.
    """
    if is_running(base_url):
        return {"ok": True, "started": False, "process": None, "reason": "already running"}

    executable = find_executable()
    if not executable:
        return {"ok": False, "started": False, "process": None, "reason": "ollama executable not found"}

    creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(  # noqa: S603 - fixed executable and arguments
        [executable, "serve"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        creationflags=creation_flags,
    )

    deadline = time.monotonic() + max(0.5, wait_seconds)
    while time.monotonic() < deadline:
        if is_running(base_url, timeout=0.5):
            return {"ok": True, "started": True, "process": process, "reason": f"started (pid {process.pid})"}
        if process.poll() is not None:
            return {
                "ok": False,
                "started": False,
                "process": None,
                "reason": f"ollama exited with code {process.returncode}",
            }
        time.sleep(0.25)

    return {
        "ok": False,
        "started": False,
        "process": process,
        "reason": "timed out waiting for the Ollama API",
    }


def stop(process: Optional[subprocess.Popen]) -> None:
    """Stop a process that this module started (never a user-managed one)."""
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
