import { BarChart3, Clock3, DollarSign, Table2, Target } from 'lucide-react'

import { api, type EvalResult } from '../api'
import { GroupedBars, Legend, MeasureBars, type Series } from '../components/Charts'
import { Card, ErrorBox, Skeleton } from '../components/ui'
import { fmtCost, fmtTime } from '../format'
import { useLoad } from '../hooks'
import { STATIC_SITE, staticJson } from '../staticFile'
import { SERIES_COLORS } from '../styles'

const ACCURACY = [
  { key: 'ac@1', label: 'AC@1' },
  { key: 'ac@3', label: 'AC@3' },
  { key: 'avg@5', label: 'Avg@5' },
  { key: 'fault@1', label: 'Fault@1' },
]
const COLUMNS: { key: string; label: string; title: string; fmt?: (v: number) => string }[] = [
  { key: 'n', label: 'n', title: 'Incidents evaluated', fmt: String },
  { key: 'ac@1', label: 'AC@1', title: 'Root-cause service ranked first' },
  { key: 'ac@3', label: 'AC@3', title: 'Root-cause service in the top 3' },
  { key: 'avg@5', label: 'Avg@5', title: 'Mean of AC@1..AC@5' },
  { key: 'fault@1', label: 'Fault@1', title: 'Top hypothesis has the right fault type' },
  { key: 'report_valid', label: 'Valid', title: 'Reports that passed the citation validator' },
  { key: 'cost_per_run', label: '$/run', title: 'Mean LLM cost per incident', fmt: fmtCost },
  { key: 'latency_p50_s', label: 'p50 s', title: 'Median latency per incident (seconds)', fmt: (v) => v.toFixed(1) },
]

const loadResults = STATIC_SITE
  ? () => staticJson<EvalResult[]>('results.json', 'Results not found')
  : api.results

const num = (r: EvalResult | undefined, key: string): number | null => {
  const v = r?.summary[key]
  return typeof v === 'number' ? v : null
}

function SplitResults({ split, rows }: { split: string; rows: EvalResult[] }) {
  // Colour follows the configuration name, in a fixed order, whatever subset is present.
  const order = ['C0', 'C1', 'C2']
  const series: Series[] = rows
    .map((r) => ({ key: r.meta.config, label: `${r.meta.config} · ${r.meta.description ?? ''}`, color: SERIES_COLORS[order.indexOf(r.meta.config)] ?? '#94a3b8' }))
    .sort((a, b) => order.indexOf(a.key) - order.indexOf(b.key))
  const by = (cfg: string) => rows.find((r) => r.meta.config === cfg)
  const n = num(rows[0], 'n')

  return (
    <div className="space-y-4">
      <div className="flex items-baseline justify-between">
        <h2 className="text-lg font-semibold capitalize text-white">{split} split</h2>
        <span className="text-xs text-slate-500">{n ?? '?'} incidents · one incident = {n ? (1 / n).toFixed(3) : '?'}</span>
      </div>
      {split === 'test' && (
        <p className="max-w-4xl rounded-lg bg-amber-500/[0.07] px-4 py-3 text-sm leading-relaxed text-slate-300 ring-1 ring-amber-400/20">
          <strong className="text-amber-200">Read with care:</strong> C2&apos;s lead over C1 on the service (30 of 30 against
          27 of 30) does not show that multi-agent reasoning is better. All three C1 misses were malformed JSON, and only C2
          uses structured output. The difference is not statistically significant, and C1 named the right fault type more often.
        </p>
      )}
      <div className="grid gap-4 xl:grid-cols-3">
        <Card title="Accuracy" icon={Target} className="xl:col-span-2" actions={<Legend series={series} />}>
          <GroupedBars groups={ACCURACY} series={series} values={(g, s) => num(by(s), g)} />
        </Card>
        <div className="space-y-4">
          <Card title="Cost per incident" icon={DollarSign}>
            <MeasureBars series={series} values={(s) => num(by(s), 'cost_per_run')} format={fmtCost} />
          </Card>
          <Card title="Median latency" icon={Clock3}>
            <MeasureBars series={series} values={(s) => num(by(s), 'latency_p50_s')} format={(v) => `${v.toFixed(1)} s`} />
          </Card>
        </div>
      </div>
      <Card title="All numbers" icon={Table2} padded={false}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-white/[0.06] text-[10px] uppercase tracking-[0.12em] text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Config</th>
                {COLUMNS.map((c) => (
                  <th key={c.key} title={c.title} className="px-3 py-3 text-right font-medium">{c.label}</th>
                ))}
                <th className="px-4 py-3 font-medium">Provenance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.04]">
              {series.map((s) => {
                const r = by(s.key)!
                return (
                  <tr key={r.file}>
                    <td className="px-4 py-3">
                      <span className="flex items-center gap-2 font-semibold text-white">
                        <span className="size-2.5 rounded-sm" style={{ background: s.color }} />
                        {r.meta.config}
                      </span>
                      <span className="block text-xs text-slate-500">{r.meta.description}</span>
                    </td>
                    {COLUMNS.map((c) => {
                      const v = num(r, c.key)
                      return (
                        <td key={c.key} className="tabular px-3 py-3 text-right font-mono text-slate-200">
                          {v == null ? '–' : c.fmt ? c.fmt(v) : v.toFixed(3)}
                        </td>
                      )
                    })}
                    <td className="px-4 py-3 font-mono text-[11px] leading-snug text-slate-500">
                      git {r.meta.git_sha}{r.meta.git_dirty ? ' (dirty)' : ''} · prompt {r.meta.prompt_hash ?? '–'}
                      <br />
                      data {r.meta.dataset_hash ?? '–'} · {r.meta.mode ?? '–'} · {fmtTime(r.meta.finished)}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}

export default function Results() {
  const results = useLoad(loadResults)
  // Test first: it is the unbiased result.
  const order = ['test', 'dev', 'train']
  const splits = [...new Set((results.data ?? []).map((r) => r.meta.split))].sort((a, b) => order.indexOf(a) - order.indexOf(b))
  return (
    <div className="space-y-6">
      <header className="animate-enter">
        <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.18em] text-indigo-300">
          <BarChart3 className="size-3.5" /> Evaluation
        </p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-white">How well does it find the root cause?</h1>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-400">
          The latest complete run per configuration, from <code className="font-mono text-slate-300">eval/run_eval.py</code>. Only
          numbers from completed runs appear here. C0 is the statistical baseline (no LLM), C1 a single agent, C2 the
          multi-agent workflow with the verifier. Dev was used for tuning, so dev numbers are optimistic; the test split is
          run once, frozen.
        </p>
      </header>
      <ErrorBox error={results.error} />
      {results.loading && !results.data && (
        <div className="grid gap-4 xl:grid-cols-3">
          <Skeleton className="h-72 xl:col-span-2" />
          <Skeleton className="h-72" />
        </div>
      )}
      {results.data?.length === 0 && <p className="text-sm text-slate-500">No evaluation results yet.</p>}
      {splits.map((split) => (
        <SplitResults key={split} split={split} rows={results.data!.filter((r) => r.meta.split === split)} />
      ))}
    </div>
  )
}
