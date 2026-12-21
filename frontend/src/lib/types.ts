/* ============================================================
   VORA frontend types - mirror of backend/app/models.py
   and the payload shapes returned by backend/app/main.py routes.
   ============================================================ */

export type PermissionLevel = 'safe' | 'confirm' | 'blocked'
export type TaskState =
  | 'queued'
  | 'running'
  | 'awaiting_approval'
  | 'completed'
  | 'failed'
  | 'cancelled'

export type StepState =
  | 'pending'
  | 'running'
  | 'awaiting_approval'
  | 'done'
  | 'failed'
  | 'cancelled'
  | 'skipped'

export interface ActionStep {
  step_id: string
  action_id: string
  params: Record<string, unknown>
  description: string
  permission: PermissionLevel
  requires_approval: boolean
}

export interface ActionPlan {
  intent: string
  confidence: number
  source: 'deterministic' | 'local_ai' | 'fallback'
  steps: ActionStep[]
  raw_query: string
  summary: string
}

export interface ChatResponse {
  conversation_id: string
  message_id: string
  reply: string
  intent: string
  confidence: number
  source: 'deterministic' | 'local_ai' | 'fallback'
  plan?: ActionPlan | null
  task?: TaskStatus | null
  requires_approval: boolean
  timestamp: string
}

export interface TaskStepStatus {
  step_id: string
  action_id: string
  params: Record<string, unknown>
  description: string
  permission: PermissionLevel
  status: StepState
  result?: unknown
  error?: string | null
  started_at?: string | null
  finished_at?: string | null
}

export interface ApprovalRequest {
  approval_id: string
  task_id: string
  step_id: string
  action_id: string
  description: string
  params: Record<string, unknown>
  permission: PermissionLevel
  created_at: string
}

export interface TaskStatus {
  task_id: string
  title: string
  intent: string
  status: TaskState
  progress: number
  current_step_index: number
  steps: TaskStepStatus[]
  pending_approval?: ApprovalRequest | null
  error?: string | null
  created_at: string
  updated_at: string
}

export interface SystemStatus {
  status: 'ok' | 'degraded' | 'emergency_stopped'
  emergency_stop: boolean
  cpu_percent: number
  ram_used_gb: number
  ram_total_gb: number
  ram_percent: number
  disk_used_gb: number
  disk_total_gb: number
  battery_percent: number | null
  charging: boolean | null
  uptime_seconds: number
  active_tasks: number
  pending_approvals: number
  ollama_available: boolean
  voice_available: boolean
  timestamp: string
}

export interface SystemMetrics {
  ok: boolean
  cpu_percent: number
  ram_used_gb: number
  ram_total_gb: number
  ram_available_gb: number
  ram_percent: number
  disk_used_gb: number
  disk_total_gb: number
  disk_percent: number
  net_upload_kbps: number
  net_download_kbps: number
  net_bytes_sent: number
  net_bytes_recv: number
  battery_available: boolean
  battery_percent: number | null
  charging: boolean | null
  active_window_title: string
  active_process: string
  active_pid: number | null
  timestamp: string
}

export interface Settings {
  performance_mode: 'efficiency' | 'balanced' | 'enhanced'
  local_ai_enabled: boolean
  local_ai_model: string
  local_ai_url: string
  num_ctx: number
  offline_only: boolean
  confirm_destructive: boolean
  voice_enabled: boolean
  voice_push_to_talk: boolean
  voice_mic: string
  voice_model: string
  output_dir: string
  theme: 'dark' | 'light'
}

export type SettingsUpdate = Partial<Settings>

export interface ControlStatus {
  mode: 'USER_CONTROL' | 'ASSISTANT_CONTROL' | 'PAUSED'
  emergency_stop: boolean
  active_task_id: string | null
  updated_at: string
}

export interface ActivityEventRecord {
  id: string
  event_type: string
  title: string
  detail: string
  status: string
  metadata: Record<string, unknown>
  created_at: string
}

export interface ConversationRecord {
  id: string
  title: string
  topic: string
  pinned: number
  saved: number
  created_at: string
  updated_at: string
}

export interface MessageRecord {
  id: string
  conversation_id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  intent?: string | null
  tokens?: number | null
  created_at: string
}

export interface MemoryItem {
  id: string
  category: string
  title: string
  content: string
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface MemorySearchResponse {
  query: string
  category: string | null
  items: MemoryItem[]
  total: number
}

export interface InstalledAppRecord {
  display_name: string
  aliases: string[]
  application_type: string
  launch_identifier: string
  discovery_source?: string
  launch_method?: string
  last_opened_at?: string | null
  is_custom?: boolean
}

export interface RunningApp {
  pid: number
  name: string
  exe: string
  status: string
  memory_mb?: number
  window_title?: string
  has_window?: boolean
}

export interface ActiveWindowResponse {
  ok: boolean
  hwnd?: number
  title?: string
  pid?: number
  process_name?: string
  minimized?: boolean
  rect?: { left: number; top: number; right: number; bottom: number; width: number; height: number }
}

export interface WindowInfo {
  hwnd: number
  pid?: number
  process_name?: string
  title?: string
  minimized?: boolean
  rect?: { left: number; top: number; right: number; bottom: number; width: number; height: number }
}

export interface VoiceStatus {
  stt_available: boolean
  tts_available: boolean
  backend: string
  stt_backend: string
  tts_backend: string
  mics: string[]
  push_to_talk: boolean
}

export interface SecurityAction {
  action_id: string
  permission: PermissionLevel
  description: string
  required_params?: string[]
  optional_params?: string[]
}

export interface ModelsResponse {
  available: boolean
  models: string[]
  selected: string
  url: string
  error?: string | null
}

export interface FileResult {
  name?: string
  path?: string
  is_dir?: boolean
  is_file?: boolean
  extension?: string
  size_bytes?: number
  modified_at?: string
  created_at?: string
  [key: string]: unknown
}

export interface Toast {
  id: string
  kind: 'success' | 'error' | 'info' | 'warning'
  title: string
  body?: string
}
