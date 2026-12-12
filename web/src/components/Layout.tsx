import { BarChart3, Film, KeyRound, ListChecks, Radar, ShieldCheck, Siren } from 'lucide-react'
import { useState } from 'react'
import { NavLink, Outlet } from 'react-router'

import { api, type ApiConfig, getInvite, setInvite } from '../api'
import { ConfigContext } from '../config'
import { useLoad } from '../hooks'
import { STATIC_SITE } from '../staticFile'

const ALL_NAV = [
  { to: '/', label: 'Incidents', icon: Siren, end: true },
  { to: '/investigations', label: 'Investigations', icon: ListChecks, end: false },
  { to: '/recordings', label: 'Recordings', icon: Film, end: false },
  { to: '/results', label: 'Results', icon: BarChart3, end: false },
]

const NAV = STATIC_SITE ? ALL_NAV.filter((n) => n.to === '/recordings' || n.to === '/results') : ALL_NAV
const loadConfig = (): Promise<ApiConfig | undefined> => (STATIC_SITE ? Promise.resolve(undefined) : api.config())

function InviteField() {
  const [value, setValue] = useState(getInvite())
  return (
    <label className="block space-y-1">
      <span className="flex items-center gap-1 text-[10px] font-medium uppercase tracking-[0.12em] text-slate-500">
        <KeyRound className="size-3" /> Invite code
      </span>
      <input
        type="password"
        value={value}
        onChange={(e) => {
          setValue(e.target.value)
          setInvite(e.target.value)
        }}
        className="w-full rounded-md bg-slate-950/70 px-2 py-1 text-xs ring-1 ring-white/10 focus:outline-none focus:ring-indigo-500/70"
      />
    </label>
  )
}

function ModeCard({ mode, error }: { mode?: string; error: unknown }) {
  if (error) {
    return (
      <div className="rounded-lg bg-rose-500/10 p-3 ring-1 ring-rose-500/25">
        <p className="text-xs font-semibold text-rose-200">API unreachable</p>
        <p className="mt-0.5 text-[11px] text-rose-300/80">Recordings still work without it.</p>
      </div>
    )
  }
  if (!mode) return null
  const live = mode === 'live'
  return (
    <div className={`rounded-lg p-3 ring-1 ${live ? 'bg-amber-500/10 ring-amber-500/25' : 'bg-emerald-500/[0.07] ring-emerald-500/20'}`}>
      <p className={`flex items-center gap-1.5 text-xs font-semibold ${live ? 'text-amber-200' : 'text-emerald-200'}`}>
        <span className={`size-1.5 rounded-full ${live ? 'bg-amber-400' : 'bg-emerald-400'}`} />
        {live ? 'Live LLM' : 'Replay mode · $0'}
      </p>
      <p className="mt-1 text-[11px] leading-snug text-slate-400">
        {live ? 'New model calls are paid; the budget guard applies.' : 'Only cached model replies are replayed. Nothing is spent.'}
      </p>
    </div>
  )
}

export default function Layout() {
  const cfg = useLoad(loadConfig)
  return (
    <ConfigContext.Provider value={cfg.data}>
      <div className="flex min-h-screen">
        <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-white/[0.06] bg-slate-950/70 px-4 py-5 backdrop-blur md:flex">
          <NavLink to="/" className="flex items-center gap-2.5 px-2">
            <span className="grid size-8 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-cyan-500 shadow-lg shadow-indigo-500/30">
              <Radar className="size-4.5 text-white" />
            </span>
            <span>
              <span className="block text-sm font-semibold tracking-tight text-white">IncidentLens</span>
              <span className="block text-[11px] text-slate-500">Evidence-grounded RCA</span>
            </span>
          </NavLink>
          <nav className="mt-8 space-y-1">
            {NAV.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  `group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-indigo-500/15 text-white ring-1 ring-indigo-400/20'
                      : 'text-slate-400 hover:bg-white/[0.04] hover:text-slate-100'
                  }`
                }
              >
                <Icon className="size-4" />
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="mt-auto space-y-3">
            {cfg.data?.invite_required && <InviteField />}
            {STATIC_SITE && (
              <div className="rounded-lg bg-indigo-500/10 p-3 ring-1 ring-indigo-400/20">
                <p className="text-xs font-semibold text-indigo-200">Recorded demo</p>
                <p className="mt-1 text-[11px] leading-snug text-slate-400">Real runs, replayed from files. No server or model is running.</p>
              </div>
            )}
            <ModeCard mode={cfg.data?.llm_mode} error={cfg.error} />
            <p className="flex items-center gap-1.5 px-1 text-[11px] text-slate-500">
              <ShieldCheck className="size-3.5" /> Actions run only after approval
            </p>
          </div>
        </aside>

        <div className="min-w-0 flex-1">
          {/* compact top bar on small screens */}
          <header className="flex items-center gap-3 border-b border-white/[0.06] px-4 py-3 md:hidden">
            <Radar className="size-5 text-indigo-400" />
            <span className="font-semibold">IncidentLens</span>
            <nav className="ml-auto flex gap-3 text-sm">
              {NAV.map(({ to, label, end }) => (
                <NavLink key={to} to={to} end={end} className={({ isActive }) => (isActive ? 'text-white' : 'text-slate-400')}>
                  {label}
                </NavLink>
              ))}
            </nav>
          </header>
          <main className="mx-auto max-w-[1500px] px-5 py-6 lg:px-8">
            <Outlet />
          </main>
        </div>
      </div>
    </ConfigContext.Provider>
  )
}
