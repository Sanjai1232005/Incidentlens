// Small SVG charts for the results page. Colours follow the configuration (never its rank):
// slots 1-3 of the dataviz reference palette, dark steps, validated on this surface.
import { useState } from 'react'


export interface Series {
  key: string
  label: string
  color: string
}

export function Legend({ series }: { series: Series[] }) {
  return (
    <div className="flex flex-wrap gap-4 text-xs text-slate-300">
      {series.map((s) => (
        <span key={s.key} className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm" style={{ background: s.color }} />
          {s.label}
        </span>
      ))}
    </div>
  )
}

interface Tip {
  x: number
  y: number
  title: string
  value: string
}

function Tooltip({ tip }: { tip: Tip | null }) {
  if (!tip) return null
  return (
    <div
      className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md bg-slate-950 px-2 py-1 text-xs shadow-lg ring-1 ring-white/10"
      style={{ left: tip.x, top: tip.y - 6 }}
    >
      <span className="block text-slate-400">{tip.title}</span>
      <span className="tabular font-mono font-semibold text-slate-100">{tip.value}</span>
    </div>
  )
}

/** Grouped vertical bars on a shared 0..1 scale: one group per metric, one bar per series. */
export function GroupedBars({ groups, series, values, height = 220 }: {
  groups: { key: string; label: string }[]
  series: Series[]
  values: (group: string, series: string) => number | null
  height?: number
}) {
  const [tip, setTip] = useState<Tip | null>(null)
  const W = 640
  const pad = { l: 36, r: 8, t: 12, b: 28 }
  const plotW = W - pad.l - pad.r
  const plotH = height - pad.t - pad.b
  const groupW = plotW / groups.length
  const barW = Math.min(30, (groupW * 0.7 - 2 * (series.length - 1)) / series.length)
  const clusterW = barW * series.length + 2 * (series.length - 1)
  const y = (v: number) => pad.t + plotH * (1 - v)

  return (
    <div className="relative" onMouseLeave={() => setTip(null)}>
      <svg viewBox={`0 0 ${W} ${height}`} className="w-full" role="img" aria-label="Accuracy by configuration">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} stroke="rgb(148 163 184 / 0.12)" strokeDasharray={t === 0 ? undefined : '2 4'} />
            <text x={pad.l - 8} y={y(t)} dy="0.32em" textAnchor="end" className="fill-slate-500 font-mono text-[10px]">{t.toFixed(2)}</text>
          </g>
        ))}
        {groups.map((g, gi) => {
          const x0 = pad.l + gi * groupW + (groupW - clusterW) / 2
          return (
            <g key={g.key}>
              {series.map((s, si) => {
                const v = values(g.key, s.key)
                if (v == null) return null
                const x = x0 + si * (barW + 2)
                const h = Math.max(plotH * v, 1)
                const top = y(v)
                const r = Math.min(4, barW / 2, h)
                // rounded at the data end only, square on the baseline
                const d = `M${x},${y(0)} V${top + r} Q${x},${top} ${x + r},${top} H${x + barW - r} Q${x + barW},${top} ${x + barW},${top + r} V${y(0)} Z`
                return (
                  <g key={s.key}>
                    <path d={d} fill={s.color} opacity={tip && tip.title !== `${s.label} · ${g.label}` ? 0.55 : 1} className="transition-opacity" />
                    {/* hit target taller and wider than the mark */}
                    <rect
                      x={x - 1}
                      y={pad.t}
                      width={barW + 2}
                      height={plotH}
                      fill="transparent"
                      onMouseEnter={(e) => {
                        const box = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect()
                        const k = box.width / W
                        setTip({ x: (x + barW / 2) * k, y: top * k, title: `${s.label} · ${g.label}`, value: v.toFixed(3) })
                      }}
                    />
                  </g>
                )
              })}
              <text x={pad.l + gi * groupW + groupW / 2} y={height - 8} textAnchor="middle" className="fill-slate-300 text-[11px] font-medium">
                {g.label}
              </text>
            </g>
          )
        })}
      </svg>
      <Tooltip tip={tip} />
    </div>
  )
}

/** Horizontal bars for one measure, one bar per series, value labelled at the bar end. */
export function MeasureBars({ series, values, format, max }: {
  series: Series[]
  values: (series: string) => number | null
  format: (v: number) => string
  max?: number
}) {
  const nums = series.map((s) => values(s.key) ?? 0)
  const top = max ?? Math.max(...nums, 1e-9)
  return (
    <ul className="space-y-2.5">
      {series.map((s) => {
        const v = values(s.key)
        const pct = v == null ? 0 : Math.max((v / top) * 100, v > 0 ? 1.5 : 0)
        return (
          <li key={s.key} className="grid grid-cols-[44px_1fr_72px] items-center gap-3 text-xs" title={`${s.label}: ${v == null ? '–' : format(v)}`}>
            <span className="font-medium text-slate-300">{s.key}</span>
            <span className="h-2.5 overflow-hidden rounded-r bg-slate-800/60">
              <span className="block h-full rounded-r transition-all duration-700" style={{ width: `${pct}%`, background: s.color }} />
            </span>
            <span className="tabular text-right font-mono text-slate-200">{v == null ? '–' : format(v)}</span>
          </li>
        )
      })}
    </ul>
  )
}
