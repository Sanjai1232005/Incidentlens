import { ArrowLeft, Braces, ExternalLink, FileSearch, History, ScrollText, Workflow } from 'lucide-react'
import { type ReactNode, useMemo, useState } from 'react'
import { Link } from 'react-router'

import type { ActionResult, EvidenceItem, RunStatus } from '../api'
import { fmtCost, fmtTime } from '../format'
import { pipeline } from '../pipeline'
import { fromStored, type TimelineState } from '../timeline'
import EvidencePanel from './EvidencePanel'
import PipelineView from './PipelineView'
import { Findings, Hypotheses, VerifierSummary } from './ReportView'
import TimelineView from './TimelineView'
import { Badge, Card, ErrorBox, Skeleton, Spinner, Stat, StatusBadge, Tabs } from './ui'

type Tab = 'cause' | 'investigators' | 'verifier' | 'audit'

/** Where an action's result can be seen: the created issue or the saved postmortem. */
function ActionLink({ action, postmortemUrl }: { action: ActionResult; postmortemUrl?: string }) {
  const { url, number, error } = action.detail
  if (typeof error === 'string') return <span className="text-xs text-rose-300">{error}</span>
  if (action.status !== 'executed') return null
  let href: string | undefined
  if (typeof url === 'string' && url.startsWith('https://github.com/')) href = url
  else if (action.kind === 'postmortem_draft') href = postmortemUrl
  if (!href) return null
  return (
    <a href={href} target="_blank" rel="noreferrer" className="ml-auto inline-flex shrink-0 items-center gap-1 text-xs text-indigo-300 hover:underline">
      {action.kind === 'github_issue' ? `Issue #${String(number)}` : 'Open draft'} <ExternalLink className="size-3" />
    </a>
  )
}

