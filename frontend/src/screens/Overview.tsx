import {
  AppWindow,
  BatteryCharging,
  Cpu,
  HardDrive,
  MemoryStick,
  Play,
  Pause,
  Square,
  OctagonX,
  RefreshCw,
  ShieldCheck,
  Wifi,
  Zap,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { controlApi, systemApi } from '../lib/api'
import type { ActiveWindowResponse } from '../lib/types'
import { useApp } from '../state/AppContext'
import { Badge, Button, Card, clockTime, IconButton, Sparkline, StatusDot } from '../components/ui'

function MetricCard({
  icon,
  label,
  value,
  sub,
  spark,
}: {
  icon: React.ReactNode
  label: string
  value: string
  sub?: string
  spark?: number[]
}) {
  return (
    <Card className="p-3.5">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 text-xxs font-medium uppercase tracking-wider text-faint">
          {icon} {label}
        </span>
        {spark && <Sparkline data={spark} className="opacity-80" />}
      </div>
      <div className="mt-1 text-xl font-semibold tabular-nums tracking-tight">{value}</div>
      {sub && <div className="mt-0.5 text-xxs text-muted">{sub}</div>}
    </Card>
  )
}

export default function Overview({ navigate }: { navigate: (r: string) => void }) {
  const { metrics, metricsHistory, health, control, refreshControl, emergencyStop, resumeFromStop, tasks, activities, models, settings, toast } = useApp()
  const [activeWindow, setActiveWindow] = useState<ActiveWindowResponse | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const perfMode = settings?.performance_mode ?? 'balanced'
  const activePollMs = perfMode === 'efficiency' ? 15000 : perfMode === 'enhanced' ? 3000 : 5000
  const metricsInterval = perfMode === 'efficiency' ? 5 : perfMode === 'enhanced' ? 1 : 1.5

  const loadActiveWindow = useCallback(async () => {
    try {
      setActiveWindow(await systemApi.activeWindow())
    } catch {
      /* offline */
    }
  }, [])

  useEffect(() => {
    void loadActiveWindow()
    const id = window.setInterval(() => void loadActiveWindow(), activePollMs)
    return () => window.clearInterval(id)
  }, [loadActiveWindow, activePollMs])

  const controlAction = async (kind: 'start' | 'pause' | 'stop') => {
    setBusy(kind)
    try {
      const res = kind === 'start' ? await controlApi.start() : kind === 'pause' ? await controlApi.pause() : await controlApi.stop()
      toast({ kind: 'info', title: `Control: ${res.mode}` })
      await refreshControl()
    } catch (err) {
      toast({ kind: 'error', title: 'Control action failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setBusy(null)
    }
  }

  const pending = tasks.filter((t) => t.status === 'awaiting_approval' || t.pending_approval)

  return (
    <div className="h-full overflow-y-auto p-5">
      <div className="mx-auto max-w-5xl">
        <header className="mb-5 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold tracking-tight">Good {new Date().getHours() < 12 ? 'morning' : new Date().getHours() < 18 ? 'afternoon' : 'evening'}</h2>
            <p className="mt-0.5 text-xs text-muted">
              {backendLine(health?.status)} · {control?.mode ?? 'USER_CONTROL'}
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            <Badge kind={health?.ollama_available ? 'ok' : 'neutral'}>
              <StatusDot tone={health?.ollama_available ? 'ok' : 'muted'} /> Ollama {health?.ollama_available ? 'ready' : 'offline'}
            </Badge>
            <Badge kind={health?.voice_available ? 'ok' : 'neutral'}>Voice {health?.voice_available ? 'ready' : 'unavailable'}</Badge>
            <Badge kind="accent">{(models?.selected ?? settings?.local_ai_model ?? 'local').split(':')[0]}</Badge>
          </div>
        </header>

        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <MetricCard
            icon={<Cpu size={11} />}
            label="CPU"
            value={`${Math.round(metrics?.cpu_percent ?? health?.cpu_percent ?? 0)}%`}
            sub={`live, ${metricsInterval} s`}
            spark={metricsHistory.cpu}
          />
          <MetricCard
            icon={<MemoryStick size={11} />}
            label="Memory"
            value={`${(metrics?.ram_used_gb ?? health?.ram_used_gb ?? 0).toFixed(1)} GB`}
            sub={`of ${(metrics?.ram_total_gb ?? health?.ram_total_gb ?? 0).toFixed(1)} GB · ${Math.round(metrics?.ram_percent ?? health?.ram_percent ?? 0)}%`}
            spark={metricsHistory.ram}
          />
          <MetricCard
            icon={<HardDrive size={11} />}
            label="Disk"
            value={`${Math.round(metrics?.disk_percent ?? 0)}%`}
            sub={`${(metrics?.disk_total_gb ?? 0).toFixed(0)} GB total`}
          />
          <MetricCard
            icon={<BatteryCharging size={11} />}
            label="Battery"
            value={metrics?.battery_percent != null ? `${Math.round(metrics.battery_percent)}%` : 'N/A'}
            sub={metrics?.charging ? 'charging' : 'on battery'}
          />
        </div>

        <div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-3">
          {/* control */}
          <Card className="p-4 lg:col-span-2">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
                <ShieldCheck size={12} /> Computer control
              </h3>
              <Badge kind={control?.mode === 'ASSISTANT_CONTROL' ? 'accent' : control?.mode === 'PAUSED' ? 'warn' : 'ok'}>
                {control?.mode ?? 'USER_CONTROL'}
              </Badge>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-muted">
              {control?.mode === 'ASSISTANT_CONTROL'
                ? 'VORA may execute approved tasks.'
                : control?.mode === 'PAUSED'
                  ? 'Execution paused. Running steps are held; new tasks are queued.'
                  : 'You have full control. VORA only acts on your direct requests.'}
            </p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              <Button size="sm" variant="primary" icon={<Play size={12} />} loading={busy === 'start'} onClick={() => void controlAction('start')}>
                Start
              </Button>
              <Button size="sm" variant="outline" icon={<Pause size={12} />} loading={busy === 'pause'} onClick={() => void controlAction('pause')}>
                Pause
              </Button>
              <Button size="sm" variant="outline" icon={<Square size={12} />} loading={busy === 'stop'} onClick={() => void controlAction('stop')}>
                Stop
              </Button>
              <Button
                size="sm"
                variant="danger"
                icon={<OctagonX size={12} />}
                className="ml-auto"
                onClick={() => (control?.emergency_stop ? void resumeFromStop() : void emergencyStop())}
              >
                {control?.emergency_stop ? 'Resume' : 'Emergency stop'}
              </Button>
            </div>
            {pending.length > 0 && (
              <div className="mt-3 rounded-lg border border-warn/30 bg-warn/8 p-2.5 text-xs text-warn">
                {pending.length} task{pending.length > 1 ? 's' : ''} awaiting approval ·{' '}
                <button className="underline" onClick={() => navigate('chat')}>
                  review in chat
                </button>
              </div>
            )}
          </Card>

          {/* active window */}
          <Card className="p-4">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
                <AppWindow size={12} /> Active window
              </h3>
              <IconButton tip="Refresh" onClick={() => void loadActiveWindow()}>
                <RefreshCw size={12} />
              </IconButton>
            </div>
            {activeWindow?.ok ? (
              <div className="mt-2">
                <div className="truncate text-sm font-medium" title={activeWindow.title}>
                  {activeWindow.title || 'Untitled window'}
                </div>
                <div className="mt-0.5 text-xxs text-muted">
                  {activeWindow.process_name} · PID {activeWindow.pid}
                </div>
                {activeWindow.rect && (
                  <div className="mt-1 text-xxs text-faint">
                    {activeWindow.rect.width}×{activeWindow.rect.height}
                  </div>
                )}
              </div>
            ) : (
              <div className="mt-2 text-xs text-faint">No active window detected.</div>
            )}
          </Card>

          {/* net */}
          <Card className="p-4">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
              <Wifi size={12} /> Network
            </h3>
            <div className="mt-2 flex items-baseline gap-3">
              <div>
                <div className="text-lg font-semibold tabular-nums">{(metrics?.net_download_kbps ?? 0).toFixed(0)}</div>
                <div className="text-xxs text-faint">KB/s down</div>
              </div>
              <div>
                <div className="text-lg font-semibold tabular-nums">{(metrics?.net_upload_kbps ?? 0).toFixed(0)}</div>
                <div className="text-xxs text-faint">KB/s up</div>
              </div>
            </div>
            <div className="mt-2 text-xxs text-faint">
              Sent {((metrics?.net_bytes_sent ?? 0) / 1024 ** 3).toFixed(2)} GB · received{' '}
              {((metrics?.net_bytes_recv ?? 0) / 1024 ** 3).toFixed(2)} GB
            </div>
          </Card>

          {/* activity */}
          <Card className="p-4 lg:col-span-2">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
                <Zap size={12} /> Recent activity
              </h3>
              <Button size="sm" variant="ghost" onClick={() => navigate('activity')}>
                Full log
              </Button>
            </div>
            <ul className="mt-2 divide-y divide-line/70">
              {activities.slice(0, 5).map((a) => (
                <li key={a.id} className="flex items-center gap-2 py-1.5 text-xs">
                  <StatusDot tone={a.status === 'failed' ? 'err' : a.status === 'running' ? 'warn' : 'ok'} />
                  <span className="min-w-0 flex-1 truncate text-muted">{a.title || a.event_type}</span>
                  <span className="shrink-0 text-xxs text-faint">{clockTime(a.created_at)}</span>
                </li>
              ))}
              {activities.length === 0 && <li className="py-2 text-xs text-faint">No activity recorded yet.</li>}
            </ul>
          </Card>
        </div>
      </div>
    </div>
  )
}

function backendLine(status?: string): string {
  if (!status || status === 'ok') return 'All systems nominal'
  if (status === 'degraded') return 'Backend degraded'
  return 'Emergency stop active'
}
