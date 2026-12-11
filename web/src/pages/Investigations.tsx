import { Link } from 'react-router'

import { api } from '../api'
import { Card, ErrorBox, Spinner, StatusBadge } from '../components/ui'
import { fmtCost, fmtTime } from '../format'
import { useLoad } from '../hooks'

export default function Investigations() {
  const runs = useLoad(() => api.runs(100))
  return (
    <div className="space-y-4">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Investigations</h1>
          <p className="mt-1 text-sm text-slate-600">
            Multi-agent runs, newest first. This includes runs made by the evaluation harness, which
            skip the approval step.
          </p>
        </div>
        <button
          type="button"
          onClick={runs.reload}
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm hover:bg-slate-50"
        >
          Refresh
        </button>
      </div>
      <ErrorBox error={runs.error} />
      <Card>
        {runs.loading && !runs.data ? (
          <Spinner />
        ) : !runs.data?.length ? (
          <p className="text-sm text-slate-500">No investigations yet. Start one from the Incidents page.</p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="pb-2 font-medium">Run</th>
                <th className="pb-2 font-medium">Incident</th>
                <th className="pb-2 font-medium">Status</th>
                <th className="pb-2 font-medium">Cost</th>
                <th className="pb-2 font-medium">Started</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {runs.data.map((r) => (
                <tr key={r.run_id} className="hover:bg-slate-50">
                  <td className="py-2">
                    <Link to={`/investigations/${r.run_id}`} className="font-mono text-indigo-700 hover:underline">
                      {r.run_id}
                    </Link>
                  </td>
                  <td className="py-2 font-mono">{r.incident_id}</td>
                  <td className="py-2"><StatusBadge status={r.status} /></td>
                  <td className="py-2 font-mono text-xs">{fmtCost(r.cost_usd)}</td>
                  <td className="py-2 font-mono text-xs text-slate-600">{fmtTime(r.started_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  )
}
