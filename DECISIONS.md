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

## 2026-12-08: Retrieval stack: fastembed for both models, bm25s in memory, exact pgvector scan

- **Models:** fastembed runs bge-small-en-v1.5 (embeddings) and ms-marco-MiniLM-L-6-v2 (reranker) on ONNX, on CPU, with no PyTorch: about 150 MB of downloads. The bge query instruction is added to queries, not to passages.
- **huggingface-hub pin relaxed to `<2`:** every fastembed release needs hub `<2.0`, and the Day 2 downloader only uses `hf_hub_download` and `snapshot_download`, which behave the same in 1.x (re-checked after the change).
- **BM25 in memory:** about 230 chunks index in milliseconds when the retriever starts, from the same Postgres rows the vectors come from, so both searches always see the same corpus. Nothing extra to persist.
- **Exact vector scan, no HNSW index:** at this size an exact cosine scan takes about 20 ms, and it never misses a neighbour the way an approximate index can.
- **Fusion:** RRF with k = 60 over the top 30 from each method, then the cross-encoder re-scores the top 20. The four modes (bm25, dense, hybrid, hybrid_rerank) stay selectable for the Day 9 comparison.
- **The `service` filter also returns general docs** (`service: all`, the runbooks), because a question about a service's failure needs the fault runbook too.
- **Ingestion is idempotent:** a chunk is re-embedded only when its content hash (text plus metadata) or the embedding model changes. Removed chunks are deleted.

## 2026-12-08: Contextual chunk headers

Documents are chunked at `##` headings. Small sections, such as a postmortem timeline ("cpu goes down, latency goes up"), matched symptom queries without saying which fault they describe. Every chunk now starts with a line like `[postmortem | service: emailservice | fault: delay] <title> - <section>`, so both keyword and vector search see the context. The header is stripped from tool output, since its fields are returned separately. This was checked by eye on four queries; Day 9 measures it properly.

## 2026-12-08: 127.0.0.1 instead of localhost for Postgres

Every dense search took about 5.1 s, exactly the connect timeout. On Windows `localhost` resolves to IPv6 `::1` first, but Docker publishes Postgres on IPv4 `127.0.0.1` only, so each new connection waited out the timeout. `DATABASE_URL` now uses `127.0.0.1`, and the store keeps one connection open. Dense search: 5,100 ms → about 20 ms.

## 2026-12-08: Retrieval evaluation, and what it says about the Day 8 choices

60 labelled queries (`eval/retrieval_queries.json`), committed in `fae2b1e` before any results were computed. The results are in `eval/results/retrieval.md`. Nothing was tuned on these queries afterwards.

- **hybrid_rerank stays the default.** nDCG@10: bm25 0.620, dense 0.572, hybrid (RRF) 0.657, hybrid + rerank 0.730. Recall@5 0.667 → 0.842. Keyword and vector search fail on different kinds of query, which is why fusing them helps. Keyword search wins on symptom queries full of exact names (nDCG 0.720 vs 0.359); vector search wins on paraphrased architecture and investigation questions (0.741 vs 0.534, 0.725 vs 0.322).
- **Reranking costs about 1.6 s per query (p50; p95 2.5 s) on CPU.** That's acceptable for an agent tool call. If latency matters later, a smaller rerank pool is the first thing to try.
- **The context header was not supported by the evaluation.** On Day 8 it looked helpful by eye on four queries; across 60 queries it made no measurable difference (hybrid_rerank nDCG 0.730 both ways; within noise for the other modes). It's kept, since it costs nothing, but it isn't claimed as an improvement.
- **The bge query instruction helps vector search** (dense nDCG 0.572 vs 0.501 without it). Reranking hides the difference in the full pipeline.
- **Misses:** 6 of 60 queries had no direct answer in the top 5. Four were near misses: the right fault's postmortems came back instead of its runbook. Two were real misses (a CPU query whose top hit was a memory postmortem, and "which services are not traced").
- Limitation: the same author (Claude) wrote the knowledge base, the queries and the labels.

