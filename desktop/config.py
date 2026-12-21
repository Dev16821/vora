"""Persisted desktop-shell preferences (window position, theme, API base)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "bar_x": None,
    "bar_y": None,
    "theme": "dark",
    "overlay_enabled": False,
    "api_base": "http://127.0.0.1:8000/api",
}


def config_path() -> Path:
    override = os.environ.get("VORA_DESKTOP_CONFIG")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "VORA" / "desktop.json"


class DesktopConfig:
    """Thread-safe JSON-backed settings for the desktop shell."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else config_path()
        self._lock = threading.Lock()
        self._data = dict(DEFAULTS)
        self._data.update(self._read())

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, default)

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._data)

    def update(self, **values: Any) -> dict[str, Any]:
        with self._lock:
            self._data.update(values)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            return dict(self._data)
