---
doc_type: service
service: redis
title: redis (cart store)
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# redis

**Role:** in-memory key-value store holding shopping carts.

**Calls:** nothing.
**Called by:** cartservice.

## Telemetry
- Metrics: `cpu`, `mem`, `diskio`, `socket` only (no latency or workload).
- Logs: almost none.
- Traces: not traced.

## Reading its signals
- A redis problem appears as cartservice latency or errors, and then at frontend cart pages and checkout.
