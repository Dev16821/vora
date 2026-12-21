import { Mic, Play, Volume2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { voiceApi } from '../lib/api'
import type { VoiceStatus } from '../lib/types'
import { useApp } from '../state/AppContext'
import { Badge, Button, Card, Field, StatusDot, Textarea } from '../components/ui'

export default function Voice() {
  const { toast, refreshActivities, settings } = useApp()
  const [status, setStatus] = useState<VoiceStatus | null>(null)
  const [text, setText] = useState('')
  const [speaking, setSpeaking] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [transcript, setTranscript] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    voiceApi
      .status()
      .then((s) => {
        if (alive) setStatus(s)
      })
      .catch(() => {
        if (alive) setStatus(null)
      })
    return () => {
      alive = false
    }
  }, [])

  const speak = async () => {
    if (!text.trim()) return
    setSpeaking(true)
    try {
      const res = await voiceApi.speak(text.trim())
      const ok = res.ok !== false
      toast({
        kind: ok ? 'success' : 'warning',
        title: ok ? 'Speech synthesized' : 'Speech unavailable',
        body: String(res.backend ?? res.error ?? ''),
      })
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: 'TTS failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setSpeaking(false)
    }
  }

  const transcribe = async () => {
    setTranscribing(true)
    setTranscript(null)
    try {
      const res = await voiceApi.transcribe(5)
      setTranscript(res.ok === false ? String(res.error ?? 'Transcription unavailable') : String(res.text ?? ''))
    } catch (err) {
      toast({ kind: 'warning', title: 'Transcription unavailable', body: err instanceof Error ? err.message : '' })
    } finally {
      setTranscribing(false)
    }
  }

  const sttReady = Boolean(status?.stt_available)
  const ttsReady = Boolean(status?.tts_available)
  const micEnabled = Boolean(settings?.voice_enabled)

  return (
    <div className="flex h-full flex-col gap-3 p-5 lg:flex-row">
      <div className="flex w-full flex-col gap-3 lg:w-[400px]">
        <Card className="p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Voice backends</h3>
          <ul className="mt-2 space-y-1.5 text-xs text-muted">
            <li className="flex items-center gap-2">
              <StatusDot tone={sttReady ? 'ok' : 'muted'} />
              STT: <span className="text-ink">{status?.stt_backend ?? 'checking…'}</span>
            </li>
            <li className="flex items-center gap-2">
              <StatusDot tone={ttsReady ? 'ok' : 'muted'} />
              TTS: <span className="text-ink">{status?.tts_backend ?? 'checking…'}</span>
            </li>
            <li className="flex items-center gap-2">
              <StatusDot tone={(status?.mics?.length ?? 0) > 0 ? 'ok' : 'muted'} />
              Microphones: <span className="text-ink">{status?.mics?.length ?? 0}</span>
            </li>
          </ul>
          {status?.mics && status.mics.length > 0 && (
            <div className="mt-2 max-h-24 overflow-y-auto rounded-lg border border-line bg-card2 p-2 font-mono text-xxs text-muted">
              {status.mics.map((m) => (
                <div key={m} className="truncate">
                  {m}
                </div>
              ))}
            </div>
          )}
          <p className="mt-2 text-xxs leading-relaxed text-faint">
            Offline-first: speech never leaves this machine. Push-to-talk: {settings?.voice_push_to_talk ? 'on' : 'off'} · mic:{' '}
            {settings?.voice_mic ?? 'default'} · model: {settings?.voice_model ?? 'default'}
          </p>
        </Card>

        <Card className="p-4">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
            <Mic size={12} /> Push-to-talk transcription
          </h3>
          <p className="mt-1.5 text-xs text-muted">Records 5 seconds from the microphone, then runs offline STT.</p>
          {!micEnabled && <p className="mt-1 text-xxs text-warn">Enable voice features in Settings to use the microphone.</p>}
          <Button
            size="sm"
            variant="outline"
            className="mt-3"
            loading={transcribing}
            disabled={!micEnabled || !sttReady}
            onClick={() => void transcribe()}
          >
            Record & transcribe
          </Button>
          {transcript !== null && (
            <div className="mt-2 rounded-lg border border-line bg-card2 p-2 text-xs">
              <Badge kind="accent">transcript</Badge>
              <div className="mt-1 text-muted">{transcript}</div>
            </div>
          )}
        </Card>
      </div>

      <Card className="flex min-h-0 flex-1 flex-col p-4">
        <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
          <Volume2 size={12} /> Text to speech
        </h3>
        <Field label="Text" hint="max 4000 chars">
          <Textarea value={text} onChange={(e) => setText(e.target.value)} rows={10} placeholder="Type what VORA should say out loud…" />
        </Field>
        <Button
          variant="primary"
          className="mt-3 w-fit"
          icon={<Play size={13} />}
          loading={speaking}
          disabled={!text.trim() || !ttsReady}
          onClick={() => void speak()}
        >
          Speak
        </Button>
      </Card>
    </div>
  )
}
