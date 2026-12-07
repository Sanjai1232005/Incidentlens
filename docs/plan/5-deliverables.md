# IncidentLens: Deliverables, Outcomes & References

[1 Overview](1-overview.md) · [2 Design](2-design.md) · [3 Evaluation & Safety](3-evaluation-and-safety.md) · [4 Schedule & Deployment](4-schedule-and-deployment.md) · **5 Deliverables**

## Deliverables

- Public GitHub repo: code, tests, CI, Docker Compose, DECISIONS.md.
- README: problem, **results table first**, architecture, trade-offs, eval method, limitations, setup, cost breakdown.
- Public demo site on CloudFront (recorded investigations + results).
- 3–5 minute demo video.
- Project report and presentation for college evaluation.

## Demonstration

| Mode | Audience | Cost |
|---|---|---|
| Public replay site | Recruiters, mentor, anyone | $0 |
| Recorded video | README, LinkedIn, resume | ~$0.05 |
| Live run (laptop or on-demand EC2) | Viva / interviews; examiner picks an unseen case | ~$0.01/run |
| MCP tools from Claude Desktop | Technical interviewers | $0 of your credit |

**Demo script (~4 min):**
1. Problem (30 s)
2. Live streaming investigation (75 s)
3. Evidence walk-through (45 s)
4. Approval + GitHub issue (30 s)
5. Trace with cost and latency (30 s)
6. Results table + one honest failure (45 s)

## Expected outcomes

- A deployed system that investigates benchmark incidents end to end, with evidence-cited reports.
- A results table: statistical vs single-agent vs multi-agent on accuracy, groundedness, latency and cost.
- Measured retrieval gains from hybrid search + reranking.
- Demonstrated safe actions: approval, crash-safe resume, injection resistance.
- ≤$5 total LLM cost; near-zero monthly cloud bill.

**Resume bullet templates (fill in measured values only):**
- Built IncidentLens, a multi-agent incident RCA system (LangGraph, Claude, FastAPI, Postgres/pgvector), achieving [X]% AC@3 on RCAEval vs [Y]% for a statistical baseline.
- Designed context-compressing telemetry tools (Drain3, change-point detection, DuckDB) behind a custom MCP server, cutting tokens per investigation by [X]%.
- Implemented hybrid retrieval (BM25 + dense + RRF + cross-encoder), improving nDCG@10 from [X] to [Y].
- Enforced evidence-cited outputs with a verifier agent ([X]% claim support) and approval-gated actions with crash-safe resume; deployed on AWS for under $[X]/month with CI evaluation gates.

## Future work

- Live Prometheus / Loki / Tempo / OpenTelemetry adapters behind the same MCP interface.
- Kubernetes actions (restart, rollback, scale) with least-privilege service accounts.
- Evaluation on Sock Shop, Train Ticket, RE3 and OpenRCA.
- Slack / PagerDuty intake and approvals.
- Learning from operator feedback.

## References

1. Pham et al., *RCAEval*, arXiv:2412.17015. Data: zenodo.org/records/14504481; code: github.com/phamquiluan/RCAEval.
2. Xu et al., *OpenRCA*, ICLR 2025. microsoft.github.io/OpenRCA.
3. Pham, Ha, Zhang, *BARO*, FSE 2024.
4. He et al., *Drain*, ICWS 2017.
5. Cormack, Clarke, Buettcher, *Reciprocal Rank Fusion*, SIGIR 2009.
6. Lewis et al., *Retrieval-Augmented Generation*, NeurIPS 2020.
7. Yao et al., *ReAct*, ICLR 2023.
8. MCP spec + Python SDK: modelcontextprotocol.io.
9. LangGraph docs: langchain-ai.github.io/langgraph.
10. langfuse.com · anthropic.com/pricing · aws.amazon.com/free.

> Verify Haiku 5.5 pricing, the RCAEval download size and AWS Free Tier status on day 1. All costs are estimates; all performance numbers come only from completed experiments.
