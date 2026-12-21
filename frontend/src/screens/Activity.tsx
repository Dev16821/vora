import { Activity as ActivityIcon, RefreshCw } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useApp } from '../state/AppContext'
import { Badge, Button, Card, clockTime, EmptyState } from '../components/ui'

const STATUS_TONE: Record<string, 'ok' | 'warn' | 'err' | 'neutral'> = {
  ok: 'ok',
  success: 'ok',
  running: 'warn',
  paused: 'warn',
  denied: 'err',
  failed: 'err',
  stopped: 'neutral',
}

export default function Activity() {
  const { activities, refreshActivities } = useApp()
  const [filter, setFilter] = useState('')
  const [query, setQuery] = useState('')

  const eventTypes = useMemo(() => Array.from(new Set(activities.map((a) => a.event_type))).sort(), [activities])

  const filtered = activities.filter((a) => {
    if (filter && a.event_type !== filter) return false
    const q = query.trim().toLowerCase()
    return !q || `${a.title} ${a.detail} ${a.event_type}`.toLowerCase().includes(q)
  })

  return (
    <div className="flex h-full flex-col p-5">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-1.5 text-xs text-muted">
          <ActivityIcon size={13} />
          {activities.length} events · live via WebSocket
        </div>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search events…"
          className="ml-auto h-8 w-56 rounded-lg border border-line bg-surface px-2.5 text-xs outline-none placeholder:text-faint focus:border-accent/60"
        />
        <select
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className="h-8 rounded-lg border border-line bg-surface px-2 text-xs outline-none"
          aria-label="Filter event type"
        >
          <option value="">All event types</option>
          {eventTypes.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
        <Button size="sm" variant="outline" icon={<RefreshCw size={12} />} onClick={() => void refreshActivities()}>
          Refresh
        </Button>
      </div>

      <Card className="min-h-0 flex-1 overflow-hidden">
        <ul className="h-full divide-y divide-line/60 overflow-y-auto">
          {filtered.map((a) => (
            <li key={a.id} className="flex items-start gap-3 px-4 py-2.5">
              <div className="w-14 shrink-0 pt-0.5 text-xxs tabular-nums text-faint">{clockTime(a.created_at)}</div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-xs font-medium">{a.title || a.event_type}</span>
                  <Badge kind="neutral">{a.event_type}</Badge>
                  <Badge kind={STATUS_TONE[a.status] ?? 'neutral'}>{a.status}</Badge>
                </div>
                {a.detail && <div className="mt-0.5 truncate text-xxs text-muted">{a.detail}</div>}
                {Object.keys(a.metadata ?? {}).length > 0 && (
                  <div className="mt-0.5 truncate font-mono text-xxs text-faint">{JSON.stringify(a.metadata)}</div>
                )}
              </div>
              <span className="shrink-0 text-xxs text-faint">{new Date(a.created_at).toLocaleDateString()}</span>
            </li>
          ))}
          {filtered.length === 0 && (
            <li className="p-6">
              <EmptyState title="No matching events" desc="Activity appears here as soon as VORA (or the backend) does something." />
            </li>
          )}
        </ul>
      </Card>
    </div>
  )
}
