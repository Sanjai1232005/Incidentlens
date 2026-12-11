import type { Entry } from '../timeline'

const DOT: Record<Entry['tone'], string> = {
  neutral: 'bg-slate-300',
  info: 'bg-sky-500',
  good: 'bg-emerald-500',
  warn: 'bg-amber-500',
  bad: 'bg-rose-500',
}

export default function TimelineView({ entries, live, onEvidence, selected }: {
  entries: Entry[]
  live: boolean
  onEvidence: (id: string) => void
  selected: string | null
}) {
  if (entries.length === 0) {
    return <p className="text-sm text-slate-500">{live ? 'Waiting for the first event…' : 'No events.'}</p>
  }
  return (
    <ol className="relative space-y-0.5 border-l border-slate-200 pl-4">
      {entries.map((e) => {
        const clickable = e.evidenceId !== undefined
        const Tag = clickable ? 'button' : 'div'
        return (
          <li key={e.key} className="relative">
            <span className={`absolute -left-[21px] top-2.5 size-2.5 rounded-full ring-2 ring-white ${DOT[e.tone]}`} />
            <Tag
              {...(clickable ? { type: 'button' as const, onClick: () => onEvidence(e.evidenceId!) } : {})}
              className={`block w-full rounded px-2 py-1 text-left ${
                clickable ? 'hover:bg-indigo-50' : ''
              } ${selected && e.evidenceId === selected ? 'bg-indigo-50' : ''}`}
            >
              <span className={`text-sm ${e.kind === 'evidence' ? 'font-mono text-xs text-slate-800' : 'font-medium text-slate-800'}`}>
                {e.title}
              </span>
              {e.detail && <span className="block truncate text-xs text-slate-500" title={e.detail}>{e.detail}</span>}
            </Tag>
          </li>
        )
      })}
      {live && (
        <li className="relative">
          <span className="absolute -left-[21px] top-2.5 size-2.5 animate-ping rounded-full bg-sky-400" />
          <span className="px-2 text-xs text-slate-500">listening…</span>
        </li>
      )}
    </ol>
  )
}
