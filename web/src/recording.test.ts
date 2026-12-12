import { describe, expect, it } from 'vitest'

import type { Proposal, RunStatus } from './api'
import { delayBefore, pausePoint, type Recording, stateAt } from './recording'

const proposals: Proposal[] = [{ kind: 'github_issue', title: 't', body: 'b', rationale: '' }]
const rec: Recording = {
  version: 1, id: 'rec-0000beef', incident_id: 'inc-0000beef', recorded_at: '2026-12-12T00:00:00Z',
  model: 'm', duration_ms: 3000, status: 'completed', top: null,
  evidence: {},
  frames: [
    { t: 0, event: { seq: 0, type: 'started' }, patch: { status: 'running' } },
    { t: 2900, event: { seq: 1, type: 'evidence', id: 'E1', tool: 'x', args: {} },
      patch: { evidence: [{ id: 'E1', tool: 'x', args: {}, error: false }] } },
    { t: 2901, event: { seq: 2, type: 'awaiting_approval' }, patch: { status: 'awaiting_approval' } },
    { t: 2902, patch: { pending_approval: { proposals } } },
    { t: 2903, patch: { pending_approval: null } },
    { t: 3000, event: { seq: 3, type: 'finished', status: 'completed' }, patch: { status: 'completed' } },
  ],
}

describe('recordings', () => {
  it('reveals state frame by frame', () => {
    expect(stateAt(rec, 1).run.evidence).toEqual([])
    const mid = stateAt(rec, 4)
    expect(mid.run.status).toBe('awaiting_approval')
    expect(mid.run.pending_approval?.proposals).toEqual(proposals)
    const end = stateAt(rec, 99)
    expect(end.run.status).toBe<RunStatus['status']>('completed')
    expect(end.run.pending_approval).toBeNull()
    expect(end.timeline.done).toBe(true)
  })

  it('keeps recorded times in the timeline', () => {
    expect(stateAt(rec, 2).timeline.entries.map((e) => e.at)).toEqual([0, 2900])
  })

  it('finds the approval pause', () => {
    expect(pausePoint(rec)).toEqual({ count: 4, proposals })
    expect(pausePoint({ ...rec, frames: rec.frames.slice(0, 2) })).toBeNull()
  })

  it('paces playback for reading', () => {
    expect(delayBefore(rec, 1, 1)).toBe(1500) // a long gap is shortened
    expect(delayBefore(rec, 2, 1)).toBe(450) // a 1 ms gap is stretched
    expect(delayBefore(rec, 2, 2)).toBe(225)
    expect(delayBefore(rec, 3, 1)).toBe(0) // state-only frame
    expect(delayBefore(rec, 99, 1)).toBe(0)
  })
})
