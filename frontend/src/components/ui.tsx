import { X } from 'lucide-react'
import { useEffect, type ButtonHTMLAttributes, type ReactNode } from 'react'

export function Spinner({ size = 14, className = '' }: { size?: number; className?: string }) {
  return (
    <span
      className={`inline-block animate-spin rounded-full border-2 border-current border-t-transparent ${className}`}
      style={{ width: size, height: size }}
      role="status"
      aria-label="Loading"
    />
  )
}

export function StatusDot({ tone = 'ok', pulse = false }: { tone?: 'ok' | 'warn' | 'err' | 'accent' | 'muted'; pulse?: boolean }) {
  const color =
    tone === 'ok' ? 'bg-ok' : tone === 'warn' ? 'bg-warn' : tone === 'err' ? 'bg-err' : tone === 'accent' ? 'bg-accent' : 'bg-faint'
  return <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${color} ${pulse ? 'animate-pulse-dot' : ''}`} />
}

type ButtonVariant = 'primary' | 'outline' | 'ghost' | 'danger' | 'subtle'

export function Button({
  variant = 'outline',
  size = 'md',
  icon,
  loading = false,
  className = '',
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant
  size?: 'sm' | 'md'
  icon?: ReactNode
  loading?: boolean
}) {
  const base =
    'inline-flex select-none items-center justify-center gap-1.5 rounded-lg font-medium transition-colors duration-150 ease-vora disabled:cursor-not-allowed disabled:opacity-45'
  const sizes = size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-9 px-3.5 text-sm'
  const variants: Record<ButtonVariant, string> = {
    primary: 'bg-accent text-accent-ink hover:opacity-[0.92]',
    outline: 'border border-line bg-transparent text-ink hover:bg-card2',
    ghost: 'text-muted hover:bg-card2 hover:text-ink',
    danger: 'border border-err/40 bg-err/10 text-err hover:bg-err/20',
    subtle: 'bg-card2 text-ink hover:bg-line/60',
  }
  return (
    <button
      className={`${base} ${sizes} ${variants[variant]} ${className}`}
      disabled={disabled || loading}
      {...rest}
    >
      {loading ? <Spinner size={size === 'sm' ? 11 : 13} /> : icon}
      {children}
    </button>
  )
}

export function IconButton({
  tip,
  className = '',
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { tip?: string }) {
  return (
    <button
      aria-label={tip}
      title={tip}
      className={`inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted transition-colors duration-150 hover:bg-card2 hover:text-ink ${className}`}
      {...rest}
    >
      {children}
    </button>
  )
}

type BadgeKind = 'ok' | 'warn' | 'err' | 'accent' | 'neutral' | 'info'

export function Badge({ kind = 'neutral', children, className = '' }: { kind?: BadgeKind; children: ReactNode; className?: string }) {
  const map: Record<BadgeKind, string> = {
    ok: 'border-ok/30 bg-ok/10 text-ok',
    warn: 'border-warn/30 bg-warn/10 text-warn',
    err: 'border-err/30 bg-err/10 text-err',
    accent: 'border-accent/30 bg-accent/10 text-accent',
    info: 'border-info/30 bg-info/10 text-info',
    neutral: 'border-line bg-card2 text-muted',
  }
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xxs font-medium ${map[kind]} ${className}`}>
      {children}
    </span>
  )
}

export function Card({ children, className = '', ...rest }: { children: ReactNode; className?: string } & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={`rounded-card border border-line bg-card card-shadow ${className}`} {...rest}>
      {children}
    </div>
  )
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 flex items-baseline justify-between text-xs font-medium text-muted">
        {label}
        {hint && <span className="text-xxs font-normal text-faint">{hint}</span>}
      </span>
      {children}
    </label>
  )
}

const inputCls =
  'h-9 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink outline-none transition-colors placeholder:text-faint focus:border-accent/60'

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  const { className = '', ...rest } = props
  return <input className={`${inputCls} ${className}`} {...rest} />
}

export function Textarea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const { className = '', ...rest } = props
  return <textarea className={`${inputCls} h-auto min-h-20 py-2 leading-relaxed ${className}`} {...rest} />
}

