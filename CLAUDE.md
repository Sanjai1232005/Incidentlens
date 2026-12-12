# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Status

This repository is **IncidentLens**, and as of 2026-12-12 Days 1–18 are done (Day 18's real GitHub issue is tested only against a fake GitHub until the user creates a demo repo and token): scaffold, data loader, clock, alert, the metric, log, trace, graph and sandboxed SQL tools in `src/incidentlens/telemetry/`, the MCP server in `src/incidentlens/mcp_server/` (see `docs/mcp.md`), the knowledge base in `knowledge/` (36 docs, train split only; see `knowledge/README.md`), hybrid retrieval in `src/incidentlens/retrieval/` (BM25 + pgvector + RRF + cross-encoder; MCP tools `search_knowledge`, `find_similar_incidents`), the LLM client in `src/incidentlens/llm/` (budget guard, disk cache in `.cache/llm`, `llm_calls` ledger, Langfuse SDK tracing) the single-agent baseline in `src/incidentlens/agents/single_agent.py` (own tool loop over MCP; no langchain-mcp-adapters), the multi-agent LangGraph workflow in `src/incidentlens/agents/multi_agent.py` with the verifier in `agents/verifier.py` (code checks + LLM critique; re-plan decided in code, max 2) (shared runtime in `agents/runtime.py`; per-investigator evidence ID series E/M/L/T keep reruns cacheable), and the evidence store + citation validator in `src/incidentlens/evidence/` (tables `investigations`, `evidence`, `reports`; errors reject a report, warnings don't; one repair round), the FastAPI + SSE API in `src/incidentlens/api/` with the approval interrupt and Postgres checkpointer, the React UI in `web/` (Day 17; see `web/README.md`), the real approved actions in `agents/executors.py` and static recordings from `src/incidentlens/recordings.py` (Day 18). Train and dev telemetry are both prepared locally (60 incidents). Everything below comes from the project plan, which is the source of truth for scope, schedule and design. A condensed markdown copy is in `docs/plan/` as five files (start at `docs/plan/1-overview.md`; the day-by-day schedule is in `4-schedule-and-deployment.md`); the original is `C:\Users\sanja\Documents\IncidentLens_Project_Plan.pdf`. Once code lands, update this file to match what was actually built and remove anything that turned out differently.

IncidentLens is an evidence-grounded multi-agent system for incident root-cause analysis (RCA). It replays recorded failures from the RCAEval RE2 Online Boutique benchmark and identifies the root-cause service and fault type (cpu / memory / disk / delay / loss / socket). Every claim must cite stored evidence. It proposes a remediation that runs only after human approval, and is measured against baselines.

## Commands

Public site (Day 19): Terraform in `infra/site/` (local state file, gitignored: never delete it), published with `uv run python scripts/deploy_site.py`. Served from a public S3 bucket until AWS verifies the account for CloudFront (then `use_cloudfront = true`). The static build (`VITE_STATIC=1`) has no API: recordings + `web/public/results.json` (from `uv run python -m eval.export_results`). Final test results exist (2026-12-12): never rerun or tune on test. The EC2 live demo is still planned.

