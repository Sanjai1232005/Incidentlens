// Recorded investigations: static JSON written by src/incidentlens/recordings.py and replayed
// here with no backend. The functions below are pure, so they are unit-tested.

import type { EvidenceItem, Proposal, RunStatus, RunSummary } from './api'
import { initialTimeline, reduce, type StreamEvent, type TimelineState } from './timeline'

export interface Frame {
  t: number // ms since the first event
  event?: StreamEvent
  patch?: Partial<RunStatus> // run fields that changed at this moment
}

export interface RecordingSummary {
  id: string
  incident_id: string
  recorded_at: string
  model: string
  duration_ms: number
  status: string
  top: RunSummary['top']
  evidence_count: number
}

export interface Recording extends Omit<RecordingSummary, 'evidence_count'> {
  version: number
  frames: Frame[]
  evidence: Record<string, EvidenceItem>
}

export const SPEEDS = [0.5, 1, 2, 4] as const

const EMPTY_PROGRESS: RunStatus['progress'] = {
  plan: null, findings: null, notes: null, critique: null, replans: null, actions: null, outcome: null,
}

/** The run and its timeline after the first `count` frames. */
export function stateAt(rec: Recording, count: number): { run: RunStatus; timeline: TimelineState } {
  let run: RunStatus = {
    run_id: rec.id, incident_id: rec.incident_id, agent: 'multi', status: 'running', stop_reason: null,
    report: null, verdict: null, progress: EMPTY_PROGRESS, pending_approval: null, approvals: [],
    evidence: [], started_at: rec.recorded_at,
  }
  let timeline = initialTimeline
  for (const f of rec.frames.slice(0, count)) {
    if (f.patch) run = { ...run, ...f.patch }
    if (f.event) timeline = reduce(timeline, { ...f.event, receivedAt: f.t })
  }
  return { run, timeline }
}

/** The frame count at which the run is paused for a human, and what was proposed. */
export function pausePoint(rec: Recording): { count: number; proposals: Proposal[] } | null {
  const i = rec.frames.findIndex((f) => f.patch?.pending_approval)
  if (i < 0) return null
  return { count: i + 1, proposals: rec.frames[i].patch!.pending_approval!.proposals }
}

/** How long to wait before showing frame `count`. Model replies came from the cache, so
 * recorded gaps are lopsided: they are clamped to a pace a person can follow. The timeline
 * still shows the recorded times. */
export function delayBefore(rec: Recording, count: number, speed: number): number {
  const next = rec.frames[count]
  if (!next) return 0
  if (!next.event) return 0 // state-only frames come with the event next to them
  const gap = next.t - (rec.frames[count - 1]?.t ?? 0)
  return Math.min(1500, Math.max(450, gap)) / speed
}

async function load<T>(file: string): Promise<T> {
  const r = await fetch(`${import.meta.env.BASE_URL}recordings/${file}`)
  // A static host may answer unknown paths with index.html, so check the type too.
  if (!r.ok || !r.headers.get('content-type')?.includes('json')) throw new Error('Recording not found')
  return (await r.json()) as T
}

export const recordings = {
  list: () => load<RecordingSummary[]>('index.json'),
  get: (id: string) =>
    /^rec-[0-9a-f]{8}$/.test(id)
      ? load<Recording>(`${id}.json`)
      : Promise.reject(new Error('Recording not found')),
}
