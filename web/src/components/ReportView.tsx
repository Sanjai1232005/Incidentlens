import { AlertTriangle, CheckCircle2, CircleHelp, Crosshair, ShieldCheck, ShieldX, XCircle } from 'lucide-react'

import type { ClaimCheck, Finding, Hypothesis, Issue, Progress, Report, Verdict } from '../api'
import { Badge, ConfidenceRing, EvidenceChip } from './ui'

type Select = (id: string) => void

const SUPPORT = {
  yes: { tone: 'good', label: 'well supported', icon: CheckCircle2 },
  partly: { tone: 'warn', label: 'partly supported', icon: AlertTriangle },
  no: { tone: 'bad', label: 'not supported', icon: XCircle },
} as const
const SEVERITY_TONE = { high: 'bad', medium: 'warn', low: 'neutral' } as const
// The critic's verdicts are already shown on each card as "evidence support" + its comment.
const CRITIC_CODES = new Set(['UNSUPPORTED_CLAIM', 'PARTLY_SUPPORTED'])

function Citations({ ids, known, onSelect, selected }: {
  ids: string[]
  known: Set<string>
  onSelect: Select
  selected: string | null
}) {
  return (
    <span className="inline-flex flex-wrap gap-1">
      {ids.map((id) => (
        <EvidenceChip key={id} id={id} onClick={onSelect} active={id === selected} invalid={known.size > 0 && !known.has(id)} />
      ))}
    </span>
  )
}

function SupportBadge({ claim }: { claim?: ClaimCheck }) {
  if (!claim) return null
  const s = SUPPORT[claim.supported]
  const Icon = s.icon
  return (
    <Badge tone={s.tone} title="The verifier's LLM critic: does the cited evidence show what is claimed?">
      <Icon className="size-3" /> {s.label}
    </Badge>
  )
}

function Issues({ issues }: { issues: Issue[] }) {
  return (
    <>
      {issues.map((i, k) => (
        <p key={k} className={`mt-1 text-xs ${i.severity === 'error' ? 'text-rose-300' : 'text-amber-300/90'}`}>
          {i.severity}: {i.detail}
        </p>
      ))}
    </>
  )
}

function Lead({ h, known, claim, issues, onSelect, selected }: {
  h: Hypothesis
  known: Set<string>
  claim?: ClaimCheck
  issues: Issue[]
  onSelect: Select
  selected: string | null
}) {
  return (
    <article className="relative overflow-hidden rounded-xl bg-gradient-to-br from-indigo-500/15 via-slate-900/80 to-cyan-500/10 p-5 ring-1 ring-indigo-400/25">
      <div className="pointer-events-none absolute -right-16 -top-16 size-48 rounded-full bg-indigo-500/20 blur-3xl" />
      <div className="relative flex items-start gap-5">
        <ConfidenceRing value={h.confidence} size={84} />
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.16em] text-indigo-300">
            <Crosshair className="size-3.5" /> Most likely root cause
          </p>
          <h3 className="mt-1 font-mono text-2xl font-semibold tracking-tight text-white">{h.component}</h3>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Badge tone="info" className="text-xs">fault: {h.fault_type}</Badge>
            <SupportBadge claim={claim} />
          </div>
        </div>
      </div>
      <p className="relative mt-4 text-sm leading-relaxed text-slate-300">{h.reasoning}</p>
      <div className="relative mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-[11px] text-slate-400">
        <span className="flex items-center gap-1.5">
          Evidence <Citations ids={h.evidence_ids} known={known} onSelect={onSelect} selected={selected} />
        </span>
        {h.counter_evidence_ids.length > 0 && (
          <span className="flex items-center gap-1.5">
            Against <Citations ids={h.counter_evidence_ids} known={known} onSelect={onSelect} selected={selected} />
          </span>
        )}
      </div>
      {claim?.problem && (
        <p className="relative mt-3 rounded-lg bg-amber-500/[0.07] p-3 text-xs leading-relaxed text-amber-200/90 ring-1 ring-amber-500/15">
          <span className="font-semibold">Critic: </span>
          {claim.problem}
        </p>
      )}
      <Issues issues={issues} />
    </article>
  )
}

