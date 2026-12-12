// Typed client for the IncidentLens HTTP API (src/incidentlens/api/app.py).

export const API_BASE: string = (import.meta.env.VITE_API_BASE as string | undefined) ?? '/api'

export type FaultType = 'cpu' | 'memory' | 'disk' | 'delay' | 'loss' | 'socket' | 'code' | 'unknown'

export interface Incident {
  incident_id: string
  split?: string
  system?: string
  time_start?: string
  time_end?: string
  fault_ts?: string
  services?: string[]
}

export interface RunSummary {
  run_id: string
  incident_id: string
  status: string
  cost_usd: number
  started_at: string | null
  top: { component: string; fault_type: FaultType; confidence: number } | null
}

export interface Hypothesis {
  component: string
  fault_type: FaultType
  confidence: number
  evidence_ids: string[]
  counter_evidence_ids: string[]
  reasoning: string
}

export interface Proposal {
  kind: 'github_issue' | 'postmortem_draft'
  title: string
  body: string
  rationale: string
}

export interface Report {
  incident_id: string
  hypotheses: Hypothesis[]
  remediation: Proposal[]
  open_questions: string[]
}

export interface Issue {
  code: string
  severity: 'error' | 'warning'
  detail: string
  hypothesis: number | null
}

export interface ClaimCheck {
  hypothesis: number
  supported: 'yes' | 'partly' | 'no'
  problem: string
}

export interface Critique {
  claims: ClaimCheck[]
  gaps: string[]
  decision: 'accept' | 'replan'
  summary: string
  available: boolean
}

export interface Verdict {
  valid: boolean
  issues: Issue[]
  critique?: Critique
}

export interface Finding {
  specialist: 'metrics' | 'logs' | 'traces'
  round: number
  claim: string
  component: string | null
  fault_type: FaultType | null
  evidence_ids: string[]
  severity: 'high' | 'medium' | 'low'
  citations_ok: boolean
}

export interface PlanTask {
  specialist: 'metrics' | 'logs' | 'traces'
  focus: string
  suspects: string[]
}

export interface Progress {
  plan: { tasks: PlanTask[]; rationale: string } | null
  findings: Finding[] | null
  notes: string[] | null
  critique: Critique | null
  replans: number | null
  actions: ActionResult[] | null
  outcome: string | null
}

export interface ActionResult {
  kind: string
  title: string
  status: 'executed' | 'dry_run' | 'failed' | 'refused'
  detail: Record<string, unknown>
}

export interface AuditEntry {
  event: string
  actor: string
  detail: Record<string, unknown>
  at?: string
}

export interface EvidenceRef {
  id: string
  tool: string
  args: Record<string, unknown>
  error: boolean
}

export interface EvidenceItem {
  id: string
  tool: string
  args: Record<string, unknown>
  data: unknown
  untrusted: boolean
}

export interface RunStatus {
  run_id: string
  incident_id: string
  agent: string
  status: string
  stop_reason: string | null
  tool_calls?: number
  llm_calls?: number
  tokens?: number
  cost_usd?: number
  started_at?: string | null
  finished_at?: string | null
  report: Report | null
  verdict: Verdict | null
  progress: Progress
  pending_approval: { proposals: Proposal[] } | null
  approvals: AuditEntry[]
  evidence: EvidenceRef[]
}

export interface ApiConfig {
  llm_mode: 'cache-only' | 'live'
  invite_required: boolean
  actions: Record<Proposal['kind'], string> // what approving really does, or 'dry run'
}

export interface EvalResult {
  file: string
  summary: Record<string, number | Record<string, number> | null>
  meta: {
    config: string
    description?: string
    split: string
    git_sha?: string
    git_dirty?: boolean
    model?: string
    prompt_hash?: string
    dataset_hash?: string
    mode?: string
    finished?: string
  }
}

export interface Decision {
  decision: 'approve' | 'reject'
  approved?: number[]
  proposals?: Proposal[]
  actor: string
  comment: string
}

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

const INVITE_KEY = 'incidentlens.invite'
export const getInvite = (): string => localStorage.getItem(INVITE_KEY) ?? ''
export const setInvite = (code: string): void => localStorage.setItem(INVITE_KEY, code)

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  if (init?.body) headers.set('Content-Type', 'application/json')
  const invite = getInvite()
  if (invite && init?.method === 'POST') headers.set('X-Invite-Code', invite)
  const r = await fetch(`${API_BASE}${path}`, { ...init, headers })
  if (!r.ok) {
    let message = `${r.status} ${r.statusText}`
    try {
      const body = (await r.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') message = body.detail
      else if (body.detail) message = JSON.stringify(body.detail)
    } catch {
      // not JSON: keep the status line
    }
    throw new ApiError(r.status, message)
  }
  return (await r.json()) as T
}

export const api = {
  config: () => request<ApiConfig>('/config'),
  incidents: () => request<Incident[]>('/incidents'),
  results: () => request<EvalResult[]>('/results'),
  runs: (limit = 50) => request<RunSummary[]>(`/investigations?limit=${limit}`),
  run: (runId: string) => request<RunStatus>(`/investigations/${encodeURIComponent(runId)}`),
  evidence: (runId: string, id: string) =>
    request<EvidenceItem>(
      `/investigations/${encodeURIComponent(runId)}/evidence/${encodeURIComponent(id)}`,
    ),
  start: (incidentId: string) =>
    request<{ run_id: string; stream: string }>('/investigations', {
      method: 'POST',
      body: JSON.stringify({ incident_id: incidentId }),
    }),
  decide: (runId: string, decision: Decision) =>
    request<{ run_id: string; status: string }>(
      `/investigations/${encodeURIComponent(runId)}/decision`,
      { method: 'POST', body: JSON.stringify(decision) },
    ),
  postmortemUrl: (runId: string) => `${API_BASE}/investigations/${encodeURIComponent(runId)}/postmortem`,
  streamUrl: (runId: string) => `${API_BASE}/investigations/${encodeURIComponent(runId)}/stream`,
}
