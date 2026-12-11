import { describe, expect, it } from 'vitest'

import type { RunStatus } from './api'
import { fromStored, initialTimeline, reduce, type StreamEvent } from './timeline'

const run = (events: StreamEvent[]) => events.reduce(reduce, initialTimeline)

describe('reduce', () => {
  it('builds entries in order and marks evidence', () => {
    const s = run([
      { seq: 0, type: 'started', run_id: 'r' },
      { seq: 1, type: 'evidence', id: 'E1', tool: 'get_incident_context', args: {}, error: false },
      { seq: 2, type: 'step', node: 'triage', keys: [] },
      { seq: 3, type: 'evidence', id: 'M1', tool: 'scan_metric_anomalies', args: { top_k: 5 } },
    ])
    expect(s.entries.map((e) => e.kind)).toEqual(['started', 'evidence', 'step', 'evidence'])
    expect(s.entries[3]).toMatchObject({ evidenceId: 'M1', detail: 'top_k=5' })
    expect(s.done).toBe(false)
  })

  it('ignores events replayed after a reconnect, and pings', () => {
    const s = run([
      { seq: 0, type: 'started' },
      { seq: 1, type: 'step', node: 'planner' },
      { type: 'ping' },
      { seq: 0, type: 'started' },
      { seq: 1, type: 'step', node: 'planner' },
      { seq: 2, type: 'step', node: 'specialist' },
    ])
    expect(s.entries).toHaveLength(3)
    expect(s.lastSeq).toBe(2)
  })

  it('shows the double pause once and stops on a terminal event', () => {
    const s = run([
      { seq: 0, type: 'awaiting_approval' },
      { seq: 1, type: 'awaiting_approval', status: 'awaiting_approval' },
      { seq: 2, type: 'decision', decision: 'reject', actor: 'sre-1' },
      { seq: 3, type: 'finished', status: 'rejected' },
    ])
    expect(s.entries.map((e) => e.kind)).toEqual(['awaiting', 'decision', 'finished'])
    expect(s.entries[2].tone).toBe('warn')
    expect(s.done).toBe(true)
  })

  it('treats a snapshot as the end of live history', () => {
    const s = run([{ type: 'snapshot', status: 'awaiting_approval' }])
    expect(s).toMatchObject({ snapshot: true, done: true, entries: [] })
  })

  it('stops on errors', () => {
    const s = run([{ seq: 0, type: 'error', message: 'LLMError: cache miss' }])
    expect(s.done).toBe(true)
    expect(s.entries[0]).toMatchObject({ tone: 'bad', detail: 'LLMError: cache miss' })
  })
})

describe('fromStored', () => {
  it('rebuilds evidence and the audit log', () => {
    const status = {
      evidence: [{ id: 'E1', tool: 'get_incident_context', args: {}, error: false }],
      approvals: [
        { event: 'requested', actor: 'system', detail: {} },
        { event: 'approved', actor: 'sre-1', detail: {} },
        { event: 'executed', actor: 'system', detail: { title: 'Postmortem draft' } },
      ],
    } as unknown as RunStatus
    const entries = fromStored(status)
    expect(entries.map((e) => e.title)).toEqual([
      'E1 · get_incident_context',
      'Paused: approval requested',
      'Approved',
      'Action ran: Postmortem draft',
    ])
    expect(entries[2].detail).toBe('by sre-1')
  })
})
