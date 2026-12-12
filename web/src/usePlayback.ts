import { useCallback, useEffect, useMemo, useState } from 'react'

import { delayBefore, pausePoint, type Recording, stateAt } from './recording'

/** Plays a recording frame by frame. It stops at the approval step until the viewer continues. */
export function usePlayback(rec: Recording) {
  const total = rec.frames.length
  const [count, setCount] = useState(1)
  const [playing, setPlaying] = useState(true)
  const [speed, setSpeed] = useState(1)
  const pause = useMemo(() => pausePoint(rec), [rec])
  const atPause = pause !== null && count === pause.count
  const running = playing && !atPause && count < total

  useEffect(() => {
    if (!running) return
    const t = window.setTimeout(() => setCount((c) => Math.min(total, c + 1)), delayBefore(rec, count, speed))
    return () => window.clearTimeout(t)
  }, [running, rec, count, speed, total])

  const state = useMemo(() => stateAt(rec, count), [rec, count])
  const toggle = useCallback(() => setPlaying((p) => !p), [])
  const seek = useCallback((n: number) => setCount(Math.max(1, Math.min(total, n))), [total])
  /** Move past the approval step. */
  const proceed = useCallback(() => {
    setCount((c) => Math.min(total, c + 1))
    setPlaying(true)
  }, [total])
  const restart = useCallback(() => {
    setCount(1)
    setPlaying(true)
  }, [])

  return { ...state, count, total, playing, running, atPause, pause, speed, setSpeed, toggle, seek, proceed, restart }
}
