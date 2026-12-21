import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import {
  activitiesApi,
  ApiError,
  controlApi,
  conversationsApi,
  emergencyApi,
  getEventsWsUrl,
  getSystemWsUrl,
  healthApi,
  modelsApi,
  settingsApi,
  systemApi,
  tasksApi,
} from '../lib/api'
import type {
  ActivityEventRecord,
  ControlStatus,
  ConversationRecord,
  ModelsResponse,
  Settings,
  SettingsUpdate,
  SystemMetrics,
  SystemStatus,
  TaskStatus,
  Toast,
} from '../lib/types'

export type BackendStatus = 'checking' | 'connected' | 'error'
export type Theme = 'dark' | 'light'

interface AppState {
  theme: Theme
  setTheme: (t: Theme) => void
  backendStatus: BackendStatus
  backendError: string | null
  health: SystemStatus | null
  metrics: SystemMetrics | null
  metricsHistory: { cpu: number[]; ram: number[] }
  settings: Settings | null
  models: ModelsResponse | null
  tasks: TaskStatus[]
  pendingApprovals: TaskStatus[]
  activities: ActivityEventRecord[]
  control: ControlStatus | null
  conversations: ConversationRecord[]
  toasts: Toast[]
  toast: (t: Omit<Toast, 'id'>) => void
  dismissToast: (id: string) => void
  refreshHealth: () => Promise<void>
  refreshMetrics: () => Promise<void>
  refreshSettings: () => Promise<void>
  refreshModels: () => Promise<void>
  refreshTasks: () => Promise<void>
  refreshActivities: () => Promise<void>
  refreshControl: () => Promise<void>
  refreshConversations: () => Promise<void>
  updateSettings: (patch: SettingsUpdate) => Promise<Settings | null>
  upsertTask: (task: TaskStatus) => void
  emergencyStop: () => Promise<void>
  resumeFromStop: () => Promise<void>
}

const Ctx = createContext<AppState | null>(null)
let toastSeq = 0