function Alternative({ h, rank, known, claim, issues, onSelect, selected }: {
  h: Hypothesis
  rank: number
  known: Set<string>
  claim?: ClaimCheck
  issues: Issue[]
  onSelect: Select
  selected: string | null
}) {
  const pct = Math.round(h.confidence * 100)
  return (
    <details className="group rounded-xl bg-slate-900/50 ring-1 ring-white/[0.06] open:bg-slate-900/80">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
        <span className="grid size-6 shrink-0 place-items-center rounded-full bg-slate-800 text-[11px] font-semibold text-slate-300">{rank}</span>
        <span className="font-mono text-sm font-semibold text-slate-100">{h.component}</span>
        <Badge tone="info">{h.fault_type}</Badge>
        <SupportBadge claim={claim} />
        <span className="ml-auto flex items-center gap-2">
          <span className="h-1.5 w-14 overflow-hidden rounded-full bg-slate-800">
            <span className="block h-full rounded-full bg-gradient-to-r from-indigo-400 to-cyan-400" style={{ width: `${pct}%` }} />
          </span>
          <span className="tabular w-8 text-right font-mono text-xs text-slate-400">{pct}%</span>
        </span>
      </summary>
      <div className="border-t border-white/[0.05] px-4 pb-4 pt-3">
        <p className="text-sm leading-relaxed text-slate-300">{h.reasoning}</p>
        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-[11px] text-slate-400">
          <span className="flex items-center gap-1.5">
            Evidence <Citations ids={h.evidence_ids} known={known} onSelect={onSelect} selected={selected} />
          </span>
          {h.counter_evidence_ids.length > 0 && (
            <span className="flex items-center gap-1.5">
              Against <Citations ids={h.counter_evidence_ids} known={known} onSelect={onSelect} selected={selected} />
            </span>
          )}
        </div>
        {claim?.problem && <p className="mt-2 text-xs text-amber-200/80">Critic: {claim.problem}</p>}
        <Issues issues={issues} />
      </div>
    </details>
  )
}

