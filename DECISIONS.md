# Decisions

Short records of design choices and why they were made. Newest last.

## 2026-12-06: Replay recorded incidents instead of running microservices

The system replays RCAEval RE2 Online Boutique recordings instead of running live services. The recordings come with ground-truth answers, so the AI can be scored. They are also free and repeatable, and avoid needing Kubernetes. A live mini system (Chaos Lab) stays optional.

## 2026-12-06: OpenRouter for LLM access, Claude Haiku 5.5 for every agent node

The $5 LLM budget is held as OpenRouter credits; after the $0.80 minimum fee, about $4.20 is usable. Every agent node uses Haiku 5.5, so single-agent vs multi-agent comparisons differ only by design, not by model. Free models and a fake LLM are used while wiring the workflow.

## 2026-12-07: React + Vite instead of Next.js

The UI is a static single-page app talking to FastAPI over REST and SSE. Next.js server features would go unused, so plain React + Vite is simpler and builds faster. CloudFront maps 403/404 to `/index.html` for client-side routes.

## 2026-12-07: Python 3.12

The machine has Python 3.14, but several planned dependencies (Drain3, fastembed/onnxruntime) may lack 3.14 wheels. The project is pinned to 3.12 through uv.

## 2026-12-07: Opaque incident IDs; test telemetry not downloaded while tuning

RCAEval case names (`re2ob_checkoutservice_cpu_1`) contain the answer. Incidents get a hashed ID (`inc-xxxxxxxx`), and the real name is stored only in `data/answers/answers.json`. `prepare` downloads dev telemetry by default and never test telemetry unless asked, so tuning cannot touch the test split.

## 2026-12-07: One clock choke point in DuckDB views

"now" = fault injection + 5 min, following the benchmark's convention of anchoring on injection time. Every tool reads through `telemetry.store.connect`, whose `metrics` / `logs` / `traces` views already filter `ts <= now`. No tool can see the future by accident. A unit test checks this.

## 2026-12-07: Alert rule never names a service

In 7 of 15 dev incidents the frontend shows no symptom (e.g. email or checkout-memory faults). The alert therefore reports a frontend symptom when there is one, and otherwise a generic "N metrics across M services" alert. Naming the most anomalous service would give the agent the answer: it is top-1 in 13 of 15 dev cases.

## 2026-12-07: Metric scan results on dev (first version, untuned)

Robust z-score (median/MAD) of the last 5 min vs the 10 min before. Dev split, 15 incidents: faulty service top-1 in 13/15 and top-3 in 15/15, ~670 tokens and ~300 ms per scan. Both misses are productcatalogservice faults where its caller, recommendationservice, shows the larger latency spike. This error propagation is what the trace tools (Day 4) and the agents need to untangle.

## 2026-12-07: Trace edge latency is measured from the caller's side

The first version timed edges with the callee's server span, which misses network delay and packet loss: those happen between the services. Edges now use the caller's client span (what the caller observes), plus `network_gap` (caller-observed minus callee-internal time). Dev top-1 for trace edges went from 4/15 to 13/15. This is a measurement fix, not threshold tuning. Results should still be confirmed on train data before being trusted.

## 2026-12-07: Logs are masked and processed in a fixed order

Log messages contain UUIDs, product IDs and card-like numbers (synthetic payment data). Drain3 masks these, so tools emit templates only, never raw values. Drain3's clustering depends on input order, and DuckDB's GROUP BY returns rows in no fixed order, which made the tool silently non-deterministic. The query now orders its rows, and a test checks the output is repeatable.

## 2026-12-07: Day 4 tool results on dev

Faulty service rank across 15 dev incidents. Metric scan: top-1 13/15, top-3 15/15. Trace edges: top-1 13/15, top-3 14/15. Self time: top-1 4/15. Logs: top-1 4/15; productcatalogservice writes no logs. For every dev incident, the metric scan or the trace edges ranks the faulty service first; the two metric misses are both trace-edge hits. Worst-case output is about 700 tokens per tool.

