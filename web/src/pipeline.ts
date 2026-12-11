// Where an investigation is in the LangGraph workflow, for the pipeline view.
// Pure: derived from the nodes the stream reported plus the stored run state, so it also
// works for runs whose live events are gone (after a restart) or that ran without the UI.

export type StageState = 'pending' | 'active' | 'waiting' | 'done' | 'failed' | 'skipped'

export interface Stage {
  id: string
  label: string
  state: StageState
  sub?: { id: string; label: string; state: StageState; count: number }[]
}

export interface PipelineInput {
  nodes: string[] // finished graph nodes from the live stream (may be empty)
  status: string // stored run status
  hasReport: boolean
  hasPlan: boolean
  evidenceIds: string[]
  planned: string[] // specialists in the plan
  approvals: string[] // audit events
}

const ORDER = ['triage', 'planner', 'specialist', 'synthesizer', 'verify', 'approval', 'execute'] as const
const LABELS: Record<(typeof ORDER)[number], string> = {
  triage: 'Triage',
  planner: 'Planner',
  specialist: 'Investigators',
  synthesizer: 'Synthesizer',
  verify: 'Verifier',
  approval: 'Human approval',
  execute: 'Actions',
}
const SPECIALISTS = [
  { id: 'metrics', label: 'Metrics', prefix: 'M' },
  { id: 'logs', label: 'Logs', prefix: 'L' },
  { id: 'traces', label: 'Traces', prefix: 'T' },
]
const ACTIVE = new Set(['running', 'executing', 'awaiting_approval'])

export function pipeline(i: PipelineInput): Stage[] {
  const done = new Set<string>(i.nodes)
  // Infer from stored state too (covers snapshots and runs watched from the middle).
  if (i.evidenceIds.length > 0 || i.hasPlan) done.add('triage')
  if (i.hasPlan) done.add('planner')
  if (i.hasReport) ['triage', 'planner', 'specialist', 'synthesizer', 'verify'].forEach((n) => done.add(n))
  if (i.approvals.includes('requested') || done.has('propose')) done.add('verify')
  const decided = i.approvals.some((a) => a === 'approved' || a === 'rejected') || done.has('approval')
  if (decided) done.add('approval')
  const finished = ['completed', 'rejected', 'failed'].includes(i.status)
  if (i.status === 'completed' && decided) done.add('execute')
  const noApproval = finished && !i.approvals.includes('requested') // evaluation runs

  const active = ACTIVE.has(i.status)
  const current: string | undefined = ORDER.find((n) => !done.has(n))

  const stages: Stage[] = ORDER.map((id) => {
    let state: StageState = done.has(id) ? 'done' : 'pending'
    if ((id === 'approval' || id === 'execute') && noApproval) state = 'skipped'
    else if (id === 'execute' && i.status === 'rejected') state = 'skipped'
    else if (id === current && state === 'pending') {
      if (i.status === 'awaiting_approval' && id === 'approval') state = 'waiting'
      else if (active) state = 'active'
      else if (i.status === 'failed') state = 'failed'
    }
    return { id, label: LABELS[id], state }
  })

  const investigators = stages.find((s) => s.id === 'specialist')!
  investigators.sub = SPECIALISTS.filter((s) => i.planned.length === 0 || i.planned.includes(s.id)).map((s) => {
    const count = i.evidenceIds.filter((e) => e.replace(/\d+$/, '') === s.prefix).length
    let state: StageState = 'pending'
    if (investigators.state === 'done') state = 'done'
    else if (investigators.state === 'active') state = count > 0 || i.hasPlan ? 'active' : 'pending'
    else if (investigators.state === 'failed') state = 'failed'
    return { id: s.id, label: s.label, state, count }
  })
  return stages
}
