import { Bot, Cable, Moon, RefreshCw, Save, Settings as SettingsIcon, Sun, Volume2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { getApiBaseUrl, setApiBaseUrl } from '../lib/api'
import { useApp } from '../state/AppContext'
import { Badge, Button, Card, Field, Input, Select, Spinner, Toggle } from '../components/ui'

export default function Settings() {
  const { settings, models, health, updateSettings, refreshHealth, refreshModels, refreshSettings, theme, setTheme, toast } = useApp()
  const [baseUrl, setBaseUrl] = useState(getApiBaseUrl())
  const [modelUrl, setModelUrl] = useState('')
  const [ctx, setCtx] = useState(2048)
  const [outputDir, setOutputDir] = useState('')
  const [mic, setMic] = useState('')
  const [voiceModel, setVoiceModel] = useState('')

  useEffect(() => {
    if (settings) {
      setModelUrl(settings.local_ai_url)
      setCtx(settings.num_ctx)
      setOutputDir(settings.output_dir)
      setMic(settings.voice_mic)
      setVoiceModel(settings.voice_model)
    }
  }, [settings])

  if (!settings) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-xs text-muted">
        <Spinner /> Loading settings…
      </div>
    )
  }

  const saveConnection = async () => {
    setApiBaseUrl(baseUrl)
    toast({ kind: 'info', title: 'API base URL updated', body: 'Reconnecting…' })
    window.setTimeout(() => window.location.reload(), 400)
  }

  const modelOptions = models?.models ?? []
  const selectedInList = modelOptions.includes(settings.local_ai_model)

  return (
    <div className="h-full overflow-y-auto p-5">
      <div className="mx-auto max-w-3xl space-y-3">
        <Card className="p-4">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
            <Bot size={12} /> Local AI
          </h3>
          <div className="mt-2">
            <Toggle
              checked={settings.local_ai_enabled}
              onChange={(v) => void updateSettings({ local_ai_enabled: v })}
              label="Enable local AI"
              desc="Uses the Ollama server below for chat and planning fallbacks."
            />
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <Field label="Model" hint={models?.available ? `${modelOptions.length} available` : 'Ollama offline'}>
                <Select
                  value={settings.local_ai_model}
                  onChange={(e) => void updateSettings({ local_ai_model: e.target.value })}
                >
                  {!selectedInList && <option value={settings.local_ai_model}>{settings.local_ai_model} (current)</option>}
                  {modelOptions.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Ollama URL">
                <div className="flex gap-1.5">
                  <Input value={modelUrl} onChange={(e) => setModelUrl(e.target.value)} />
                  <Button size="sm" variant="outline" onClick={() => void updateSettings({ local_ai_url: modelUrl })}>
                    Apply
                  </Button>
                </div>
              </Field>
              <Field label="Context window (num_ctx)" hint="512 – 32768">
                <div className="flex gap-1.5">
                  <Input type="number" min={512} max={32768} step={512} value={ctx} onChange={(e) => setCtx(Number(e.target.value))} />
                  <Button size="sm" variant="outline" onClick={() => void updateSettings({ num_ctx: ctx })}>
                    Apply
                  </Button>
                </div>
              </Field>
              <Field label="Available models">
                <div className="flex h-9 items-center gap-1.5 text-xs">
                  {models?.available ? (
                    <>
                      <Badge kind="ok">online</Badge>
                      <span className="truncate text-muted">{modelOptions.join(', ')}</span>
                      <button onClick={() => void refreshModels()} className="text-faint hover:text-ink" aria-label="Refresh models">
                        <RefreshCw size={11} />
                      </button>
                    </>
                  ) : (
                    <Badge kind="err">offline</Badge>
                  )}
                </div>
              </Field>
            </div>
          </div>
        </Card>

        <Card className="p-4">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
            <SettingsIcon size={12} /> Behavior
          </h3>
          <div className="mt-2">
            <Toggle checked={settings.offline_only} onChange={(v) => void updateSettings({ offline_only: v })} label="Offline only" desc="Keep VORA from reaching the network for AI features." />
            <Toggle checked={settings.confirm_destructive} onChange={(v) => void updateSettings({ confirm_destructive: v })} label="Confirm destructive actions" desc="Ask before closing apps or deleting files." />
            <div className="mt-2 grid grid-cols-2 gap-2">
              <Field label="Performance mode">
                <Select value={settings.performance_mode} onChange={(e) => void updateSettings({ performance_mode: e.target.value as typeof settings.performance_mode })}>
                  <option value="efficiency">efficiency</option>
                  <option value="balanced">balanced</option>
                  <option value="enhanced">enhanced</option>
                </Select>
              </Field>
              <Field label="Output directory">
                <Input
                  value={outputDir}
                  onChange={(e) => setOutputDir(e.target.value)}
                  onBlur={() => outputDir !== settings.output_dir && void updateSettings({ output_dir: outputDir })}
                />
              </Field>
            </div>
          </div>
        </Card>

        <Card className="p-4">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
            <Volume2 size={12} /> Voice
          </h3>
          <div className="mt-2">
            <Toggle checked={settings.voice_enabled} onChange={(v) => void updateSettings({ voice_enabled: v })} label="Enable voice features" desc="Microphone capture stays push-to-talk, as implemented by the voice engine." />
            <div className="mt-2 grid grid-cols-2 gap-2">
              <Field label="Microphone">
                <Input value={mic} onChange={(e) => setMic(e.target.value)} onBlur={() => mic !== settings.voice_mic && void updateSettings({ voice_mic: mic })} />
              </Field>
              <Field label="STT model">
                <Input
                  value={voiceModel}
                  onChange={(e) => setVoiceModel(e.target.value)}
                  onBlur={() => voiceModel !== settings.voice_model && void updateSettings({ voice_model: voiceModel })}
                />
              </Field>
            </div>
          </div>
        </Card>

        <Card className="p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Appearance</h3>
          <div className="mt-2 flex items-center justify-between rounded-lg border border-line bg-card2/40 px-3 py-2">
            <span className="text-sm">Theme</span>
            <Button size="sm" variant="outline" icon={theme === 'dark' ? <Sun size={12} /> : <Moon size={12} />} onClick={() => void updateSettings({ theme: theme === 'dark' ? 'light' : 'dark' })}>
              {theme === 'dark' ? 'Light' : 'Dark'}
            </Button>
          </div>
        </Card>

        <Card className="p-4">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
            <Cable size={12} /> Backend connection
          </h3>
          <div className="mt-2 flex flex-wrap items-end gap-2">
            <div className="min-w-[240px] flex-1">
              <Field label="API base URL" hint="default /api via dev proxy">
                <Input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="http://127.0.0.1:8000/api" />
              </Field>
            </div>
            <Button variant="primary" icon={<Save size={13} />} onClick={() => void saveConnection()}>
              Save & reconnect
            </Button>
            <Button variant="ghost" icon={<RefreshCw size={13} />} onClick={() => void refreshSettings()}>
              Reload settings
            </Button>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xxs text-muted">
            <Badge kind={health ? 'ok' : 'err'}>{health ? 'backend reachable' : 'backend unreachable'}</Badge>
            {health && <span>uptime {Math.round(health.uptime_seconds / 3600)}h · {health.active_tasks} active tasks · {health.pending_approvals} approvals</span>}
          </div>
        </Card>
      </div>
    </div>
  )
}
