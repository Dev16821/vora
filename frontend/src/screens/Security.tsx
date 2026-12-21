import { Database, OctagonX, Pause, Play, ShieldCheck, Square, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { controlApi, memoryApi, securityApi } from '../lib/api'
import type { MemoryItem, SecurityAction } from '../lib/types'
import { useApp } from '../state/AppContext'
import { Badge, Button, Card, EmptyState, Input, Spinner } from '../components/ui'

export default function Security() {
  const { toast, control, refreshControl, emergencyStop, resumeFromStop, activities, refreshActivities } = useApp()
  const [actions, setActions] = useState<SecurityAction[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)
  const [memQuery, setMemQuery] = useState('')
  const [memItems, setMemItems] = useState<MemoryItem[] | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await securityApi.actions()
      setActions(res.actions)
    } catch (err) {
      toast({ kind: 'error', title: 'Could not load security actions', body: err instanceof Error ? err.message : '' })
    } finally {
      setLoading(false)
    }
  }, [toast])

  useEffect(() => {
    void load()
    void refreshControl()
  }, [load, refreshControl])

  const controlAction = async (kind: 'start' | 'pause' | 'stop') => {
    setBusy(kind)
    try {
      const res = kind === 'start' ? await controlApi.start() : kind === 'pause' ? await controlApi.pause() : await controlApi.stop()
      toast({ kind: 'info', title: `Control: ${res.mode}` })
      await refreshControl()
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: 'Control action failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setBusy(null)
    }
  }

  const searchMemory = async () => {
    try {
      const res = await memoryApi.search(memQuery)
      setMemItems(res.items)
    } catch (err) {
      toast({ kind: 'error', title: 'Memory search failed', body: err instanceof Error ? err.message : '' })
    }
  }

  const deleteMemory = async (item: MemoryItem) => {
    try {
      await memoryApi.remove(item.category, item.id)
      setMemItems((items) => items?.filter((i) => i.id !== item.id) ?? null)
      toast({ kind: 'success', title: 'Memory item deleted' })
    } catch (err) {
      toast({ kind: 'error', title: 'Delete failed', body: err instanceof Error ? err.message : '' })
    }
  }

  const confirmActions = actions.filter((a) => a.permission === 'confirm')
  const blockedActions = actions.filter((a) => a.permission === 'blocked')

  return (
    <div className="h-full overflow-y-auto p-5">
      <div className="mx-auto max-w-5xl space-y-3">
        <Card className="p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
                <ShieldCheck size={12} /> Execution safety
              </h3>
              <p className="mt-1 text-xs text-muted">
                Control mode: <span className="text-ink">{control?.mode ?? 'USER_CONTROL'}</span> · Emergency stop:{' '}
                <span className={control?.emergency_stop ? 'text-err' : 'text-ok'}>{control?.emergency_stop ? 'ACTIVE' : 'clear'}</span>
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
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
                onClick={() => (control?.emergency_stop ? void resumeFromStop() : void emergencyStop())}
              >
                {control?.emergency_stop ? 'Resume from E-Stop' : 'Emergency stop'}
              </Button>
            </div>
          </div>
        </Card>

        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          <Card className="p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Allowlisted actions</h3>
              <Badge kind="neutral">{actions.length}</Badge>
            </div>
            {loading ? (
              <div className="mt-3 flex items-center gap-2 text-xs text-muted">
                <Spinner /> Loading…
              </div>
            ) : (
              <ul className="mt-2 max-h-[300px] divide-y divide-line/60 overflow-y-auto text-xs">
                {actions.map((a) => (
                  <li key={a.action_id} className="flex items-center gap-2 py-1.5">
                    <span className="min-w-0 flex-1 truncate font-mono text-xxs text-muted">{a.action_id}</span>
                    <Badge kind={a.permission === 'confirm' ? 'warn' : a.permission === 'blocked' ? 'err' : 'ok'}>{a.permission}</Badge>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-2 text-xxs text-faint">
              {confirmActions.length} actions require confirmation · {blockedActions.length} blocked (shell/command execution).
            </p>
          </Card>

          <Card className="flex flex-col p-4">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
              <Database size={12} /> SQLite memory
            </h3>
            <div className="mt-2 flex gap-2">
              <Input value={memQuery} onChange={(e) => setMemQuery(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && void searchMemory()} placeholder="Search stored memory…" />
              <Button size="sm" variant="outline" onClick={() => void searchMemory()}>
                Search
              </Button>
            </div>
            <ul className="mt-2 min-h-0 flex-1 divide-y divide-line/60 overflow-y-auto text-xs">
              {(memItems ?? []).map((m) => (
                <li key={`${m.category}-${m.id}`} className="flex items-start gap-2 py-1.5">
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">{m.title}</div>
                    <div className="truncate text-xxs text-faint">
                      {m.category} · {m.content}
                    </div>
                  </div>
                  <button onClick={() => void deleteMemory(m)} className="text-faint hover:text-err" aria-label="Delete memory item">
                    <Trash2 size={12} />
                  </button>
                </li>
              ))}
              {memItems !== null && memItems.length === 0 && (
                <li>
                  <EmptyState title="Nothing stored matches" />
                </li>
              )}
            </ul>
          </Card>
        </div>

        <Card className="p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Recent security events</h3>
            <Button size="sm" variant="ghost" onClick={() => void refreshActivities()}>
              Refresh
            </Button>
          </div>
          <ul className="mt-2 divide-y divide-line/60 text-xs">
            {activities
              .filter((a) => ['security', 'control', 'denied', 'APPLICATION_CLOSE'].some((k) => a.event_type.includes(k) || a.status === k))
              .slice(0, 8)
              .map((a) => (
                <li key={a.id} className="flex items-center gap-2 py-1.5">
                  <Badge kind={a.status === 'denied' || a.status === 'failed' ? 'err' : 'neutral'}>{a.status}</Badge>
                  <span className="min-w-0 flex-1 truncate text-muted">{a.title || a.event_type}</span>
                  <span className="text-xxs text-faint">{new Date(a.created_at).toLocaleTimeString()}</span>
                </li>
              ))}
            {activities.length === 0 && <li className="py-2 text-faint">No events yet.</li>}
          </ul>
        </Card>
      </div>
    </div>
  )
}
