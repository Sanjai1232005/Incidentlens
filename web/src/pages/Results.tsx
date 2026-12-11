import { api, type EvalResult } from '../api'
import { Card, ErrorBox, Spinner } from '../components/ui'
import { fmtCost, fmtTime } from '../format'
import { useLoad } from '../hooks'

const COLUMNS: { key: string; label: string; title: string; fmt?: (v: number) => string }[] = [
  { key: 'n', label: 'n', title: 'Incidents evaluated' },
  { key: 'ac@1', label: 'AC@1', title: 'Root-cause service ranked first' },
  { key: 'ac@3', label: 'AC@3', title: 'Root-cause service in the top 3' },
  { key: 'avg@5', label: 'Avg@5', title: 'Mean of AC@1..AC@5' },
  { key: 'fault@1', label: 'Fault@1', title: 'Top hypothesis has the right fault type' },
  { key: 'report_valid', label: 'Valid', title: 'Reports that passed the citation validator' },
  { key: 'cost_per_run', label: '$/run', title: 'Mean LLM cost per incident', fmt: fmtCost },
  { key: 'latency_p50_s', label: 'p50 s', title: 'Median latency per incident (seconds)', fmt: (v) => v.toFixed(1) },
]

function cell(r: EvalResult, key: string, fmt?: (v: number) => string) {
  const v = r.summary[key]
  if (typeof v !== 'number') return '–'
  if (fmt) return fmt(v)
  return key === 'n' ? String(v) : v.toFixed(3) // rates: same precision in every row
}

export default function Results() {
  const results = useLoad(api.results)
  const splits = [...new Set((results.data ?? []).map((r) => r.meta.split))]
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Results</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-600">
          The latest complete evaluation per configuration, as written by <code className="font-mono">eval/run_eval.py</code>.
          Only numbers from completed runs appear here. C0 is the statistical baseline (no LLM), C1 the single agent,
          C2 the multi-agent workflow with the verifier.
        </p>
      </div>
      <ErrorBox error={results.error} />
      {results.loading && !results.data && <Spinner />}
      {results.data?.length === 0 && <p className="text-sm text-slate-500">No evaluation results yet.</p>}
      {splits.map((split) => (
        <Card key={split} title={`${split} split`}>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="pb-2 font-medium">Config</th>
                  {COLUMNS.map((c) => (
                    <th key={c.key} title={c.title} className="pb-2 text-right font-medium">{c.label}</th>
                  ))}
                  <th className="pb-2 pl-4 font-medium">Provenance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {results.data!.filter((r) => r.meta.split === split).map((r) => (
                  <tr key={r.file}>
                    <td className="py-2">
                      <span className="font-semibold">{r.meta.config}</span>
                      <span className="block text-xs text-slate-500">{r.meta.description}</span>
                    </td>
                    {COLUMNS.map((c) => (
                      <td key={c.key} className="py-2 text-right font-mono">{cell(r, c.key, c.fmt)}</td>
                    ))}
                    <td className="py-2 pl-4 font-mono text-[11px] leading-tight text-slate-500">
                      git {r.meta.git_sha}{r.meta.git_dirty ? ' (dirty)' : ''} · prompt {r.meta.prompt_hash ?? '–'}
                      <br />
                      data {r.meta.dataset_hash ?? '–'} · {r.meta.mode ?? '–'} · {fmtTime(r.meta.finished)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ))}
    </div>
  )
}
