import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'

import ApprovalPanel from '../components/ApprovalPanel'
import EvidencePanel from '../components/EvidencePanel'
import { Findings, Hypotheses, VerifierSummary } from '../components/ReportView'
import TimelineView from '../components/TimelineView'
import { Badge, Card, ErrorBox, Spinner, Stat, StatusBadge } from '../components/ui'
import { fmtCost, fmtTime } from '../format'
import { fromStored } from '../timeline'
import { useInvestigation } from '../useInvestigation'

export default function Investigation() {
  const { runId = '' } = useParams()
  const { run, timeline, error, refresh, streamOpen } = useInvestigation(runId)
  const [selected, setSelected] = useState<string | null>(null)

  const known = useMemo(() => new Set(run?.evidence.map((e) => e.id) ?? []), [run])
  // Live history is kept in server memory only; after a restart, rebuild it from Postgres.
  const entries = timeline.snapshot && run ? fromStored(run) : timeline.entries
  const select = (id: string) => setSelected(id)

  if (!run) {
    return (
      <div className="space-y-3">
        <ErrorBox error={error} />
        {!error && <Spinner label="Loading investigation…" />}
      </div>
    )
  }

  const actions = run.progress.actions ?? []
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs text-slate-500">
            <Link to="/investigations" className="hover:underline">Investigations</Link> /
          </p>
          <h1 className="flex flex-wrap items-center gap-3 text-xl font-semibold tracking-tight">
            <span className="font-mono">{run.incident_id}</span>
            <StatusBadge status={run.status} />
          </h1>
          <p className="mt-0.5 font-mono text-xs text-slate-500">
            {run.run_id} · started {fmtTime(run.started_at)}
            {run.stop_reason && ` · stop reason: ${run.stop_reason}`}
          </p>
        </div>
        <div className="flex gap-6 rounded-lg border border-slate-200 bg-white px-4 py-2 shadow-sm" title="Recorded when the run pauses or ends">
          <Stat label="Cost" value={fmtCost(run.cost_usd)} />
          <Stat label="Tokens" value={run.tokens?.toLocaleString() ?? '–'} />
          <Stat label="LLM calls" value={run.llm_calls ?? '–'} />
          <Stat label="Tool calls" value={run.tool_calls ?? '–'} />
        </div>
      </div>
      <ErrorBox error={error} />

      {run.status === 'awaiting_approval' && run.pending_approval && (
        <Card title="Approval required" className="border-amber-300 bg-amber-50/60">
          <ApprovalPanel runId={run.run_id} proposals={run.pending_approval.proposals} onDecided={refresh} />
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-12">
        <div className="lg:col-span-3">
          <Card
            title="Timeline"
            actions={
              timeline.snapshot ? (
                <Badge title="The server restarted since this run; events are rebuilt from the database">stored</Badge>
              ) : streamOpen ? (
                <Badge tone="info">live</Badge>
              ) : null
            }
          >
            <TimelineView entries={entries} live={streamOpen && !timeline.done} onEvidence={select} selected={selected} />
          </Card>
        </div>

        <div className="space-y-4 lg:col-span-5">
          <Card title="Root-cause hypotheses">
            {run.report ? (
              <Hypotheses report={run.report} verdict={run.verdict} known={known} onSelect={select} selected={selected} />
            ) : run.status === 'failed' ? (
              <p className="text-sm text-rose-700">No valid report was produced.</p>
            ) : (
              <Spinner label="Agents are investigating…" />
            )}
          </Card>
          <Card title="Verifier">
            <VerifierSummary verdict={run.verdict} replans={run.progress.replans} />
          </Card>
          <Card title="Investigators">
            <Findings progress={run.progress} known={known} onSelect={select} selected={selected} />
          </Card>
          {(actions.length > 0 || run.approvals.length > 0) && (
            <Card title="Actions and audit log">
              {actions.length > 0 && (
                <ul className="mb-3 space-y-1">
                  {actions.map((a, i) => (
                    <li key={i} className="flex items-center gap-2 text-sm">
                      <Badge tone={a.status === 'failed' || a.status === 'refused' ? 'bad' : 'good'}>{a.status.replace('_', ' ')}</Badge>
                      <span>{a.title}</span>
                    </li>
                  ))}
                </ul>
              )}
              <table className="w-full text-left text-xs">
                <tbody className="divide-y divide-slate-100">
                  {run.approvals.map((a, i) => (
                    <tr key={i}>
                      <td className="py-1.5 pr-2 font-medium">{a.event}</td>
                      <td className="py-1.5 pr-2 text-slate-600">{a.actor}</td>
                      <td className="py-1.5 pr-2 text-slate-500">
                        {typeof a.detail.comment === 'string' && a.detail.comment ? `“${a.detail.comment}”` : ''}
                        {typeof a.detail.title === 'string' ? a.detail.title : ''}
                      </td>
                      <td className="py-1.5 text-right font-mono text-slate-400">{fmtTime(a.at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
        </div>

        <div className="lg:col-span-4">
          <div className="lg:sticky lg:top-20">
            <Card title={`Evidence (${run.evidence.length})`}>
              <EvidencePanel runId={run.run_id} refs={run.evidence} selected={selected} onSelect={select} />
            </Card>
          </div>
        </div>
      </div>
    </div>
  )
}
