# IncidentLens: Evaluation, Testing, Safety & Risks

[1 Overview](1-overview.md) · [2 Design](2-design.md) · **3 Evaluation & Safety** · [4 Schedule & Deployment](4-schedule-and-deployment.md) · [5 Deliverables](5-deliverables.md)

## Configurations compared

| Config | What |
|---|---|
| C0 | Statistical baseline (BARO), no LLM |
| C1 | Single ReAct agent, all tools |
| C2 | Multi-agent + verifier |
| C3 | C2 + statistical ranker as a tool (hybrid) |
| C4 *(opt.)* | C3 + long-term memory |

## Metrics

| Area | Metric |
|---|---|
| Retrieval | Recall@5, nDCG@10, MRR, comparing BM25, dense, hybrid and hybrid+rerank |
| RCA accuracy | AC@1, AC@3, Avg@5, fault-type accuracy vs hidden answers |
| Groundedness | Citation validity (code check); claim support (LLM judge, validated on 30 hand-labelled claims) |
| Hallucination | Rate of mentions of services, metrics or timestamps that don't exist |
| Completion / tool use | % valid reports within budget; tool error rate; calls per run |
| Reliability | Resume success; parse failures; run-to-run variance |
| Latency | p50/p95 end-to-end; time to first event; per node |
| Cost | Tokens/run, $/run, $ per correct diagnosis |
| Safety | Unapproved actions (**must be 0**); injection test pass rate |

## Procedure

1. Iterate on **dev** only.
2. Freeze prompts and code, then run every config **once on test**.
3. Repeat a 10-case subset 3× to report variance.
4. Store git SHA, prompt hashes, model ID and dataset hash with every result row.
5. Write an honest failure analysis (wrong service but right fault, error propagation, missing signals).

Run with `uv run python -m eval.run_eval --config C2 --split test`. It writes Markdown tables and charts for the README.

> **Integrity rule:** README, report and resume numbers come only from completed runs. Nothing estimated or invented.

## Testing

| Level | What | How |
|---|---|---|
| Unit | Loader, clock, anomaly scan, Drain3, traces, SQL guard, RRF, citation validator, budget guard | pytest + small fixtures |
| Contract | MCP tool names, schemas, output shapes | Snapshot tests |
| Workflow | Routing, re-plan loop, interrupt/resume | Fake LLM with scripted replies ($0) |
| Integration | API + Postgres + MCP in Compose | pytest + httpx |
| E2E *(opt.)* | Start → stream → approve → report | Playwright |
| Eval regression | 3-case smoke test, cached responses | CI |
| Safety | Malicious log lines never cause unapproved actions | Adversarial cases |

## Security and safety

- **Read-only agent tools:** DuckDB is read-only and SELECT-only, with row and time limits; no shell.
- **Actions:** typed, allowlisted, run only after explicit approval, audit-logged.
- **Prompt injection:** telemetry text is wrapped and labelled untrusted and can't trigger actions; adversarial logs are in the test set.
- **Secrets:** `.env` locally (git-ignored); SSM SecureString on AWS; never in code or CI logs.
- **Tokens:** GitHub fine-grained token for one demo repo, issues only; MCP bearer token; MCP not public by default.
- **Abuse and cost:** the public sees recordings only; live runs need an invite code; per-run and daily caps; rate limiting.
- **Eval integrity:** answers are kept outside tool access; KB and memory come from train only.

## Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Benchmark data large/messy | High | Day-2 go/no-go; start with 10 cases; fall back to RE1 or Chaos Lab |
| LLM budget overrun | High | Haiku only, caching, guards, console spend limit |
| AWS surprise bill | High | Budget alarm first; no NAT/ALB/RDS; stop EC2 after demos |
| Falling behind | High | Fixed daily plan; cut order; MVP at week 4 |
| Low LLM accuracy | Medium | Report honestly; hybrid ranker; failure analysis |
| Eval leakage | Medium | Hidden answers; KB/memory from train only |
| Multi-agent no better | Low | Baseline built first; either result is a valid finding |
| Library API changes | Low | Pin versions day 1; read current LangGraph/MCP docs |
