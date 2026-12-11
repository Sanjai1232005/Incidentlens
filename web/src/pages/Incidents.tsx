import { ArrowRight, Boxes, Clock, Play, Search, Timer } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { api, type Incident, type RunSummary } from '../api'
import { Badge, Button, ErrorBox, inputClass, Skeleton, StatusBadge } from '../components/ui'
import { useApiConfig } from '../config'
import { fmtCost, fmtTime, minutesBetween } from '../format'
import { useLoad } from '../hooks'

const SPLITS = ['dev', 'train', 'all'] as const

function Tile({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="rounded-xl bg-slate-900/60 px-4 py-3 ring-1 ring-white/[0.06]">
      <p className="text-[10px] font-medium uppercase tracking-[0.12em] text-slate-500">{label}</p>
      <p className="tabular mt-1 font-mono text-2xl font-semibold text-white">{value}</p>
      <p className="mt-0.5 text-[11px] text-slate-500">{hint}</p>
    </div>
  )
}

function IncidentCard({ inc, last, onStart, starting, disabled }: {
  inc: Incident
  last?: RunSummary
  onStart: () => void
  starting: boolean
  disabled: boolean
}) {
  return (
    <article className="group relative flex flex-col rounded-xl bg-slate-900/60 p-4 ring-1 ring-white/[0.06] transition-all hover:-translate-y-0.5 hover:bg-slate-900 hover:ring-indigo-400/30">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-mono text-[15px] font-semibold text-white">{inc.incident_id}</p>
          <p className="text-xs text-slate-500">{inc.system ?? 'unknown system'}</p>
        </div>
        <Badge tone={inc.split === 'dev' ? 'info' : 'neutral'}>{inc.split ?? '?'}</Badge>
      </div>
      <dl className="mt-4 grid grid-cols-3 gap-2 text-xs">
        <div>
          <dt className="flex items-center gap-1 text-slate-500"><Clock className="size-3" /> Fault</dt>
          <dd className="tabular mt-0.5 font-mono text-slate-300">{fmtTime(inc.fault_ts).slice(11, 16)}</dd>
        </div>
        <div>
          <dt className="flex items-center gap-1 text-slate-500"><Timer className="size-3" /> Window</dt>
          <dd className="tabular mt-0.5 font-mono text-slate-300">{minutesBetween(inc.time_start, inc.time_end) ?? '–'}m</dd>
        </div>
        <div>
          <dt className="flex items-center gap-1 text-slate-500"><Boxes className="size-3" /> Services</dt>
          <dd className="tabular mt-0.5 font-mono text-slate-300">{inc.services?.length ?? '–'}</dd>
        </div>
      </dl>
      <div className="mt-4 min-h-[44px] rounded-lg bg-slate-950/50 px-3 py-2 ring-1 ring-white/[0.04]">
        {last ? (
          <Link to={`/investigations/${last.run_id}`} className="flex items-center justify-between gap-2 text-xs">
            <span className="min-w-0">
              <span className="block text-[10px] uppercase tracking-wider text-slate-500">Last verdict</span>
              <span className="block truncate font-mono text-slate-200">
                {last.top ? `${last.top.component} · ${last.top.fault_type}` : 'no report'}
              </span>
            </span>
            <StatusBadge status={last.status} />
          </Link>
        ) : (
          <p className="pt-1.5 text-xs text-slate-500">Not investigated yet</p>
        )}
      </div>
      <Button onClick={onStart} disabled={disabled} className="mt-4 w-full" variant={starting ? 'secondary' : 'primary'}>
        {starting ? (
          <>
            <span className="size-3.5 animate-spin rounded-full border-2 border-white/30 border-t-white" /> Starting…
          </>
        ) : (
          <>
            <Play className="size-3.5" /> Investigate <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" />
          </>
        )}
      </Button>
    </article>
  )
}