export function Hypotheses({ report, verdict, known, onSelect, selected }: {
  report: Report
  verdict: Verdict | null
  known: Set<string>
  onSelect: Select
  selected: string | null
}) {
  const claims = verdict?.critique?.claims ?? []
  const issues = verdict?.issues ?? []
  const props = (i: number) => ({
    known,
    onSelect,
    selected,
    claim: claims.find((c) => c.hypothesis === i + 1),
    issues: issues.filter((x) => x.hypothesis === i && !CRITIC_CODES.has(x.code)),
  })
  const [lead, ...rest] = report.hypotheses
  return (
    <div className="space-y-3">
      <Lead h={lead} {...props(0)} />
      {rest.length > 0 && (
        <p className="pt-1 text-[11px] font-medium uppercase tracking-[0.12em] text-slate-500">Alternatives considered</p>
      )}
      {rest.map((h, i) => (
        <Alternative key={i} h={h} rank={i + 2} {...props(i + 1)} />
      ))}
      {report.open_questions.length > 0 && (
        <div className="rounded-xl bg-slate-900/50 p-4 ring-1 ring-white/[0.06]">
          <h3 className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-[0.12em] text-slate-500">
            <CircleHelp className="size-3.5" /> Open questions
          </h3>
          <ul className="mt-2 space-y-1.5 text-sm text-slate-300">
            {report.open_questions.map((q, i) => (
              <li key={i} className="flex gap-2">
                <span className="mt-2 size-1 shrink-0 rounded-full bg-slate-500" />
                {q}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

export function VerifierSummary({ verdict, replans }: { verdict: Verdict | null; replans: number | null }) {
  if (!verdict) return <p className="text-sm text-slate-500">Not verified yet.</p>
  const reportLevel = verdict.issues.filter((i) => i.hypothesis === null)
  const c = verdict.critique
  const Icon = verdict.valid ? ShieldCheck : ShieldX
  return (
    <div className="space-y-4 text-sm">
      <div className="grid gap-3 sm:grid-cols-3">
        <div className={`rounded-lg p-3 ring-1 ${verdict.valid ? 'bg-emerald-500/[0.07] ring-emerald-500/20' : 'bg-rose-500/10 ring-rose-500/25'}`}>
          <p className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
            <Icon className={`size-4 ${verdict.valid ? 'text-emerald-400' : 'text-rose-400'}`} /> Code checks
          </p>
          <p className="mt-1 text-xs text-slate-400">{verdict.valid ? 'Citations, services and timestamps valid' : 'Report rejected'}</p>
        </div>
        <div className="rounded-lg bg-slate-950/50 p-3 ring-1 ring-white/[0.06]">
          <p className="text-xs font-semibold text-slate-200">LLM critic</p>
          <p className="mt-1 text-xs text-slate-400">{c ? (c.decision === 'accept' ? 'Accepted the report' : 'Asked for a re-plan') : 'not run'}</p>
        </div>
        <div className="rounded-lg bg-slate-950/50 p-3 ring-1 ring-white/[0.06]">
          <p className="text-xs font-semibold text-slate-200">Re-plans</p>
          <p className="tabular mt-1 font-mono text-xs text-slate-400">{replans ?? 0} of max 2</p>
        </div>
      </div>
      {c?.summary && <p className="leading-relaxed text-slate-300">{c.summary}</p>}
      {c && c.gaps.length > 0 && (
        <div>
          <p className="text-[11px] font-medium uppercase tracking-[0.12em] text-slate-500">Gaps the critic noted</p>
          <ul className="mt-1.5 space-y-1 text-xs text-slate-400">
            {c.gaps.map((g, i) => (
              <li key={i} className="flex gap-2">
                <span className="mt-1.5 size-1 shrink-0 rounded-full bg-slate-500" />
                {g}
              </li>
            ))}
          </ul>
        </div>
      )}
      <Issues issues={reportLevel} />
      <p className="text-[11px] text-slate-500">
        Code checks: every cited ID exists, named services exist, timestamps are not after “now”. The critic then judges
        whether the cited evidence supports each claim, and can send the run back to the planner (at most twice).
      </p>
    </div>
  )
}

const SPECIALISTS = [
  { id: 'metrics', label: 'Metrics', dot: 'bg-sky-400' },
  { id: 'logs', label: 'Logs', dot: 'bg-amber-400' },
  { id: 'traces', label: 'Traces', dot: 'bg-violet-400' },
] as const

export function Findings({ progress, known, onSelect, selected }: {
  progress: Progress
  known: Set<string>
  onSelect: Select
  selected: string | null
}) {
  const findings: Finding[] = progress.findings ?? []
  const tasks = progress.plan?.tasks ?? []
  if (!tasks.length && !findings.length) return <p className="text-sm text-slate-500">No plan yet.</p>
  return (
    <div className="space-y-4">
      {progress.plan?.rationale && (
        <p className="rounded-lg bg-slate-950/50 p-3 text-sm leading-relaxed text-slate-300 ring-1 ring-white/[0.05]">
          <span className="font-semibold text-slate-100">Planner: </span>
          {progress.plan.rationale}
        </p>
      )}
      {SPECIALISTS.filter((s) => tasks.some((t) => t.specialist === s.id) || findings.some((f) => f.specialist === s.id)).map((s) => {
        const task = tasks.find((t) => t.specialist === s.id)
        const mine = findings.filter((f) => f.specialist === s.id)
        return (
          <div key={s.id} className="rounded-xl bg-slate-900/50 p-4 ring-1 ring-white/[0.06]">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
              <span className={`size-2 rounded-full ${s.dot}`} /> {s.label} investigator
              <span className="tabular ml-auto font-mono text-[11px] font-normal text-slate-500">{mine.length} findings</span>
            </h3>
            {task && (
              <p className="mt-1 text-xs leading-relaxed text-slate-500">
                {task.focus}
                {task.suspects.length > 0 && <span className="text-slate-400"> · suspects: {task.suspects.join(', ')}</span>}
              </p>
            )}
            {mine.length === 0 ? (
              <p className="mt-2 text-xs text-slate-500">No findings reported.</p>
            ) : (
              <ul className="mt-3 space-y-2">
                {mine.map((f, i) => (
                  <li key={i} className="flex flex-wrap items-start gap-2 border-t border-white/[0.04] pt-2 text-[13px] first:border-0 first:pt-0">
                    <Badge tone={SEVERITY_TONE[f.severity]}>{f.severity}</Badge>
                    {f.round > 0 && <Badge>round {f.round + 1}</Badge>}
                    <span className="min-w-0 flex-1 leading-relaxed text-slate-300">{f.claim}</span>
                    <Citations ids={f.evidence_ids} known={known} onSelect={onSelect} selected={selected} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        )
      })}
    </div>
  )
}
