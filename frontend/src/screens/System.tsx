import { Camera, Cpu, HardDrive, MemoryStick, RefreshCw, Wifi, BatteryCharging } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { visionApi } from '../lib/api'
import type { WindowInfo } from '../lib/types'
import { useApp } from '../state/AppContext'
import { Badge, Button, Card, IconButton, Sparkline, StatusDot } from '../components/ui'

export default function System() {
  const { metrics, metricsHistory, toast } = useApp()
  const [windows, setWindows] = useState<WindowInfo[]>([])
  const [activeTitle, setActiveTitle] = useState('')
  const [loadingWindows, setLoadingWindows] = useState(false)
  const [shot, setShot] = useState<{ path?: string; image?: string; width?: number; height?: number; ocrText?: string } | null>(null)
  const [shotBusy, setShotBusy] = useState(false)
  const [ocr, setOcr] = useState(false)

  const loadWindows = useCallback(async () => {
    setLoadingWindows(true)
    try {
      const res = await visionApi.windows()
      setWindows(res.windows)
      setActiveTitle(res.active?.title ?? '')
    } catch (err) {
      toast({ kind: 'error', title: 'Window enumeration failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setLoadingWindows(false)
    }
  }, [toast])

  useEffect(() => {
    void loadWindows()
  }, [loadWindows])

  const takeScreenshot = async () => {
    setShotBusy(true)
    try {
      const res = await visionApi.screenshot({ ocr })
      const width = typeof res.width === 'number' ? res.width : undefined
      const height = typeof res.height === 'number' ? res.height : undefined
      const path = typeof res.path === 'string' ? res.path : undefined
      setShot({
        path,
        image: typeof res.image_base64 === 'string' ? res.image_base64 : undefined,
        width,
        height,
        ocrText: typeof res.ocr_text === 'string' && res.ocr_text ? res.ocr_text : undefined,
      })
      toast({
        kind: 'success',
        title: 'Screenshot captured',
        body: [width && height ? `${width}×${height}` : '', path ?? 'inline preview'].filter(Boolean).join(' · '),
      })
    } catch (err) {
      toast({ kind: 'error', title: 'Screenshot failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setShotBusy(false)
    }
  }

  const cards = [
    { icon: <Cpu size={11} />, label: 'CPU', value: `${Math.round(metrics?.cpu_percent ?? 0)}%`, spark: metricsHistory.cpu },
    { icon: <MemoryStick size={11} />, label: 'RAM', value: `${(metrics?.ram_used_gb ?? 0).toFixed(1)} / ${(metrics?.ram_total_gb ?? 0).toFixed(1)} GB`, spark: metricsHistory.ram },
    { icon: <HardDrive size={11} />, label: 'Disk', value: `${(metrics?.disk_used_gb ?? 0).toFixed(0)} / ${(metrics?.disk_total_gb ?? 0).toFixed(0)} GB` },
    { icon: <Wifi size={11} />, label: 'Network', value: `${(metrics?.net_download_kbps ?? 0).toFixed(0)} ↓ / ${(metrics?.net_upload_kbps ?? 0).toFixed(0)} ↑ KB/s` },
    { icon: <BatteryCharging size={11} />, label: 'Battery', value: metrics?.battery_percent != null ? `${Math.round(metrics.battery_percent)}%${metrics.charging ? ' · charging' : ''}` : 'N/A' },
  ]

  return (
    <div className="h-full overflow-y-auto p-5">
      <div className="mx-auto max-w-5xl space-y-3">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          {cards.map((c) => (
            <Card key={c.label} className="p-3.5">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-xxs font-medium uppercase tracking-wider text-faint">
                  {c.icon} {c.label}
                </span>
                {c.spark && <Sparkline data={c.spark} className="w-16" />}
              </div>
              <div className="mt-1 truncate text-sm font-semibold tabular-nums">{c.value}</div>
            </Card>
          ))}
        </div>

        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          <Card className="p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Open windows ({windows.length})</h3>
              <IconButton tip="Refresh windows" onClick={() => void loadWindows()}>
                <RefreshCw size={12} className={loadingWindows ? 'animate-spin' : ''} />
              </IconButton>
            </div>
            <div className="mb-2 mt-1 text-xxs text-muted">
              Active: <span className="text-ink">{activeTitle || 'unknown'}</span>
            </div>
            <ul className="max-h-[340px] divide-y divide-line/60 overflow-y-auto">
              {windows.map((w) => (
                <li key={w.hwnd} className="flex items-center gap-2 py-1.5 text-xs">
                  <StatusDot tone={w.minimized ? 'muted' : 'ok'} />
                  <span className="min-w-0 flex-1 truncate text-muted" title={w.title}>
                    {w.title || '(untitled)'}
                  </span>
                  <span className="shrink-0 text-xxs text-faint">{w.process_name}</span>
                </li>
              ))}
              {windows.length === 0 && <li className="py-3 text-xs text-faint">No visible windows.</li>}
            </ul>
          </Card>

          <Card className="p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Desktop capture</h3>
              <Badge kind="neutral">vision engine</Badge>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-muted">
              Captures the current desktop with the real Windows screenshot engine and shows an inline preview. OCR is reported honestly when
              Tesseract is unavailable.
            </p>
            <label className="mt-2 flex items-center gap-2 text-xs text-muted">
              <input type="checkbox" checked={ocr} onChange={(e) => setOcr(e.target.checked)} className="accent-[var(--v-accent)]" />
              Extract text with OCR
            </label>
            <Button size="sm" variant="primary" className="mt-3" icon={<Camera size={12} />} loading={shotBusy} onClick={() => void takeScreenshot()}>
              Take screenshot
            </Button>
            {shot && (
              <div className="mt-3 rounded-lg border border-line bg-card2 p-2.5 text-xxs">
                {shot.width && shot.height && (
                  <div className="text-muted">
                    {shot.width}×{shot.height}
                  </div>
                )}
                {shot.image && (
                  <img
                    src={`data:image/png;base64,${shot.image}`}
                    alt="Desktop screenshot"
                    className="mt-1.5 max-h-64 w-full rounded border border-line object-contain"
                  />
                )}
                {shot.path && <div className="mt-0.5 break-all font-mono text-muted">{shot.path}</div>}
                {shot.ocrText && <div className="mt-1 whitespace-pre-wrap text-muted">{shot.ocrText}</div>}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  )
}
