import { ExternalLink, FileDown, Globe, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { webApi } from '../lib/api'
import { useApp } from '../state/AppContext'
import { Badge, Button, Card, Field, Input, StatusDot } from '../components/ui'

export default function Web() {
  const { toast, refreshActivities } = useApp()
  const [online, setOnline] = useState<boolean | null>(null)
  const [url, setUrl] = useState('')
  const [scrapeUrl, setScrapeUrl] = useState('')
  const [save, setSave] = useState(true)
  const [scraped, setScraped] = useState<Record<string, unknown> | null>(null)
  const [busy, setBusy] = useState<'open' | 'scrape' | 'status' | null>(null)

  const check = useCallback(async () => {
    setBusy('status')
    try {
      const res = await webApi.status()
      setOnline(res.online)
    } catch {
      setOnline(false)
    } finally {
      setBusy(null)
    }
  }, [])

  useEffect(() => {
    void check()
  }, [check])

  const open = async () => {
    if (!url.trim()) return
    setBusy('open')
    try {
      const res = await webApi.open(url.trim())
      toast({ kind: 'success', title: 'Opened in browser', body: String(res.url ?? url) })
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: 'Open failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setBusy(null)
    }
  }

  const scrape = async () => {
    if (!scrapeUrl.trim()) return
    setBusy('scrape')
    setScraped(null)
    try {
      const res = await webApi.scrape(scrapeUrl.trim(), save)
      setScraped(res)
      toast({ kind: 'success', title: 'Page scraped', body: save ? 'Stored in the local registry.' : 'Not saved.' })
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: 'Scrape failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 p-5 lg:flex-row">
      <div className="flex w-full shrink-0 flex-col gap-3 lg:w-[380px]">
        <Card className="p-4">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
              <Globe size={12} /> Connectivity
            </h3>
            <Button size="sm" variant="ghost" icon={<RefreshCw size={12} />} loading={busy === 'status'} onClick={() => void check()}>
              Check
            </Button>
          </div>
          <div className="mt-2 flex items-center gap-2 text-sm">
            <StatusDot tone={online ? 'ok' : online === null ? 'warn' : 'err'} pulse={online === null} />
            {online === null ? 'Checking…' : online ? 'Online' : 'Offline - web actions unavailable'}
          </div>
        </Card>

        <Card className="p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Open a URL</h3>
          <div className="mt-3 flex gap-2">
            <Input value={url} onChange={(e) => setUrl(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && void open()} placeholder="https://…" />
            <Button variant="primary" icon={<ExternalLink size={13} />} loading={busy === 'open'} disabled={!url.trim()} onClick={() => void open()}>
              Open
            </Button>
          </div>
        </Card>

        <Card className="flex min-h-0 flex-1 flex-col p-4">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
            <FileDown size={12} /> Scrape & inspect
          </h3>
          <div className="mt-3 space-y-2">
            <Field label="URL">
              <Input value={scrapeUrl} onChange={(e) => setScrapeUrl(e.target.value)} placeholder="https://example.com" />
            </Field>
            <label className="flex items-center gap-2 text-xs text-muted">
              <input type="checkbox" checked={save} onChange={(e) => setSave(e.target.checked)} className="accent-[var(--v-accent)]" />
              Save to local registry
            </label>
            <Button variant="primary" className="w-full" loading={busy === 'scrape'} disabled={!scrapeUrl.trim()} onClick={() => void scrape()}>
              Scrape page
            </Button>
          </div>
        </Card>
      </div>

      <Card className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <div className="flex h-11 items-center justify-between border-b border-line px-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Extracted content</h3>
          {scraped && <Badge kind="neutral">{JSON.stringify(scraped).length.toLocaleString()} chars</Badge>}
        </div>
        {scraped === null ? (
          <div className="flex flex-1 items-center justify-center p-6 text-center text-xs text-faint">
            Scrape a page to see its cleaned text here.
          </div>
        ) : (
          <div className="min-h-0 flex-1 overflow-y-auto p-4 text-xs leading-relaxed">
            <div className="text-sm font-semibold">{String(scraped.title || 'Untitled page')}</div>
            <div className="mt-0.5 break-all text-xxs text-faint">{String(scraped.url ?? '')}</div>
            {Boolean(scraped.summary) && <p className="mt-3 text-muted">{String(scraped.summary)}</p>}
            {Array.isArray(scraped.headings) && scraped.headings.length > 0 && (
              <div className="mt-3">
                <div className="text-xxs uppercase tracking-wider text-faint">Headings</div>
                <ul className="mt-1 list-disc pl-4 text-muted">
                  {(scraped.headings as unknown[]).slice(0, 30).map((h, i) => (
                    <li key={i}>{String(h)}</li>
                  ))}
                </ul>
              </div>
            )}
            {Array.isArray(scraped.paragraphs) && scraped.paragraphs.length > 0 && (
              <div className="mt-3 space-y-2 text-muted">
                {(scraped.paragraphs as unknown[]).map((p, i) => (
                  <p key={i}>{String(p)}</p>
                ))}
              </div>
            )}
            {Boolean(scraped.saved_path) && (
              <div className="mt-3 break-all font-mono text-xxs text-faint">Saved: {String(scraped.saved_path)}</div>
            )}
          </div>
        )}
      </Card>
    </div>
  )
}
