/* ============================================================
   VORA API client - every call maps to a real FastAPI route
   in backend/app/main.py. No mock fallbacks.
   ============================================================ */

import type {
  ActiveWindowResponse,
  ActivityEventRecord,
  ControlStatus,
  ConversationRecord,
  InstalledAppRecord,
  MemorySearchResponse,
  MessageRecord,
  ModelsResponse,
  RunningApp,
  SecurityAction,
  Settings,
  SettingsUpdate,
  SystemMetrics,
  SystemStatus,
  TaskStatus,
  VoiceStatus,
  WindowInfo,
} from './types'

export class ApiError extends Error {
  status: number
  code?: string
  constructor(message: string, opts: { status?: number; code?: string } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = opts.status ?? 0
    this.code = opts.code
  }
  get isNetworkError(): boolean {
    return this.code === 'NETWORK_ERROR'
  }
}

const API_BASE_KEY = 'vora.apiBaseUrl'
const DEFAULT_TIMEOUT_MS = 120_000

export function normalizeBaseUrl(raw: string): string {
  const trimmed = raw.trim()
  if (!trimmed) return '/api'
  if (trimmed === '/') return '/api'
  const clean = trimmed.replace(/\/+$/, '')
  if (/^https?:\/\/[^/]+$/i.test(clean)) return `${clean}/api`
  return clean
}

export function getApiBaseUrl(): string {
  try {
    const stored = window.localStorage.getItem(API_BASE_KEY)
    if (stored && stored.trim()) return normalizeBaseUrl(stored)
  } catch {
    /* storage unavailable */
  }
  return '/api'
}

export function setApiBaseUrl(url: string): string {
  try {
    if (url.trim()) window.localStorage.setItem(API_BASE_KEY, normalizeBaseUrl(url))
    else window.localStorage.removeItem(API_BASE_KEY)
  } catch {
    /* storage unavailable */
  }
  return getApiBaseUrl()
}

function buildUrl(path: string): string {
  const base = getApiBaseUrl()
  return `${base.replace(/\/$/, '')}${path.startsWith('/') ? '' : '/'}${path}`
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  body?: unknown
  signal?: AbortSignal
  timeoutMs?: number
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, signal, timeoutMs = DEFAULT_TIMEOUT_MS } = options
  const controller = new AbortController()
  const onAbort = () => controller.abort()
  signal?.addEventListener('abort', onAbort)
  const timer = window.setTimeout(() => controller.abort(), timeoutMs)
  try {
    let res: Response
    try {
      res = await fetch(buildUrl(path), {
        method,
        headers: {
          Accept: 'application/json',
          ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body !== undefined ? JSON.stringify(body) : undefined,
        signal: controller.signal,
      })
    } catch (err) {
      if (signal?.aborted) throw new ApiError('Request aborted', { code: 'ABORTED' })
      if (controller.signal.aborted) throw new ApiError(`Request timed out after ${timeoutMs}ms`, { code: 'TIMEOUT' })
      throw new ApiError(err instanceof Error ? err.message : 'Network request failed', { code: 'NETWORK_ERROR' })
    }
    if (!res.ok) {
      let detail = `HTTP ${res.status}`
      try {
        const payload = (await res.json()) as { detail?: unknown }
        if (typeof payload?.detail === 'string') detail = payload.detail
        else if (payload?.detail) detail = JSON.stringify(payload.detail)
      } catch {
        /* non-JSON error body */
      }
      throw new ApiError(detail, { status: res.status, code: res.status === 403 ? 'FORBIDDEN' : undefined })
    }
    if (res.status === 204) return undefined as T
    const text = await res.text()
    return (text ? JSON.parse(text) : undefined) as T
  } finally {
    window.clearTimeout(timer)
    signal?.removeEventListener('abort', onAbort)
  }
}

/* ---------- WebSocket URLs ---------- */

export function getWsUrl(path: string): string {
  const base = getApiBaseUrl()
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  if (/^https?:\/\//i.test(base)) {
    const origin = base.replace(/\/api\/?$/i, '')
    return `${origin.replace(/^http/i, proto)}${path}`
  }
  return `${proto}://${window.location.host}${path}`
}

export const getSystemWsUrl = (intervalSeconds = 1.5) =>
  getWsUrl(`/ws/system?interval=${Math.min(10, Math.max(0.5, intervalSeconds))}`)
export const getEventsWsUrl = (intervalSeconds = 2) =>
  getWsUrl(`/ws/events?interval=${Math.min(10, Math.max(0.5, intervalSeconds))}`)

