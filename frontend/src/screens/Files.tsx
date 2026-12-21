import { ExternalLink, FolderPlus, FolderSearch, Pencil, Trash2, Wand2 } from 'lucide-react'
import { useState } from 'react'
import { filesApi } from '../lib/api'
import type { FileResult } from '../lib/types'
import { useApp } from '../state/AppContext'
import { Badge, Button, Card, EmptyState, Field, formatBytes, Input, Modal, Select, Spinner } from '../components/ui'

export default function Files() {
  const { toast, refreshActivities, settings } = useApp()
  const [directory, setDirectory] = useState('.')
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<FileResult[] | null>(null)
  const [searching, setSearching] = useState(false)
  const [plan, setPlan] = useState<Array<Record<string, unknown>> | null>(null)
  const [planId, setPlanId] = useState<string | null>(null)
  const [planDir, setPlanDir] = useState('')
  const [deleteTarget, setDeleteTarget] = useState<FileResult | null>(null)
  const [opTarget, setOpTarget] = useState<FileResult | null>(null)
  const [opKind, setOpKind] = useState<'rename' | 'move' | 'copy'>('rename')
  const [opValue, setOpValue] = useState('')
  const [newFolderOpen, setNewFolderOpen] = useState(false)
  const [newFolder, setNewFolder] = useState('')

  const search = async () => {
    setSearching(true)
    try {
      const res = await filesApi.search({ directory, query, max_results: 200 })
      setResults(res.results as FileResult[])
    } catch (err) {
      toast({ kind: 'error', title: 'File search failed', body: err instanceof Error ? err.message : '' })
    } finally {
      setSearching(false)
    }
  }

  const open = async (f: FileResult) => {
    if (!f.path) return
    try {
      await filesApi.open(f.path)
      toast({ kind: 'success', title: 'Opened', body: f.path })
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: 'Open failed', body: err instanceof Error ? err.message : '' })
    }
  }

  const remove = async (path?: string) => {
    if (!path) return
    try {
      await filesApi.remove(path, true)
      toast({ kind: 'success', title: 'File deleted', body: path })
      setDeleteTarget(null)
      void search()
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: 'Delete failed', body: err instanceof Error ? err.message : '' })
    }
  }

  const requestDelete = (f: FileResult) => {
    if (settings?.confirm_destructive === false) void remove(f.path)
    else setDeleteTarget(f)
  }

  const openAction = (f: FileResult, kind: 'rename' | 'move' | 'copy' = 'rename') => {
    setOpTarget(f)
    setOpKind(kind)
    setOpValue(kind === 'rename' ? String(f.name ?? '') : directory)
  }

  const runAction = async () => {
    if (!opTarget?.path || !opValue.trim()) return
    try {
      if (opKind === 'rename') await filesApi.rename(opTarget.path, opValue.trim())
      else if (opKind === 'move') await filesApi.move(opTarget.path, opValue.trim())
      else await filesApi.copy(opTarget.path, opValue.trim())
      toast({ kind: 'success', title: `File ${opKind}d`, body: opTarget.path })
      setOpTarget(null)
      void search()
      void refreshActivities()
    } catch (err) {
      toast({ kind: 'error', title: `${opKind} failed`, body: err instanceof Error ? err.message : '' })
    }
  }

  const createFolder = async () => {
    if (!newFolder.trim()) return
    try {
      await filesApi.createDir(`${directory.replace(/[\\/]+$/, '')}\\${newFolder.trim()}`)
      toast({ kind: 'success', title: 'Folder created', body: newFolder.trim() })
      setNewFolderOpen(false)
      setNewFolder('')
      void search()
    } catch (err) {
      toast({ kind: 'error', title: 'Create folder failed', body: err instanceof Error ? err.message : '' })
    }
  }

  const previewOrganize = async () => {
    try {
      const res = await filesApi.organize(directory, false)
      const moves = (res.plan ?? res.moves ?? res.changes ?? []) as Array<Record<string, unknown>>
      setPlan(Array.isArray(moves) ? moves : [])
      setPlanId(typeof res.plan_id === 'string' ? res.plan_id : null)
      setPlanDir(directory)
    } catch (err) {
      toast({ kind: 'error', title: 'Organize preview failed', body: err instanceof Error ? err.message : '' })
    }
  }

  const executeOrganize = async () => {
    try {
      const res = await filesApi.organize(planDir, true, true, planId ?? undefined)
      toast({ kind: 'success', title: 'Files organized', body: `${res.moved_count ?? res.moved ?? ''} ${String(res.message ?? '')}`.trim() })
      setPlan(null)
      setPlanId(null)
      void refreshActivities()
      void search()
    } catch (err) {
      toast({ kind: 'error', title: 'Organize failed', body: err instanceof Error ? err.message : '' })
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 p-5">
      <Card className="p-3.5">
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-[180px] flex-1">
            <Field label="Directory">
              <Input value={directory} onChange={(e) => setDirectory(e.target.value)} placeholder="C:\Users\you\Downloads" />
            </Field>
          </div>
          <div className="min-w-[180px] flex-1">
            <Field label="Query" hint="optional">
              <Input value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && void search()} placeholder="invoice, *.pdf…" />
            </Field>
          </div>
          <Button variant="primary" icon={<FolderSearch size={13} />} loading={searching} onClick={() => void search()}>
            Search
          </Button>
          <Button variant="outline" icon={<Wand2 size={13} />} onClick={() => void previewOrganize()}>
            Preview organize
          </Button>
          <Button variant="outline" icon={<FolderPlus size={13} />} onClick={() => setNewFolderOpen(true)}>
            New folder
          </Button>
        </div>
      </Card>

      <Card className="min-h-0 flex-1 overflow-hidden">
        {searching ? (
          <div className="flex h-full items-center justify-center gap-2 text-xs text-muted">
            <Spinner /> Scanning {directory}…
          </div>
        ) : results === null ? (
          <div className="p-6">
            <EmptyState title="Search your files" desc="Results come straight from the file_manager engine. Nothing is mocked." />
          </div>
        ) : (
          <ul className="h-full divide-y divide-line/60 overflow-y-auto">
            {results.map((f, i) => (
              <li key={`${f.path}-${i}`} className="group flex items-center gap-3 px-4 py-2">
                <div className="min-w-0 flex-1">
                  <div className="truncate text-xs font-medium">{f.name ?? f.path}</div>
                  <div className="truncate text-xxs text-faint">{f.path}</div>
                </div>
                {f.is_dir ? <Badge kind="accent">dir</Badge> : <Badge kind="neutral">{f.extension ?? 'file'}</Badge>}
                <span className="text-xxs tabular-nums text-muted">{f.is_dir ? '' : formatBytes(f.size_bytes)}</span>
                <Button size="sm" variant="ghost" icon={<ExternalLink size={12} />} onClick={() => void open(f)}>
                  Open
                </Button>
                <Button size="sm" variant="ghost" icon={<Pencil size={12} />} onClick={() => openAction(f)}>
                  Edit
                </Button>
                <Button size="sm" variant="ghost" className="text-err" icon={<Trash2 size={12} />} onClick={() => requestDelete(f)}>
                  Delete
                </Button>
              </li>
            ))}
            {results.length === 0 && (
              <li className="p-6">
                <EmptyState title="No files matched" desc="Check the directory or broaden the query." />
              </li>
            )}
          </ul>
        )}
      </Card>

      <Modal
        open={plan !== null}
        onClose={() => setPlan(null)}
        title="Organize preview"
        footer={
          <>
            <Button variant="ghost" onClick={() => setPlan(null)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={!plan?.length} onClick={() => void executeOrganize()}>
              Execute {plan?.length ?? 0} move{(plan?.length ?? 0) === 1 ? '' : 's'}
            </Button>
          </>
        }
      >
        <p className="text-xs text-muted">
          Planned moves in <span className="font-mono">{planDir}</span> (nothing has been changed yet):
        </p>
        <ul className="mt-2 max-h-64 overflow-y-auto rounded-lg border border-line bg-card2 p-2 text-xxs font-mono">
          {(plan ?? []).slice(0, 100).map((p, i) => (
            <li key={i} className="truncate py-0.5 text-muted">
              {String(p.src ?? p.source ?? p.from ?? p.name ?? JSON.stringify(p))} → {String(p.dst ?? p.destination ?? p.to ?? p.target_dir ?? '')}
            </li>
          ))}
          {(plan ?? []).length === 0 && <li className="text-faint">No files need organizing.</li>}
        </ul>
      </Modal>

      <Modal
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title="Delete file?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={() => void remove(deleteTarget?.path)}>
              Delete permanently
            </Button>
          </>
        }
      >
        <p className="text-xs leading-relaxed text-muted">
          <span className="font-mono text-ink">{deleteTarget?.path}</span> will be removed through the destructive file action (Recycle Bin first when
          available).
        </p>
      </Modal>

      <Modal
        open={Boolean(opTarget)}
        onClose={() => setOpTarget(null)}
        title={`Edit ${opTarget?.name ?? 'file'}`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpTarget(null)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={!opValue.trim()} onClick={() => void runAction()}>
              Apply
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <Field label="Action">
            <Select
              value={opKind}
              onChange={(e) => {
                const kind = e.target.value as typeof opKind
                setOpKind(kind)
                setOpValue(kind === 'rename' ? String(opTarget?.name ?? '') : directory)
              }}
            >
              <option value="rename">Rename</option>
              <option value="move">Move</option>
              <option value="copy">Copy</option>
            </Select>
          </Field>
          <Field label={opKind === 'rename' ? 'New name' : 'Destination path'}>
            <Input value={opValue} onChange={(e) => setOpValue(e.target.value)} />
          </Field>
          <p className="text-xxs text-faint">Source: <span className="font-mono">{opTarget?.path}</span></p>
        </div>
      </Modal>

      <Modal
        open={newFolderOpen}
        onClose={() => setNewFolderOpen(false)}
        title="New folder"
        footer={
          <>
            <Button variant="ghost" onClick={() => setNewFolderOpen(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={!newFolder.trim()} onClick={() => void createFolder()}>
              Create
            </Button>
          </>
        }
      >
        <Field label="Folder name">
          <Input value={newFolder} onChange={(e) => setNewFolder(e.target.value)} placeholder="invoices" />
        </Field>
        <p className="mt-2 text-xxs text-faint">Created inside <span className="font-mono">{directory}</span>.</p>
      </Modal>
    </div>
  )
}
