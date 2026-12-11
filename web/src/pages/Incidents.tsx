import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router'

import { api, type Incident } from '../api'
import { Card, ErrorBox, Spinner } from '../components/ui'
import { fmtTime, minutesBetween } from '../format'
import { useApiConfig } from '../config'
import { useLoad } from '../hooks'

const SPLITS = ['dev', 'train', 'all'] as const

export default function Incidents() {
  const incidents = useLoad(api.incidents)
  const cfg = useApiConfig()
  const navigate = useNavigate()
  const [split, setSplit] = useState<(typeof SPLITS)[number]>('dev')
  const [starting, setStarting] = useState<string | null>(null)
  const [error, setError] = useState<unknown>(null)

  const rows = useMemo(
    () => (incidents.data ?? []).filter((i) => split === 'all' || i.split === split),
    [incidents.data, split],
  )
  const counts = useMemo(() => {
    const c: Record<string, number> = { all: incidents.data?.length ?? 0 }
    for (const i of incidents.data ?? []) c[i.split ?? '?'] = (c[i.split ?? '?'] ?? 0) + 1
    return c
  }, [incidents.data])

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
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Incidents</h1>
          <p className="mt-1 max-w-3xl text-sm text-slate-600">
            Recorded failures from the RCAEval RE2 Online Boutique benchmark, replayed as if they were
            happening now: every tool sees telemetry only up to fault injection + 5 minutes. Start an
            investigation to watch the agents gather evidence, then approve or reject the proposed actions.
          </p>
        </div>
        <div className="flex rounded-md bg-slate-200/70 p-0.5 text-sm">
          {SPLITS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setSplit(s)}
              className={`rounded px-3 py-1 font-medium ${split === s ? 'bg-white shadow-sm' : 'text-slate-600'}`}
            >
              {s} <span className="text-slate-400">{counts[s] ?? 0}</span>
            </button>
          ))}
        </div>
      </div>

      {cfg?.llm_mode === 'cache-only' && (
        <p className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-900">
          Replay mode: the server answers only from cached model replies, so investigations cost $0.
          Dev incidents have cached replies from the evaluation runs; others stop with a cache-miss error.
        </p>
      )}
      <ErrorBox error={error} />
      <ErrorBox error={incidents.error} />

      <Card>
        {incidents.loading && !incidents.data ? (
          <Spinner />
        ) : rows.length === 0 ? (
          <p className="text-sm text-slate-500">No prepared incidents in this split.</p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="pb-2 font-medium">Incident</th>
                <th className="pb-2 font-medium">Split</th>
                <th className="pb-2 font-medium">System</th>
                <th className="pb-2 font-medium">Fault injected at</th>
                <th className="pb-2 font-medium">Window</th>
                <th className="pb-2 font-medium">Services</th>
                <th className="pb-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((inc) => (
                <tr key={inc.incident_id} className="hover:bg-slate-50">
                  <td className="py-2 font-mono">{inc.incident_id}</td>
                  <td className="py-2">{inc.split ?? '–'}</td>
                  <td className="py-2 text-slate-600">{inc.system ?? '–'}</td>
                  <td className="py-2 font-mono text-xs">{fmtTime(inc.fault_ts)}</td>
                  <td className="py-2 text-slate-600">
                    {minutesBetween(inc.time_start, inc.time_end) ?? '–'} min
                  </td>
                  <td className="py-2 text-slate-600">{inc.services?.length ?? '–'}</td>
                  <td className="py-2 text-right">
                    <button
                      type="button"
                      disabled={starting !== null}
                      onClick={() => start(inc)}
                      className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                    >
                      {starting === inc.incident_id ? 'Starting…' : 'Investigate'}
                    </button>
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
