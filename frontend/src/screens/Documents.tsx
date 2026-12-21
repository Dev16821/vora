import { FileText, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { docsApi } from '../lib/api'
import { useApp } from '../state/AppContext'
import { Badge, Button, Card, EmptyState, Field, Input, Select, Spinner, Textarea, formatBytes } from '../components/ui'

export default function Documents() {
  const { toast, settings } = useApp()
  const [docs, setDocs] = useState<Array<Record<string, unknown>>>([])
  const [loading, setLoading] = useState(true)
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [format, setFormat] = useState<'pdf' | 'docx' | 'txt'>('txt')
  const [mode, setMode] = useState<'fast' | 'ai' | 'research'>('fast')
  const [topic, setTopic] = useState('')
  const [url, setUrl] = useState('')
  const [generating, setGenerating] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await docsApi.list()
      setDocs(res.documents ?? [])
    } catch (err) {
      toast({ kind: 'error', title: 'Could not list documents', body: err instanceof Error ? err.message : '' })
    } finally {
      setLoading(false)
    }
  }, [toast])

  useEffect(() => {
    void load()
  }, [load])

  const generate = async () => {
    if (!title.trim()) return
    setGenerating(true)
    try {
      const res = await docsApi.generate({
        title: title.trim(),
        content,
        format,
        mode,
        topic: mode === 'ai' ? topic || undefined : undefined,
        url: mode === 'research' ? url || undefined : undefined,
      })
      toast({ kind: 'success', title: 'Document generated', body: String(res.path ?? '') })
      setTitle('')
      setContent('')
      setTopic('')
      setUrl('')
      await load()
    } catch (err) {
      toast({ kind: 'error', title: 'Generation failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setGenerating(false)
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 p-5 lg:flex-row">
      <Card className="min-h-0 flex-1 overflow-hidden">
        <div className="flex h-11 items-center justify-between border-b border-line px-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Generated documents</h3>
          <Button size="sm" variant="ghost" icon={<RefreshCw size={12} />} onClick={() => void load()}>
            Refresh
          </Button>
        </div>
        {loading ? (
          <div className="flex h-32 items-center justify-center gap-2 text-xs text-muted">
            <Spinner /> Loading…
          </div>
        ) : (
          <ul className="h-[calc(100%-2.75rem)] divide-y divide-line/60 overflow-y-auto">
            {docs.map((d, i) => (
              <li key={String(d.id ?? i)} className="flex items-center gap-3 px-4 py-2.5">
                <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-card2 text-muted">
                  <FileText size={13} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-xs font-medium">{String(d.title ?? 'Untitled')}</div>
                  <div className="truncate text-xxs text-faint">{String(d.path ?? '')}</div>
                </div>
                <Badge kind="neutral">{String(d.format ?? '')}</Badge>
                <span className="text-xxs text-muted">{formatBytes(Number(d.size_bytes ?? 0))}</span>
                <span className="text-xxs text-faint">{String(d.created_at ?? '').slice(0, 16).replace('T', ' ')}</span>
              </li>
            ))}
            {docs.length === 0 && (
              <li className="p-6">
                <EmptyState title="No documents yet" desc="Generate one on the right - files land in the configured output directory." />
              </li>
            )}
          </ul>
        )}
      </Card>

      <Card className="w-full shrink-0 p-4 lg:w-[360px]">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Generate document</h3>
        <div className="mt-3 space-y-3">
          <Field label="Title">
            <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Weekly report" />
          </Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Format">
              <Select value={format} onChange={(e) => setFormat(e.target.value as typeof format)}>
                <option value="txt">txt</option>
                <option value="docx">docx</option>
                <option value="pdf">pdf</option>
              </Select>
            </Field>
            <Field label="Mode">
              <Select value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
                <option value="fast">fast</option>
                <option value="ai">ai</option>
                <option value="research">research</option>
              </Select>
            </Field>
          </div>
          {mode === 'ai' && (
            <Field label="Topic" hint="local model">
              <Input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="Summarize VORA's architecture" />
            </Field>
          )}
          {mode === 'research' && (
            <Field label="Source URL">
              <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/article" />
            </Field>
          )}
          <Field label="Content" hint={mode !== 'fast' ? 'optional' : 'required for fast mode'}>
            <Textarea value={content} onChange={(e) => setContent(e.target.value)} rows={8} placeholder="Paste or write the document body…" />
          </Field>
          <Button variant="primary" className="w-full" loading={generating} disabled={!title.trim()} onClick={() => void generate()}>
            Generate
          </Button>
          <p className="text-xxs leading-relaxed text-faint">
            Output directory: <span className="font-mono">{settings?.output_dir ?? 'backend/outputs'}</span>
          </p>
        </div>
      </Card>
    </div>
  )
}
