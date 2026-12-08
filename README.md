# IncidentLens

An evidence-grounded multi-agent system for automated incident root-cause analysis.

IncidentLens replays recorded microservice failures from the [RCAEval](https://github.com/phamquiluan/RCAEval) benchmark. It works out which service broke and how, cites stored evidence for every claim, and proposes a fix that runs only after a human approves it. Accuracy, cost and latency are measured against baselines.

> **Status:** week 2 in progress: data loader, deterministic telemetry tools, a knowledge base with hybrid search, and an MCP server exposing them ([how to connect](docs/mcp.md)). Results will appear here only from completed evaluation runs.

The full plan is in [`docs/plan/`](docs/plan/1-overview.md).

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