/** One investigation, live or recorded: the caller supplies the state and the approval step. */
export default function InvestigationView({
  run, timeline, live, error, back, subtitle, loadEvidence, postmortemUrl, banner, approval,
}: {
  run: RunStatus
  timeline: TimelineState
  live: boolean
  error?: unknown
  back: { to: string; label: string }
  subtitle: string
  loadEvidence: (id: string) => Promise<EvidenceItem>
  postmortemUrl?: string
  banner?: ReactNode
  approval?: ReactNode
}) {
  const [selected, setSelected] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('cause')

  const known = useMemo(() => new Set(run.evidence.map((e) => e.id)), [run])
  // Live history is kept in server memory only; after a restart, rebuild it from Postgres.
  const entries = timeline.snapshot ? fromStored(run) : timeline.entries
  const stages = useMemo(
    () =>
      run
        ? pipeline({
            nodes: timeline.nodes,
            status: run.status,
            hasReport: !!run.report,
            hasPlan: !!run.progress.plan,
            evidenceIds: run.evidence.map((e) => e.id),
            planned: run.progress.plan?.tasks.map((t) => t.specialist) ?? [],
            approvals: run.approvals.map((a) => a.event),
          })
        : [],
    [run, timeline.nodes],
  )

  const actions = run.progress.actions ?? []
  const findings = run.progress.findings?.length ?? 0
  return (
    <div className="space-y-5">
      <div className="animate-enter flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link to={back.to} className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-300">
            <ArrowLeft className="size-3.5" /> {back.label}
          </Link>
          <h1 className="mt-1 flex flex-wrap items-center gap-3 text-2xl font-semibold tracking-tight text-white">
            <span className="font-mono">{run.incident_id}</span>
            <StatusBadge status={run.status} />
          </h1>
          <p className="mt-1 font-mono text-[11px] text-slate-500">
            {run.run_id} · {subtitle}
            {run.stop_reason && ` · ${run.stop_reason}`}
          </p>
        </div>
        <div className="flex gap-6 rounded-xl bg-slate-900/60 px-5 py-3 ring-1 ring-white/[0.06]" title="Recorded when the run pauses or ends">
          <Stat label="Cost" value={fmtCost(run.cost_usd)} hint="cache hits cost $0" />
          <Stat label="Tokens" value={run.tokens ? run.tokens.toLocaleString() : '–'} />
          <Stat label="LLM calls" value={run.llm_calls ?? '–'} />
          <Stat label="Tool calls" value={`${run.tool_calls ?? '–'} / 12`} hint="per-run cap: 12 tool calls" />
        </div>
      </div>

      {banner}

      <Card title="Agent workflow" icon={Workflow}>
        <PipelineView stages={stages} />
      </Card>

      <ErrorBox error={error} />

      {approval}

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="lg:col-span-3">
          <Card
            title="Timeline"
            icon={History}
            actions={
              timeline.snapshot ? (
                <Badge title="The server restarted since this run; events are rebuilt from the database">stored</Badge>
              ) : live ? (
                <Badge tone="info">
                  <span className="size-1.5 animate-pulse rounded-full bg-sky-400" /> {banner ? 'playing' : 'live'}
                </Badge>
              ) : null
            }
          >
            <TimelineView entries={entries} live={live} onEvidence={setSelected} selected={selected} />
          </Card>
        </div>

        <div className="space-y-4 lg:col-span-5">
          <Tabs<Tab>
            value={tab}
            onChange={setTab}
            tabs={[
              { id: 'cause', label: 'Root cause', count: run.report?.hypotheses.length },
              { id: 'investigators', label: 'Investigators', count: findings },
              { id: 'verifier', label: 'Verifier' },
              { id: 'audit', label: 'Actions & audit', count: run.approvals.length },
            ]}
          />
          <div key={tab} className="animate-enter">
            {tab === 'cause' &&
              (run.report ? (
                <Hypotheses report={run.report} verdict={run.verdict} known={known} onSelect={setSelected} selected={selected} />
              ) : run.status === 'failed' ? (
                <Card><p className="text-sm text-rose-300">No valid report was produced{run.stop_reason ? ` (${run.stop_reason})` : ''}.</p></Card>
              ) : (
                <Card>
                  <Spinner label="Agents are investigating…" />
                  <div className="mt-4 space-y-2">
                    <Skeleton className="h-32" />
                    <Skeleton className="h-12" />
                    <Skeleton className="h-12" />
                  </div>
                </Card>
              ))}
            {tab === 'investigators' && (
              <Findings progress={run.progress} known={known} onSelect={setSelected} selected={selected} />
            )}
            {tab === 'verifier' && (
              <Card><VerifierSummary verdict={run.verdict} replans={run.progress.replans} /></Card>
            )}
            {tab === 'audit' && (
              <Card title="Audit log" icon={ScrollText}>
                {actions.length > 0 && (
                  <ul className="mb-4 space-y-2">
                    {actions.map((a, i) => (
                      <li key={i} className="flex items-center gap-2 rounded-lg bg-slate-950/50 px-3 py-2 text-sm ring-1 ring-white/[0.05]">
                        <Badge tone={a.status === 'failed' || a.status === 'refused' ? 'bad' : 'good'}>{a.status.replace('_', ' ')}</Badge>
                        <span className="min-w-0 text-slate-200">{a.title}</span>
                        <ActionLink action={a} postmortemUrl={postmortemUrl} />
                      </li>
                    ))}
                  </ul>
                )}
                {run.approvals.length === 0 ? (
                  <p className="text-sm text-slate-500">No approval activity. Evaluation runs skip the approval step.</p>
                ) : (
                  <ol className="space-y-2">
                    {run.approvals.map((a, i) => (
                      <li key={i} className="flex items-start gap-3 text-xs">
                        <span className="tabular w-16 shrink-0 pt-0.5 font-mono text-slate-500">{fmtTime(a.at).slice(11, 19)}</span>
                        <span className="min-w-0">
                          <span className="font-semibold capitalize text-slate-200">{a.event}</span>
                          <span className="text-slate-500"> · {a.actor}</span>
                          {typeof a.detail.comment === 'string' && a.detail.comment && (
                            <span className="block text-slate-400">“{a.detail.comment}”</span>
                          )}
                          {typeof a.detail.title === 'string' && <span className="block text-slate-400">{a.detail.title}</span>}
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
              </Card>
            )}
          </div>
        </div>

        <div className="lg:col-span-4">
          <div className={`lg:sticky ${banner ? 'lg:top-24' : 'lg:top-6'}`}>
            <Card
              title="Evidence"
              icon={Braces}
              actions={<span className="tabular font-mono text-[11px] text-slate-500">{run.evidence.length} stored</span>}
            >
              <EvidencePanel key={run.run_id} load={loadEvidence} refs={run.evidence} selected={selected} onSelect={setSelected} />
            </Card>
            <p className="mt-2 flex items-center gap-1.5 px-1 text-[11px] text-slate-500">
              <FileSearch className="size-3.5" /> Every claim must cite one of these IDs; the verifier checks that they exist.
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}
