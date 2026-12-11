import {
  Activity,
  Database,
  FileSearch,
  GitBranch,
  type LucideIcon,
  Network,
  ScrollText,
  Search,
  Waypoints,
} from 'lucide-react'
import type { ReactNode } from 'react'

import { STATUS_LABELS } from '../format'
import { SERIES_STYLE, seriesOf } from '../styles'
import type { Tone } from '../timeline'

const TONE_CLASSES: Record<Tone, string> = {
  neutral: 'bg-slate-500/10 text-slate-300 ring-slate-500/25',
  info: 'bg-sky-500/10 text-sky-300 ring-sky-500/25',
  good: 'bg-emerald-500/10 text-emerald-300 ring-emerald-500/25',
  warn: 'bg-amber-500/10 text-amber-300 ring-amber-500/25',
  bad: 'bg-rose-500/10 text-rose-300 ring-rose-500/25',
}

export function Badge({ tone = 'neutral', children, title, className = '' }: {
  tone?: Tone
  children: ReactNode
  title?: string
  className?: string
}) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${TONE_CLASSES[tone]} ${className}`}
    >
      {children}
    </span>
  )
}

const STATUS_TONES: Record<string, Tone> = {
  running: 'info',
  executing: 'info',
  awaiting_approval: 'warn',
  completed: 'good',
  rejected: 'neutral',
  failed: 'bad',
}

export function StatusBadge({ status }: { status: string }) {
  const live = status === 'running' || status === 'executing'
  return (
    <Badge tone={STATUS_TONES[status] ?? 'neutral'}>
      <span className="relative flex size-1.5">
        {live && <span className="absolute inline-flex size-full animate-ping rounded-full bg-current opacity-75" />}
        <span className="relative inline-flex size-1.5 rounded-full bg-current" />
      </span>
      {STATUS_LABELS[status] ?? status}
    </Badge>
  )
}

export function Card({ title, icon: Icon, actions, children, className = '', padded = true }: {
  title?: ReactNode
  icon?: LucideIcon
  actions?: ReactNode
  children: ReactNode
  className?: string
  padded?: boolean
}) {
  return (
    <section className={`rounded-xl bg-slate-900/60 shadow-lg shadow-black/20 ring-1 ring-white/[0.06] backdrop-blur-sm ${className}`}>
      {title && (
        <header className="flex items-center justify-between gap-2 border-b border-white/[0.06] px-4 py-3">
          <h2 className="flex items-center gap-2 text-[13px] font-semibold tracking-wide text-slate-200">
            {Icon && <Icon className="size-4 text-slate-400" />}
            {title}
          </h2>
          {actions}
        </header>
      )}
      <div className={padded ? 'p-4' : ''}>{children}</div>
    </section>
  )
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null
  const msg = error instanceof Error ? error.message : String(error)
  return (
    <div role="alert" className="rounded-lg bg-rose-500/10 px-3 py-2 text-sm text-rose-200 ring-1 ring-rose-500/25">
      {msg}
    </div>
  )
}

export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <p className="flex items-center gap-2 text-sm text-slate-400">
      <span className="size-3.5 animate-spin rounded-full border-2 border-slate-600 border-t-indigo-400" />
      {label}
    </p>
  )
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`animate-pulse rounded-lg bg-slate-800/60 ${className}`} />
}

export function EvidenceChip({ id, onClick, active, invalid }: {
  id: string
  onClick?: (id: string) => void
  active?: boolean
  invalid?: boolean
}) {
  const style = invalid
    ? 'bg-rose-500/10 text-rose-300 ring-rose-500/40 line-through'
    : active
      ? 'bg-indigo-500 text-white ring-indigo-400 shadow-md shadow-indigo-500/30'
      : (SERIES_STYLE[seriesOf(id)] ?? SERIES_STYLE.E)
  return (
    <button
      type="button"
      onClick={() => onClick?.(id)}
      title={invalid ? 'This ID is not in the evidence store' : `Show evidence ${id}`}
      className={`rounded-md px-1.5 py-0.5 font-mono text-[11px] font-medium ring-1 ring-inset transition-all ${style}`}
    >
      {id}
    </button>
  )
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="flex flex-col" title={hint}>
      <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-slate-500">{label}</span>
      <span className="tabular font-mono text-sm text-slate-100">{value}</span>
    </div>
  )
}

const TOOL_ICONS: Record<string, LucideIcon> = {
  get_incident_context: FileSearch,
  find_similar_incidents: Search,
  search_knowledge: Search,
  scan_metric_anomalies: Activity,
  summarize_logs: ScrollText,
  analyze_traces: Waypoints,
  get_service_graph: Network,
  query_telemetry_sql: Database,
}

export function ToolIcon({ tool, className = 'size-3.5' }: { tool: string; className?: string }) {
  const Icon = TOOL_ICONS[tool] ?? GitBranch
  return <Icon className={className} />
}

export function Tabs<T extends string>({ tabs, value, onChange }: {
  tabs: { id: T; label: string; count?: number }[]
  value: T
  onChange: (id: T) => void
}) {
  return (
    <div role="tablist" className="flex gap-1 rounded-lg bg-slate-950/60 p-1 ring-1 ring-white/[0.06]">
      {tabs.map((t) => (
        <button
          key={t.id}
          role="tab"
          type="button"
          aria-selected={value === t.id}
          onClick={() => onChange(t.id)}
          className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
            value === t.id ? 'bg-slate-800 text-white shadow-sm ring-1 ring-white/10' : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          {t.label}
          {t.count !== undefined && (
            <span className={`rounded px-1 text-[10px] ${value === t.id ? 'bg-indigo-500/30 text-indigo-200' : 'bg-slate-800 text-slate-400'}`}>
              {t.count}
            </span>
          )}
        </button>
      ))}
    </div>
  )
}

/** Confidence as a ring gauge (0..1). */
export function ConfidenceRing({ value, size = 72 }: { value: number; size?: number }) {
  const stroke = 6
  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  const pct = Math.max(0, Math.min(1, value))
  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }} title={`confidence ${value.toFixed(2)}`}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgb(51 65 85 / 0.6)" strokeWidth={stroke} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="url(#ring)"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${c * pct} ${c}`}
          style={{ transition: 'stroke-dasharray 0.8s cubic-bezier(0.2,0.8,0.2,1)' }}
        />
        <defs>
          <linearGradient id="ring" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#818cf8" />
            <stop offset="100%" stopColor="#22d3ee" />
          </linearGradient>
        </defs>
      </svg>
      <span className="tabular absolute font-mono text-base font-semibold text-white">{Math.round(pct * 100)}%</span>
    </div>
  )
}

export function Button({ children, onClick, disabled, variant = 'primary', type = 'button', className = '', title }: {
  children: ReactNode
  onClick?: () => void
  disabled?: boolean
  variant?: 'primary' | 'secondary' | 'success' | 'ghost'
  type?: 'button' | 'submit'
  className?: string
  title?: string
}) {
  const styles = {
    primary: 'bg-indigo-500 text-white shadow-lg shadow-indigo-500/20 hover:bg-indigo-400',
    success: 'bg-emerald-500 text-emerald-950 shadow-lg shadow-emerald-500/20 hover:bg-emerald-400',
    secondary: 'bg-slate-800 text-slate-100 ring-1 ring-white/10 hover:bg-slate-700',
    ghost: 'text-slate-300 hover:bg-slate-800 hover:text-white',
  }[variant]
  return (
    <button
      type={type}
      title={title}
      disabled={disabled}
      onClick={onClick}
      className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-semibold transition-all active:scale-[0.98] disabled:pointer-events-none disabled:opacity-40 ${styles} ${className}`}
    >
      {children}
    </button>
  )
}

export const inputClass =
  'rounded-lg bg-slate-950/70 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 ring-1 ring-white/10 focus:outline-none focus:ring-2 focus:ring-indigo-500/70'
