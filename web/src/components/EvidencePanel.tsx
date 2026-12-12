import { Check, Copy, ShieldAlert } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'

import { type EvidenceItem, type EvidenceRef } from '../api'
import { tokenize, type TokenKind } from '../jsonTokens'
import { describeArgs } from '../timeline'
import { ErrorBox, EvidenceChip, Spinner, ToolIcon } from './ui'

const TOKEN_CLASS: Record<TokenKind, string> = {
  key: 'text-sky-300',
  string: 'text-emerald-300',
  number: 'text-amber-300',
  literal: 'text-fuchsia-300',
  plain: 'text-slate-400',
}
const GROUPS = [
  { prefix: 'E', label: 'Triage' },
  { prefix: 'M', label: 'Metrics' },
  { prefix: 'L', label: 'Logs' },
  { prefix: 'T', label: 'Traces' },
]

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
export default function EvidencePanel({ load, refs, selected, onSelect }: {
  load: (id: string) => Promise<EvidenceItem>
  refs: EvidenceRef[]
  selected: string | null
  onSelect: (id: string) => void
}) {
  const [cache, setCache] = useState<Record<string, EvidenceItem>>({})
  const [error, setError] = useState<unknown>(null)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!selected || cache[selected]) return
    let live = true
    setError(null)
    load(selected)
      .then((item) => live && setCache((c) => ({ ...c, [selected]: item })))
      .catch((e: unknown) => live && setError(e))
    return () => {
      live = false
    }
  }, [load, selected, cache])

  const item = selected ? cache[selected] : undefined
  const text = useMemo(() => (item ? pretty(item.data) : ''), [item])
  const tokens = useMemo(() => tokenize(text), [text])
  const ref = refs.find((r) => r.id === selected)

  return (
    <div className="space-y-4">
      {refs.length === 0 && <p className="text-sm text-slate-500">No evidence yet.</p>}
      <div className="space-y-2">
        {GROUPS.map((g) => {
          const mine = refs.filter((r) => r.id.replace(/\d+$/, '') === g.prefix)
          if (!mine.length) return null
          return (
            <div key={g.prefix} className="flex items-center gap-2">
              <span className="w-14 shrink-0 text-[10px] font-medium uppercase tracking-wider text-slate-500">{g.label}</span>
              <span className="flex flex-wrap gap-1.5">
                {mine.map((r) => (
                  <EvidenceChip key={r.id} id={r.id} active={r.id === selected} invalid={false} onClick={onSelect} />
                ))}
              </span>
            </div>
          )
        })}
      </div>

      {selected ? (
        <div className="animate-enter space-y-3" key={selected}>
          <div className="flex items-start gap-3 rounded-lg bg-slate-950/50 p-3 ring-1 ring-white/[0.05]">
            <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-indigo-500/15 text-indigo-300 ring-1 ring-indigo-400/20">
              <ToolIcon tool={item?.tool ?? ref?.tool ?? ''} className="size-4" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="font-mono text-sm font-semibold text-white">
                {selected} <span className="font-normal text-slate-400">· {item?.tool ?? ref?.tool}</span>
              </p>
              <p className="truncate font-mono text-[11px] text-slate-500" title={describeArgs(item?.args ?? ref?.args)}>
                {describeArgs(item?.args ?? ref?.args) || 'no arguments'}
              </p>
            </div>
            {item && (
              <button
                type="button"
                title="Copy JSON"
                onClick={() => {
                  void navigator.clipboard.writeText(text).then(() => {
                    setCopied(true)
                    window.setTimeout(() => setCopied(false), 1200)
                  })
                }}
                className="rounded-md p-1.5 text-slate-400 hover:bg-white/5 hover:text-white"
              >
                {copied ? <Check className="size-4 text-emerald-400" /> : <Copy className="size-4" />}
              </button>
            )}
          </div>
          <p className="flex items-center gap-1.5 text-[11px] text-amber-300/90">
            <ShieldAlert className="size-3.5" /> Tool output derived from telemetry: untrusted data, shown as text only.
          </p>
          <ErrorBox error={error} />
          {!item && !error && <Spinner />}
          {item && (
            <pre className="max-h-[58vh] overflow-auto rounded-lg bg-[#0a0f1c] p-3 font-mono text-[11px] leading-relaxed ring-1 ring-white/[0.06]">
              {tokens.map((t, i) => (
                <span key={i} className={TOKEN_CLASS[t.kind]}>{t.text}</span>
              ))}
            </pre>
          )}
        </div>
      ) : (
        refs.length > 0 && (
          <div className="rounded-lg border border-dashed border-white/10 p-6 text-center">
            <p className="text-sm text-slate-400">Select an evidence ID</p>
            <p className="mt-1 text-xs text-slate-500">here, in the timeline, or in any citation to inspect the stored tool result.</p>
          </div>
        )
      )}
    </div>
  )
}
