import { ArrowLeft, Braces, FileSearch, History, ScrollText, Workflow } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'

import ApprovalPanel from '../components/ApprovalPanel'
import EvidencePanel from '../components/EvidencePanel'
import PipelineView from '../components/PipelineView'
import { Findings, Hypotheses, VerifierSummary } from '../components/ReportView'
import TimelineView from '../components/TimelineView'
import { Badge, Card, ErrorBox, Skeleton, Spinner, Stat, StatusBadge, Tabs } from '../components/ui'
import { fmtCost, fmtTime } from '../format'
import { pipeline } from '../pipeline'
import { fromStored } from '../timeline'
import { useInvestigation } from '../useInvestigation'

type Tab = 'cause' | 'investigators' | 'verifier' | 'audit'

export default function Investigation() {
  const { runId = '' } = useParams()
  const { run, timeline, error, refresh, streamOpen } = useInvestigation(runId)
  const [selected, setSelected] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('cause')

  const known = useMemo(() => new Set(run?.evidence.map((e) => e.id) ?? []), [run])
  // Live history is kept in server memory only; after a restart, rebuild it from Postgres.
  const entries = timeline.snapshot && run ? fromStored(run) : timeline.entries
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

  if (!run) {
    return (
      <div className="space-y-4">
        <ErrorBox error={error} />
        {!error && (
          <>
            <Skeleton className="h-20" />
            <Skeleton className="h-28" />
            <div className="grid gap-4 lg:grid-cols-12">
              <Skeleton className="h-96 lg:col-span-3" />
              <Skeleton className="h-96 lg:col-span-5" />
              <Skeleton className="h-96 lg:col-span-4" />
            </div>
          </>
        )}
      </div>
    )
  }

  const actions = run.progress.actions ?? []
  const findings = run.progress.findings?.length ?? 0
  return (
    <div className="space-y-5">
      <div className="animate-enter flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link to="/investigations" className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-300">
            <ArrowLeft className="size-3.5" /> All investigations
          </Link>
          <h1 className="mt-1 flex flex-wrap items-center gap-3 text-2xl font-semibold tracking-tight text-white">
            <span className="font-mono">{run.incident_id}</span>
            <StatusBadge status={run.status} />
          </h1>
          <p className="mt-1 font-mono text-[11px] text-slate-500">
            {run.run_id} · started {fmtTime(run.started_at)}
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

      <Card title="Agent workflow" icon={Workflow}>
        <PipelineView stages={stages} />
      </Card>

      <ErrorBox error={error} />

      {run.status === 'awaiting_approval' && run.pending_approval && (
        <ApprovalPanel runId={run.run_id} proposals={run.pending_approval.proposals} onDecided={refresh} />
      )}

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="lg:col-span-3">
          <Card
            title="Timeline"
            icon={History}
            actions={
              timeline.snapshot ? (
                <Badge title="The server restarted since this run; events are rebuilt from the database">stored</Badge>
              ) : streamOpen && !timeline.done ? (
                <Badge tone="info">
                  <span className="size-1.5 animate-pulse rounded-full bg-sky-400" /> live
                </Badge>
              ) : null
            }
          >
            <TimelineView entries={entries} live={streamOpen && !timeline.done} onEvidence={setSelected} selected={selected} />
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
                        <span className="text-slate-200">{a.title}</span>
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
          <div className="lg:sticky lg:top-6">
            <Card
              title="Evidence"
              icon={Braces}
              actions={<span className="tabular font-mono text-[11px] text-slate-500">{run.evidence.length} stored</span>}
            >
              <EvidencePanel runId={run.run_id} refs={run.evidence} selected={selected} onSelect={setSelected} />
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
