import { Play } from 'lucide-react'
import { Link } from 'react-router'

import { ErrorBox, Skeleton } from '../components/ui'
import { useLoad } from '../hooks'
import { recordings } from '../recording'

export default function Recordings() {
  const list = useLoad(recordings.list)
  return (
    <div className="space-y-5">
      <div className="animate-enter">
        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-indigo-300">Replay</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-white">Recorded investigations</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-400">
          Real runs of the multi-agent workflow, replayed in your browser without a server. Every development incident is
          here, not only the ones it got right: see Results for how often it is.
        </p>
      </div>
      <ErrorBox error={list.error} />
      <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {!list.data && !list.error && Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-36" />)}
        {list.data?.map((r) => (
          <li key={r.id}>
            <Link
              to={`/recordings/${r.id}`}
              className="group block h-full rounded-xl bg-slate-900/60 p-4 ring-1 ring-white/[0.06] transition hover:bg-slate-900 hover:ring-indigo-400/40"
            >
              <span className="flex items-center justify-between">
                <span className="font-mono text-sm font-semibold text-white">{r.incident_id}</span>
                <span className="grid size-8 place-items-center rounded-full bg-indigo-500/15 text-indigo-300 ring-1 ring-indigo-400/25 group-hover:bg-indigo-500 group-hover:text-white">
                  <Play className="size-3.5" />
                </span>
              </span>
              <span className="mt-3 block text-[10px] font-medium uppercase tracking-wider text-slate-500">IncidentLens concluded</span>
              <span className="mt-0.5 block font-mono text-[13px] text-slate-100">
                {r.top ? (
                  <>
                    {r.top.component}
                    <span className="text-slate-400"> · {r.top.fault_type} · {Math.round(r.top.confidence * 100)}%</span>
                  </>
                ) : '–'}
              </span>
              <span className="mt-3 block text-[11px] text-slate-500">{r.evidence_count} pieces of evidence</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}
