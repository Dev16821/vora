"""Pydantic schemas for VORA Core API, NLU, Orchestrator, Security, and Persistence."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class PermissionLevel(str, Enum):
    SAFE = "safe"
    CONFIRM = "confirm"
    BLOCKED = "blocked"


class TaskState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


# ---------------------------------------------------------------------------
# Action Plan & NLU
# ---------------------------------------------------------------------------


class ActionStep(BaseModel):
    step_id: str = Field(default="")
    action_id: str
    params: dict[str, Any] = Field(default_factory=dict)
    description: str = ""
    permission: PermissionLevel = PermissionLevel.SAFE
    requires_approval: bool = False


class ActionPlan(BaseModel):
    intent: str
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    source: Literal["deterministic", "local_ai", "fallback"] = "deterministic"
    steps: list[ActionStep] = Field(default_factory=list)
    raw_query: str = ""
    summary: str = ""


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    conversation_id: Optional[str] = None
    execute: bool = True
    use_ai_fallback: bool = True


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str
    reply: str
    intent: str
    confidence: float
    source: Literal["deterministic", "local_ai", "fallback"] = "deterministic"
    plan: Optional[ActionPlan] = None
    task: Optional["TaskStatus"] = None
    requires_approval: bool = False
    timestamp: str = Field(default_factory=utc_now_iso)


# ---------------------------------------------------------------------------
# Tasks & Approvals
# ---------------------------------------------------------------------------


class TaskStepStatus(BaseModel):
    step_id: str
    action_id: str
    params: dict[str, Any] = Field(default_factory=dict)
    description: str = ""
    permission: PermissionLevel = PermissionLevel.SAFE
    status: StepState = StepState.PENDING
    result: Any = None
    error: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None


class TaskStatus(BaseModel):
    task_id: str
    title: str
    intent: str
    status: TaskState = TaskState.QUEUED
    progress: int = Field(default=0, ge=0, le=100)
    current_step_index: int = 0
    steps: list[TaskStepStatus] = Field(default_factory=list)
    pending_approval: Optional["ApprovalRequest"] = None
    error: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


class ApprovalRequest(BaseModel):
    approval_id: str
    task_id: str
    step_id: str
    action_id: str
    description: str
    params: dict[str, Any] = Field(default_factory=dict)
    permission: PermissionLevel = PermissionLevel.CONFIRM
    created_at: str = Field(default_factory=utc_now_iso)


class ApprovalDecision(BaseModel):
    approved: bool = True
    reason: Optional[str] = None


# ---------------------------------------------------------------------------
# Memory & Persistence
# ---------------------------------------------------------------------------


class MemoryCategory(str, Enum):
    CONVERSATIONS = "conversations"
    MESSAGES = "messages"
    WEBSITES = "website_registry"
    APPS = "app_registry"
    PREFERENCES = "preferences"
    DOCUMENTS = "generated_documents"
    TASKS = "task_history"


class MemoryItem(BaseModel):
    id: str
    category: str
    title: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


class MemorySearchResponse(BaseModel):
    query: str = ""
    category: Optional[str] = None
    items: list[MemoryItem] = Field(default_factory=list)
    total: int = 0


# ---------------------------------------------------------------------------
# System Status & Settings
# ---------------------------------------------------------------------------


class SystemStatus(BaseModel):
    status: Literal["ok", "degraded", "emergency_stopped"] = "ok"
    emergency_stop: bool = False
    cpu_percent: float = 0.0
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    ram_percent: float = 0.0
    disk_used_gb: float = 0.0
    disk_total_gb: float = 0.0
    battery_percent: Optional[float] = None
    charging: Optional[bool] = None
    uptime_seconds: float = 0.0
    active_tasks: int = 0
    pending_approvals: int = 0
    ollama_available: bool = False
    voice_available: bool = False
    timestamp: str = Field(default_factory=utc_now_iso)


class Settings(BaseModel):
    performance_mode: Literal["efficiency", "balanced", "enhanced"] = "balanced"
    local_ai_enabled: bool = True
    local_ai_model: str = "llama3.2:3b"
    local_ai_url: str = "http://127.0.0.1:11434"
    num_ctx: int = Field(default=2048, ge=512, le=32768)
    offline_only: bool = True
    confirm_destructive: bool = True
    voice_enabled: bool = False
    voice_push_to_talk: bool = True
    voice_mic: str = "default"
    voice_model: str = "vosk-small-en"
    output_dir: str = "backend/outputs"
    theme: Literal["dark", "light"] = "dark"
    autonomy_policy: Literal["supervised", "balanced", "trusted_autonomy"] = "balanced"


class SettingsUpdate(BaseModel):
    performance_mode: Optional[Literal["efficiency", "balanced", "enhanced"]] = None
    local_ai_enabled: Optional[bool] = None
    local_ai_model: Optional[str] = None
    local_ai_url: Optional[str] = None
    num_ctx: Optional[int] = Field(default=None, ge=512, le=32768)
    offline_only: Optional[bool] = None
    confirm_destructive: Optional[bool] = None
    voice_enabled: Optional[bool] = None
    voice_push_to_talk: Optional[bool] = None
    voice_mic: Optional[str] = None
    voice_model: Optional[str] = None
    output_dir: Optional[str] = None
    theme: Optional[Literal["dark", "light"]] = None
    autonomy_policy: Optional[Literal["supervised", "balanced", "trusted_autonomy"]] = None


# ---------------------------------------------------------------------------
# Engine Endpoint Schemas
# ---------------------------------------------------------------------------


class FileSearchRequest(BaseModel):
    directory: str = "."
    query: str = ""
    extension: Optional[str] = None
    max_results: int = Field(default=100, ge=1, le=1000)


class FileOpRequest(BaseModel):
    path: str
    destination: Optional[str] = None
    new_name: Optional[str] = None
    confirm: bool = False


class FileOrganizeRequest(BaseModel):
    directory: str
    execute: bool = False
    confirm: bool = False
    plan_id: Optional[str] = None


class AppLaunchRequest(BaseModel):
    app_name: str
    args: list[str] = Field(default_factory=list)


class AppCloseRequest(BaseModel):
    app_name: str
    pid: Optional[int] = Field(default=None, gt=0)
    force: bool = False
    confirm: bool = False


class AppRegisterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    executable: str = Field(..., min_length=1, max_length=2048)
    aliases: list[str] = Field(default_factory=list)
    application_type: Literal["win32", "shortcut", "uwp"] = "win32"
    category: str = Field(default="custom", max_length=100)


class VisionScreenshotRequest(BaseModel):
    save_path: Optional[str] = None
    ocr: bool = False


class InputActionRequest(BaseModel):
    action: Literal[
        "move",
        "click",
        "double_click",
        "right_click",
        "scroll",
        "drag",
        "type_text",
        "press_shortcut",
        "select_all",
        "copy",
        "paste",
    ]
    x: Optional[int] = None
    y: Optional[int] = None
    to_x: Optional[int] = None
    to_y: Optional[int] = None
    clicks: int = 1
    text: Optional[str] = None
    keys: list[str] = Field(default_factory=list)
    confirm: bool = False


class VoiceTranscribeRequest(BaseModel):
    duration_seconds: float = Field(default=5.0, ge=0.5, le=60.0)
    audio_path: Optional[str] = None


class VoiceSpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


class DocGenerateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=256)
    content: str = ""
    format: Literal["pdf", "docx", "txt"] = "pdf"
    mode: Literal["fast", "ai", "research"] = "fast"
    topic: Optional[str] = None
    url: Optional[str] = None


class WebRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=2048)
    save: bool = True


class ComputerElementRequest(BaseModel):
    window_title: Optional[str] = Field(default=None, max_length=200)
    query: dict[str, Any] = Field(default_factory=dict)
    first_only: bool = False


class ComputerInstruction(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)


class ComputerSendRequest(BaseModel):
    token: str = Field(min_length=8, max_length=64)


class EmergencyStopRequest(BaseModel):
    reset: bool = False


class ControlStatus(BaseModel):
    mode: Literal["USER_CONTROL", "ASSISTANT_CONTROL", "PAUSED"] = "USER_CONTROL"
    emergency_stop: bool = False
    active_task_id: Optional[str] = None
    updated_at: str = Field(default_factory=utc_now_iso)


class ActivityItem(BaseModel):
    id: str
    event_type: str
    title: str
    detail: str = ""
    status: str = "ok"
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_iso)


class SystemMetrics(BaseModel):
    ok: bool = True
    cpu_percent: float = 0.0
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    ram_available_gb: float = 0.0
    ram_percent: float = 0.0
    disk_used_gb: float = 0.0
    disk_total_gb: float = 0.0
    disk_percent: float = 0.0
    net_upload_kbps: float = 0.0
    net_download_kbps: float = 0.0
    net_bytes_sent: int = 0
    net_bytes_recv: int = 0
    battery_available: bool = False
    battery_percent: Optional[float] = None
    charging: Optional[bool] = None
    active_window_title: str = ""
    active_process: str = ""
    active_pid: Optional[int] = None
    timestamp: str = Field(default_factory=utc_now_iso)


ChatResponse.model_rebuild()
TaskStatus.model_rebuild()
