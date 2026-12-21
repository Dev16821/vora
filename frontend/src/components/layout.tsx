import {
  Activity,
  AppWindow,
  CheckCircle2,
  Cpu,
  FileText,
  FolderOpen,
  Globe,
  Info,
  LayoutDashboard,
  MessageSquare,
  Mic,
  Moon,
  OctagonX,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Shield,
  Sun,
  TriangleAlert,
  X,
  XCircle,
  Zap,
} from 'lucide-react'
import { useApp } from '../state/AppContext'
import { Badge, Button, IconButton, StatusDot } from './ui'

export interface NavProps {
  route: string
  navigate: (route: string) => void
}

const NAV: Array<{ section: string; items: Array<{ id: string; label: string; icon: React.ReactNode }> }> = [
  {
    section: 'Workspace',
    items: [
      { id: 'chat', label: 'Chat', icon: <MessageSquare size={15} /> },
      { id: 'overview', label: 'Overview', icon: <LayoutDashboard size={15} /> },
    ],
  },
  {
    section: 'System',
    items: [
      { id: 'apps', label: 'Applications', icon: <AppWindow size={15} /> },
      { id: 'system', label: 'System Monitor', icon: <Cpu size={15} /> },
      { id: 'files', label: 'Files', icon: <FolderOpen size={15} /> },
      { id: 'activity', label: 'Activity', icon: <Activity size={15} /> },
    ],
  },
  {
    section: 'Tools',
    items: [
      { id: 'documents', label: 'Documents', icon: <FileText size={15} /> },
      { id: 'web', label: 'Web', icon: <Globe size={15} /> },
      { id: 'voice', label: 'Voice', icon: <Mic size={15} /> },
    ],
  },
]

function Brand() {
  return (
    <div className="flex items-center gap-2.5 px-1">
      <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-accent/15 ring-1 ring-accent/30">
        <svg viewBox="0 0 32 32" className="h-4.5 w-4.5" width={18} height={18} aria-hidden>
          <path d="M6 8l10 18 10-18" stroke="var(--v-accent)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" fill="none" />
          <circle cx="16" cy="22" r="2" fill="var(--v-ok)" />
        </svg>
      </div>
      <div className="leading-tight">
        <div className="text-sm font-semibold tracking-wide">VORA</div>
        <div className="text-xxs text-faint">Voice Operated Responsive Assistant</div>
      </div>
    </div>
  )
}

