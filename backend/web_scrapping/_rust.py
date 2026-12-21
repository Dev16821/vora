"""Subprocess bridge to the Rust web-scraping engine (``vora-scrape``).

Two transport modes:

- ``oneshot`` (default): one process per request.
- ``persistent``: a single ``vora-scrape --serve`` worker exchanging one JSON
  object per line, removing process-startup cost.

Set ``VORA_SCRAPER_MODE=persistent`` to change the default. The engine never
receives shell commands, and Python validates every request before sending it.
"""

from __future__ import annotations

import atexit
import json
import math
import os
import subprocess
import threading
from pathlib import Path
from typing import Any

_BASE_DIR = Path(__file__).resolve().parent
_BINARY_NAME = "vora-scrape.exe" if os.name == "nt" else "vora-scrape"
_DEFAULT_TIMEOUT = 30.0
_MAX_URL_CHARS = 8192
_MAX_PATH_CHARS = 4096
_MODES = frozenset({"oneshot", "persistent"})
# The persistent worker is the default: one-shot startup cost (~22 ms) was
# measured to exceed the work itself for every operation.
_DEFAULT_MODE = os.environ.get("VORA_SCRAPER_MODE", "persistent").strip().lower()

_ALLOWED_OPS = frozenset(
    {
        "validate_url",
        "scrape",
        "fetch_clean",
        "check_internet",
        "normalize_url",
        "is_url_scraped",
        "store",
        "get_saved",
    }
)

_EXC_MAP: dict[str, type[Exception]] = {
    "ValueError": ValueError,
    "TypeError": TypeError,
    "OSError": OSError,
    "PermissionError": PermissionError,
    "RuntimeError": RuntimeError,
    "OverflowError": OverflowError,
}

_worker: subprocess.Popen | None = None
_worker_lock = threading.Lock()


class RustEngineError(RuntimeError):
    """The Rust engine failed or returned something unusable."""


class RustEngineUnavailable(RustEngineError):
    """The Rust engine binary could not be found or started."""


def binary_path() -> Path:
    configured = os.environ.get("VORA_SCRAPER_BIN")
    candidates: list[Path] = []
    if configured:
        candidates.append(Path(configured))
    candidates.extend(
        [
            _BASE_DIR / "bin" / _BINARY_NAME,
            _BASE_DIR / "rust" / "vora-scrape" / "target" / "release" / _BINARY_NAME,
            _BASE_DIR / "rust" / "vora-scrape" / "target" / "debug" / _BINARY_NAME,
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise RustEngineUnavailable(
        "Rust scraping engine not found. Build it with: "
        "cd backend/web_scrapping/rust/vora-scrape; cargo build --release"
    )


def _validate(op: str, payload: dict[str, Any]) -> None:
    if op not in _ALLOWED_OPS:
        raise ValueError(f"Unsupported Rust engine operation: {op!r}")
    url = payload.get("url")
    if url is not None:
        if not isinstance(url, str):
            raise TypeError("url must be a string.")
        if len(url) > _MAX_URL_CHARS:
            raise ValueError(f"url exceeds {_MAX_URL_CHARS} characters.")
    storage_path = payload.get("storage_path")
    if storage_path is not None:
        if not isinstance(storage_path, str):
            raise TypeError("storage_path must be a string.")
        if len(storage_path) > _MAX_PATH_CHARS or "\x00" in storage_path:
            raise ValueError("storage_path is invalid.")
    # JSON cannot represent NaN/Infinity, and Python rejects booleans; both
    # are rejected with the engine's canonical message before spawning.
    if op == "check_internet":
        timeout = payload.get("timeout", 3)
        if isinstance(timeout, bool) or (
            isinstance(timeout, float) and not math.isfinite(timeout)
        ):
            raise ValueError("timeout must be a positive finite number.")


def _parse_response(raw: str) -> Any:
    try:
        response = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RustEngineError("Rust scraping engine returned malformed JSON.") from exc
    if not isinstance(response, dict) or "ok" not in response:
        raise RustEngineError("Rust scraping engine returned an unexpected response.")
    if response["ok"]:
        return response.get("data")

    error = response.get("error") or {}
    kind = str(error.get("type") or "RuntimeError")
    message = str(error.get("message") or "Rust scraping engine failed.")
    raise _EXC_MAP.get(kind, RuntimeError)(message)


def _call_oneshot(request: str, timeout: float) -> str:
    executable = binary_path()
    try:
        completed = subprocess.run(  # noqa: S603 - fixed executable, JSON on stdin
            [str(executable)],
            input=request,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise RustEngineError(f"Rust scraping engine timed out after {timeout:.0f}s") from exc
    except OSError as exc:
        raise RustEngineUnavailable(f"Could not start the Rust scraping engine: {exc}") from exc
    if completed.returncode != 0:
        raise RustEngineError(
            f"Rust scraping engine exited with code {completed.returncode}: "
            f"{(completed.stderr or '').strip()[:500]}"
        )
    return completed.stdout


def _start_worker() -> subprocess.Popen:
    global _worker
    if _worker is not None and _worker.poll() is None:
        return _worker
    executable = binary_path()
    _worker = subprocess.Popen(  # noqa: S603 - fixed executable, JSON over stdin
        [str(executable), "--serve"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return _worker


def shutdown_worker() -> None:
    """Stop the persistent worker, if any (called on interpreter exit)."""
    global _worker
    with _worker_lock:
        worker, _worker = _worker, None
    if worker is None:
        return
    try:
        if worker.stdin:
            worker.stdin.close()
    except OSError:
        pass
    try:
        worker.wait(timeout=3)
    except subprocess.TimeoutExpired:
        worker.kill()
        worker.wait(timeout=3)


atexit.register(shutdown_worker)


def _readline_with_timeout(worker: subprocess.Popen, timeout: float) -> str:
    assert worker.stdout is not None
    result: dict[str, str] = {}

    def read() -> None:
        result["line"] = worker.stdout.readline()

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(timeout)
    if reader.is_alive():
        worker.kill()
        raise RustEngineError(f"Rust scraping worker timed out after {timeout:.0f}s")
    return result.get("line", "")


def _call_persistent(request: str, timeout: float) -> str:
    with _worker_lock:
        worker = _start_worker()
        assert worker.stdin is not None
        try:
            worker.stdin.write(request + "\n")
            worker.stdin.flush()
        except OSError as exc:
            raise RustEngineError(f"Rust scraping worker is not writable: {exc}") from exc
        line = _readline_with_timeout(worker, timeout)
    if not line:
        shutdown_worker()
        raise RustEngineError("Rust scraping worker exited unexpectedly.")
    return line


def call(
    op: str,
    _timeout: float = _DEFAULT_TIMEOUT,
    _mode: str | None = None,
    **payload: Any,
) -> Any:
    """Run one operation in the Rust engine and return its ``data`` field."""
    _validate(op, payload)
    mode = (_mode or _DEFAULT_MODE).lower()
    if mode not in _MODES:
        raise ValueError(f"Unsupported Rust engine transport mode: {mode!r}")
    request = json.dumps({"op": op, **payload}, ensure_ascii=False)
    raw = _call_persistent(request, _timeout) if mode == "persistent" else _call_oneshot(request, _timeout)
    return _parse_response(raw)
