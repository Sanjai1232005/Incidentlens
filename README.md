# IncidentLens

An evidence-grounded multi-agent system for automated incident root-cause analysis.

IncidentLens replays recorded microservice failures from the [RCAEval](https://github.com/phamquiluan/RCAEval) benchmark. It works out which service broke and how, cites stored evidence for every claim, and proposes a fix that runs only after a human approves it. Accuracy, cost and latency are measured against baselines.

> **Status:** week 2 in progress: data loader, deterministic telemetry tools, a knowledge base with hybrid search, and an MCP server exposing them ([how to connect](docs/mcp.md)). Results will appear here only from completed evaluation runs.

The full plan is in [`docs/plan/`](docs/plan/1-overview.md).

## Results so far

**Knowledge retrieval** (60 labelled queries, 228 chunks; [full report](eval/results/retrieval.md)):

| Search | Recall@5 | nDCG@10 | MRR |
|---|---|---|---|
| Keyword (BM25) | 0.667 | 0.620 | 0.555 |
| Vector (bge-small) | 0.633 | 0.572 | 0.508 |
| Hybrid (RRF) | 0.758 | 0.657 | 0.548 |
| Hybrid + cross-encoder rerank | **0.842** | **0.730** | **0.701** |

**Root-cause analysis**, dev split (15 incidents; iteration set, not the final test numbers; [summary](eval/results/summary.md)):

| Config | AC@1 | AC@3 | Avg@5 | Fault type @1 | $/run |
|---|---|---|---|---|---|
| C0 statistical baseline (BARO-style) | 0.400 | 1.000 | 0.853 | 0.333 | $0 |
| C1 single agent (Claude Haiku 5.5) | 1.000 | 1.000 | 1.000 | 0.600 | $0.0032 |
| C2 multi-agent + verifier | 1.000 | 1.000 | 1.000 | 0.467 | $0.0066 |

Dev was used for tuning (one round of fixes), so these numbers are optimistic. With 15 incidents, one incident is 0.067. Final numbers come from one frozen run on the 30-incident test split.

## Local setup

Requirements: [uv](https://docs.astral.sh/uv/), Docker Desktop, Node 20+.

```bash
cp .env.example .env          # then fill in values
docker compose up -d          # Postgres 16 + pgvector
uv sync                       # Python 3.12 + dependencies
uv run pytest                 # unit + integration tests
uv run pytest -m "not integration"   # unit tests only (no Docker needed)
```

Lint and type-check:

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy src tests
```