export function Sidebar({
  route,
  navigate,
  collapsed,
  onToggle,
}: NavProps & { collapsed: boolean; onToggle: () => void }) {
  const { backendStatus, pendingApprovals, control } = useApp()
  return (
    <aside
      className={`flex h-full shrink-0 flex-col border-r border-line bg-surface/70 transition-[width] duration-200 ease-vora ${collapsed ? 'w-[64px]' : 'w-[248px]'}`}
    >
      <div className={`flex h-14 items-center border-b border-line ${collapsed ? 'justify-center px-2' : 'justify-between px-4'}`}>
        {collapsed ? (
          <IconButton tip="Expand sidebar" onClick={onToggle}>
            <PanelLeftOpen size={16} />
          </IconButton>
        ) : (
          <>
            <Brand />
            <IconButton tip="Collapse sidebar" onClick={onToggle}>
              <PanelLeftClose size={15} />
            </IconButton>
          </>
        )}
      </div>

      <nav className="min-h-0 flex-1 overflow-y-auto px-2.5 py-3">
        {NAV.map((group) => (
          <div key={group.section} className="mb-4">
            {!collapsed && (
              <div className="mb-1 px-2 text-xxs font-semibold uppercase tracking-wider text-faint">{group.section}</div>
            )}
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const active = route === item.id
                return (
                  <li key={item.id}>
                    <button
                      onClick={() => navigate(item.id)}
                      title={collapsed ? item.label : undefined}
                      aria-current={active ? 'page' : undefined}
                      className={`group flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-[13px] transition-colors duration-150 ${
                        active
                          ? 'bg-accent/12 font-medium text-ink ring-1 ring-inset ring-accent/25'
                          : 'text-muted hover:bg-card2/70 hover:text-ink'
                      } ${collapsed ? 'justify-center' : ''}`}
                    >
                      <span className={active ? 'text-accent' : 'text-faint group-hover:text-muted'}>{item.icon}</span>
                      {!collapsed && <span className="flex-1 text-left">{item.label}</span>}
                      {!collapsed && item.id === 'chat' && pendingApprovals.length > 0 && (
                        <Badge kind="warn">{pendingApprovals.length}</Badge>
                      )}
                    </button>
                  </li>
                )
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-line px-2.5 py-3">
        <ul className="space-y-0.5">
          {[
            { id: 'security', label: 'Security', icon: <Shield size={15} /> },
            { id: 'settings', label: 'Settings', icon: <Settings size={15} /> },
          ].map((item) => (
            <li key={item.id}>
              <button
                onClick={() => navigate(item.id)}
                title={collapsed ? item.label : undefined}
                className={`flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-[13px] transition-colors duration-150 ${
                  route === item.id ? 'bg-accent/12 font-medium text-ink ring-1 ring-inset ring-accent/25' : 'text-muted hover:bg-card2/70 hover:text-ink'
                } ${collapsed ? 'justify-center' : ''}`}
              >
                <span className={route === item.id ? 'text-accent' : 'text-faint'}>{item.icon}</span>
                {!collapsed && <span>{item.label}</span>}
              </button>
            </li>
          ))}
        </ul>
        {!collapsed && (
          <div className="mt-3 rounded-lg border border-line bg-card px-2.5 py-2">
            <div className="flex items-center gap-1.5 text-xxs text-muted">
              <StatusDot tone={backendStatus === 'connected' ? 'ok' : backendStatus === 'checking' ? 'warn' : 'err'} pulse={backendStatus !== 'connected'} />
              {backendStatus === 'connected' ? 'Backend connected' : backendStatus === 'checking' ? 'Connecting…' : 'Backend offline'}
            </div>
            <div className="mt-1 text-xxs text-faint">
              Control: <span className="text-muted">{control?.mode ?? 'USER_CONTROL'}</span>
            </div>
          </div>
        )}
      </div>
    </aside>
  )
}

const ROUTE_TITLES: Record<string, string> = {
  chat: 'Chat',
  overview: 'Overview',
  apps: 'Applications',
  system: 'System Monitor',
  files: 'Files',
  activity: 'Activity',
  documents: 'Documents',
  web: 'Web',
  voice: 'Voice',
  security: 'Security',
  settings: 'Settings',
}

export function TopBar({ route, navigate }: NavProps) {
  const { health, models, control, theme, setTheme, updateSettings, emergencyStop, resumeFromStop, pendingApprovals } = useApp()
  const toggleTheme = () => {
    const next = theme === 'dark' ? 'light' : 'dark'
    setTheme(next)
    void updateSettings({ theme: next })
  }
  return (
    <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-line bg-surface/70 px-4">
      <div className="flex min-w-0 items-center gap-2">
        <h1 className="truncate text-sm font-semibold">{ROUTE_TITLES[route] ?? 'VORA'}</h1>
        {pendingApprovals.length > 0 && (
          <button onClick={() => navigate('chat')} className="inline-flex">
            <Badge kind="warn">{pendingApprovals.length} awaiting approval</Badge>
          </button>
        )}
      </div>
      <div className="flex items-center gap-1.5">
        <span className="hidden items-center gap-1.5 rounded-full border border-line bg-card px-2.5 py-1 text-xxs text-muted md:inline-flex">
          <StatusDot tone={health?.ollama_available ? 'ok' : 'muted'} />
          {health?.ollama_available ? models?.selected ?? 'Ollama ready' : 'Ollama offline'}
        </span>
        <span className="hidden items-center gap-1.5 rounded-full border border-line bg-card px-2.5 py-1 text-xxs text-muted lg:inline-flex">
          <Zap size={11} className="text-accent" />
          {control?.mode ?? 'USER_CONTROL'}
        </span>
        <Button
          size="sm"
          variant={control?.emergency_stop ? 'danger' : 'outline'}
          icon={<OctagonX size={12} />}
          onClick={() => (control?.emergency_stop ? void resumeFromStop() : void emergencyStop())}
          title={control?.emergency_stop ? 'Resume from emergency stop' : 'Trigger emergency stop'}
        >
          {control?.emergency_stop ? 'Resume' : 'E-Stop'}
        </Button>
        <IconButton tip={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} onClick={toggleTheme}>
          {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
        </IconButton>
      </div>
    </header>
  )
}

export function HaltedBanner() {
  const { control, resumeFromStop } = useApp()
  if (!control?.emergency_stop) return null
  return (
    <div className="flex items-center gap-2 border-b border-err/30 bg-err/10 px-4 py-1.5 text-xs text-err">
      <TriangleAlert size={13} />
      Emergency stop is active — all automation is halted.
      <Button size="sm" variant="danger" className="ml-auto h-6" onClick={() => void resumeFromStop()}>
        Resume
      </Button>
    </div>
  )
}

export function ToastHost() {
  const { toasts, dismissToast } = useApp()
  const icon = (kind: string) =>
    kind === 'success' ? <CheckCircle2 size={15} className="text-ok" /> :
    kind === 'error' ? <XCircle size={15} className="text-err" /> :
    kind === 'warning' ? <TriangleAlert size={15} className="text-warn" /> :
    <Info size={15} className="text-info" />
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[340px] flex-col gap-2">
      {toasts.map((t) => (
        <div
          key={t.id}
          className="animate-toast pointer-events-auto flex items-start gap-2.5 rounded-xl border border-line bg-card/95 px-3 py-2.5 card-shadow backdrop-blur"
          role="status"
        >
          <span className="mt-0.5">{icon(t.kind)}</span>
          <div className="min-w-0 flex-1">
            <div className="text-xs font-semibold">{t.title}</div>
            {t.body && <div className="mt-0.5 break-words text-xxs leading-relaxed text-muted">{t.body}</div>}
          </div>
          <button onClick={() => dismissToast(t.id)} className="text-faint hover:text-ink" aria-label="Dismiss">
            <X size={13} />
          </button>
        </div>
      ))}
    </div>
  )
}
