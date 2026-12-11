import type { ReactNode } from 'react'

import { STATUS_LABELS } from '../format'
import type { Tone } from '../timeline'

const TONE_CLASSES: Record<Tone, string> = {
  neutral: 'bg-slate-100 text-slate-700 ring-slate-200',
  info: 'bg-sky-50 text-sky-800 ring-sky-200',
  good: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  warn: 'bg-amber-50 text-amber-900 ring-amber-200',
  bad: 'bg-rose-50 text-rose-800 ring-rose-200',
}

export function Badge({ tone = 'neutral', children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${TONE_CLASSES[tone]}`}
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
  return (
    <Badge tone={STATUS_TONES[status] ?? 'neutral'}>
      {(status === 'running' || status === 'executing') && (
        <span className="size-1.5 animate-pulse rounded-full bg-sky-500" />
      )}
      {STATUS_LABELS[status] ?? status}
    </Badge>
  )
}

export function Card({ title, actions, children, className = '' }: {
  title?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`rounded-lg border border-slate-200 bg-white shadow-sm ${className}`}>
      {title && (
        <header className="flex items-center justify-between gap-2 border-b border-slate-100 px-4 py-2.5">
          <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
          {actions}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  )
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null
  const msg = error instanceof Error ? error.message : String(error)
  return (
    <div role="alert" className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">
      {msg}
    </div>
  )
}

export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return <p className="animate-pulse text-sm text-slate-500">{label}</p>
}

export function EvidenceChip({ id, onClick, active, invalid }: {
  id: string
  onClick?: (id: string) => void
  active?: boolean
  invalid?: boolean
}) {
  return (
    <button
      type="button"
      onClick={() => onClick?.(id)}
      title={invalid ? 'This ID is not in the evidence store' : `Show evidence ${id}`}
      className={`rounded px-1.5 py-0.5 font-mono text-xs ring-1 ring-inset transition-colors ${
        invalid
          ? 'bg-rose-50 text-rose-700 ring-rose-300 line-through'
          : active
            ? 'bg-indigo-600 text-white ring-indigo-600'
            : 'bg-indigo-50 text-indigo-700 ring-indigo-200 hover:bg-indigo-100'
      }`}
    >
      {id}
    </button>
  )
}

export function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-col">
      <span className="text-[11px] uppercase tracking-wide text-slate-500">{label}</span>
      <span className="font-mono text-sm text-slate-900">{value}</span>
    </div>
  )
}