## 2026-12-08: SQL escape hatch is sandboxed in four layers

`query_telemetry_sql` runs LLM-written SQL, so the query is treated as hostile:
1. **Parse check:** exactly one statement, and it must be a SELECT, checked with DuckDB's own parser rather than regexes.
2. **Sandbox:** a fresh in-memory database holding only this incident's rows up to "now". `enable_external_access` is then turned off and the configuration is locked, so `read_csv`, `read_parquet`, `ATTACH` and `COPY` cannot reach the disk. That covers the answers file and the full Parquet files that contain future rows.
3. **Limits:** 50 rows, a 5 s timeout (via `interrupt()`) and a 512 MB memory cap.
4. **Output:** text cells are cut at 200 characters and labelled untrusted.

Errors come back as tool output with the table schema, so the agent can correct its query. Building the sandbox copies about 680K rows and takes about 0.4 s per call. That's acceptable for now; it could be cached per incident if it matters later.

## 2026-12-08: MCP server on the official SDK, with a static bearer token

The plan named FastMCP. The official `mcp` package (2.3) has absorbed it as `MCPServer`, and `langchain-mcp-adapters` already depends on that package, so there is one MCP library instead of two. The SDK's built-in auth expects a full OAuth authorization server, which is too much for one agent client and a demo. HTTP requests therefore pass through a small ASGI wrapper that compares `Authorization: Bearer <MCP_TOKEN>` in constant time. The server refuses to start with a token under 32 characters and binds to localhost by default. stdio (Claude Desktop, Claude Code) needs no token, because the client starts the server as its own child process.

## 2026-12-08: Tool results are sent as compact JSON

By default the SDK turns a returned dict into indented JSON text, which is what the LLM reads. Tools now return a `CallToolResult` with unindented JSON text plus the same data as structured content. On a dev incident this cut tool output by 25–43% (traces: ~617 → ~353 tokens) at no cost. Tool descriptions are also flattened to one line.

## 2026-12-08: get_incident_context shows only what is known at "now"

The manifest holds the split name and the recording's end time. Neither is something an on-call engineer would know, and the split would hint at evaluation structure. The context tool returns the services, "now", the window and baseline ranges, and the alert, and nothing else. `list_incidents` returns opaque IDs only.

## 2026-12-08: Knowledge base written from measured train-split signals

The plan called for LLM-assisted documents. Rather than generic SRE advice, the runbooks and postmortems are written from what the deterministic tools measure on the 45 train incidents (`eval/kb_facts.py`). Postmortem evidence tables are generated from tool output, so no number is typed by hand; only the analysis is hand-written. Writing was done in Claude Code, so no OpenRouter credit was spent.

Measured findings that shaped the runbooks:
- Every stress fault (cpu, memory, disk, socket) pushes the service's CPU up, so CPU alone does not identify a CPU fault. The second signal decides: memory up several times means memory or disk; diskio up from zero means disk; a socket count several times its baseline means socket.
- Network faults leave CPU flat (delay) or lower it (loss). Delay adds about 200 ms to every edge touching the service. Loss adds about 1 s and halves throughput.
- Traced error rates on edges into the faulty service stayed at 0 in all 45 train incidents, so runbooks don't tell the agent to expect them.

Kept out on purpose: the benchmark only injects faults into 5 of the 11 services. The KB doesn't state this, so it can't become a shortcut that only works on this benchmark. Postmortems naturally cover only those services, which retrieval may still reflect.

## 2026-12-08: Memory vs disk is a known ambiguity

In 2 of 7 train disk incidents, `diskio` was not among the flagged anomalies, and memory and CPU looked exactly like a memory fault. The runbooks tell the agent to query `diskio` directly and to report the uncertainty, rather than hiding it. Expect memory/disk confusion in the evaluation's fault-type accuracy.
