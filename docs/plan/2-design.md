# IncidentLens: Design

[1 Overview](1-overview.md) · **2 Design** · [3 Evaluation & Safety](3-evaluation-and-safety.md) · [4 Schedule & Deployment](4-schedule-and-deployment.md) · [5 Deliverables](5-deliverables.md)

## Architecture

```mermaid
flowchart LR
    user["Browser"] --> ui["React + Vite static UI<br/>S3 + CloudFront"]
    ui -- "REST / SSE" --> api["FastAPI + LangGraph<br/>budget guard + LLM cache"]
    ext["Claude Desktop / Code"] -- MCP --> mcp
    api --> llm["Claude Haiku 5.5"]
    api --> lf["Langfuse<br/>traces + cost"]
    api --> gh["GitHub API"]
    api --> pg["Postgres + pgvector<br/>state, evidence, checkpoints,<br/>memory, KB vectors"]
    api -- MCP --> mcp["IncidentLens MCP server<br/>FastMCP, HTTP + bearer token"]
    mcp --> ret["Hybrid retriever"]
    mcp --> duck["DuckDB over Parquet<br/>telemetry replay"]
    ret --> pg
```

**One investigation:**
1. The UI calls `POST /investigations` and opens an SSE stream.
2. Triage fetches context, similar incidents and runbooks via MCP.
3. The planner picks checks; three investigators run in parallel, each with only its own tools.
4. Every tool result is stored as **Evidence** (ID, tool, args, summary) and streamed.
5. The synthesizer writes an `RCAReport`; the verifier checks citations and may re-plan (max 2).
6. The graph **pauses** for approval (checkpoint saved), then runs the allowlisted action.
7. Tokens, cost and latency per step go to Langfuse and `llm_calls`.

## Agent workflow (LangGraph)

```mermaid
flowchart LR
    alert[Alert] --> triage[Triage] --> planner[Planner]
    planner --> mi[Metrics] & li[Logs] & ti[Traces]
    mi & li & ti --> synth[Synthesizer] --> verifier[Verifier]
    verifier -- "gaps: re-plan (max 2)" --> planner
    verifier -- valid --> report[Report + remediation] --> approval[Human approval<br/>interrupt]
    approval -- "reject / edit" --> report
    approval -- approve --> exec[Action executor] --> mem[Memory writer] --> done[Done]
```

- **Investigators** are small ReAct loops returning `Finding{claim, evidence_ids, severity}`.
- **Verifier:** code checks (IDs exist, services exist, timestamps valid) plus a short LLM critique.
- **Action executor:** allowlisted actions only (GitHub issue, postmortem draft).
- **Single-agent baseline:** one ReAct agent, all tools, same budgets; it is the experimental control.

```python
class Hypothesis(BaseModel):
    component: str                # e.g. "cartservice"
    fault_type: Literal["cpu","memory","disk","delay","loss","socket","code","unknown"]
    confidence: float             # 0..1
    evidence_ids: list[str]       # must exist in the evidence store
    counter_evidence_ids: list[str] = []
    reasoning: str

class RCAReport(BaseModel):
    incident_id: str
    hypotheses: list[Hypothesis]  # ranked, best first
    remediation: list[ActionProposal]
    open_questions: list[str]
```

## Data loader and incident clock

- Each RCAEval case becomes `metrics.parquet`, `logs.parquet` and `traces.parquet` plus `manifest.json`. `answers.json` goes in a **separate folder only the evaluator reads**.
- **"Now" = fault injection + 5 min**; every tool filters to timestamps ≤ now.
- Alert rule: a threshold on frontend p95 latency or error rate gives the starting alert.

## Tools (deterministic, no LLM; exposed via MCP)

| Tool | Does |
|---|---|
| `scan_metric_anomalies` | Median/MAD z-score vs 10-min baseline + change time → top-k metrics |
| `summarize_logs` | Drain3 templates; new or increased vs baseline |
| `analyze_traces` | Per caller→callee edge error rate and latency change |
| `get_service_graph` | Dependency graph from traces |
| `query_telemetry_sql` | Read-only DuckDB SELECT, ≤50 rows, time-limited |
| `rank_root_causes_baseline` | *(Should)* BARO-style statistical ranking |
| `get_incident_context`, `search_knowledge(query, service?, doc_type?, k)`, `find_similar_incidents(symptoms, k)` | Context + retrieval |

The agent connects with `langchain-mcp-adapters`. MCP decouples agents from back-ends (replay now, Prometheus later) and lets external AI clients use the same tools.

## Knowledge base and retrieval

- **Corpus:** ~30–40 markdown files: service docs, runbooks per fault type, and postmortems written from **train-split cases only**. LLM-assisted, hand-edited, labelled synthetic.
- **Ingest:** split by headings, add metadata (service, doc_type, source case), embed with bge-small (fastembed, CPU) into pgvector, build a bm25s index; idempotent via content hashes.
- **Query:** rewrite symptoms → BM25 top-30 + dense top-30 → RRF → metadata filter → MiniLM cross-encoder → top-5.

