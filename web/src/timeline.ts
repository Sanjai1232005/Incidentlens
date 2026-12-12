// Turns the server's stream of investigation events into timeline entries.
// Pure functions only, so they are unit-tested without a browser.

import type { RunStatus } from './api'

export interface StreamEvent {
  seq?: number
  type: string
  [key: string]: unknown
}

export type Tone = 'neutral' | 'info' | 'good' | 'warn' | 'bad'

export interface Entry {
  key: string
  kind: string
  title: string
  detail?: string
  evidenceId?: string
  tool?: string
  tone: Tone
  at?: number // ms since the first live event (live streams only)
}

export interface TimelineState {
  entries: Entry[]
  lastSeq: number
  done: boolean // a terminal event arrived: stop listening
  snapshot: boolean // the server had no live history (e.g. after a restart)
  nodes: string[] // graph nodes that finished, in order (repeats allowed)
  t0?: number // arrival time of the first event (ms epoch)
}

export const initialTimeline: TimelineState = {
  entries: [],
  lastSeq: -1,
  done: false,
  snapshot: false,
  nodes: [],
}

const NODE_TITLES: Record<string, string> = {
  triage: 'Triage gathered the incident context',
  planner: 'Planner chose what to check',
  specialist: 'An investigator reported its findings',
  synthesizer: 'Synthesizer wrote the ranked report',
  verify: 'Verifier checked citations and evidence support',
  propose: 'Remediation proposed for human review',
  approval: 'Human decision received',
  execute: 'Approved actions ran',
}

const TERMINAL = new Set(['finished', 'error'])

export function describeArgs(args: unknown): string {
  if (!args || typeof args !== 'object') return ''
  return Object.entries(args as Record<string, unknown>)
    .map(([k, v]) => `${k}=${typeof v === 'string' ? v : JSON.stringify(v)}`)
    .join(', ')
}

function toEntry(e: StreamEvent, key: string): Entry | null {
  switch (e.type) {
    case 'started':
      return { key, kind: 'started', title: 'Investigation started', tone: 'info' }
    case 'step': {
      const node = String(e.node)
      return { key, kind: 'step', title: NODE_TITLES[node] ?? `Step: ${node}`, tone: 'neutral' }
    }
    case 'evidence':
      return {
        key,
        kind: 'evidence',
        title: `${String(e.id)} · ${String(e.tool)}`,
        detail: describeArgs(e.args),
        evidenceId: String(e.id),
        tool: String(e.tool),
        tone: e.error ? 'bad' : 'neutral',
      }
    case 'awaiting_approval':
      return { key, kind: 'awaiting', title: 'Paused: waiting for a human decision', tone: 'warn' }
    case 'decision':
      return {
        key,
        kind: 'decision',
        title: e.decision === 'approve' ? 'Approved' : 'Rejected',
        detail: `by ${String(e.actor ?? 'unknown')}`,
        tone: e.decision === 'approve' ? 'good' : 'warn',
      }
    case 'action':
      return {
        key,
        kind: 'action',
        title: `Action ${String(e.status).replace('_', ' ')}: ${String(e.title ?? e.kind)}`,
        tone: e.status === 'failed' || e.status === 'refused' ? 'bad' : 'good',
      }
    case 'finished': {
      const ok = e.status === 'completed'
      return {
        key,
        kind: 'finished',
        title: `Finished: ${String(e.status ?? 'done')}`,
        detail: e.stop_reason ? `stop reason: ${String(e.stop_reason)}` : undefined,
        tone: ok ? 'good' : e.status === 'rejected' ? 'warn' : 'bad',
      }
    }
    case 'error':
      return { key, kind: 'error', title: 'Error', detail: String(e.message ?? ''), tone: 'bad' }
    default:
      return null // ping and unknown types are not shown
  }
}

export function reduce(state: TimelineState, e: StreamEvent): TimelineState {
  if (e.type === 'snapshot') {
    return { ...state, snapshot: true, done: true }
  }
  if (typeof e.seq === 'number') {
    if (e.seq <= state.lastSeq) return state // replayed after a reconnect
  }
  const lastSeq = typeof e.seq === 'number' ? e.seq : state.lastSeq
  const done = state.done || TERMINAL.has(e.type)
  const received = typeof e.receivedAt === 'number' ? e.receivedAt : undefined
  const t0 = state.t0 ?? (e.type === 'ping' ? undefined : received)
  const nodes = e.type === 'step' ? [...state.nodes, String(e.node)] : state.nodes
  // The server reports the pause twice (graph interrupt, then run end): show it once.
  const prev = state.entries.at(-1)
  if (e.type === 'awaiting_approval' && prev?.kind === 'awaiting') {
    return { ...state, lastSeq, done, t0, nodes }
  }
  const entry = toEntry(e, `s${lastSeq}-${state.entries.length}`)
  if (entry && received !== undefined && t0 !== undefined) entry.at = received - t0
  return {
    ...state,
    lastSeq,
    done,
    t0,
    nodes,
    entries: entry ? [...state.entries, entry] : state.entries,
  }
}

const AUDIT_TITLES: Record<string, [string, Tone]> = {
  requested: ['Paused: approval requested', 'warn'],
  approved: ['Approved', 'good'],
  rejected: ['Rejected', 'warn'],
  executed: ['Action ran', 'good'],
  failed: ['Action failed', 'bad'],
  refused: ['Action refused', 'bad'],
}

/** A timeline rebuilt from stored state, for runs whose live events are gone. */
export function fromStored(run: RunStatus): Entry[] {
  const entries: Entry[] = run.evidence.map((ev, i) => ({
    key: `ev${i}`,
    kind: 'evidence',
    title: `${ev.id} · ${ev.tool}`,
    detail: describeArgs(ev.args),
    evidenceId: ev.id,
    tool: ev.tool,
    tone: ev.error ? 'bad' : 'neutral',
  }))
  run.approvals.forEach((a, i) => {
    const [title, tone] = AUDIT_TITLES[a.event] ?? [a.event, 'neutral']
    const extra = typeof a.detail.title === 'string' ? `: ${a.detail.title}` : ''
    entries.push({
      key: `ap${i}`,
      kind: 'audit',
      title: `${title}${extra}`,
      detail: a.actor !== 'system' ? `by ${a.actor}` : undefined,
      tone,
    })
  })
  return entries
}

/** Events after which the stored run state has changed and should be fetched again. */
export const REFRESH_ON = new Set([
  'step',
  'awaiting_approval',
  'decision',
  'action',
  'finished',
  'error',
  'snapshot',
])