## 2026-12-08: Own tool-calling loop instead of langchain-mcp-adapters (single agent)

The plan named langchain-mcp-adapters. The single agent instead uses a small loop of its own: the official MCP client lists the tools, they are turned into OpenAI-format tool schemas, and every model turn goes through `llm/client.py`. The architectural rule the plan cares about still holds: agents reach tools only through MCP. Benefits:
- **Every LLM call passes one choke point,** with nothing hidden inside a framework: the budget guard, the disk cache, the cost ledger and tracing all apply.
- **The run is fully deterministic given cached responses,** so reruns cost $0.
- **Fewer dependencies.**

LangGraph is still planned for multi-agent orchestration (Day 12); its nodes will call the same client.

## 2026-12-08: Budget guard design

Four checks, cheapest first:
1. **Per-run token cap** (150K): refuses before calling.
2. **Disk cache:** an identical request is free.
3. **Global cap:** recorded spend in `llm_calls` plus this call's worst case must stay under `LLM_BUDGET_USD` ($4.00).
4. **OpenRouter credit:** checked once per process; refuses below $0.25.

The ledger lives in Postgres, so the cap survives restarts. If the database is down, paid calls fail rather than run unmetered. The recorded cost is the one OpenRouter reports for each call (`usage.include`), not an estimate. Tests write to a throwaway schema, never the real ledger.

## 2026-12-08: Langfuse via the official SDK

The first tracer posted to Langfuse's `/api/public/ingestion`, which returned 410: Langfuse Cloud shut that API down on 2026-11-16. Tracing now uses the official Python SDK (v5, OpenTelemetry-based):
- each run is an `agent` observation;
- each LLM call is a `generation` with model, tokens and cost;
- each tool call is a `tool` observation.

Observations start before the work and end after it, so timings are real. The keys are checked once; tracing switches itself off on failure and never raises into a run. Verified by reading a trace back: 14 observations (1 agent, 6 generations, 7 tools).

A bug found while testing: the client passed a reference to the caller's message list, which the agent keeps appending to, so a recorded request showed the later conversation. The client now snapshots messages per call; a regression test covers it.

## 2026-12-08: First live run, and what it means for the budget

Single agent, dev incident inc-011f3b9b, Claude Haiku 5.5:
- 6 LLM calls, 7 tool calls, 57,368 tokens, 32 s;
- **$0.0074** (OpenRouter-reported);
- all citations valid;
- right service (emailservice), wrong fault type (said delay, truth loss).

The same run replayed from the cache cost $0 and took 6.7 s.

At about $0.01 per single-agent run, the plan's evaluation (15 dev + 30 test incidents across the LLM configurations, plus a variance subset) fits in the budget even if multi-agent runs cost 2-3x more. This is one run, not an accuracy result; it is not reported as one.

## 2026-12-08: Evidence store and citation validator

**Store.** Postgres tables:
- `investigations`: one row per run, with incident, agent, model, prompt hash, status and cost.
- `evidence`: every tool result, unique per (run, evidence ID).
- `reports`: the final report plus its validation result.

Agents cite the short per-run IDs (E1, E2, …) they were shown. Reports that fail validation are stored too, marked invalid, so failures can be analysed rather than silently dropped.

**Validator** (`evidence/validator.py`), the code half of the verifier. The incident's services and "now" come from the run's own `get_incident_context` evidence, i.e. what the agent saw through MCP.

These **errors** reject the report:
- citing an evidence ID that doesn't exist (supporting or counter evidence);
- a hypothesis with no evidence;
- citing a failed tool call;
- blaming a service that isn't in the incident;
- a timestamp after "now";
- supporting evidence with no telemetry result (knowledge docs or the alert alone).

That last rule matters: runbooks and postmortems describe *other* incidents, so they can't prove anything about this one.

These **warnings** are recorded but don't reject:
- none of the cited evidence mentions the blamed service;
- the reasoning mentions a service name that doesn't exist;
- duplicate hypotheses;
- confidences out of order.

