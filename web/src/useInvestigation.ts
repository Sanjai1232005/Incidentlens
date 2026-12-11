import { useCallback, useEffect, useReducer, useRef, useState } from 'react'

import { api, type RunStatus } from './api'
import { initialTimeline, reduce, REFRESH_ON, type StreamEvent } from './timeline'

const EVENT_TYPES = [
  'started', 'step', 'evidence', 'awaiting_approval', 'decision', 'action', 'finished', 'error',
  'ping', 'snapshot',
]
const ACTIVE = new Set(['running', 'executing'])

/** Live view of one investigation: the SSE timeline plus the stored run state, refetched
 * after events that change it (and polled while the run is active, in case the stream drops). */
export function useInvestigation(runId: string) {
  const [timeline, dispatch] = useReducer(reduce, initialTimeline)
  const [run, setRun] = useState<RunStatus>()
  const [error, setError] = useState<unknown>(null)
  const [streamOpen, setStreamOpen] = useState(false)
  const pending = useRef<number | undefined>(undefined)

  const refresh = useCallback(() => {
    api
      .run(runId)
      .then((r) => {
        setRun(r)
        setError(null)
      })
      .catch(setError)
  }, [runId])

  const scheduleRefresh = useCallback(() => {
    window.clearTimeout(pending.current)
    pending.current = window.setTimeout(refresh, 250)
  }, [refresh])

  useEffect(() => {
    refresh()
    const es = new EventSource(api.streamUrl(runId))
    setStreamOpen(true)
    let closed = false
    const close = () => {
      closed = true
      es.close()
      setStreamOpen(false)
    }
    const onEvent = (msg: Event) => {
      // The server's "error" event shares its name with EventSource's connection-error
      // event; only the server's carries data.
      if (!(msg instanceof MessageEvent) || typeof msg.data !== 'string') {
        if (es.readyState === EventSource.CLOSED) close()
        return
      }
      const e = { ...(JSON.parse(msg.data) as StreamEvent), receivedAt: Date.now() }
      dispatch(e)
      if (REFRESH_ON.has(e.type)) scheduleRefresh()
      if (e.type === 'finished' || e.type === 'error' || e.type === 'snapshot') close()
    }
    for (const t of EVENT_TYPES) es.addEventListener(t, onEvent)
    return () => {
      if (!closed) close()
      window.clearTimeout(pending.current)
    }
  }, [runId, refresh, scheduleRefresh])

  // Poll while the run is active, and after a decision when there is no live stream.
  const active = run ? ACTIVE.has(run.status) : true
  useEffect(() => {
    if (!active) return
    const t = window.setInterval(refresh, streamOpen ? 4000 : 1500)
    return () => window.clearInterval(t)
  }, [active, streamOpen, refresh])

  return { run, timeline, error, refresh, streamOpen }
}
