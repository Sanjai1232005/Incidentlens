import { CheckCheck, CircleDot, FileText, PencilLine, ShieldCheck, X } from 'lucide-react'
import { useState } from 'react'

import { api, type Proposal } from '../api'
import { useApiConfig } from '../config'
import { Button, ErrorBox, inputClass } from './ui'

const ACTOR_KEY = 'incidentlens.actor'
const KIND = {
  github_issue: { label: 'GitHub issue', icon: CircleDot },
  postmortem_draft: { label: 'Postmortem draft', icon: FileText },
} as const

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
  const effects = useApiConfig()?.actions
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
    <section className="animate-enter relative overflow-hidden rounded-xl bg-gradient-to-br from-amber-500/[0.12] via-slate-900/80 to-slate-900/80 p-5 ring-1 ring-amber-400/30">
      <div className="pointer-events-none absolute -left-10 -top-10 size-40 rounded-full bg-amber-500/20 blur-3xl" />
      <div className="relative flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="flex items-center gap-2 text-sm font-semibold text-amber-100">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-amber-400 opacity-75" />
              <span className="relative inline-flex size-2 rounded-full bg-amber-400" />
            </span>
            Your decision is needed
          </p>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-400">
            The run is paused and its state is saved in Postgres, so this can wait, even across a server restart. Pick which
            actions may run, edit them if you like, then approve or reject.
          </p>
        </div>
        <p className="flex items-center gap-1.5 text-[11px] text-slate-400">
          <ShieldCheck className="size-3.5 text-emerald-400" /> allowlisted · audit-logged
        </p>
      </div>

      <ul className="relative mt-4 grid gap-3 lg:grid-cols-2">
        {drafts.map((p, i) => {
          const k = KIND[p.kind] ?? { label: p.kind, icon: FileText }
          const Icon = k.icon
          return (
            <li
              key={i}
              className={`rounded-lg p-3 ring-1 transition-colors ${chosen[i] ? 'bg-slate-950/60 ring-indigo-400/30' : 'bg-slate-950/30 ring-white/[0.06] opacity-70'}`}
            >
              <div className="flex items-center gap-2.5">
                <input
                  type="checkbox"
                  checked={chosen[i]}
                  onChange={(e) => setChosen((c) => c.map((v, j) => (j === i ? e.target.checked : v)))}
                  aria-label={`Run "${p.title}"`}
                  className="size-4 accent-indigo-500"
                />
                <span className="grid size-7 place-items-center rounded-md bg-slate-800 text-slate-300">
                  <Icon className="size-4" />
                </span>
                <span className="text-[10px] font-medium uppercase tracking-wider text-slate-500">{k.label}</span>
                <button
                  type="button"
                  onClick={() => setOpen(open === i ? null : i)}
                  className="ml-auto flex items-center gap-1 rounded-md px-2 py-1 text-xs text-indigo-300 hover:bg-indigo-500/10"
                >
                  <PencilLine className="size-3.5" /> {open === i ? 'Done' : 'Edit'}
                </button>
              </div>
              <input
                value={p.title}
                maxLength={200}
                onChange={(e) => update(i, { title: e.target.value })}
                className="mt-2 w-full rounded-md bg-transparent px-1 py-0.5 text-sm font-medium text-slate-100 ring-1 ring-transparent hover:ring-white/10 focus:outline-none focus:ring-indigo-500/60"
              />
              {p.rationale && <p className="mt-1 px-1 text-xs text-slate-500">{p.rationale}</p>}
              {effects?.[p.kind] && (
                <p className="mt-1 px-1 text-xs text-amber-200/80">
                  {effects[p.kind] === 'dry run' ? 'Dry run: recorded in the audit log, nothing is created.' : `${effects[p.kind]}.`}
                </p>
              )}
              {open === i && (
                <textarea
                  value={p.body}
                  maxLength={4000}
                  onChange={(e) => update(i, { body: e.target.value })}
                  rows={12}
                  className={`${inputClass} mt-2 w-full font-mono text-xs leading-relaxed`}
                />
              )}
            </li>
          )
        })}
      </ul>

      <div className="relative mt-4 grid gap-2 sm:grid-cols-[200px_1fr]">
        <input placeholder="Your name" value={actor} maxLength={100} onChange={(e) => setActor(e.target.value)} className={inputClass} />
        <input placeholder="Comment (optional)" value={comment} maxLength={2000} onChange={(e) => setComment(e.target.value)} className={inputClass} />
      </div>
      <div className="relative mt-3"><ErrorBox error={error} /></div>
      <div className="relative mt-3 flex flex-wrap items-center gap-2">
        <Button variant="success" disabled={busy || nChosen === 0} onClick={() => decide('approve')}>
          <CheckCheck className="size-4" /> Approve {nChosen === drafts.length ? 'all' : `${nChosen} of ${drafts.length}`}
        </Button>
        <Button variant="secondary" disabled={busy} onClick={() => decide('reject')}>
          <X className="size-4" /> Reject
        </Button>
        {edited && <span className="text-xs text-slate-400">Your edits are sent with the approval.</span>}
      </div>
    </section>
  )
}
