import { FilmIcon, Pause, Play, RotateCcw } from 'lucide-react'

import { SPEEDS } from '../recording'
import type { usePlayback } from '../usePlayback'
import { Button } from './ui'

export default function PlaybackBar({ p }: { p: ReturnType<typeof usePlayback> }) {
  const ended = p.count >= p.total
  return (
    <section aria-label="Playback" className="sticky top-3 z-20 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl bg-slate-900/95 px-4 py-3 shadow-xl shadow-black/30 ring-1 ring-indigo-400/25 backdrop-blur">
      <span className="flex items-center gap-1.5 text-xs font-semibold text-indigo-200">
        <FilmIcon className="size-4" /> Recording
      </span>
      {ended ? (
        <Button onClick={p.restart}><RotateCcw className="size-4" /> Replay</Button>
      ) : (
        <Button onClick={p.toggle} disabled={p.atPause} title={p.atPause ? 'Waiting at the approval step' : undefined}>
          {p.running ? <Pause className="size-4" /> : <Play className="size-4" />} {p.running ? 'Pause' : 'Play'}
        </Button>
      )}
      <input
        type="range"
        min={1}
        max={p.total}
        value={p.count}
        onChange={(e) => p.seek(Number(e.target.value))}
        aria-label="Position in the recording"
        className="min-w-32 flex-1 accent-indigo-500"
      />
      <span className="tabular w-14 text-right font-mono text-[11px] text-slate-400">{p.count} / {p.total}</span>
      <div className="flex rounded-lg bg-slate-950/60 p-1 ring-1 ring-white/[0.06]" role="group" aria-label="Speed">
        {SPEEDS.map((s) => (
          <button
            key={s}
            type="button"
            aria-pressed={p.speed === s}
            onClick={() => p.setSpeed(s)}
            className={`rounded-md px-2 py-0.5 text-xs font-medium ${p.speed === s ? 'bg-slate-700 text-white' : 'text-slate-400 hover:text-slate-200'}`}
          >
            {s}×
          </button>
        ))}
      </div>
    </section>
  )
}