- Install deps: `uv sync`
- Local infra (Postgres 16 + pgvector): `docker compose up -d --wait`. It listens on **localhost:5433**, because the user has a separate native Postgres on 5432; don't touch that one. CI's Postgres service uses 5432. If `docker` isn't on PATH in Git Bash, prepend `/c/Program Files/Docker/Docker/resources/bin`.
- Unit tests only (no Docker): `uv run pytest -m "not integration"`
- Lint / types: `uv run ruff check .`, `uv run mypy src`
- Tests: `uv run pytest`; single test: `uv run pytest tests/unit/test_x.py::test_name`
- MCP server: `uv run python -m incidentlens.mcp_server` (stdio, no token) or `... --http` (http://127.0.0.1:8765/mcp, needs `MCP_TOKEN` ≥32 chars in `.env`). Use `npx @modelcontextprotocol/inspector@latest`; the cached 0.15 can't send headers.
- Ingest knowledge base into Postgres (idempotent, only changed chunks re-embedded): `uv run python -m incidentlens.retrieval.ingest [--query "..."]`. Models (~150 MB) cache in `.cache/fastembed`. Tests marked `models` use the real models and are skipped in CI.
- Use `127.0.0.1`, not `localhost`, in DATABASE_URL: on Windows `localhost` tries IPv6 first and each connection waits out the 5 s timeout.
- Retrieval evaluation: `uv run python -m eval.retrieval_eval` (4 modes x 3 variants; writes `eval/results/retrieval.{md,json}`; needs Postgres + models). The query set `eval/retrieval_queries.json` is frozen: don't tune retrieval on it and then report it as unbiased.
- Knowledge base: `uv run python -m eval.kb_facts --summary` (train-only facts), then `uv run python -m eval.kb_postmortems` (regenerates `knowledge/postmortems/`; analysis text lives in that script). `src/incidentlens/retrieval/corpus.py` parses and validates front matter.
- API server: `uv run python -m incidentlens.api --port 8000` (FastAPI + SSE, approval workflow, Postgres checkpointer). `API_LLM_MODE` defaults to `cache-only` (never spends); set `live` deliberately. On Windows it runs on the selector event loop (psycopg async needs it); async Postgres tests must use the selector loop too.
- Multi-agent investigation (paid; `--live`): `uv run python -m incidentlens.agents.multi_agent <incident_id> --live` (about $0.015/run).
- Single-agent investigation (paid; refuses without `--live`): `uv run python -m incidentlens.agents.single_agent <incident_id> --live`. About $0.0074 per uncached run; an identical rerun is served from `.cache/llm` for $0. Ask the user before any paid run that isn't already agreed.
- Every LLM call sends an explicit `reasoning.effort` (`LLM_REASONING_EFFORT`, default low): Haiku 5.5 otherwise reasons at medium effort inside `max_tokens` and truncates answers. Keep it identical across agents being compared.
- Telemetry tool output must be deterministic (sorts need name tie-breakers): prompts include it, so any nondeterminism breaks the disk cache and reproducibility.
- Tests use `llm/fake.py` (FakeTransport) and `MemoryLedger`; never point tests at the real `llm_calls` table (use a throwaway schema), because it is the budget's source of truth.
- Prepare data: `uv run python -m incidentlens.data.prepare` (dev split by default; `--splits train dev --limit 0` for more). Check tools against dev answers: `uv run python -m eval.check_tools`
- Evaluation: `uv run python -m eval.run_eval --config C0|C1|C2 --split dev [--live --max-cost 0.30 | --cache-only]` (C3/C4 later). Test needs `--final` and a clean tree. It runs once per config (enforced). `--repeat N --live` measures variance on dev with a fresh cache. The API never lists test incidents. Commit code before runs whose results you keep (results record the git SHA and a dirty flag). Results: `eval/results/` (summary.md = latest per config/split).
- Web UI: `cd web && npm ci && npm run dev` (http://localhost:5173; Vite proxies `/api` to the API on 127.0.0.1:8000, so start the API first). `npm test` (Vitest), `npm run lint` (oxlint), `npm run build` (tsc + static build into `web/dist/`). Vite listens on `localhost` (IPv6 on Windows): use `localhost:5173`, not `127.0.0.1:5173`. A deployed build reads `VITE_API_BASE`; the API then needs the UI origin in `API_CORS_ORIGINS`.
- Recordings: `uv run python -m incidentlens.recordings [incident_id ...]` re-records dev incidents into `web/public/recordings/` (always cache-only, $0, dry-run actions, in-memory store; needs Postgres up for the knowledge base). Re-record after changing prompts, tools or event/report shapes; a prompt change means a cache miss until a paid run fills the cache. Never record test incidents before the final evaluation.
- Approved actions: `GITHUB_TOKEN` + `GITHUB_DEMO_REPO` (owner/name) make the GitHub issue real; without both it is a dry run. Postmortem drafts go to `var/postmortems/` (gitignored), never `knowledge/`. Tests use a fake GitHub (`httpx.MockTransport`); never point them at the real one.
- If `npm run dev` says another Vite process is running but nothing listens on 5173, the lock in `web/node_modules/.vite/lock/` is stale (reused PID after a reboot): check the PID, then delete the file.
- Results the UI shows come from `GET /results`, which returns eval meta + summary only: never send per-incident eval rows to the browser (they contain the answers).
- AWS live demo backend: `scripts/demo_up.ps1` / `scripts/demo_down.ps1` (start/stop the EC2 instance)

The developer works on Windows 11 with WSL2, Docker Desktop and Node 20+. The frontend is a React 19 + Vite (TypeScript) single-page app in `web/` (React Router 7, Tailwind 4, hand-written components instead of shadcn/ui). `npm run build` produces static files in `web/dist/`, which are hosted on S3 + CloudFront.

## Architecture (the big picture)

The request flow is: React (Vite) UI → FastAPI (REST + SSE) → LangGraph workflow → **MCP client** → IncidentLens MCP server (official `mcp` SDK 2.x `MCPServer`, formerly FastMCP; streamable HTTP with a static bearer token, or stdio) → DuckDB over Parquet (telemetry) and the hybrid retriever (bm25s + pgvector + RRF + MiniLM cross-encoder). State, evidence, checkpoints, vectors and LLM cost logs all live in one Postgres database.

Key boundaries that span modules:

- **Agents get tools only through MCP** (the official `mcp` client; MCP tool schemas are converted to OpenAI-format tools in `agents/single_agent.py`), never by importing `telemetry/` or `retrieval/` directly. This keeps the data backend swappable (replay now, Prometheus or Loki later) and lets Claude Desktop use the same tools.
- **The telemetry tools are deterministic and use no LLM** (`telemetry/`: MAD z-score anomaly scan, Drain3 log templates, trace edge degradation, service graph, read-only SQL). They return compact JSON of roughly 2K tokens or less (the MCP server sends it unindented; keep it that way). The LLM never sees raw logs, metrics or traces.
- **Incident clock:** "now" is the fault injection time + 5 minutes. Every tool must filter to timestamps ≤ now. Any new tool or SQL path must respect this.
- **Evidence store:** every tool result is saved to the `evidence` table with an ID. Agent `Finding`s and `RCAReport.hypotheses[].evidence_ids` must cite existing IDs. The verifier checks this in code: IDs exist, services exist, timestamps are valid. It then adds an LLM critique and can send the run back to the planner, at most 2 times.
- **The LangGraph graph** runs: triage → planner → metrics/logs/traces investigators **in parallel via Send**, each restricted to its own tools → synthesizer (Pydantic `RCAReport`) → verifier → report + remediation → **interrupt for human approval** (Postgres checkpointer, must survive a server restart) → allowlisted action executor (GitHub issue or postmortem draft) → memory writer.
- **The single-agent baseline** (`agents/single_agent.py`) uses the same tools and budgets. It is the experimental control, so keep it comparable when changing shared tools or prompts.
- **LLM access goes only through `llm/client.py`**, which applies the budget guard, the disk response cache and Langfuse tracing, and writes a row to `llm_calls`. Never call OpenRouter or any LLM SDK directly elsewhere.

## Hard constraints

- **LLM budget is US$5 total, as OpenRouter credits** (the user's decision; it replaces the plan's direct Anthropic API). After OpenRouter's $0.80 minimum fee, about $4.20 is usable. Use Claude Haiku 5.5 via OpenRouter (`anthropic/claude-haiku-5.5`, an OpenAI-compatible API) for every agent node, so experiments stay comparable. Use the fake LLM, Ollama or cached responses for development and tests; CI must cost $0. Per-run caps are about 150K tokens and about 12 tool calls.
- **AWS costs about $0–3/month.** Use only S3 + CloudFront + an on-demand EC2 t4g.small. Never add a NAT Gateway, ALB, RDS, ECS/EKS, OpenSearch, ElastiCache, Secrets Manager or Elastic IPs. Secrets go in `.env` locally and SSM SecureString in the cloud.
- **Evaluation integrity:**
  - Ground-truth `answers.json` is stored apart from the data and is read only by the evaluator; tools must never read it.
  - The knowledge base, postmortems, long-term memory and prompt examples come from the **train split only**.
  - Tune only on **dev**. Run **test** once with prompts and code frozen.
  - Each eval result stores the git SHA, prompt hash, model ID and dataset hash.
  - Never write estimated or invented metrics into the README or docs; report only numbers from completed runs.
- **Safety:**
  - Agent tools are read-only; DuckDB is opened read-only, SELECT only, with row and time limits.
  - Actions are typed, allowlisted, approval-gated and audit-logged in `approvals`.
  - Telemetry text is untrusted: wrap it and label it as data, and never let it trigger actions.
- **If the schedule slips, cut in this order:** Chaos Lab, then memory, then the GitHub action, then multi-agent (keep single agent + verifier). Never cut the evaluation.

Record significant design choices in `DECISIONS.md`.
