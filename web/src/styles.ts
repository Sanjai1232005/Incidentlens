/** Evidence ID series: E = triage/single, M = metrics, L = logs, T = traces investigator. */
export const SERIES_STYLE: Record<string, string> = {
  E: 'text-slate-200 ring-slate-400/30 bg-slate-400/10 hover:bg-slate-400/20',
  M: 'text-sky-300 ring-sky-400/30 bg-sky-400/10 hover:bg-sky-400/20',
  L: 'text-amber-300 ring-amber-400/30 bg-amber-400/10 hover:bg-amber-400/20',
  T: 'text-violet-300 ring-violet-400/30 bg-violet-400/10 hover:bg-violet-400/20',
}
export const seriesOf = (id: string) => id.replace(/\d+$/, '')

// Chart series colours, by configuration (see index.css).
export const SERIES_COLORS = ['var(--color-series-1)', 'var(--color-series-2)', 'var(--color-series-3)']