export default function Incidents() {
  const incidents = useLoad(api.incidents)
  const runs = useLoad(() => api.runs(200))
  const cfg = useApiConfig()
  const navigate = useNavigate()
  const [split, setSplit] = useState<(typeof SPLITS)[number]>('dev')
  const [query, setQuery] = useState('')
  const [starting, setStarting] = useState<string | null>(null)
  const [error, setError] = useState<unknown>(null)

  const lastRun = useMemo(() => {
    const m = new Map<string, RunSummary>()
    for (const r of runs.data ?? []) if (!m.has(r.incident_id)) m.set(r.incident_id, r) // newest first
    return m
  }, [runs.data])
  const rows = useMemo(
    () =>
      (incidents.data ?? []).filter(
        (i) => (split === 'all' || i.split === split) && i.incident_id.includes(query.trim().toLowerCase()),
      ),
    [incidents.data, split, query],
  )
  const counts = useMemo(() => {
    const c: Record<string, number> = { all: incidents.data?.length ?? 0 }
    for (const i of incidents.data ?? []) c[i.split ?? '?'] = (c[i.split ?? '?'] ?? 0) + 1
    return c
  }, [incidents.data])
  const spent = (runs.data ?? []).reduce((a, r) => a + (r.cost_usd || 0), 0)

  async function start(inc: Incident) {
    setStarting(inc.incident_id)
    setError(null)
    try {
      const { run_id } = await api.start(inc.incident_id)
      navigate(`/investigations/${run_id}`)
    } catch (e) {
      setError(e)
      setStarting(null)
    }
  }

  return (
    <div className="space-y-6">
      <header className="animate-enter">
        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-indigo-300">Incident replay</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-white">Which service broke, and how?</h1>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-400">
          Recorded failures from the RCAEval RE2 Online Boutique benchmark, replayed as if they were happening now:
          tools only see telemetry up to fault injection + 5 minutes. Agents gather evidence in parallel, every claim
          cites a stored tool result, and nothing runs until you approve it.
        </p>
      </header>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Tile label="Incidents" value={String(counts.all ?? 0)} hint={`${counts.dev ?? 0} dev · ${counts.train ?? 0} train`} />
        <Tile label="Investigations" value={String(runs.data?.length ?? 0)} hint="multi-agent runs stored" />
        <Tile label="Spent on these runs" value={fmtCost(spent)} hint="LLM cost; cache hits are free" />
        <Tile label="Mode" value={cfg?.llm_mode === 'live' ? 'Live' : 'Replay'} hint={cfg?.llm_mode === 'live' ? 'paid calls allowed' : 'cached replies only, $0'} />
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search incident ID"
            className={`${inputClass} w-64 pl-9`}
          />
        </div>
        <div className="flex rounded-lg bg-slate-900/70 p-1 ring-1 ring-white/[0.06]">
          {SPLITS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setSplit(s)}
              className={`rounded-md px-3 py-1 text-xs font-medium capitalize transition-colors ${
                split === s ? 'bg-slate-700 text-white shadow-sm' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {s} <span className="tabular ml-0.5 text-slate-500">{counts[s] ?? 0}</span>
            </button>
          ))}
        </div>
        {cfg?.llm_mode === 'cache-only' && split !== 'dev' && (
          <p className="text-xs text-amber-300/90">Only dev incidents have cached replies; others stop with a cache miss in replay mode.</p>
        )}
      </div>

      <ErrorBox error={error} />
      <ErrorBox error={incidents.error} />

      {incidents.loading && !incidents.data ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-60" />)}
        </div>
      ) : rows.length === 0 ? (
        <p className="text-sm text-slate-500">No incidents match.</p>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {rows.map((inc, i) => (
            <div key={inc.incident_id} className="animate-enter" style={{ animationDelay: `${Math.min(i, 12) * 25}ms` }}>
              <IncidentCard
                inc={inc}
                last={lastRun.get(inc.incident_id)}
                onStart={() => start(inc)}
                starting={starting === inc.incident_id}
                disabled={starting !== null}
              />
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