/* ---------- Endpoint groups ---------- */

export const healthApi = {
  get: (signal?: AbortSignal) => request<SystemStatus>('/health', { signal, timeoutMs: 15_000 }),
}

export interface ChatStreamEvent {
  event: 'intent' | 'status' | 'token' | 'task' | 'done' | string
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: Record<string, any>
}

async function* chatStream(
  body: { message: string; conversation_id?: string | null; execute?: boolean; use_ai_fallback?: boolean },
  signal?: AbortSignal,
): AsyncGenerator<ChatStreamEvent> {
  const res = await fetch(buildUrl('/chat/stream'), {
    method: 'POST',
    headers: { Accept: 'text/event-stream', 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
  if (!res.ok) throw new ApiError(`HTTP ${res.status}`, { status: res.status })
  if (!res.body) throw new ApiError('Streaming is not supported in this environment', { code: 'NO_STREAM' })
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buf = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buf += decoder.decode(value, { stream: true })
      let idx = buf.indexOf('\n\n')
      while (idx >= 0) {
        const frame = buf.slice(0, idx)
        buf = buf.slice(idx + 2)
        let event = 'message'
        let data = ''
        for (const line of frame.split('\n')) {
          if (line.startsWith('event: ')) event = line.slice(7)
          else if (line.startsWith('data: ')) data += line.slice(6)
        }
        if (data) yield { event, data: JSON.parse(data) as Record<string, any> }
        idx = buf.indexOf('\n\n')
      }
    }
  } finally {
    reader.releaseLock()
  }
}

export const chatApi = {
  stream: chatStream,
}

export const conversationsApi = {
  list: (limit = 50, signal?: AbortSignal) =>
    request<{ conversations: ConversationRecord[]; total: number }>(`/conversations?limit=${limit}`, { signal }),
  messages: (id: string, limit = 100, signal?: AbortSignal) =>
    request<{ conversation: ConversationRecord; messages: MessageRecord[]; total: number }>(
      `/conversations/${encodeURIComponent(id)}/messages?limit=${limit}`,
      { signal },
    ),
  remove: (id: string) =>
    request<{ deleted: boolean; conversation_id: string }>(`/conversations/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),
}

export const tasksApi = {
  list: (signal?: AbortSignal) => request<{ tasks: TaskStatus[] }>('/tasks', { signal }),
  approve: (id: string, approved: boolean, reason?: string) =>
    request<TaskStatus>(`/tasks/${encodeURIComponent(id)}/approve`, {
      method: 'POST',
      body: { approved, reason },
    }),
  cancel: (id: string) =>
    request<TaskStatus>(`/tasks/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
}

export const emergencyApi = {
  trigger: (reset = false) =>
    request<{ emergency_stop: boolean; cancelled_tasks: number; message: string }>(
      `/emergency-stop${reset ? '?reset=true' : ''}`,
      { method: 'POST' },
    ),
}

export const securityApi = {
  actions: (signal?: AbortSignal) =>
    request<{ emergency_stop: boolean; actions: SecurityAction[] }>('/security/actions', { signal }),
}

export const memoryApi = {
  search: (query = '', category?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams()
    if (query) qs.set('query', query)
    if (category) qs.set('category', category)
    return request<MemorySearchResponse>(`/memory${qs.size ? `?${qs}` : ''}`, { signal })
  },
  remove: (category: string, id: string) =>
    request<{ deleted: boolean }>(`/memory/${encodeURIComponent(category)}/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),
}

export const settingsApi = {
  get: (signal?: AbortSignal) => request<Settings>('/settings', { signal }),
  update: (patch: SettingsUpdate) => request<Settings>('/settings', { method: 'PUT', body: patch }),
}

export const modelsApi = {
  list: (signal?: AbortSignal) => request<ModelsResponse>('/models', { signal }),
}

export const filesApi = {
  search: (body: { directory?: string; query?: string; extension?: string; max_results?: number }) =>
    request<{ results: Array<Record<string, unknown>> }>('/files/search', { method: 'POST', body }),
  open: (path: string) => request<Record<string, unknown>>('/files/open', { method: 'POST', body: { path } }),
  createDir: (path: string) => request<Record<string, unknown>>('/files/create-dir', { method: 'POST', body: { path } }),
  rename: (path: string, newName: string, confirm = true) =>
    request<Record<string, unknown>>('/files/rename', {
      method: 'POST',
      body: { path, new_name: newName, confirm },
    }),
  move: (path: string, destination: string, confirm = true) =>
    request<Record<string, unknown>>('/files/move', {
      method: 'POST',
      body: { path, destination, confirm },
    }),
  copy: (path: string, destination: string) =>
    request<Record<string, unknown>>('/files/copy', { method: 'POST', body: { path, destination } }),
  remove: (path: string, confirm = true) =>
    request<Record<string, unknown>>(`/files/delete?path=${encodeURIComponent(path)}&confirm=${confirm}`, {
      method: 'DELETE',
    }),
  organize: (directory: string, execute = false, confirm = false, planId?: string) =>
    request<Record<string, unknown>>('/files/organize', {
      method: 'POST',
      body: { directory, execute, confirm, ...(planId ? { plan_id: planId } : {}) },
    }),
}

export const applicationsApi = {
  list: (refresh = false, includeUwp = true, signal?: AbortSignal) =>
    request<{ applications: InstalledAppRecord[]; total: number }>(
      `/applications?refresh=${refresh}&include_uwp=${includeUwp}`,
      { signal, timeoutMs: DEFAULT_TIMEOUT_MS },
    ),
  refresh: () => request<Record<string, unknown>>('/applications/refresh', { method: 'POST' }),
  register: (body: { name: string; executable: string; aliases?: string[]; application_type?: string; category?: string }) =>
    request<Record<string, unknown>>('/applications/register', { method: 'POST', body }),
}

export const activitiesApi = {
  list: (limit = 100, eventType?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams({ limit: String(limit) })
    if (eventType) qs.set('event_type', eventType)
    return request<{ activities: ActivityEventRecord[]; total: number }>(`/activities?${qs}`, { signal })
  },
}

export const appsApi = {
  running: (signal?: AbortSignal) => request<{ apps: RunningApp[] }>('/apps/running', { signal }),
  open: (appName: string, args: string[] = []) =>
    request<Record<string, unknown>>('/apps/open', { method: 'POST', body: { app_name: appName, args } }),
  close: (appName: string, opts: { pid?: number; force?: boolean; confirm: boolean }) =>
    request<Record<string, unknown>>('/apps/close', {
      method: 'POST',
      body: { app_name: appName, ...opts },
    }),
}

export const systemApi = {
  activeWindow: (signal?: AbortSignal) => request<ActiveWindowResponse>('/system/active-window', { signal }),
  metrics: (signal?: AbortSignal) => request<SystemMetrics>('/system/metrics', { signal }),
}

export const controlApi = {
  status: (signal?: AbortSignal) => request<ControlStatus>('/control/status', { signal }),
  start: () => request<ControlStatus>('/control/start', { method: 'POST' }),
  pause: () => request<ControlStatus>('/control/pause', { method: 'POST' }),
  stop: () => request<ControlStatus>('/control/stop', { method: 'POST' }),
}

export const visionApi = {
  screenshot: (body: { save_path?: string | null; ocr?: boolean } = {}) =>
    request<Record<string, unknown>>('/vision/screenshot', { method: 'POST', body }),
  windows: (signal?: AbortSignal) =>
    request<{ windows: WindowInfo[]; active: ActiveWindowResponse }>('/vision/windows', { signal }),
}

export const voiceApi = {
  status: (signal?: AbortSignal) => request<VoiceStatus>('/voice/status', { signal }),
  transcribe: (durationSeconds = 5, audioPath?: string) =>
    request<Record<string, unknown>>('/voice/transcribe', {
      method: 'POST',
      body: { duration_seconds: durationSeconds, audio_path: audioPath },
      timeoutMs: 120_000,
    }),
  speak: (text: string) =>
    request<Record<string, unknown>>('/voice/speak', { method: 'POST', body: { text } }),
}

export const docsApi = {
  list: (signal?: AbortSignal) => request<{ documents: Array<Record<string, unknown>> }>('/docs/list', { signal }),
  generate: (body: { title: string; content?: string; format?: 'pdf' | 'docx' | 'txt'; mode?: 'fast' | 'ai' | 'research'; topic?: string; url?: string }) =>
    request<Record<string, unknown>>('/docs/generate', { method: 'POST', body, timeoutMs: 180_000 }),
}

export const webApi = {
  status: (signal?: AbortSignal) => request<{ online: boolean }>('/web/status', { signal }),
  open: (url: string) => request<Record<string, unknown>>('/web/open', { method: 'POST', body: { url } }),
  scrape: (url: string, save = true) =>
    request<Record<string, unknown>>('/web/scrape', { method: 'POST', body: { url, save }, timeoutMs: 60_000 }),
}
