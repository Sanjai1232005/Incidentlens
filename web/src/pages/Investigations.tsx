import { ChevronRight, RefreshCw, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router'

import { api } from '../api'
import { Button, Card, ErrorBox, inputClass, Skeleton, StatusBadge } from '../components/ui'
import { fmtCost, fmtTime } from '../format'
import { useLoad } from '../hooks'

const FILTERS = ['all', 'awaiting_approval', 'completed', 'rejected', 'failed'] as const
const FILTER_LABEL: Record<(typeof FILTERS)[number], string> = {
  all: 'All',
  awaiting_approval: 'Awaiting',
  completed: 'Completed',
  rejected: 'Rejected',
  failed: 'Failed',
}

export default function Investigations() {
  const runs = useLoad(() => api.runs(200))
  const navigate = useNavigate()
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>('all')
  const [query, setQuery] = useState('')
  const rows = useMemo(
    () =>
      (runs.data ?? []).filter(
        (r) =>
          (filter === 'all' || r.status === filter) &&
          (r.incident_id.includes(query.trim()) || r.run_id.includes(query.trim()) || r.top?.component.includes(query.trim())),
      ),
    [runs.data, filter, query],
  )

  return (
    <div className="space-y-5">
      <div className="animate-enter flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-indigo-300">History</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-white">Investigations</h1>
          <p className="mt-1 text-sm text-slate-400">Multi-agent runs, newest first, including evaluation runs (which skip approval).</p>
        </div>
        <Button variant="secondary" onClick={runs.reload}>
          <RefreshCw className={`size-4 ${runs.loading ? 'animate-spin' : ''}`} /> Refresh
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Incident, run or service" className={`${inputClass} w-64 pl-9`} />
        </div>
        <div className="flex rounded-lg bg-slate-900/70 p-1 ring-1 ring-white/[0.06]">
          {FILTERS.map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className={`rounded-md px-3 py-1 text-xs font-medium transition-colors ${filter === f ? 'bg-slate-700 text-white' : 'text-slate-400 hover:text-slate-200'}`}
            >
              {FILTER_LABEL[f]}
            </button>
          ))}
        </div>
      </div>

      <ErrorBox error={runs.error} />
      <Card padded={false}>
        {runs.loading && !runs.data ? (
          <div className="space-y-2 p-4">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-10" />)}</div>
        ) : rows.length === 0 ? (
          <p className="p-6 text-sm text-slate-500">No investigations match. Start one from the Incidents page.</p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-white/[0.06] text-[10px] uppercase tracking-[0.12em] text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Incident</th>
                <th className="px-4 py-3 font-medium">Verdict</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 text-right font-medium">Cost</th>
                <th className="px-4 py-3 font-medium">Started</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.04]">
              {rows.map((r) => (
                <tr
                  key={r.run_id}
                  onClick={() => navigate(`/investigations/${r.run_id}`)}
                  className="group cursor-pointer transition-colors hover:bg-white/[0.03]"
                >
                  <td className="px-4 py-3">
                    <span className="block font-mono text-slate-100">{r.incident_id}</span>
                    <span className="block font-mono text-[11px] text-slate-500">{r.run_id}</span>
                  </td>
                  <td className="px-4 py-3">
                    {r.top ? (
                      <span className="font-mono text-[13px]">
                        <span className="text-slate-100">{r.top.component}</span>
                        <span className="text-slate-500"> · {r.top.fault_type} · {Math.round(r.top.confidence * 100)}%</span>
                      </span>
                    ) : (
                      <span className="text-slate-600">–</span>
                    )}
                  </td>
                  <td className="px-4 py-3"><StatusBadge status={r.status} /></td>
                  <td className="tabular px-4 py-3 text-right font-mono text-xs text-slate-300">{fmtCost(r.cost_usd)}</td>
                  <td className="tabular px-4 py-3 font-mono text-xs text-slate-500">{fmtTime(r.started_at)}</td>
                  <td className="px-4 py-3 text-right">
                    <ChevronRight className="inline size-4 text-slate-600 transition-transform group-hover:translate-x-0.5 group-hover:text-slate-300" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  )
}
