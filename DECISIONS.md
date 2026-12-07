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
