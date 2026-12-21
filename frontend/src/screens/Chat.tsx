import { Bot, Check, ChevronRight, Loader2, MessageSquarePlus, Send, ShieldAlert, Square, Trash2, User, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { chatApi, conversationsApi, tasksApi } from '../lib/api'
import type { ChatResponse, MessageRecord, TaskStatus } from '../lib/types'
import { useApp } from '../state/AppContext'
import { Badge, Button, EmptyState, IconButton, timeAgo } from '../components/ui'

interface UIMessage {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  meta?: string
  pending?: boolean
}

const SUGGESTIONS = [
  'Open Notepad',
  'Which applications are currently running?',
  'Search my files for invoices',
  'What can you do?',
]

export default function Chat() {
  const {
    conversations,
    refreshConversations,
    refreshActivities,
    refreshTasks,
    pendingApprovals,
    toast,
    settings,
    models,
    upsertTask,
  } = useApp()

  const [convId, setConvId] = useState<string | null>(null)
  const [convTitle, setConvTitle] = useState('New conversation')
  const [messages, setMessages] = useState<UIMessage[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [phase, setPhase] = useState('')
  const [task, setTask] = useState<TaskStatus | null>(null)
  const [loadingConv, setLoadingConv] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, sending])

  const loadConversation = useCallback(async (id: string) => {
    setLoadingConv(true)
    try {
      const res = await conversationsApi.messages(id)
      setConvId(id)
      setConvTitle(res.conversation.title)
      setMessages(
        res.messages.map((m: MessageRecord) => ({
          id: m.id,
          role: m.role as UIMessage['role'],
          content: m.content,
          meta: [m.intent, m.created_at ? timeAgo(m.created_at) : ''].filter(Boolean).join(' · '),
        })),
      )
      setTask(null)
    } catch (err) {
      toast({ kind: 'error', title: 'Could not load conversation', body: err instanceof Error ? err.message : '' })
    } finally {
      setLoadingConv(false)
    }
  }, [toast])

  const newConversation = () => {
    setConvId(null)
    setConvTitle('New conversation')
    setMessages([])
    setTask(null)
    inputRef.current?.focus()
  }

  const deleteConversation = async (id: string) => {
    try {
      await conversationsApi.remove(id)
      if (convId === id) newConversation()
      await refreshConversations()
      toast({ kind: 'success', title: 'Conversation deleted' })
    } catch (err) {
      toast({ kind: 'error', title: 'Delete failed', body: err instanceof Error ? err.message : '' })
    }
  }

  const send = async () => {
    const text = input.trim()
    if (!text || sending) return
    setInput('')
    setSending(true)
    setPhase('Understanding your request…')
    const userMsg: UIMessage = { id: `local-u-${Date.now()}`, role: 'user', content: text }
    const pendingMsg: UIMessage = { id: `local-a-${Date.now()}`, role: 'assistant', content: '', pending: true }
    setMessages((m) => [...m, userMsg, pendingMsg])
    try {
      setPhase('Routing intent…')
      let final: ChatResponse | null = null
      let acc = ''
      for await (const ev of chatApi.stream({
        message: text,
        conversation_id: convId,
        execute: true,
        use_ai_fallback: true,
      })) {
        if (ev.event === 'intent') {
          setPhase(`Intent: ${ev.data.intent} · ${Math.round(Number(ev.data.confidence ?? 0) * 100)}%`)
        } else if (ev.event === 'status') {
          setPhase(
            ev.data.stage === 'generating'
              ? `Generating with ${ev.data.model}…`
              : ev.data.stage === 'executing'
                ? `Executing ${ev.data.steps} step(s)…`
                : String(ev.data.stage ?? 'Working…'),
          )
        } else if (ev.event === 'token') {
          acc += String(ev.data.text ?? '')
          setMessages((m) => m.map((msg) => (msg.id === pendingMsg.id ? { ...msg, content: acc } : msg)))
        } else if (ev.event === 'task') {
          const t = ev.data as TaskStatus
          setTask(t)
          upsertTask(t)
        } else if (ev.event === 'done') {
          final = ev.data as ChatResponse
        }
      }
      if (!final) throw new Error('The stream ended without a final response.')
      const res = final
      setConvId(res.conversation_id)
      setConvTitle((t) => (convId ? t : text.slice(0, 48)))
      setMessages((m) =>
        m.map((msg) =>
          msg.id === pendingMsg.id
            ? {
                ...msg,
                pending: false,
                content: res.reply,
                meta: `${res.source} · ${res.intent} · ${Math.round(res.confidence * 100)}%`,
              }
            : msg,
        ),
      )
      if (res.task) {
        setTask(res.task)
        upsertTask(res.task)
      }
      void refreshConversations()
      void refreshActivities()
      void refreshTasks()
    } catch (err) {
      setMessages((m) =>
        m.map((msg) =>
          msg.id === pendingMsg.id
            ? { ...msg, pending: false, content: `Request failed: ${err instanceof Error ? err.message : 'unknown error'}` }
            : msg,
        ),
      )
      toast({ kind: 'error', title: 'Chat request failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setSending(false)
      setPhase('')
    }
  }

  const resolveApproval = async (approved: boolean) => {
    if (!task) return
    try {
      const updated = await tasksApi.approve(task.task_id, approved)
      setTask(updated)
      upsertTask(updated)
      setMessages((m) => [
        ...m,
        {
          id: `sys-${Date.now()}`,
          role: 'system',
          content: approved ? `Approved: ${updated.title}. ${updated.error ?? ''}` : `Declined: ${updated.title}.`,
        },
      ])
      void refreshTasks()
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: 'Approval failed', body: err instanceof Error ? err.message : '' })
    }
  }

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      void send()
    }
  }

  const cancelTask = async () => {
    if (!task) return
    try {
      const updated = await tasksApi.cancel(task.task_id)
      setTask(updated)
      upsertTask(updated)
      setMessages((m) => [
        ...m,
        { id: `sys-${Date.now()}`, role: 'system', content: `Cancelled: ${updated.title}.` },
      ])
      void refreshTasks()
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: 'Cancel failed', body: err instanceof Error ? err.message : '' })
    }
  }

  return (
    <div className="flex h-full min-h-0">
      {/* conversation rail */}
      <aside className="hidden w-[264px] shrink-0 flex-col border-r border-line bg-surface/50 md:flex">
        <div className="flex h-12 items-center justify-between border-b border-line px-3">
          <span className="text-xs font-semibold uppercase tracking-wider text-faint">Conversations</span>
          <IconButton tip="New conversation" onClick={newConversation} disabled={sending}>
            <MessageSquarePlus size={15} />
          </IconButton>
        </div>
        <ul className="min-h-0 flex-1 space-y-0.5 overflow-y-auto p-2">
          {conversations.length === 0 && <li className="px-2 py-6 text-center text-xxs text-faint">No conversations yet</li>}
          {conversations.map((c) => (
            <li key={c.id} className="group relative">
              <button
                onClick={() => void loadConversation(c.id)}
                className={`w-full rounded-lg px-2.5 py-2 pr-7 text-left transition-colors ${
                  convId === c.id ? 'bg-accent/12 ring-1 ring-inset ring-accent/25' : 'hover:bg-card2/70'
                }`}
              >
                <div className="truncate text-xs font-medium text-ink">{c.title || 'Untitled'}</div>
                <div className="mt-0.5 truncate text-xxs text-faint">{timeAgo(c.updated_at)}</div>
              </button>
              <button
                onClick={() => void deleteConversation(c.id)}
                className="absolute right-1.5 top-1/2 hidden -translate-y-1/2 text-faint hover:text-err group-hover:block"
                aria-label={`Delete ${c.title}`}
              >
                <Trash2 size={12} />
              </button>
            </li>
          ))}
        </ul>
        {pendingApprovals.length > 0 && (
          <div className="border-t border-line p-2.5">
            <div className="mb-1 flex items-center gap-1 text-xxs font-semibold text-warn">
              <ShieldAlert size={11} /> Pending approvals
            </div>
            {pendingApprovals.slice(0, 3).map((t) => (
              <button
                key={t.task_id}
                onClick={() => setTask(t)}
                className="mb-0.5 flex w-full items-center gap-1 rounded-md px-1.5 py-1 text-left text-xxs text-muted hover:bg-card2"
              >
                <ChevronRight size={10} /> <span className="truncate">{t.title}</span>
              </button>
            ))}
          </div>
        )}
      </aside>

      {/* main column */}
      <section className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
          <span className="truncate text-xs font-medium text-muted">{convTitle}</span>
          {loadingConv && <Loader2 size={12} className="animate-spin text-faint" />}
          <div className="ml-auto flex items-center gap-1.5">
            <Badge kind={models?.available ? 'ok' : 'neutral'}>
              <Bot size={10} /> {models?.selected ?? settings?.local_ai_model ?? 'local'}
            </Badge>
            <Badge kind="neutral">{settings?.num_ctx ?? 2048} ctx</Badge>
          </div>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-5">
          {messages.length === 0 ? (
            <div className="mx-auto mt-10 max-w-xl">
              <EmptyState
                icon={<Bot size={22} />}
                title="Talk to VORA"
                desc="Ask naturally. VORA understands intent, then routes to the Python action layer, the task orchestrator, or the local model."
              />
              <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    onClick={() => setInput(s)}
                    className="rounded-lg border border-line bg-card px-3 py-2 text-left text-xs text-muted transition-colors hover:border-accent/40 hover:text-ink"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <ol className="mx-auto flex max-w-3xl flex-col gap-4">
              {messages.map((m) =>
                m.role === 'system' ? (
                  <li key={m.id} className="self-center rounded-full border border-line bg-card2 px-3 py-1 text-xxs text-muted">
                    {m.content}
                  </li>
                ) : (
                  <li key={m.id} className={`flex gap-2.5 ${m.role === 'user' ? 'justify-end' : ''}`}>
                    {m.role === 'assistant' && (
                      <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-accent/15 text-accent ring-1 ring-accent/25">
                        <Bot size={13} />
                      </span>
                    )}
                    <div className={`max-w-[85%] ${m.role === 'user' ? 'order-1' : ''}`}>
                      <div
                        className={`whitespace-pre-wrap rounded-xl px-3.5 py-2.5 text-[13px] leading-relaxed ${
                          m.role === 'user'
                            ? 'rounded-tr-sm bg-accent/15 ring-1 ring-inset ring-accent/25'
                            : 'rounded-tl-sm border border-line bg-card'
                        }`}
                      >
                        {m.pending ? (
                          m.content ? (
                            <span className="stream-caret whitespace-pre-wrap">{m.content}</span>
                          ) : (
                            <span className="flex items-center gap-2 text-muted">
                              <Loader2 size={12} className="animate-spin" /> {phase || 'Working…'}
                            </span>
                          )
                        ) : (
                          m.content
                        )}
                      </div>
                      {m.meta && <div className="mt-1 text-xxs text-faint">{m.meta}</div>}
                    </div>
                    {m.role === 'user' && (
                      <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-card2 text-muted ring-1 ring-line">
                        <User size={13} />
                      </span>
                    )}
                  </li>
                ),
              )}
            </ol>
          )}
          <div ref={endRef} />
        </div>

        {/* task / approval panel */}
        {task && ['awaiting_approval', 'running', 'queued'].includes(task.status) && (
          <div className="mx-4 mb-2 rounded-card border border-warn/40 bg-warn/8 p-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-warn">
              <ShieldAlert size={13} /> {task.title} <Badge kind="warn">{task.status}</Badge>
            </div>
            {task.pending_approval && (
              <div className="mt-1.5 text-xs text-muted">
                {task.pending_approval.description} <span className="text-faint">({task.pending_approval.action_id})</span>
              </div>
            )}
            <div className="mt-2 flex gap-2">
              {task.pending_approval && (
                <>
                  <Button size="sm" variant="primary" icon={<Check size={12} />} onClick={() => void resolveApproval(true)}>
                    Approve
                  </Button>
                  <Button size="sm" variant="outline" icon={<X size={12} />} onClick={() => void resolveApproval(false)}>
                    Decline
                  </Button>
                </>
              )}
              <Button size="sm" variant="ghost" icon={<Square size={11} />} onClick={() => void cancelTask()}>
                Cancel task
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setTask(null)}>
                Dismiss
              </Button>
            </div>
          </div>
        )}

        {/* composer */}
        <div className="shrink-0 border-t border-line p-3">
          <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-xl border border-line bg-card px-3 py-2 focus-within:border-accent/50">
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              rows={Math.min(5, Math.max(1, input.split('\n').length))}
              placeholder="Ask VORA anything, or tell it what to do…"
              className="max-h-40 min-h-[24px] w-full resize-none bg-transparent text-[13px] leading-relaxed outline-none placeholder:text-faint"
              aria-label="Message VORA"
            />
            <Button
              size="sm"
              variant="primary"
              onClick={() => void send()}
              disabled={!input.trim() || sending}
              loading={sending}
              icon={<Send size={12} />}
              aria-label="Send message"
            >
              Send
            </Button>
          </div>
          <div className="mx-auto mt-1.5 flex max-w-3xl items-center justify-between px-1 text-xxs text-faint">
            <span>Enter to send · Shift+Enter for a new line</span>
            <span>{sending ? phase : 'VORA routes intent → action → verification'}</span>
          </div>
        </div>
      </section>
    </div>
  )
}