They are heuristics with false positives (e.g. a correct claim backed by a metric the scan didn't name), so they inform rather than block.

**Repair, not silent acceptance.** An invalid report gets exactly one repair round, with the problems listed for the agent. If it is still invalid, it is kept and marked `invalid_report`. One round, the same as the JSON retry, keeps runs comparable and bounded in cost. Day 13 adds the LLM critique and the re-plan loop on top.

**Checked on real data:** the first live report (Day 10) validates with no issues. With three planted errors (an invented evidence ID, an invented service, a timestamp after now), all three are caught.

**The system prompt now states the citation rules.** That changed its hash, which is fine: no evaluation has run yet. Prompts are frozen only before the test split is run.

## 2026-12-08: Multi-agent workflow (LangGraph)

Flow: `triage → planner → [metrics | logs | traces] in parallel (Send) → synthesizer → validate`, with one repair round from validate back to the synthesizer.
- **Triage has no LLM.** It fetches the incident context and `find_similar_incidents` through MCP, which saves a model call.
- **Planner:** if its JSON is unusable twice, a default plan (all three investigators) keeps the run alive.
- **Investigators each get only their own tools,** offered and enforced: a call to any other tool is refused, not run. Each has at most 3 calls, inside the run's overall cap of 12 (the same as the single agent). Malformed individual findings are dropped rather than failing the investigator, and one failing investigator doesn't stop the run.
- **The synthesizer sees the findings and an evidence index, not the raw tool outputs.** This compression is the design difference from the single agent.

**Parallelism.** LLM calls run in worker threads, because the client's HTTP call blocks. Without that, the "parallel" branches would run one after another. A test with 0.4 s fake calls proves real concurrency, and run-budget updates are now lock-protected.

**Reproducibility fix.** Evidence IDs were first numbered in arrival order, so with parallel investigators the IDs (and therefore every later prompt) depended on timing: reruns missed the disk cache, which would break the planned CI smoke test on cached replies. Each investigator now has its own ID series (triage `E1, E2`; metrics `M1…`; logs `L1…`; traces `T1…`), and the synthesizer's inputs are sorted. A test reruns with random per-call delays and requires 100% cache hits. With the old numbering forced back on, that test failed 3 of 4 times, so it does detect the bug.

**First live run** (dev inc-011f3b9b, before the ID fix):
- 17 LLM calls, 9 tool calls, 88K tokens, **$0.0154**, 55 s;
- valid report with no issues;
- emailservice / delay at 0.55 (truth: loss): the same miss as the single agent ($0.0074, 32 s).

The traces investigator explicitly checked throughput and found it unchanged (26.5 → 25.8 calls/min); loss usually halves throughput in the train incidents. So this miss is driven by the data, not by the workflow: good material for the failure analysis.

Multi-agent cost about 2.1x the single agent and was slower despite parallelism, because each investigator makes several calls in sequence. These are single-run observations, not results.

## 2026-12-08: Verifier = code checks + LLM critique, re-plan decided in code

`verify` replaces `validate` in the multi-agent graph.
1. **Code checks first** (Day 11 validator). Citation errors go back to the synthesizer for one repair.
2. **LLM critique** (`agents/verifier.py`). The critic sees each hypothesis next to the full text of the evidence it cites (up to 3,000 characters each) and rates support as yes, partly or no. It judges support only, not whether the conclusion is right in general.
3. **The decision to re-plan is made in code, not by the critic.** It re-plans only when the critic asks for it (or the top hypothesis is unsupported) AND names concrete gaps AND rounds remain (at most 2) AND tool budget remains. A critic that fails is recorded as unavailable and never blocks a run. Unsupported or partly supported claims are recorded as verdict warnings.
4. **Budget:** investigators now get 2 calls each in the first round (7 of 12 used), leaving room for re-plan rounds, which split what is left. This is a dev-time choice that Day 15 can revisit.

**Live check** (real critic, real evidence from dev inc-011f3b9b):
- A planted claim, "checkoutservice CPU 0.4 → 16 units", citing real metric and trace evidence, **passed every code check** and was rated **"no"** by the critic ("E2 shows no checkoutservice cpu anomaly at all"), which asked to re-plan.
- The real report was rated **"partly"**: the network gap is shown, but the report ignored emailservice's own latency, memory and socket rise. That's a fair criticism, and it would also trigger a re-plan.

## 2026-12-08: Haiku 5.5's default reasoning was truncating answers

Haiku 5.5 on OpenRouter reasons by default ("medium" effort, about half the output limit), and reasoning counts inside `max_tokens`. Across the first 27 calls:
- reasoning was 50% of output tokens;
- **8 calls were cut off** (`finish_reason: length`), some with empty content that was still billed. This also inflated the multi-agent run's call count, through retries.

Changes:
- **Explicit effort on every call:** `LLM_REASONING_EFFORT`, default "low". One setting for every node and agent keeps runs comparable; Day 15 can compare low and medium on dev.
- **More output room per node:** planner and critic 1,500; investigators, synthesizer and single agent 2,000.
- **Truncation retry in the client:** a reply cut off without tool calls (empty or half-written) is retried with twice the room, bounded at 8,000, under the same budget checks.
- **`reasoning_tokens` and `finish_reason` are now ledger columns and Langfuse metadata.**

"Low" is not a hard cap: the critic still reasoned for about 1,000 tokens once. The retry is what guarantees an answer.

## 2026-12-08: Tie-breakers in every telemetry sort (reproducibility)

`analyze_traces` gave different output in different processes. Two services tied on self-time ratio (1.0), and without a tie-breaker their order followed DuckDB's row order. Different tool output means a different prompt, which defeats the disk cache and makes reruns non-reproducible. Every sort in the telemetry tools now breaks ties by service, metric or template name, and the graph SQL orders by caller and callee too. Verified:
- all 25 outputs (5 tools × 5 incidents) are byte-identical across 3 processes;
- dev rankings are unchanged from Day 4 (metrics 13/15 top-1, edges 13/15 top-1).

## 2026-12-08: Evaluation harness

`uv run python -m eval.run_eval --config C0|C1|C2 --split dev|test` runs one configuration on one split. Every config produces the same `Prediction`, so all are scored the same way.

**Metrics:**
- RCAEval accuracy: AC@1, AC@3, Avg@5;
- fault type: Fault@1, and Joint@1 (service and fault both right);
- groundedness: report valid by code checks, share of citations that exist, unknown-service mentions, and the critic's rating of the top hypothesis (C2);
- completion, cost (total, per run, per correct diagnosis), tokens, LLM and tool calls, truncated calls, latency p50/p95.

Results go to `eval/results/<config>_<split>_<time>.{json,md}` (committed) and to the Postgres tables `eval_runs` / `eval_results`. `eval/results/summary.md` keeps the latest complete run per config and split.

**Integrity, enforced in code:**
- Answers are opened only after every prediction exists.
- LLM configs need `--live` (paid) or `--cache-only` ($0; any uncached request fails instead of spending).
- `--max-cost` (default $0.50) stops a run before the next incident.
- The test split needs `--final` **and** a clean git tree, and its telemetry isn't downloaded yet.
- Each record carries the git SHA (with a dirty flag), prompt hash, model, reasoning effort and dataset hash.
- Partial runs (`--limit`, `--incidents`) are marked and left out of the summary.
- An AI failure in one incident is recorded as `llm_error` and the evaluation continues.

Results are committed only from clean commits. The first C0 run, made before the harness was committed, was discarded and re-run at `185dca6`, with identical numbers.

## 2026-12-08: C0 baseline is BARO's RobustScorer, honestly reported

C0 is `telemetry/baseline.py`: for each metric, the maximum over the incident window of |x − baseline median| / baseline IQR (scale 1 when the IQR is 0, the scikit-learn RobustScaler convention). Services are ranked by their best metric.

Two documented deviations from BARO:
- the incident-clock window replaces BARO's change-point detection, so every method sees the same data;
- a minimal rule maps the top metric to a fault type, since BARO ranks services only.

**Dev result:** AC@1 0.40, AC@3 1.00, Avg@5 0.853, Fault@1 0.333. Redis ranks first in 7 of 15 dev incidents, because max-over-IQR favours spiky metrics with large raw units (redis disk I/O). That's a known weakness of the method, so C0 was not tuned to hide it. For contrast, the median/MAD metric scan the agents use ranks the true service first in 13 of 15 dev incidents; that's a tool measurement, not a configuration result.

## 2026-12-08: Day 15 dev runs, failure analysis and one round of fixes

**First dev runs** (15 incidents; C1 and C2 at `4c27b7a`):

| | AC@1 | Fault@1 | Completed | $/run | p50 |
|---|---|---|---|---|---|
| C0 | 0.40 | 0.33 | 15/15 | $0 | 0.2 s |
| C1 | 1.00 | 0.47 | 15/15 | $0.0019 | 7.7 s |
| C2 | 0.67 | 0.33 | 10/15 | $0.0158 | 74 s |

**Failure analysis:**
- **C1's perfect AC@1 is genuine.** It ran the metric scan and the trace analysis in every incident; each ranks the true service first in 13/15 dev incidents, and their misses don't overlap. Train postmortems were never consulted, and the KB holds only train incidents.
- **Fault type was the main error in every config.** Memory and socket faults were called "cpu" (stress raises CPU too). The KB's "telling it apart" advice was consulted in only 2/15 C1 runs.
- **C2's 5 failures:**
  - 3 hit the 150K token cap through re-plan rounds; all 7 re-plans came from "partly" ratings, and the critic never said "no";
  - 2 were malformed synthesizer JSON, a systematic stray `"` after a long string that the JSON-retry repeated.

**Fixes** (`cbf5ab3`):
- structured outputs (strict JSON schema) for the planner, synthesizer and critic;
- re-plan only on a "no" rating;
- agents consult the KB before naming a fault type;
- critic output room raised to 2,500;
- the provenance dirty flag ignores `eval/results`.

**After the fixes** (same 15 incidents, `cbf5ab3`):

| | AC@1 | Fault@1 | Completed | Report valid | $/run | p50 | Truncated |
|---|---|---|---|---|---|---|---|
| C1 | 1.00 | **0.60** | 15/15 | 1.00 | $0.0032 | 11.5 s | 0 |
| C2 | **1.00** | **0.47** | **15/15** | 1.00 | **$0.0066** | **26 s** | **0** |

- C1 consulted the KB in 15/15 runs, and the memory→cpu and socket→cpu errors disappeared.
- C2 did so in only 8/15 (its metrics investigator has 2 calls in round 1).
- Remaining errors are mostly resource faults read as "delay", plus loss↔delay and disk↔memory.

**Tuning stops here.** With 15 incidents, one incident is 0.067, so these differences are suggestive, not significant. Another round would start fitting the prompts to these particular incidents and weaken the test-split result. The next candidate cause ("→ delay" over-prediction) is recorded rather than tuned.

Spend so far: $0.44 of $4.00.

## 2026-12-08: Human approval, Postgres checkpointer and the HTTP API

**Approval workflow.** It is only active when `approval=True`; evaluation runs never pause. After a verified report the graph runs:
- `propose`: in code, no LLM. It builds two typed proposals from the report: a GitHub issue and a postmortem draft.
- `approval`: LangGraph `interrupt()`; the graph pauses.
- `execute`: runs only the proposals a human approved.

Safety, enforced in code:
- `ActionProposal.kind` is a Literal over the allowlist, and the executor re-checks it;
- nothing runs without an explicit approval for that proposal;
- the approval node has no side effects, because LangGraph re-runs it on resume;
- every request, decision and execution goes to the `approvals` audit table;
- a failing action is recorded and doesn't hide the others.

Today's executor is a dry run; Day 18 adds the real GitHub issue and postmortem actions behind the same interface.

**Checkpointer.** Every compiled graph gets a checkpointer: in-memory by default, LangGraph's `AsyncPostgresSaver` for the API. `MultiAgent.resume()` rebuilds everything from the checkpoint and the evidence store, so a decision can come from a different process after a restart. On Windows, psycopg's async driver needs the selector event loop, so the API server and the database tests start on one explicitly.

**API** (FastAPI):
- `POST /investigations`
- `GET /investigations/{id}`: status, report, verdict, pending approval, audit log, evidence index
- `GET /investigations/{id}/stream`: SSE with history then live events; after a restart, a snapshot of the saved state
- `GET /investigations/{id}/evidence/{eid}`: clickable citations, labelled untrusted
- `POST /investigations/{id}/decision`

Defaults that protect the budget:
- `API_LLM_MODE=cache-only`: a running server can't spend unless set to `live`;
- an optional `API_INVITE_CODE` guards the two spending endpoints.

A decision **claims** the run (status `executing`) before any await, so two concurrent decisions can't both resume it. That's safe within one API process; several processes would need a compare-and-set in SQL.

**Restart-and-resume, verified two ways:**
1. **Automated:** `tests/integration/test_restart_resume.py`. A separate OS process runs the investigation until it pauses and exits; a fresh process resumes from Postgres with an empty fake LLM, which is never called.
2. **Manual, on the real server:** uvicorn plus the Postgres checkpointer, a dev incident replayed from the cache. The run paused, the server process was hard-killed, and a new server showed the pending approval, accepted it, finished, and refused a second decision with 409. All 9 LLM calls were cache hits, so it cost $0.

## 2026-12-11: Web UI (Day 17)

**Stack.** React 19 + Vite + TypeScript, React Router 7 (`createBrowserRouter`) and Tailwind 4. shadcn/ui, which the plan lists, is left out: the UI needs about ten small components (badges, cards, chips), and hand-written Tailwind ones avoid a component generator and Radix dependencies. Routes are client-side, so the static host must serve `index.html` for unknown paths (a CloudFront error response, Day 19).

**Same origin in development.** Vite proxies `/api` to the API on 127.0.0.1:8000, so local development needs no CORS. A deployed build calls `VITE_API_BASE`, and the API adds CORS headers only for origins listed in `API_CORS_ORIGINS` (GET/POST, `Content-Type` and `X-Invite-Code` only). By default the list is empty, so no CORS headers are sent.

**Live view = stream + stored state.** The page opens the SSE stream and renders its events as a timeline. After events that change stored state (steps, pause, decision, action, end), it refetches `GET /investigations/{id}`, debounced, and it also polls while a run is active in case the stream drops. Event `seq` numbers drop events replayed when the browser reconnects. The server announces the pause twice (graph interrupt, then end of run), and the timeline shows it once. The stream is closed on `finished`/`error`: otherwise `EventSource` would reconnect forever. After an API restart the server has no live history and sends a `snapshot`. The page then rebuilds the timeline from Postgres (evidence + audit log) and marks it "stored". The timeline logic is a pure reducer with Vitest tests.

**API additions for the UI**, all read-only:
- `GET /config`: LLM mode and whether an invite code is needed (shows the "Replay mode · $0" badge)
- `GET /incidents` now includes public manifest fields (split, system, time window, fault time, services). The manifest holds no answers, and only listed fields are passed on.
- `GET /investigations`: recent multi-agent runs, including evaluation runs
- `GET /investigations/{id}` gains `progress` (plan, investigator findings, critique, re-plans, actions), read from the LangGraph checkpoint, so it survives restarts
- `GET /results`: the latest complete eval per config and split, **meta and summary only**. Per-incident rows hold the ground-truth answers, so the API never sends them.

**Fixed a race found while testing.** The `propose` node set the status to `awaiting_approval` before the graph had actually paused. A client polling in that gap saw the status with no pending approval (`test_full_journey` failed about 1 in 4 runs; the UI would show a paused run without its approval form). The node no longer sets the status. `run()` sets it once the graph is paused, which is also the moment the `awaiting_approval` event goes out.

**Untrusted output in the browser.** Evidence is shown as text in a `<pre>` (React escapes it), with a label saying it is untrusted tool output. Nothing in it is rendered as HTML or acted on. Approvals stay server-enforced: the UI only sends a `Decision`, and the server re-checks the allowlist and logs every step.

**Verified in a real browser** (Edge driven by Playwright from outside the repo, replay mode, $0): incidents → Investigate → first stream event after 1.9 s → paused for approval after 10.6 s → citation opens the stored tool result → approve one of two proposals → completed. Separately, a run was paused, the API process killed and restarted, and the page showed the stored timeline and approval form; rejecting it then finished the run. No browser console errors in either run.

## 2026-12-11: UI redesign

The first UI was correct but plain. The redesign keeps the same data flow and API and changes only the presentation:
- **Dark console theme**, with Inter and JetBrains Mono bundled through `@fontsource` (no third-party font requests) and lucide icons.
- **Agent workflow stepper** (`web/src/pipeline.ts`, a pure function with tests). It shows each LangGraph stage as pending, active, waiting, done, failed or skipped, and the investigators' evidence counts. It combines the streamed node completions with the stored run state, so it is also right for runs reopened after a restart and for evaluation runs, which skip approval.
- **Root-cause verdict card** with a confidence ring. The alternatives are collapsible, and the critic's verdict is shown as an "evidence support" badge.
- **Tabs** (root cause, investigators, verifier, actions and audit) replace one long page.
- **Timeline** gets tool icons and arrival times relative to the first event.
- **Evidence** is grouped by series (E/M/L/T, colour-coded everywhere) and shown as syntax-highlighted JSON. The highlighter (`jsonTokens.ts`, tested) only splits text into React text nodes, so untrusted output is still never treated as HTML.
- **Incident cards** show the latest verdict. `GET /investigations` now includes each run's top hypothesis (component, fault type, confidence).
- **Results charts:**
  - Accuracy metrics share a 0–1 scale, so they go in one grouped bar chart.
  - Cost and latency get separate charts, because they have different units (never a dual axis).
  - Colours follow the configuration in a fixed order (C0 blue, C1 orange, C2 aqua; dataviz reference palette, dark steps). The palette was validated against the card surface with all pairs checked, and it passed.
  - The charts have a legend, hover tooltips and the full table below them.

## 2026-12-12: Real actions and recordings (Day 18)

**Actions** (`agents/executors.py`) sit behind the existing approval step; the graph didn't change.
- **GitHub issue.** It goes to the one repository in `GITHUB_DEMO_REPO`; nothing in a proposal can choose another. Without both the token and the repo it stays a dry run. The approval form says what approving will really do, from `GET /config`.
- **At most once per run.** The issue body ends with a hidden marker naming the run, and the executor looks for it before creating. It lists recent issues instead of using search, because GitHub's search index lags. A POST is never retried, since a timed-out one may have succeeded. Limit: only the latest 100 issues are checked.
- **Untrusted text.** Proposals derive from telemetry, so @mentions are defused before posting; otherwise a log line could notify strangers.
- **Postmortem.** One Markdown file per run in `var/postmortems/`, never overwritten, served as plain text. It is kept out of `knowledge/`, because dev incidents must not reach the train-only knowledge base.

**Recordings** (`recordings.py`) are static files in the web build, instead of the planned `GET /recordings/{id}`: the public site must work while the EC2 server is off.
- The real workflow runs cache-only, with an in-memory store and dry-run actions, so recording can't spend, can't open an issue and doesn't add to the run history.
- A recording is a list of frames: each streamed event plus the run fields that changed then. Plan and findings come from the checkpoints' timestamps. The browser folds frames into the same state the API returns, so live and recorded runs share one view.
- **Honest presentation.** All 15 dev incidents are recorded, not just the correct ones, and the page says so. Recordings hold no answers. The UI also says that a script gave the approval, that actions were a dry run, and that replies came from the cache. Because cached replies are instant, playback spaces events 0.45–1.5 s apart, while the timeline shows the recorded times.

**Verified** ($0): 211 Python and 17 web tests. In Edge, a static build with the API off listed 15 recordings, played one to the approval pause, opened a citation and finished. With the API on, approving a run wrote the postmortem and the UI opened it. The GitHub executor has been tested only against a fake GitHub so far.

## 2026-12-12: Final evaluation procedure, fixed before seeing any test result

- **Frozen:** the prompts are those of the dev results (C1 `edac0e98c0e2`, C2 `9d8d448d55a4`, `cbf5ab3`). Days 16-18 added the approval step, API, UI and recordings; evaluation runs skip approval.
- **Test:** C0, C1 and C2 each run once on all 30 test incidents. The harness refuses a second paid test run of a configuration that has a complete result. A run that stops early may be continued, with finished incidents served from the cache.
- **Nothing is tuned afterwards.** Bad results are reported as they are, with a failure analysis.
- **Variance:** the plan repeats a 10-case subset 3x. It is done on dev (`--repeat N`, with its own empty cache, because cached replies would show zero variance), so the test split is still used once.
- **The API hides test incidents,** so they can't be investigated from the UI.

## 2026-12-12: Final test results

30 unseen incidents, each configuration run once at `7482003`, prompts frozen:

| | AC@1 | AC@3 | Fault@1 | Completed | $/run | p50 |
|---|---|---|---|---|---|---|
| C0 | 0.300 | 0.933 | 0.233 | 30/30 | $0 | 0.3 s |
| C1 | 0.900 | 0.900 | 0.500 | 27/30 | $0.0031 | 13.5 s |
| C2 | 1.000 | 1.000 | 0.367 | 30/30 | $0.0068 | 29.5 s |

- **C2's lead on the service is not evidence for multi-agent reasoning.** All 3 C1 misses were malformed JSON; whenever C1 answered, its service was right (27/27). C2 uses structured outputs and C1 doesn't, so the comparison is confounded. With 3 discordant pairs the difference isn't significant either (exact McNemar p = 0.25).
- **Fault type is the weak spot.** Packet loss was called "delay" in all 5 cases by both agents; C2 also missed all 5 memory faults.
- C2 costs about 2.2x as much and takes about 2.2x as long as C1.
- Nothing is changed or rerun on test because of this. A fair follow-up (structured output for C1) needs new unseen incidents.

## 2026-12-12: Public site on S3 without CloudFront, for now

AWS refused to create a CloudFront distribution until AWS Support verifies the account. Until then the user chose a publicly readable bucket. It holds only the built site (recordings, summary results, no answers).
- Terraform (`infra/site`) has a switch, `use_cloudfront`. Off: objects are world-readable over HTTPS only, and can't be listed or written. On: private bucket behind CloudFront.
- The site uses S3's object address, because S3 website hosting has no HTTPS. That address has no fallback page, so the static build uses hash routes (`index.html#/recordings`).
- Plain S3 can't send security headers, so the Content Security Policy is a meta tag. It can't stop other sites from framing the page; CloudFront's header can.
- Anyone can download the files, and the owner pays for the traffic; a budget alarm is still needed.

## 2026-12-12: Run-to-run variance (dev, 10 incidents, 3 runs)

The original dev run plus two live repeats with an empty cache, same prompts, temperature 0:

| | Right service | Right fault, per run | Same fault named in all 3 runs |
|---|---|---|---|
| C1 | 10, 10, 10 | 5, 5, 5 | 9/10 |
| C2 | 10, 10, 10 | 4, 6, 5 | 4/10 |

- The service answer is stable for both. C2's fault type is not: its total barely moves, but the individual answers change in 6 of 10 incidents. Each of its roughly 10 LLM calls can vary and feeds the next.
- So a fault-type gap of one or two incidents between configurations is within noise.
- The second repeats are flagged `git_dirty` because of uncommitted Terraform and web files; agent code and prompts were unchanged (same prompt hashes).
- Total LLM spend so far: $0.95 of the $4.00 cap.
