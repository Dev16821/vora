import { AppWindow, Plus, RefreshCw, Rocket, Search, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { applicationsApi, appsApi } from '../lib/api'
import type { InstalledAppRecord, RunningApp } from '../lib/types'
import { useApp } from '../state/AppContext'
import { Badge, Button, Card, EmptyState, Field, Input, Modal, Select, Spinner } from '../components/ui'

type Tab = 'discovered' | 'running'

export default function Apps() {
  const { toast, refreshActivities, settings } = useApp()
  const [tab, setTab] = useState<Tab>('discovered')
  const [query, setQuery] = useState('')
  const [apps, setApps] = useState<InstalledAppRecord[]>([])
  const [running, setRunning] = useState<RunningApp[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [registerOpen, setRegisterOpen] = useState(false)
  const [regName, setRegName] = useState('')
  const [regExe, setRegExe] = useState('')
  const [regAliases, setRegAliases] = useState('')
  const [regType, setRegType] = useState('win32')
  const [closeTarget, setCloseTarget] = useState<RunningApp | null>(null)
  const [force, setForce] = useState(false)

  const loadDiscovered = useCallback(async (refresh = false) => {
    try {
      const res = refresh ? await applicationsApi.list(true) : await applicationsApi.list(false)
      setApps(res.applications)
    } catch (err) {
      toast({ kind: 'error', title: 'Could not load applications', body: err instanceof Error ? err.message : '' })
    }
  }, [toast])

  const loadRunning = useCallback(async () => {
    try {
      const res = await appsApi.running()
      setRunning(res.apps)
    } catch (err) {
      toast({ kind: 'error', title: 'Could not list running apps', body: err instanceof Error ? err.message : '' })
    }
  }, [toast])

  const loadAll = useCallback(async () => {
    setLoading(true)
    await Promise.all([loadDiscovered(), loadRunning()])
    setLoading(false)
  }, [loadDiscovered, loadRunning])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const refreshDiscovery = async () => {
    setRefreshing(true)
    try {
      await applicationsApi.refresh()
      await loadDiscovered(true)
      toast({ kind: 'success', title: 'Application discovery refreshed' })
    } catch (err) {
      toast({ kind: 'error', title: 'Refresh failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setRefreshing(false)
    }
  }

  const launch = async (app: InstalledAppRecord) => {
    try {
      const res = await appsApi.open(app.display_name)
      toast({
        kind: res.verified ? 'success' : 'warning',
        title: res.verified ? `Launched ${app.display_name}` : `${app.display_name} launch unconfirmed`,
        body: [res.method, res.verification_detail].filter(Boolean).join(' · '),
      })
      void loadRunning()
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: `Launch failed: ${app.display_name}`, body: err instanceof Error ? err.message : '' })
    }
  }

  const register = async () => {
    if (!regName.trim() || !regExe.trim()) return
    try {
      await applicationsApi.register({
        name: regName.trim(),
        executable: regExe.trim(),
        aliases: regAliases.split(',').map((a) => a.trim()).filter(Boolean),
        application_type: regType,
      })
      toast({ kind: 'success', title: `Registered ${regName.trim()}` })
      setRegisterOpen(false)
      setRegName('')
      setRegExe('')
      setRegAliases('')
      await loadDiscovered(true)
    } catch (err) {
      toast({ kind: 'error', title: 'Registration failed', body: err instanceof Error ? err.message : '' })
    }
  }

  const closeApp = async (target: RunningApp | null = closeTarget, forceClose = force) => {
    if (!target) return
    try {
      const res = await appsApi.close(target.name, { pid: target.pid, force: forceClose, confirm: true })
      const verified = res.verified !== false
      toast({
        kind: verified ? 'success' : 'warning',
        title: verified ? `Closed ${target.name}` : `Close unconfirmed: ${target.name}`,
        body: String(res.verification_status ?? res.error ?? res.operation ?? ''),
      })
      setCloseTarget(null)
      setForce(false)
      void loadRunning()
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: 'Close failed', body: err instanceof Error ? err.message : '' })
    }
  }

  const requestClose = (target: RunningApp) => {
    if (settings?.confirm_destructive === false) void closeApp(target, false)
    else setCloseTarget(target)
  }

  const filtered = apps.filter((a) => {
    const q = query.trim().toLowerCase()
    return !q || a.display_name.toLowerCase().includes(q) || a.aliases.some((al) => al.toLowerCase().includes(q))
  })
  const filteredRunning = running.filter((r) => {
    const q = query.trim().toLowerCase()
    return !q || r.name.toLowerCase().includes(q) || (r.window_title ?? '').toLowerCase().includes(q)
  })

  return (
    <div className="flex h-full flex-col p-5">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-line bg-card p-0.5" role="tablist">
          {(['discovered', 'running'] as Tab[]).map((t) => (
            <button
              key={t}
              role="tab"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={`rounded-md px-3 py-1 text-xs font-medium capitalize transition-colors ${tab === t ? 'bg-card2 text-ink' : 'text-muted hover:text-ink'}`}
            >
              {t} {t === 'discovered' ? `(${apps.length})` : `(${running.length})`}
            </button>
          ))}
        </div>
        <div className="relative min-w-[200px] flex-1">
          <Search size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-faint" />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={tab === 'discovered' ? 'Search applications…' : 'Search processes & windows…'} className="pl-8" />
        </div>
        <Button variant="outline" icon={<RefreshCw size={13} />} loading={refreshing} onClick={() => void refreshDiscovery()}>
          Refresh discovery
        </Button>
        <Button variant="outline" icon={<Plus size={13} />} onClick={() => setRegisterOpen(true)}>
          Register
        </Button>
      </div>

      <Card className="min-h-0 flex-1 overflow-hidden">
        {loading ? (
          <div className="flex h-full items-center justify-center gap-2 text-xs text-muted">
            <Spinner /> Loading applications…
          </div>
        ) : tab === 'discovered' ? (
          <ul className="h-full divide-y divide-line/60 overflow-y-auto">
            {filtered.map((a) => (
              <li key={`${a.display_name}-${a.launch_identifier}`} className="group flex items-center gap-3 px-4 py-2">
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-card2 text-muted">
                  <AppWindow size={13} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-xs font-medium">{a.display_name}</div>
                  <div className="truncate text-xxs text-faint">
                    {a.application_type} · {a.launch_identifier}
                  </div>
                </div>
                {a.is_custom && <Badge kind="accent">custom</Badge>}
                <span className="hidden text-xxs text-faint sm:block">{a.last_opened_at ? `last opened ${new Date(a.last_opened_at).toLocaleDateString()}` : ''}</span>
                <Button size="sm" variant="ghost" icon={<Rocket size={12} />} onClick={() => void launch(a)}>
                  Launch
                </Button>
              </li>
            ))}
            {filtered.length === 0 && (
              <li className="p-6">
                <EmptyState title="No applications match" desc="Try a different search, or refresh Windows discovery." />
              </li>
            )}
          </ul>
        ) : (
          <ul className="h-full divide-y divide-line/60 overflow-y-auto">
            {filteredRunning.map((r) => (
              <li key={`${r.pid}-${r.name}`} className="group flex items-center gap-3 px-4 py-2">
                <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${r.has_window ? 'bg-ok' : 'bg-faint'}`} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-xs font-medium">
                    {r.name} <span className="text-faint">· PID {r.pid}</span>
                  </div>
                  <div className="truncate text-xxs text-faint">{r.window_title || r.exe}</div>
                </div>
                {r.memory_mb != null && <span className="text-xxs tabular-nums text-muted">{Math.round(r.memory_mb)} MB</span>}
                <Button size="sm" variant="ghost" icon={<X size={12} />} onClick={() => requestClose(r)}>
                  Close
                </Button>
              </li>
            ))}
            {filteredRunning.length === 0 && (
              <li className="p-6">
                <EmptyState title="No running processes match" />
              </li>
            )}
          </ul>
        )}
      </Card>

      <Modal
        open={registerOpen}
        onClose={() => setRegisterOpen(false)}
        title="Register an application"
        footer={
          <>
            <Button variant="ghost" onClick={() => setRegisterOpen(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={!regName.trim() || !regExe.trim()} onClick={() => void register()}>
              Register
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <Field label="Name">
            <Input value={regName} onChange={(e) => setRegName(e.target.value)} placeholder="My Tool" />
          </Field>
          <Field label="Executable path or identifier">
            <Input value={regExe} onChange={(e) => setRegExe(e.target.value)} placeholder="C:\Tools\mytool.exe" />
          </Field>
          <Field label="Aliases" hint="comma separated">
            <Input value={regAliases} onChange={(e) => setRegAliases(e.target.value)} placeholder="tool, mytool" />
          </Field>
          <Field label="Application type">
            <Select value={regType} onChange={(e) => setRegType(e.target.value)}>
              <option value="win32">win32 (exe)</option>
              <option value="shortcut">shortcut (.lnk)</option>
              <option value="uwp">uwp (Store AppID)</option>
            </Select>
          </Field>
        </div>
      </Modal>

      <Modal
        open={Boolean(closeTarget)}
        onClose={() => setCloseTarget(null)}
        title={`Close ${closeTarget?.name ?? ''}?`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setCloseTarget(null)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={() => void closeApp()}>
              Close application
            </Button>
          </>
        }
      >
        <p className="text-xs leading-relaxed text-muted">
          VORA will request a graceful close of <span className="text-ink">{closeTarget?.name}</span> (PID {closeTarget?.pid}). Unsaved work in that
          application may be lost.
        </p>
        <label className="mt-3 flex items-center gap-2 text-xs text-muted">
          <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} className="accent-[var(--v-accent)]" />
          Force terminate if a graceful close fails
        </label>
      </Modal>
    </div>
  )
}
