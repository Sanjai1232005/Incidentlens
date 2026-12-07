# IncidentLens: Schedule, Deployment & Cost

[1 Overview](1-overview.md) · [2 Design](2-design.md) · [3 Evaluation & Safety](3-evaluation-and-safety.md) · **4 Schedule & Deployment** · [5 Deliverables](5-deliverables.md)

**Build order:** loader → telemetry tools → MCP server → retrieval → single agent + **eval harness** → multi-agent → API/approval/UI → deploy. The eval harness comes before multi-agent, so every change is measured.

**If the schedule slips, cut in this order:**
1. Chaos Lab
2. Memory
3. GitHub action
4. Multi-agent (keep single agent + verifier)

**Never cut the evaluation.**

## Day-by-day

### Week 1: Data + tools (no LLM, $0) → M1

| Day | Task | Done when |
|---|---|---|
| 1 | Repo + structure; Compose with Postgres + pgvector; CI (ruff + pytest); AWS budget alarm | CI green |
| 2 | **Go/no-go:** download RE2 Online Boutique; loader → Parquet + manifest + hidden answers; splits | 10 cases load |
| 3 | Incident clock + alert rule; metric anomaly scan | Faulty service in top-3 on most of 10 cases |
| 4 | Drain3 log summary; trace edges; service graph | Each tool ≲2K tokens |
| 5 | Read-only SQL tool; unit tests; DECISIONS.md | All tool tests pass |

### Week 2: MCP, knowledge base, retrieval, first agent → M2

| Day | Task | Done when |
|---|---|---|
| 6 | FastMCP server + token auth; MCP Inspector + Claude Desktop | External client calls tools |
| 7 | Write KB (service docs, runbooks, train-split postmortems) | ~30 reviewed files |
| 8 | Ingestion + BM25 + dense + RRF + rerank; `search_knowledge` | Relevant chunks via MCP |
| 9 | Retrieval query set + eval of 4 configs | Retrieval results table |
| 10 | LLM client (budget guard, disk cache, Langfuse); single-agent baseline | One run completes; cost measured |

### Week 3: Multi-agent + evaluation → M3

| Day | Task | Done when |
|---|---|---|
| 11 | Schemas, evidence store, citation validator | Invalid citations rejected |
| 12 | Graph: triage, planner, 3 parallel specialists, synthesizer | Runs end to end |
| 13 | Verifier (code + LLM) with re-plan loop | Catches a planted bad claim |
| 14 | Eval harness (accuracy, groundedness, latency, cost); C0 | Any config on any split |
| 15 | Dev runs C0–C2; fix top failure causes | Dev results saved |

### Week 4: Approval, UI, deploy → M4 MVP

| Day | Task | Done when |
|---|---|---|
| 16 | FastAPI + SSE; interrupt + Postgres checkpointer; decision endpoint | Restart-and-resume passes |
| 17 | React + Vite UI (scaffold with `npm create vite@latest web -- --template react-ts`): incidents, timeline, evidence, hypotheses, approval | Full journey works locally |
| 18 | GitHub issue + postmortem actions; record/replay mode | Recordings replay in browser |
| 19 | Final test-split eval; S3 + CloudFront; EC2 + start/stop scripts; deploy workflow | Public URL; final numbers |
| 20 | README (results first), diagrams, screenshots, video; tag v1.0 | Ready to share |

### Week 5 (optional, in priority order) → M5

| Day | Task | Done when |
|---|---|---|
| 21 | Long-term memory + feedback button; C4 | Similar incidents in triage |
| 22–23 | Chaos Lab: 3 FastAPI services + fault injection + load generator | Agent diagnoses a live fault |
| 24 | Statistical ranker as tool (C3); prompt-injection tests | C3 + safety results |
| 25 | RE3 code faults or extra systems; doc updates | Extended results |

## AWS deployment

| Tier | What | Services | ~Monthly |
|---|---|---|---|
| Always on | Static site, recorded runs, results | S3 (private) + CloudFront | $0–0.50 |
| On demand | Compose: API + agent, MCP, Postgres | EC2 t4g.small + 20 GB gp3, SSM Session Manager (no SSH), IAM role | Stopped ~$1.60; running ~$0.02/h |
| Guardrails | Alerts, logs | AWS Budgets ($5), CloudWatch (7–14 day retention) | ~$0 |

- **Never used:** NAT Gateway, ALB, RDS, EKS/ECS, OpenSearch, ElastiCache, Secrets Manager, idle Elastic IPs.
- **EC2 on/off:** start with `scripts/demo_up.ps1`, stop with `demo_down.ps1`.
- **Scale-up path (documented only):** bigger instance → separate worker → RDS → Fargate + ALB → OpenSearch.

**CI/CD:**
- `ci.yml` runs on every push: ruff, mypy, pytest, and a 3-case eval smoke test on cached responses ($0).
- `deploy-site.yml` runs on merge to main: `npm run build` (Vite) → sync `web/dist/` to S3 → CloudFront invalidation, authenticated with GitHub OIDC. CloudFront needs a custom error response mapping 403/404 to `/index.html` so React Router's client-side routes work on refresh.
- **Backend updates:** an SSM command runs `git pull && docker compose up -d --build` on the instance.

## LLM budget ($5)

| Item | $ |
|---|---|
| Development (mostly Ollama / fake LLM / cache) | 0.50 |
| Evaluation (dev + 30 test × 4 configs) | 1.50 |
| Recordings + video | 0.50 |
| Reserve (reruns, interviews) | 2.50 |

**Cost controls:**
- Haiku only
- Disk cache of LLM responses
- Compact tool outputs
- `max_tokens` limits and prompt caching
- Per-run and global guards
- Anthropic Console spend limit

The estimate is ~$0.01 per investigation; **measure it in week 2** and adjust.
