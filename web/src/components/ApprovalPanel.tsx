import { useState } from 'react'

import { api, type Proposal } from '../api'
import { Badge, ErrorBox } from './ui'

const ACTOR_KEY = 'incidentlens.actor'
const KIND_LABEL: Record<Proposal['kind'], string> = {
  github_issue: 'GitHub issue',
  postmortem_draft: 'Postmortem draft',
}

/** The human decision. Nothing in a proposal runs until it is approved here; the server
 * re-checks that each kind is on the allowlist and logs every step to the audit table. */
export default function ApprovalPanel({ runId, proposals, onDecided }: {
  runId: string
  proposals: Proposal[]
  onDecided: () => void
}) {
  const [drafts, setDrafts] = useState<Proposal[]>(proposals)
  const [chosen, setChosen] = useState<boolean[]>(proposals.map(() => true))
  const [open, setOpen] = useState<number | null>(null)
  const [actor, setActor] = useState(localStorage.getItem(ACTOR_KEY) ?? '')
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const edited = drafts.some((d, i) => d.title !== proposals[i].title || d.body !== proposals[i].body)
  const nChosen = chosen.filter(Boolean).length

  async function decide(decision: 'approve' | 'reject') {
    setBusy(true)
    setError(null)
    localStorage.setItem(ACTOR_KEY, actor)
    try {
      await api.decide(runId, {
        decision,
        approved: decision === 'approve' ? chosen.flatMap((c, i) => (c ? [i] : [])) : undefined,
        proposals: decision === 'approve' && edited ? drafts : undefined,
        actor: actor.trim() || 'anonymous',
        comment,
      })
      onDecided()
    } catch (e) {
      setError(e)
      setBusy(false)
    }
  }

  const update = (i: number, patch: Partial<Proposal>) =>
    setDrafts((ds) => ds.map((d, k) => (k === i ? { ...d, ...patch } : d)))

  return (
    <div className="space-y-3">
      <p className="text-sm text-amber-950">
        The run is paused and its state is saved in Postgres, so this decision can be made later, even after a
        server restart. Choose which proposed actions may run, edit them if needed, then approve or reject.
      </p>
      <ul className="space-y-2">
        {drafts.map((p, i) => (
          <li key={i} className="rounded-md border border-amber-200 bg-white p-3">
            <div className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={chosen[i]}
                onChange={(e) => setChosen((c) => c.map((v, k) => (k === i ? e.target.checked : v)))}
                aria-label={`Run "${p.title}"`}
                className="size-4 accent-indigo-600"
              />
              <Badge tone="info">{KIND_LABEL[p.kind] ?? p.kind}</Badge>
              <input
                value={p.title}
                maxLength={200}
                onChange={(e) => update(i, { title: e.target.value })}
                className="min-w-0 flex-1 rounded border border-transparent px-1 py-0.5 text-sm font-medium hover:border-slate-200 focus:border-indigo-400 focus:outline-none"
              />
              <button type="button" onClick={() => setOpen(open === i ? null : i)} className="text-xs text-indigo-700 hover:underline">
                {open === i ? 'Hide' : 'View / edit'}
              </button>
            </div>
            {p.rationale && <p className="mt-1 pl-6 text-xs text-slate-500">{p.rationale}</p>}
            {open === i && (
              <textarea
                value={p.body}
                maxLength={4000}
                onChange={(e) => update(i, { body: e.target.value })}
                rows={12}
                className="mt-2 w-full rounded border border-slate-300 p-2 font-mono text-xs focus:border-indigo-500 focus:outline-none"
              />
            )}
          </li>
        ))}
      </ul>
      <div className="grid gap-2 sm:grid-cols-[180px_1fr]">
        <input
          placeholder="Your name"
          value={actor}
          maxLength={100}
          onChange={(e) => setActor(e.target.value)}
          className="rounded border border-slate-300 px-2 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
        />
        <input
          placeholder="Comment (optional)"
          value={comment}
          maxLength={2000}
          onChange={(e) => setComment(e.target.value)}
          className="rounded border border-slate-300 px-2 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
        />
      </div>
      <ErrorBox error={error} />
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={busy || nChosen === 0}
          onClick={() => decide('approve')}
          className="rounded-md bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
        >
          Approve {nChosen === drafts.length ? 'all' : `${nChosen} of ${drafts.length}`}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => decide('reject')}
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          Reject
        </button>
        {edited && <span className="text-xs text-slate-500">Your edits will be sent with the approval.</span>}
      </div>
    </div>
  )
}
