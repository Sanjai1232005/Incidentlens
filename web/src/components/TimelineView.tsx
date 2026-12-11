import { useEffect, useRef } from 'react'

import type { Entry } from '../timeline'
import { seriesOf } from '../styles'
import { ToolIcon } from './ui'

const DOT: Record<Entry['tone'], string> = {
  neutral: 'bg-slate-500',
  info: 'bg-sky-400',
  good: 'bg-emerald-400',
  warn: 'bg-amber-400',
  bad: 'bg-rose-400',
}
const SERIES_TEXT: Record<string, string> = {
  E: 'text-slate-300',
  M: 'text-sky-300',
  L: 'text-amber-300',
  T: 'text-violet-300',
}

const fmtAt = (ms?: number) => (ms === undefined ? '' : `+${(ms / 1000).toFixed(1)}s`)

export default function TimelineView({ entries, live, onEvidence, selected }: {
  entries: Entry[]
  live: boolean
  onEvidence: (id: string) => void
  selected: string | null
}) {
  const end = useRef<HTMLLIElement>(null)
  useEffect(() => {
    if (live) end.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [entries.length, live])

  if (entries.length === 0) {
    return <p className="text-sm text-slate-500">{live ? 'Waiting for the first event…' : 'No events.'}</p>
  }
  return (
    <ol className="relative max-h-[70vh] space-y-0.5 overflow-y-auto pr-1">
      <span className="absolute bottom-2 left-[9px] top-2 w-px bg-gradient-to-b from-slate-700 via-slate-700/60 to-transparent" />
      {entries.map((e) => {
        const isEvidence = e.evidenceId !== undefined
        const body = (
          <>
            <span className="relative z-10 mt-0.5 grid size-[19px] shrink-0 place-items-center rounded-full bg-slate-900 ring-1 ring-white/10">
              {isEvidence ? (
                <ToolIcon tool={e.tool ?? ''} className={`size-3 ${SERIES_TEXT[seriesOf(e.evidenceId!)] ?? 'text-slate-300'}`} />
              ) : (
                <span className={`size-2 rounded-full ${DOT[e.tone]}`} />
              )}
            </span>
            <span className="min-w-0 flex-1">
              <span className="flex items-baseline justify-between gap-2">
                <span className={isEvidence ? 'font-mono text-xs text-slate-200' : 'text-[13px] font-medium text-slate-100'}>
                  {e.title}
                </span>
                <span className="tabular shrink-0 font-mono text-[10px] text-slate-500">{fmtAt(e.at)}</span>
              </span>
              {e.detail && (
                <span className="block truncate font-mono text-[11px] text-slate-500" title={e.detail}>
                  {e.detail}
                </span>
              )}
            </span>
          </>
        )
        const cls = `flex w-full items-start gap-2.5 rounded-lg px-1 py-1.5 text-left transition-colors ${
          selected && e.evidenceId === selected ? 'bg-indigo-500/15 ring-1 ring-indigo-400/30' : ''
        }`
        return (
          <li key={e.key} className="animate-enter">
            {isEvidence ? (
              <button type="button" onClick={() => onEvidence(e.evidenceId!)} className={`${cls} hover:bg-white/[0.04]`}>
                {body}
              </button>
            ) : (
              <div className={cls}>{body}</div>
            )}
          </li>
        )
      })}
      {live && (
        <li ref={end} className="flex items-center gap-2.5 px-1 py-1.5">
          <span className="relative z-10 grid size-[19px] place-items-center">
            <span className="absolute size-3 animate-ping rounded-full bg-indigo-400/60" />
            <span className="size-2 rounded-full bg-indigo-400" />
          </span>
          <span className="text-xs text-slate-500">listening for events…</span>
        </li>
      )}
    </ol>
  )
}
