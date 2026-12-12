import { ArrowRight, UserCheck } from 'lucide-react'

import type { Proposal } from '../api'
import { Button } from './ui'

/** The approval step of a recording: shows what was proposed; nothing can be run from here. */
export default function RecordedApproval({ proposals, onContinue }: { proposals: Proposal[]; onContinue: () => void }) {
  return (
    <section className="animate-enter rounded-xl bg-gradient-to-br from-amber-500/[0.12] via-slate-900/80 to-slate-900/80 p-5 ring-1 ring-amber-400/30">
      <p className="flex items-center gap-2 text-sm font-semibold text-amber-100">
        <UserCheck className="size-4" /> The run paused here for a human decision
      </p>
      <p className="mt-1 max-w-3xl text-xs leading-relaxed text-slate-400">
        Nothing runs until a person approves it. In this recording a script approved both actions and they ran as a dry
        run, so no real issue was created.
      </p>
      <ul className="mt-4 grid gap-3 lg:grid-cols-2">
        {proposals.map((p) => (
          <li key={p.kind} className="rounded-lg bg-slate-950/60 p-3 ring-1 ring-white/[0.06]">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-500">{p.kind.replace('_', ' ')}</p>
            <p className="mt-1 text-sm font-medium text-slate-100">{p.title}</p>
            <details className="mt-2">
              <summary className="cursor-pointer text-xs text-indigo-300">Show full text</summary>
              <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-300">{p.body}</pre>
            </details>
          </li>
        ))}
      </ul>
      <Button variant="success" className="mt-4" onClick={onContinue}>
        Continue with the recorded approval <ArrowRight className="size-4" />
      </Button>
    </section>
  )
}
