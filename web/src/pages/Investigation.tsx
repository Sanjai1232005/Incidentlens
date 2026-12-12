import { useCallback } from 'react'
import { useParams } from 'react-router'

import { api } from '../api'
import ApprovalPanel from '../components/ApprovalPanel'
import InvestigationView from '../components/InvestigationView'
import { ErrorBox, Skeleton } from '../components/ui'
import { fmtTime } from '../format'
import { useInvestigation } from '../useInvestigation'

export default function Investigation() {
  const { runId = '' } = useParams()
  const { run, timeline, error, refresh, streamOpen } = useInvestigation(runId)
  const loadEvidence = useCallback((id: string) => api.evidence(runId, id), [runId])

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

  return (
    <InvestigationView
      run={run}
      timeline={timeline}
      live={streamOpen && !timeline.done}
      error={error}
      back={{ to: '/investigations', label: 'All investigations' }}
      subtitle={`started ${fmtTime(run.started_at)}`}
      loadEvidence={loadEvidence}
      postmortemUrl={api.postmortemUrl(runId)}
      approval={
        run.status === 'awaiting_approval' && run.pending_approval && (
          <ApprovalPanel runId={run.run_id} proposals={run.pending_approval.proposals} onDecided={refresh} />
        )
      }
    />
  )
}