export function AppProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>('dark')
  const [backendStatus, setBackendStatus] = useState<BackendStatus>('checking')
  const [backendError, setBackendError] = useState<string | null>(null)
  const [health, setHealth] = useState<SystemStatus | null>(null)
  const [metrics, setMetrics] = useState<SystemMetrics | null>(null)
  const [metricsHistory, setMetricsHistory] = useState<{ cpu: number[]; ram: number[] }>({ cpu: [], ram: [] })
  const [settings, setSettings] = useState<Settings | null>(null)
  const [models, setModels] = useState<ModelsResponse | null>(null)
  const [tasks, setTasks] = useState<TaskStatus[]>([])
  const [activities, setActivities] = useState<ActivityEventRecord[]>([])
  const [control, setControl] = useState<ControlStatus | null>(null)
  const [conversations, setConversations] = useState<ConversationRecord[]>([])
  const [toasts, setToasts] = useState<Toast[]>([])
  const timers = useRef<number[]>([])

  const setTheme = useCallback((t: Theme) => {
    setThemeState(t)
    document.documentElement.classList.toggle('dark', t === 'dark')
  }, [])

  const toast = useCallback((t: Omit<Toast, 'id'>) => {
    const id = `t${++toastSeq}`
    setToasts((prev) => [...prev.slice(-3), { ...t, id }])
    timers.current.push(
      window.setTimeout(() => setToasts((prev) => prev.filter((x) => x.id !== id)), 4600),
    )
  }, [])

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((x) => x.id !== id))
  }, [])

  const applyMetrics = useCallback((m: SystemMetrics) => {
    setMetrics(m)
    setMetricsHistory((prev) => ({
      cpu: [...prev.cpu.slice(-59), Math.round(m.cpu_percent)],
      ram: [...prev.ram.slice(-59), Math.round(m.ram_percent)],
    }))
  }, [])

  const refreshHealth = useCallback(async () => {
    try {
      const res = await healthApi.get()
      setHealth(res)
      setBackendStatus('connected')
      setBackendError(null)
    } catch (err) {
      setBackendStatus('error')
      setBackendError(err instanceof ApiError ? err.message : 'Backend unreachable')
    }
  }, [])

  const refreshMetrics = useCallback(async () => {
    try {
      applyMetrics(await systemApi.metrics())
    } catch {
      /* metrics unavailable; WS will fill */
    }
  }, [applyMetrics])

  const refreshSettings = useCallback(async () => {
    try {
      const s = await settingsApi.get()
      setSettings(s)
      setTheme(s.theme)
    } catch {
      /* offline */
    }
  }, [setTheme])

  const refreshModels = useCallback(async () => {
    try {
      setModels(await modelsApi.list())
    } catch {
      /* offline */
    }
  }, [])

  const refreshTasks = useCallback(async () => {
    try {
      const res = await tasksApi.list()
      setTasks(res.tasks ?? [])
    } catch {
      /* offline */
    }
  }, [])

  const refreshActivities = useCallback(async () => {
    try {
      const res = await activitiesApi.list(100)
      setActivities(res.activities ?? [])
    } catch {
      /* offline */
    }
  }, [])

  const refreshControl = useCallback(async () => {
    try {
      setControl(await controlApi.status())
    } catch {
      /* offline */
    }
  }, [])

  const refreshConversations = useCallback(async () => {
    try {
      const res = await conversationsApi.list(50)
      setConversations(res.conversations ?? [])
    } catch {
      /* offline */
    }
  }, [])

  const updateSettings = useCallback(
    async (patch: SettingsUpdate) => {
      try {
        const updated = await settingsApi.update(patch)
        setSettings(updated)
        if (patch.theme) setTheme(updated.theme)
        if (patch.local_ai_model || patch.local_ai_url) void refreshModels()
        return updated
      } catch (err) {
        toast({ kind: 'error', title: 'Settings update failed', body: err instanceof Error ? err.message : '' })
        return null
      }
    },
    [toast, setTheme, refreshModels],
  )

  const upsertTask = useCallback((task: TaskStatus) => {
    setTasks((prev) => {
      const idx = prev.findIndex((t) => t.task_id === task.task_id)
      if (idx === -1) return [task, ...prev]
      const next = [...prev]
      next[idx] = task
      return next
    })
  }, [])

  const emergencyStop = useCallback(async () => {
    try {
      const res = await emergencyApi.trigger(false)
      toast({ kind: 'error', title: 'Emergency stop', body: `${res.message}` })
      void refreshControl()
      void refreshTasks()
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: 'Emergency stop failed', body: err instanceof Error ? err.message : '' })
    }
  }, [toast, refreshControl, refreshTasks, refreshActivities])

  const resumeFromStop = useCallback(async () => {
    try {
      const res = await emergencyApi.trigger(true)
      toast({ kind: 'success', title: 'Resumed', body: res.message })
      void refreshControl()
    } catch (err) {
      toast({ kind: 'error', title: 'Resume failed', body: err instanceof Error ? err.message : '' })
    }
  }, [toast, refreshControl])

  /* ---------- bootstrap ---------- */
  useEffect(() => {
    void refreshHealth().then(() => {
      void refreshSettings()
      void refreshModels()
      void refreshTasks()
      void refreshActivities()
      void refreshControl()
      void refreshConversations()
      void refreshMetrics()
    })
  }, [refreshHealth, refreshSettings, refreshModels, refreshTasks, refreshActivities, refreshControl, refreshConversations, refreshMetrics])

  /* Performance mode drives live-update cadence and poll intervals. */
  const cadence = useMemo(() => {
    const mode = settings?.performance_mode ?? 'balanced'
    if (mode === 'efficiency') return { ws: 5, events: 5, poll: 30 }
    if (mode === 'enhanced') return { ws: 1, events: 1, poll: 10 }
    return { ws: 1.5, events: 2, poll: 15 }
  }, [settings?.performance_mode])

  /* ---------- live metrics over WebSocket ---------- */
  useEffect(() => {
    if (backendStatus !== 'connected') return
    let alive = true
    let ws: WebSocket | null = null
    let retry: number | undefined
    let attempt = 0

    const connect = () => {
      if (!alive) return
      ws = new WebSocket(getSystemWsUrl(cadence.ws))
      ws.onopen = () => {
        attempt = 0
      }
      ws.onmessage = (ev) => {
        if (!alive) return
        try {
          const data = JSON.parse(String(ev.data)) as SystemMetrics
          if (typeof data?.cpu_percent === 'number') applyMetrics(data)
        } catch {
          /* malformed tick */
        }
      }
      ws.onclose = () => {
        if (!alive) return
        const delay = Math.min(30_000, 3000 * 2 ** attempt++)
        retry = window.setTimeout(connect, delay)
      }
    }
    connect()

    return () => {
      alive = false
      if (retry) window.clearTimeout(retry)
      ws?.close()
    }
  }, [backendStatus, applyMetrics, cadence.ws])

  /* ---------- live activity events over WebSocket ---------- */
  useEffect(() => {
    if (backendStatus !== 'connected') return
    let alive = true
    let ws: WebSocket | null = null
    let retry: number | undefined
    let attempt = 0

    const connect = () => {
      if (!alive) return
      ws = new WebSocket(getEventsWsUrl(cadence.events))
      ws.onopen = () => {
        attempt = 0
      }
      ws.onmessage = (ev) => {
        if (!alive) return
        try {
          const data = JSON.parse(String(ev.data)) as { type: string; items: ActivityEventRecord[] }
          if (data?.type === 'activity' && Array.isArray(data.items)) {
            setActivities((prev) => {
              const known = new Set(prev.map((p) => p.id))
              const incoming = data.items.filter((i) => !known.has(i.id)).reverse()
              return incoming.length ? incoming.concat(prev).slice(0, 200) : prev
            })
          }
        } catch {
          /* malformed event */
        }
      }
      ws.onclose = () => {
        if (!alive) return
        const delay = Math.min(30_000, 3000 * 2 ** attempt++)
        retry = window.setTimeout(connect, delay)
      }
    }
    connect()

    return () => {
      alive = false
      if (retry) window.clearTimeout(retry)
      ws?.close()
    }
  }, [backendStatus, cadence.events])

  const pendingApprovals = useMemo(
    () => tasks.filter((t) => t.status === 'awaiting_approval' || Boolean(t.pending_approval)),
    [tasks],
  )

  /* Keep tasks, control mode and health fresh without hammering the backend. */
  useEffect(() => {
    if (backendStatus !== 'connected') return
    const id = window.setInterval(() => {
      void refreshTasks()
      void refreshControl()
      void refreshHealth()
    }, cadence.poll * 1000)
    return () => window.clearInterval(id)
  }, [backendStatus, cadence.poll, refreshTasks, refreshControl, refreshHealth])

  const value = useMemo<AppState>(
    () => ({
      theme,
      setTheme,
      backendStatus,
      backendError,
      health,
      metrics,
      metricsHistory,
      settings,
      models,
      tasks,
      pendingApprovals,
      activities,
      control,
      conversations,
      toasts,
      toast,
      dismissToast,
      refreshHealth,
      refreshMetrics,
      refreshSettings,
      refreshModels,
      refreshTasks,
      refreshActivities,
      refreshControl,
      refreshConversations,
      updateSettings,
      upsertTask,
      emergencyStop,
      resumeFromStop,
    }),
    [
      theme, setTheme, backendStatus, backendError, health, metrics, metricsHistory, settings,
      models, tasks, pendingApprovals, activities, control, conversations, toasts, toast,
      dismissToast, refreshHealth, refreshMetrics, refreshSettings, refreshModels, refreshTasks,
      refreshActivities, refreshControl, refreshConversations, updateSettings, upsertTask,
      emergencyStop, resumeFromStop,
    ],
  )

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useApp(): AppState {
  const v = useContext(Ctx)
  if (!v) throw new Error('useApp must be used inside AppProvider')
  return v
}
