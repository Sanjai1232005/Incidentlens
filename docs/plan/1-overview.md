# IncidentLens: Overview

**An evidence-grounded multi-agent system for automated incident root-cause analysis (RCA).**
Solo final-year / portfolio project · December 2026 · 4 weeks + 1 optional week · Budget: **US$5 LLM total**, AWS **~$0–3/month**.

Plan files: **1 Overview** · [2 Design](2-design.md) · [3 Evaluation & Safety](3-evaluation-and-safety.md) · [4 Schedule & Deployment](4-schedule-and-deployment.md) · [5 Deliverables](5-deliverables.md)

## Problem

When a microservice system breaks, the symptom (e.g. slow checkout) appears far from the cause. Engineers must correlate metrics, logs and traces with deployments and runbooks, which is slow and depends on experience. LLMs could help, but they can't read gigabytes of telemetry, they hallucinate causes, and they must never take risky actions on their own.

> Given an alert and its telemetry, identify the **root-cause service and fault type**, back every claim with **verifiable evidence**, propose a fix that runs **only after human approval**, and **measure** accuracy, speed and cost against baselines.

Challenges: volume (millions of log lines), trust (hallucination), safety (risky actions, prompt injection in logs), measurement (no ground truth usually), cost ($5).

## Solution in one paragraph

Replay a recorded incident from the RCAEval benchmark as if it were live. Deterministic tools (no LLM) compress telemetry into small summaries. Specialist agents (metrics, logs, traces) investigate in parallel through a custom **MCP server**. A synthesizer ranks hypotheses that cite evidence IDs; a **verifier** rejects unsupported claims. The proposed action waits for **human approval**. Everything is evaluated on held-out cases against a statistical and a single-agent baseline.

**Contributions:** a statistical RCA ranker used as an agent tool (hybrid); citation enforcement checked in code plus an LLM verifier; an ablation of single- vs multi-agent vs hybrid on accuracy, cost and latency; a deployable open-source implementation for ~$5 of LLM use.

## Objectives

| # | Objective | Measured by |
|---|---|---|
| O1 | Deterministic tools that compress telemetry | Output ≲2K tokens; faulty service appears in findings |
| O2 | Custom MCP server | Agent and Claude Desktop both call the tools |
| O3 | Hybrid retrieval (BM25 + dense + rerank) | Recall@5, nDCG@10, MRR vs single methods |
| O4 | Multi-agent workflow with verifier | AC@1 / AC@3; citation validity |
| O5 | Human approval with crash-safe resume | Resume-after-restart test; zero unapproved actions |
| O6 | Benchmark against baselines | Results table on held-out test cases |
| O7 | Cheap AWS demo with CI/CD + observability | Public URL; ~$0–3/month; Langfuse traces |
| O8 | Stay within $5 LLM spend | Cost per run and total logged |

## Scope

| In scope (v1) | Out of scope |
|---|---|
| Replay of RCAEval RE2 Online Boutique incidents | Live Kubernetes / Prometheus / Loki |
| Root-cause service + fault type with evidence | Auto-remediation without approval |
| MCP server, hybrid retrieval, multi-agent, verifier | Multi-user / multi-tenancy |
| Approval, GitHub issue action, postmortem draft | PagerDuty / Slack / Teams |
| Eval harness, observability, cost control | Fine-tuning, self-hosted LLMs, GPUs |
| Static public demo + on-demand AWS backend | Mobile app; OpenRCA (~80 GB) |
| *Optional:* long-term memory, Chaos Lab, RE3 code faults | |

## Background (why this design)

- **RCAEval (2025):** 735 labelled failure cases, 11 fault types, 15 baselines. RE2 has metrics + logs + traces. This is the ground truth.
- **OpenRCA (ICLR 2025):** the best LLM agent solved only ~11% when reading raw telemetry, so agents need tools. This motivates the tool-first design.
- **BARO:** statistical change-point RCA. Fast, no explanation. Used as baseline C0 and optional tool.
- **Drain:** log template mining (millions of lines → tens of patterns).
- **Hybrid RAG:** BM25 + dense embeddings, fused with RRF, then cross-encoder reranking.
- **ReAct / LangGraph / MCP:** tool-using agents; explicit state, parallelism, checkpoints, human-in-the-loop; a standard tool protocol.

**Gap:** research evaluates RCA agents offline; commercial AIOps copilots are rarely measured publicly. IncidentLens is production-style *and* benchmark-measured.
