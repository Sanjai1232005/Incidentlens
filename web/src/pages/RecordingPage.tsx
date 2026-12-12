import { useCallback } from 'react'
import { useParams } from 'react-router'

import InvestigationView from '../components/InvestigationView'
import PlaybackBar from '../components/PlaybackBar'
import RecordedApproval from '../components/RecordedApproval'
import { ErrorBox, Skeleton } from '../components/ui'
import { useLoad } from '../hooks'
import { type Recording, recordings } from '../recording'
import { usePlayback } from '../usePlayback'

function Player({ rec }: { rec: Recording }) {
  const p = usePlayback(rec)
  const loadEvidence = useCallback(
    (id: string) => (rec.evidence[id] ? Promise.resolve(rec.evidence[id]) : Promise.reject(new Error('unknown evidence'))),
    [rec],
  )
  return (
    <InvestigationView
      run={p.run}
      timeline={p.timeline}
      live={p.running}
      back={{ to: '/recordings', label: 'All recordings' }}
      subtitle={`recorded ${rec.recorded_at.slice(0, 10)} · ${rec.model} · replies from cache, playback paced for reading`}
      loadEvidence={loadEvidence}
      banner={<PlaybackBar p={p} />}
      approval={p.atPause && p.pause && <RecordedApproval proposals={p.pause.proposals} onContinue={p.proceed} />}
    />
  )
}

export default function RecordingPage() {
  const { id = '' } = useParams()
  const rec = useLoad(() => recordings.get(id), id)
  if (rec.error) return <ErrorBox error={rec.error} />
  if (!rec.data || rec.data.id !== id) return <Skeleton className="h-96" />
  return <Player key={id} rec={rec.data} />
}
