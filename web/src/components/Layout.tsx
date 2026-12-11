import { useState } from 'react'
import { NavLink, Outlet } from 'react-router'

import { api, getInvite, setInvite } from '../api'
import { ConfigContext } from '../config'
import { useLoad } from '../hooks'
import { Badge } from './ui'

const link = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
    isActive ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-200/70 hover:text-slate-900'
  }`

function InviteField() {
  const [value, setValue] = useState(getInvite())
  return (
    <label className="flex items-center gap-2 text-xs text-slate-600">
      Invite code
      <input
        type="password"
        value={value}
        onChange={(e) => {
          setValue(e.target.value)
          setInvite(e.target.value)
        }}
        className="w-28 rounded border border-slate-300 px-2 py-1 text-xs focus:border-indigo-500 focus:outline-none"
      />
    </label>
  )
}

export default function Layout() {
  const cfg = useLoad(api.config)
  const mode = cfg.data?.llm_mode
  return (
    <ConfigContext.Provider value={cfg.data}>
      <div className="min-h-screen">
        <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur">
          <div className="mx-auto flex max-w-[1400px] items-center gap-6 px-6 py-3">
            <NavLink to="/" className="flex items-center gap-2">
              <span className="grid size-7 place-items-center rounded-md bg-indigo-600 text-sm font-bold text-white">IL</span>
              <span className="text-base font-semibold tracking-tight">IncidentLens</span>
            </NavLink>
            <nav className="flex gap-1">
              <NavLink to="/" end className={link}>Incidents</NavLink>
              <NavLink to="/investigations" className={link}>Investigations</NavLink>
              <NavLink to="/results" className={link}>Results</NavLink>
            </nav>
            <div className="ml-auto flex items-center gap-4">
              {cfg.data?.invite_required && <InviteField />}
              {cfg.error ? (
                <Badge tone="bad" title="Is the API server running on port 8000?">API unreachable</Badge>
              ) : mode === 'live' ? (
                <Badge tone="warn" title="New model calls are made and paid for (budget guard applies)">Live LLM</Badge>
              ) : mode ? (
                <Badge tone="info" title="Only cached model replies are replayed: runs cost $0">Replay mode · $0</Badge>
              ) : null}
            </div>
          </div>
        </header>
        <main className="mx-auto max-w-[1400px] px-6 py-6">
          <Outlet />
        </main>
      </div>
    </ConfigContext.Provider>
  )
}
