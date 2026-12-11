import { Check, Hourglass, Minus, X } from 'lucide-react'

import type { Stage, StageState } from '../pipeline'

const DOT: Record<StageState, string> = {
  pending: 'bg-slate-800 text-slate-500 ring-slate-700',
  active: 'bg-indigo-500 text-white ring-indigo-300/60 animate-glow',
  waiting: 'bg-amber-400 text-amber-950 ring-amber-200/60 animate-glow',
  done: 'bg-emerald-500/90 text-emerald-950 ring-emerald-300/40',
  failed: 'bg-rose-500 text-white ring-rose-300/50',
  skipped: 'bg-slate-800 text-slate-500 ring-slate-700',
}
const LABEL: Record<StageState, string> = {
  pending: 'text-slate-500',
  active: 'text-indigo-200',
  waiting: 'text-amber-200',
  done: 'text-slate-200',
  failed: 'text-rose-300',
  skipped: 'text-slate-600 line-through',
}
const SUB_DOT: Record<StageState, string> = {
  pending: 'bg-slate-700',
  active: 'bg-indigo-400 animate-pulse',
  waiting: 'bg-amber-400',
  done: 'bg-emerald-400',
  failed: 'bg-rose-400',
  skipped: 'bg-slate-700',
}

function Icon({ state, n }: { state: StageState; n: number }) {
  if (state === 'done') return <Check className="size-3.5" strokeWidth={3} />
  if (state === 'failed') return <X className="size-3.5" strokeWidth={3} />
  if (state === 'skipped') return <Minus className="size-3.5" />
  if (state === 'waiting') return <Hourglass className="size-3.5" />
  if (state === 'active') return <span className="size-2 animate-pulse rounded-full bg-white" />
  return <span className="text-[10px] font-semibold">{n}</span>
}

/** The multi-agent workflow as a horizontal stepper. */
export default function PipelineView({ stages }: { stages: Stage[] }) {
  return (
    <ol className="flex items-start overflow-x-auto pb-1">
      {stages.map((s, i) => {
        const next = stages[i + 1]
        const lineDone = s.state === 'done' && next && next.state !== 'pending'
        return (
          <li key={s.id} className="flex min-w-[112px] flex-1 items-start">
            <div className="flex flex-col items-center gap-1.5 text-center">
              <span className={`grid size-7 place-items-center rounded-full ring-2 transition-all duration-500 ${DOT[s.state]}`}>
                <Icon state={s.state} n={i + 1} />
              </span>
              <span className={`text-[11px] font-medium ${LABEL[s.state]}`}>{s.label}</span>
              {s.sub && (
                <span className="flex flex-col gap-0.5">
                  {s.sub.map((x) => (
                    <span key={x.id} className="flex items-center gap-1 text-[10px] text-slate-400">
                      <span className={`size-1.5 rounded-full ${SUB_DOT[x.state]}`} />
                      {x.label}
                      {x.count > 0 && <span className="tabular font-mono text-slate-500">·{x.count}</span>}
                    </span>
                  ))}
                </span>
              )}
            </div>
            {next && (
              <div className="mt-3.5 h-0.5 min-w-4 flex-1 overflow-hidden rounded-full bg-slate-800">
                <div className={`h-full bg-gradient-to-r from-emerald-400 to-emerald-500 transition-all duration-700 ${lineDone ? 'w-full' : 'w-0'}`} />
              </div>
            )}
          </li>
        )
      })}
    </ol>
  )
}
