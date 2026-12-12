# IncidentLens web UI

React 19 + Vite + TypeScript single-page app for the IncidentLens API: incidents, a live
investigation view (timeline, hypotheses with clickable citations, verifier, investigator
findings, evidence viewer, cost), the human approval step, and evaluation results.

```bash
npm ci
npm run dev        # http://localhost:5173, proxies /api to the API on 127.0.0.1:8000
npm test           # Vitest (timeline, workflow stages, recordings, JSON highlighter)
npm run build      # type-check + static build into dist/
```

Start the API first: `uv run python -m incidentlens.api --port 8000` from the repo root. It
runs in replay mode (`API_LLM_MODE=cache-only`) unless told otherwise, so the UI costs $0.

A deployed build calls the API at `VITE_API_BASE` (set at build time); the API must then list
the UI's origin in `API_CORS_ORIGINS`. Routes are client-side, so the static host must serve
`index.html` for unknown paths.

**Recordings** (`/recordings`) need no API: they are static JSON in `public/recordings/`, written
by `uv run python -m incidentlens.recordings`. `src/recording.ts` (pure, tested) rebuilds the run
state at any frame, and `src/usePlayback.ts` is the player clock. Live and recorded runs share
`src/components/InvestigationView.tsx`.

Layout: `src/api.ts` (typed client), `src/timeline.ts` (stream events to timeline entries,
pure and tested), `src/useInvestigation.ts` (SSE + status refresh), `src/pages/`,
`src/components/`.
