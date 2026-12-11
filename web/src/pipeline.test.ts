import { describe, expect, it } from 'vitest'

import { pipeline, type PipelineInput } from './pipeline'

const base: PipelineInput = {
  nodes: [], status: 'running', hasReport: false, hasPlan: false, evidenceIds: [], planned: [], approvals: [],
}
const states = (i: PipelineInput) => Object.fromEntries(pipeline(i).map((s) => [s.id, s.state]))

describe('pipeline', () => {
  it('starts with triage active', () => {
    expect(states(base)).toMatchObject({ triage: 'active', planner: 'pending', approval: 'pending' })
  })

  it('follows live nodes and lights investigators that produced evidence', () => {
    const p = pipeline({
      ...base, nodes: ['triage', 'planner'], hasPlan: true, planned: ['metrics', 'traces'],
      evidenceIds: ['E1', 'E2', 'M1'],
    })
    const inv = p.find((s) => s.id === 'specialist')!
    expect(inv.state).toBe('active')
    expect(inv.sub!.map((s) => [s.id, s.count])).toEqual([['metrics', 1], ['traces', 0]])
  })

  it('waits at approval when paused, from stored state alone', () => {
    const s = states({ ...base, status: 'awaiting_approval', hasReport: true, hasPlan: true, approvals: ['requested'] })
    expect(s).toMatchObject({ verify: 'done', approval: 'waiting', execute: 'pending' })
  })

  it('completes after approval and skips actions after a rejection', () => {
    const ok = states({ ...base, status: 'completed', hasReport: true, approvals: ['requested', 'approved', 'executed'] })
    expect(Object.values(ok).every((v) => v === 'done')).toBe(true)
    const no = states({ ...base, status: 'rejected', hasReport: true, approvals: ['requested', 'rejected'] })
    expect(no).toMatchObject({ approval: 'done', execute: 'skipped' })
  })

  it('marks approval skipped for evaluation runs and shows where a run failed', () => {
    expect(states({ ...base, status: 'completed', hasReport: true })).toMatchObject({ approval: 'skipped', execute: 'skipped' })
    expect(states({ ...base, status: 'failed', nodes: ['triage'] })).toMatchObject({ triage: 'done', planner: 'failed' })
  })
})
