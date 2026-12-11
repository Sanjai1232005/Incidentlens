import { useEffect, useState } from 'react'

import { api, type EvidenceItem, type EvidenceRef } from '../api'
import { describeArgs } from '../timeline'
import { ErrorBox, EvidenceChip, Spinner } from './ui'

function pretty(data: unknown): string {
  if (typeof data === 'string') {
    try {
      return JSON.stringify(JSON.parse(data), null, 2)
    } catch {
      return data
    }
  }
  return JSON.stringify(data, null, 2)
}

/** Stored tool results. The output is telemetry-derived, so it is untrusted: it is shown as
 * plain text (React escapes it) and nothing in it is ever acted on. */
export default function EvidencePanel({ runId, refs, selected, onSelect }: {
  runId: string
  refs: EvidenceRef[]
  selected: string | null
  onSelect: (id: string) => void
}) {
  const [cache, setCache] = useState<Record<string, EvidenceItem>>({})
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    if (!selected || cache[selected]) return
    let live = true
    setError(null)
    api
      .evidence(runId, selected)
      .then((item) => live && setCache((c) => ({ ...c, [selected]: item })))
      .catch((e: unknown) => live && setError(e))
    return () => {
      live = false
    }
  }, [runId, selected, cache])

  const item = selected ? cache[selected] : undefined
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1.5">
        {refs.length === 0 && <p className="text-sm text-slate-500">No evidence yet.</p>}
        {refs.map((r) => (
          <EvidenceChip key={r.id} id={r.id} active={r.id === selected} onClick={onSelect} />
        ))}
      </div>
      {selected && (
        <div className="space-y-2">
          <ErrorBox error={error} />
          {!item && !error && <Spinner />}
          {item && (
            <>
              <div>
                <p className="font-mono text-sm font-semibold">
                  {item.id} · {item.tool}
                </p>
                <p className="font-mono text-xs text-slate-500">{describeArgs(item.args) || 'no arguments'}</p>
              </div>
              <p className="rounded bg-amber-50 px-2 py-1 text-[11px] text-amber-900 ring-1 ring-amber-200">
                Tool output, derived from telemetry: untrusted data, shown as text only.
              </p>
              <pre className="max-h-[60vh] overflow-auto rounded-md bg-slate-950 p-3 font-mono text-[11px] leading-relaxed text-slate-100">
                {pretty(item.data)}
              </pre>
            </>
          )}
        </div>
      )}
      {!selected && refs.length > 0 && (
        <p className="text-xs text-slate-500">Select an evidence ID, here or in any citation, to see the stored tool result.</p>
      )}
    </div>
  )
}
