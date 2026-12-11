import type { ClaimCheck, Finding, Hypothesis, Issue, Progress, Report, Verdict } from '../api'
import { Badge, EvidenceChip } from './ui'

type Select = (id: string) => void

const SUPPORT_TONE = { yes: 'good', partly: 'warn', no: 'bad' } as const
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

function HypothesisCard({ h, rank, known, claim, issues, onSelect, selected }: {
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
    <article className={`rounded-lg border p-4 ${rank === 1 ? 'border-indigo-300 bg-indigo-50/40' : 'border-slate-200 bg-white'}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="grid size-6 place-items-center rounded-full bg-slate-900 text-xs font-bold text-white">{rank}</span>
        <h3 className="font-mono text-base font-semibold">{h.component}</h3>
        <Badge tone="info">{h.fault_type}</Badge>
        {claim && (
          <Badge tone={SUPPORT_TONE[claim.supported]} title={claim.problem || 'Verifier critique'}>
            evidence support: {claim.supported}
          </Badge>
        )}
        <div className="ml-auto flex items-center gap-2" title={`confidence ${h.confidence.toFixed(2)}`}>
          <div className="h-1.5 w-24 overflow-hidden rounded-full bg-slate-200">
            <div className="h-full rounded-full bg-indigo-600" style={{ width: `${pct}%` }} />
          </div>
          <span className="w-9 text-right font-mono text-xs text-slate-600">{pct}%</span>
        </div>
      </div>
      <p className="mt-2 text-sm leading-relaxed text-slate-700">{h.reasoning}</p>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-slate-500">
        <span className="flex items-center gap-1.5">
          Evidence <Citations ids={h.evidence_ids} known={known} onSelect={onSelect} selected={selected} />
        </span>
        {h.counter_evidence_ids.length > 0 && (
          <span className="flex items-center gap-1.5">
            Against <Citations ids={h.counter_evidence_ids} known={known} onSelect={onSelect} selected={selected} />
          </span>
        )}
      </div>
      {claim?.problem && <p className="mt-2 text-xs text-amber-800">Critic: {claim.problem}</p>}
      {issues.map((i, k) => (
        <p key={k} className={`mt-1 text-xs ${i.severity === 'error' ? 'text-rose-700' : 'text-amber-800'}`}>
          {i.severity}: {i.detail}
        </p>
      ))}
    </article>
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
  return (
    <div className="space-y-3">
      {report.hypotheses.map((h, i) => (
        <HypothesisCard
          key={i}
          h={h}
          rank={i + 1}
          known={known}
          claim={claims.find((c) => c.hypothesis === i + 1)}
          issues={issues.filter((x) => x.hypothesis === i && !CRITIC_CODES.has(x.code))}
          onSelect={onSelect}
          selected={selected}
        />
      ))}
      {report.open_questions.length > 0 && (
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Open questions</h3>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
            {report.open_questions.map((q, i) => <li key={i}>{q}</li>)}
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
  return (
    <div className="space-y-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={verdict.valid ? 'good' : 'bad'}>{verdict.valid ? 'Citations valid' : 'Report rejected'}</Badge>
        {c && <Badge tone={c.decision === 'accept' ? 'good' : 'warn'}>critic: {c.decision}</Badge>}
        <Badge>re-plans: {replans ?? 0}</Badge>
      </div>
      <p className="text-xs text-slate-500">
        Code checks: every cited ID exists, named services exist, timestamps are not after "now". Then an LLM
        critic judges whether the cited evidence supports each claim.
      </p>
      {c?.summary && <p className="text-slate-700">{c.summary}</p>}
      {c && c.gaps.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-slate-600">
          {c.gaps.map((g, i) => <li key={i}>{g}</li>)}
        </ul>
      )}
      {reportLevel.map((i, k) => (
        <p key={k} className={`text-xs ${i.severity === 'error' ? 'text-rose-700' : 'text-amber-800'}`}>
          {i.severity}: {i.detail}
        </p>
      ))}
    </div>
  )
}

const SPECIALISTS = ['metrics', 'logs', 'traces'] as const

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
      {progress.plan?.rationale && <p className="text-sm text-slate-600">Planner: {progress.plan.rationale}</p>}
      {SPECIALISTS.filter((s) => tasks.some((t) => t.specialist === s) || findings.some((f) => f.specialist === s)).map((s) => {
        const task = tasks.find((t) => t.specialist === s)
        const mine = findings.filter((f) => f.specialist === s)
        return (
          <div key={s}>
            <h3 className="text-sm font-semibold capitalize text-slate-800">{s} investigator</h3>
            {task && <p className="text-xs text-slate-500">Focus: {task.focus}{task.suspects.length > 0 && ` · suspects: ${task.suspects.join(', ')}`}</p>}
            {mine.length === 0 ? (
              <p className="mt-1 text-xs text-slate-400">No findings reported.</p>
            ) : (
              <ul className="mt-1.5 space-y-1.5">
                {mine.map((f, i) => (
                  <li key={i} className="flex flex-wrap items-start gap-2 text-sm">
                    <Badge tone={SEVERITY_TONE[f.severity]}>{f.severity}</Badge>
                    {f.round > 0 && <Badge>round {f.round + 1}</Badge>}
                    <span className="min-w-0 flex-1 text-slate-700">{f.claim}</span>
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