**Memory:** short-term is LangGraph state + Postgres checkpointer. Long-term *(Should)* stores resolved train-split incidents (summary embedding, root cause, feedback), retrieved at triage.

## Data

**Dataset:** RCAEval **RE2 Online Boutique**, ~90 cases (CPU, MEM, DISK, DELAY, LOSS, SOCKET). Split with a fixed seed, stratified by fault type:
- **train ~45:** KB postmortems, memory, prompt examples
- **dev 15:** all iteration
- **test 30:** final numbers only

Retrieval eval: ~60 labelled queries with hard negatives.

**Postgres tables:**
- `incidents` (no answers)
- `investigations` (status, tokens, cost)
- `evidence` (tool, args_json, summary_json)
- `reports` (report_json, verifier_result)
- `approvals` (audit log)
- `llm_calls` (node, model, tokens, cost, latency, cache_hit)
- `kb_chunks` (text, `vector(384)`, service, doc_type, content_hash)
- `incident_memory`
- `eval_runs` / `eval_results` (git_sha, prompt_hash, model, predicted, correct@k)
- LangGraph checkpoint tables

**API:**
- `GET /incidents`
- `POST /investigations`
- `GET /investigations/{id}/stream` (SSE)
- `POST /investigations/{id}/decision` (resumes the graph)
- `GET /investigations/{id}`
- `POST /investigations/{id}/feedback`
- `GET /recordings/{id}`
- `GET /health`

**UI:**
- Incidents list
- Investigation page: timeline on the left, evidence on the right, hypothesis cards with clickable citations, a cost badge and the approval dialog
- Results page

**Repository layout:**
```text
src/incidentlens/  data/ telemetry/ mcp_server/ retrieval/ agents/ llm/ memory/ api/
knowledge/         services/ runbooks/ postmortems/
eval/              splits.json run_eval.py metrics.py retrieval_eval.py results/
web/ (React + Vite)  chaos_lab/ (optional)  scripts/ demo_up.ps1 demo_down.ps1
tests/             unit/ contract/ graph/ e2e/
.github/workflows/ ci.yml deploy-site.yml     + docker-compose.yml pyproject.toml DECISIONS.md
```

## Requirements

- **Must (FR1–FR13):**
  - Parquet loader with hidden answers
  - Incident clock
  - Telemetry tools
  - MCP server with auth
  - KB ingestion and hybrid retrieval
  - Single-agent and multi-agent workflows with budgets
  - Evidence store, `RCAReport`, verifier
  - Approval interrupt with Postgres resume
  - Streaming UI
  - Eval harness
  - Tracing and cost accounting
  - Record/replay for the demo
- **Should (FR14–FR16):** GitHub issue + postmortem actions; long-term memory and feedback; statistical baseline as a tool.
- **Could (FR17):** Chaos Lab.
- **Non-functional:**
  - **Cost:** ≤$5 LLM; per-run cap ~150K tokens / 12 tool calls.
  - **Speed:** first event <3 s; full run <90 s (to measure).
  - **Reliability:** resumable runs; tool retries; structured-output retry.
  - **Reproducibility:** pinned model, prompt, dataset hashes and git SHA per eval.
  - **Code:** typed Python; CI on every push.
- **Environment:**
  - Laptop: 16 GB RAM, 30 GB disk.
  - Software: Windows 11 + WSL2, Python 3.11+, uv, Docker Desktop, Node 20+, AWS CLI.
  - Accounts: GitHub, Anthropic (spend limit), AWS (budget alarm + MFA), Langfuse Hobby.

## Tech stack (choice · rejected alternative)

| Area | Choice | Rejected |
|---|---|---|
| Backend | Python 3.11 + uv, FastAPI | Flask, Django |
| Orchestration | LangGraph | CrewAI, AutoGen |
| LLM | Claude Haiku 5.5 (~$0.10/$0.50 per M tokens, verify); Ollama or a fake LLM in dev | |
| Tools | FastMCP + langchain-mcp-adapters | |
| Telemetry | DuckDB + Parquet; Drain3; NumPy/pandas MAD + ruptures | |
| Database | Postgres 16 + pgvector | Qdrant |
| Search | bm25s | Postgres full-text |
| Embeddings | bge-small-en-v1.5 (fastembed) | |
| Reranker | ms-marco-MiniLM-L-6-v2 | |
| Frontend | React + Vite (TypeScript) + React Router + Tailwind + shadcn/ui; SSE via `EventSource`; static build to S3 | Next.js (server features unused by a static site) |
| Observability | Langfuse Cloud Hobby | |
| Testing | pytest, ruff, mypy, Playwright (optional) | |
| Delivery | Docker Compose; GitHub Actions + AWS OIDC | Kubernetes |
| Cloud | AWS S3, CloudFront, EC2 t4g.small, SSM, Budgets | ECS, RDS, ALB |
