"""Security layer: allowlisted action registry, input validation, permission gates, and emergency stop."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from backend.app.models import PermissionLevel


class SecurityError(Exception):
    """Raised when an action is unallowlisted, blocked, invalid, or stopped."""


class EmergencyStopError(SecurityError):
    """Raised when execution is halted due to active emergency stop."""


@dataclass(frozen=True)
class ActionSpec:
    action_id: str
    required_params: tuple[str, ...] = ()
    optional_params: tuple[str, ...] = ()
    permission: PermissionLevel = PermissionLevel.SAFE
    description: str = ""
    validator: Optional[Callable[[dict[str, Any]], None]] = field(default=None, repr=False)


# Sensitive system paths that must never be modified or deleted
_PROTECTED_PREFIXES = (
    "c:\\windows",
    "c:\\program files",
    "c:\\program files (x86)",
    "/bin",
    "/sbin",
    "/usr",
    "/etc",
    "/system",
)

_SHELL_INJECTION_RE = re.compile(r"[;&|`$<>]")


def _check_safe_path(path_val: Any, allow_protected: bool = True) -> None:
    if not isinstance(path_val, str) or not path_val.strip():
        raise SecurityError("Path must be a non-empty string.")
    if "\x00" in path_val:
        raise SecurityError("Path contains null bytes.")
    if not allow_protected:
        resolved = str(Path(path_val).resolve()).lower()
        for prefix in _PROTECTED_PREFIXES:
            if resolved == prefix or resolved.startswith(prefix + "\\") or resolved.startswith(prefix + "/"):
                raise SecurityError(f"Operation on protected system path is blocked: {path_val}")


def _validate_app_name(params: dict[str, Any]) -> None:
    app = params.get("app_name", "")
    if not isinstance(app, str) or not app.strip():
        raise SecurityError("app_name must be a non-empty string.")
    if _SHELL_INJECTION_RE.search(app):
        raise SecurityError("app_name contains disallowed shell characters.")


def _validate_url(params: dict[str, Any]) -> None:
    url = params.get("url", "")
    if not isinstance(url, str) or not url.strip():
        raise SecurityError("url must be a non-empty string.")
    parsed = urlparse(url if "://" in url else f"https://{url}")
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise SecurityError(f"Invalid or unsupported URL: {url}")


def _validate_file_read(params: dict[str, Any]) -> None:
    if "path" in params:
        _check_safe_path(params["path"], allow_protected=True)


def _validate_file_write(params: dict[str, Any]) -> None:
    if "path" in params:
        _check_safe_path(params["path"], allow_protected=False)
    if "destination" in params and params["destination"] is not None:
        _check_safe_path(params["destination"], allow_protected=False)
    if "directory" in params and params["directory"] is not None:
        _check_safe_path(params["directory"], allow_protected=False)
    if "new_name" in params and params["new_name"] is not None:
        name = params["new_name"]
        if not isinstance(name, str) or not name.strip() or "/" in name or "\\" in name:
            raise SecurityError("new_name must be a valid filename without path separators.")


def _validate_input_op(params: dict[str, Any]) -> None:
    action = params.get("action", "")
    allowed_kb = {"type_text", "press_shortcut", "select_all", "copy", "paste"}
    allowed_mouse = {"move", "click", "double_click", "right_click", "scroll", "drag"}
    if action not in (allowed_kb | allowed_mouse):
        raise SecurityError(f"Unsupported input action: {action}")


class SecurityManager:
    """Central allowlisted action registry, validator, and emergency stop controller."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._emergency_stopped = False
        self._registry: dict[str, ActionSpec] = {}
        self._handlers: dict[str, Callable[[dict[str, Any]], Any]] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        specs = [
            ActionSpec(
                action_id="open_app",
                required_params=("app_name",),
                optional_params=("args",),
                permission=PermissionLevel.SAFE,
                description="Launch an allowlisted desktop application",
                validator=_validate_app_name,
            ),
            ActionSpec(
                action_id="close_app",
                required_params=("app_name",),
                optional_params=("pid",),
                permission=PermissionLevel.CONFIRM,
                description="Close a running application",
                validator=_validate_app_name,
            ),
            ActionSpec(
                action_id="open_file",
                required_params=("path",),
                permission=PermissionLevel.SAFE,
                description="Open a local file with its default application",
                validator=_validate_file_read,
            ),
            ActionSpec(
                action_id="search_files",
                required_params=(),
                optional_params=("directory", "query", "extension", "max_results"),
                permission=PermissionLevel.SAFE,
                description="Search local files",
            ),
            ActionSpec(
                action_id="create_dir",
                required_params=("path",),
                permission=PermissionLevel.SAFE,
                description="Create a local directory",
                validator=_validate_file_write,
            ),
            ActionSpec(
                action_id="rename_file",
                required_params=("path", "new_name"),
                permission=PermissionLevel.CONFIRM,
                description="Rename a local file or folder",
                validator=_validate_file_write,
            ),
            ActionSpec(
                action_id="move_file",
                required_params=("path", "destination"),
                permission=PermissionLevel.CONFIRM,
                description="Move a local file or folder",
                validator=_validate_file_write,
            ),
            ActionSpec(
                action_id="copy_file",
                required_params=("path", "destination"),
                permission=PermissionLevel.SAFE,
                description="Copy a local file or folder",
                validator=_validate_file_write,
            ),
            ActionSpec(
                action_id="delete_file",
                required_params=("path",),
                permission=PermissionLevel.CONFIRM,
                description="Delete a local file (requires user approval)",
                validator=_validate_file_write,
            ),
            ActionSpec(
                action_id="organize_files",
                required_params=("directory",),
                optional_params=("execute", "plan"),
                permission=PermissionLevel.CONFIRM,
                description="Organize files in a directory by extension",
                validator=_validate_file_write,
            ),
            ActionSpec(
                action_id="create_doc",
                required_params=("title",),
                optional_params=("content", "format", "mode", "topic", "url"),
                permission=PermissionLevel.SAFE,
                description="Generate a PDF, DOCX, or TXT document locally",
            ),
            ActionSpec(
                action_id="browse_web",
                required_params=("url",),
                permission=PermissionLevel.SAFE,
                description="Open a URL in the default browser",
                validator=_validate_url,
            ),
            ActionSpec(
                action_id="scrape_web",
                required_params=("url",),
                optional_params=("save",),
                permission=PermissionLevel.SAFE,
                description="Scrape and clean a webpage when explicitly requested",
                validator=_validate_url,
            ),
            ActionSpec(
                action_id="summarize",
                required_params=(),
                optional_params=("text", "topic", "url", "path"),
                permission=PermissionLevel.SAFE,
                description="Summarize text, topic, or local content",
            ),
            ActionSpec(
                action_id="screenshot",
                required_params=(),
                optional_params=("save_path", "ocr"),
                permission=PermissionLevel.SAFE,
                description="Capture an on-demand screenshot",
            ),
            ActionSpec(
                action_id="keyboard_op",
                required_params=("action",),
                optional_params=("text", "keys"),
                permission=PermissionLevel.CONFIRM,
                description="Perform a keyboard input operation",
                validator=_validate_input_op,
            ),
            ActionSpec(
                action_id="mouse_op",
                required_params=("action",),
                optional_params=("x", "y", "to_x", "to_y", "clicks", "button"),
                permission=PermissionLevel.CONFIRM,
                description="Perform a mouse input operation",
                validator=_validate_input_op,
            ),
            ActionSpec(
                action_id="search_memory",
                required_params=(),
                optional_params=("query", "category"),
                permission=PermissionLevel.SAFE,
                description="Search local SQLite memory",
            ),
            ActionSpec(
                action_id="computer_prepare",
                required_params=("instruction",),
                permission=PermissionLevel.SAFE,
                description="Prepare a computer-use action and return its preview",
            ),
            ActionSpec(
                action_id="computer_send",
                required_params=("instruction",),
                permission=PermissionLevel.CONFIRM,
                description="Send a prepared computer-use message after approval",
            ),
            # Explicitly blocked arbitrary shell/code execution actions
            ActionSpec(
                action_id="shell_exec",
                permission=PermissionLevel.BLOCKED,
                description="Arbitrary shell execution is permanently blocked",
            ),
            ActionSpec(
                action_id="run_command",
                permission=PermissionLevel.BLOCKED,
                description="Arbitrary command execution is permanently blocked",
            ),
        ]
        for spec in specs:
            self._registry[spec.action_id] = spec

    # ------------------------------------------------------------------
    # Emergency Stop
    # ------------------------------------------------------------------

    def is_emergency_stopped(self) -> bool:
        with self._lock:
            return self._emergency_stopped

    def trigger_emergency_stop(self) -> None:
        with self._lock:
            self._emergency_stopped = True

    def reset_emergency_stop(self) -> None:
        with self._lock:
            self._emergency_stopped = False

    # ------------------------------------------------------------------
    # Registry & Validation
    # ------------------------------------------------------------------

    def register_handler(self, action_id: str, handler: Callable[[dict[str, Any]], Any]) -> None:
        if action_id not in self._registry:
            raise SecurityError(f"Cannot register handler for unallowlisted action: {action_id}")
        spec = self._registry[action_id]
        if spec.permission == PermissionLevel.BLOCKED:
            raise SecurityError(f"Cannot register handler for blocked action: {action_id}")
        self._handlers[action_id] = handler

    def get_spec(self, action_id: str) -> ActionSpec:
        spec = self._registry.get(action_id)
        if not spec:
            raise SecurityError(f"Action '{action_id}' is not in the allowlisted registry.")
        if spec.permission == PermissionLevel.BLOCKED:
            raise SecurityError(f"Action '{action_id}' is explicitly blocked by security policy.")
        return spec

    def validate_action(self, action_id: str, params: dict[str, Any]) -> ActionSpec:
        if self.is_emergency_stopped():
            raise EmergencyStopError("Execution blocked: Emergency stop is active.")

        spec = self.get_spec(action_id)

        if not isinstance(params, dict):
            raise SecurityError("Action params must be a dictionary.")

        for req in spec.required_params:
            if req not in params or params[req] is None or (isinstance(params[req], str) and not params[req].strip()):
                raise SecurityError(f"Action '{action_id}' missing required parameter: {req}")

        allowed_keys = set(spec.required_params) | set(spec.optional_params)
        unknown_keys = set(params.keys()) - allowed_keys
        if unknown_keys:
            raise SecurityError(f"Action '{action_id}' received disallowed parameters: {sorted(unknown_keys)}")

        if spec.validator:
            spec.validator(params)

        return spec

    def execute_action(self, action_id: str, params: dict[str, Any]) -> Any:
        self.validate_action(action_id, params)
        handler = self._handlers.get(action_id)
        if not handler:
            raise SecurityError(f"No execution handler bound for allowlisted action: {action_id}")
        return handler(params)

    def list_allowlisted_actions(self) -> list[dict[str, Any]]:
        return [
            {
                "action_id": s.action_id,
                "required_params": list(s.required_params),
                "optional_params": list(s.optional_params),
                "permission": s.permission.value,
                "description": s.description,
            }
            for s in self._registry.values()
        ]