export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  const { className = '', children, ...rest } = props
  return (
    <select className={`${inputCls} cursor-pointer appearance-none pr-8 ${className}`} {...rest}>
      {children}
    </select>
  )
}

export function Toggle({ checked, onChange, label, desc }: { checked: boolean; onChange: (v: boolean) => void; label: string; desc?: string }) {
  return (
    <div className="flex items-start justify-between gap-4 py-2.5">
      <div>
        <div className="text-sm font-medium text-ink">{label}</div>
        {desc && <div className="mt-0.5 text-xs text-muted">{desc}</div>}
      </div>
      <button
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className={`relative h-5 w-9 shrink-0 rounded-full transition-colors duration-150 ${checked ? 'bg-accent' : 'bg-card2 border border-line'}`}
      >
        <span
          className={`absolute top-0.5 h-4 w-4 rounded-full transition-all duration-150 ${checked ? 'left-[18px] bg-accent-ink' : 'left-0.5 bg-faint'}`}
        />
      </button>
    </div>
  )
}

export function EmptyState({ icon, title, desc, action }: { icon?: ReactNode; title: string; desc?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-card border border-dashed border-line px-6 py-12 text-center">
      {icon && <div className="mb-1 text-faint">{icon}</div>}
      <div className="text-sm font-medium text-ink">{title}</div>
      {desc && <div className="max-w-md text-xs leading-relaxed text-muted">{desc}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="rounded border border-line bg-card2 px-1.5 py-0.5 font-mono text-xxs text-muted">{children}</kbd>
  )
}

export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
}: {
  open: boolean
  onClose: () => void
  title: string
  children: ReactNode
  footer?: ReactNode
}) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className="absolute inset-0 bg-black/55 backdrop-blur-sm" onClick={onClose} />
      <div className="animate-fade-up relative w-full max-w-lg rounded-card border border-line bg-card p-5 card-shadow">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold">{title}</h2>
          <IconButton onClick={onClose} tip="Close">
            <X size={14} />
          </IconButton>
        </div>
        <div className="text-sm text-ink">{children}</div>
        {footer && <div className="mt-4 flex justify-end gap-2">{footer}</div>}
      </div>
    </div>
  )
}

export function Sparkline({ data, className = '', tone = 'accent' }: { data: number[]; className?: string; tone?: 'accent' | 'ok' | 'warn' }) {
  const w = 120
  const h = 32
  if (data.length < 2) {
    return <div className={`h-8 w-[120px] rounded bg-card2/60 ${className}`} aria-hidden />
  }
  const max = Math.max(...data, 1)
  const min = Math.min(...data, 0)
  const span = Math.max(max - min, 1)
  const pts = data
    .map((v, i) => `${(i / (data.length - 1)) * w},${h - ((v - min) / span) * (h - 4) - 2}`)
    .join(' ')
  const color = tone === 'ok' ? 'var(--v-ok)' : tone === 'warn' ? 'var(--v-warn)' : 'var(--v-accent)'
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className={`h-8 w-[120px] overflow-visible ${className}`} aria-hidden>
      <polyline points={pts} fill="none" stroke={color} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function formatBytes(n?: number | null): string {
  if (n == null || Number.isNaN(n)) return '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let v = n
  let u = 0
  while (v >= 1024 && u < units.length - 1) {
    v /= 1024
    u++
  }
  return `${v.toFixed(u === 0 ? 0 : 1)} ${units[u]}`
}

export function timeAgo(iso?: string | null): string {
  if (!iso) return '—'
  const then = new Date(iso).getTime()
  if (Number.isNaN(then)) return '—'
  const sec = Math.max(0, Math.round((Date.now() - then) / 1000))
  if (sec < 60) return `${sec}s ago`
  const min = Math.round(sec / 60)
  if (min < 60) return `${min}m ago`
  const hr = Math.round(min / 60)
  if (hr < 24) return `${hr}h ago`
  return `${Math.round(hr / 24)}d ago`
}

export function clockTime(iso?: string | null): string {
  if (!iso) return '--:--'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '--:--' : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}
