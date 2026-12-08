---
doc_type: service
service: frontend
title: frontend service
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# frontend

**Role:** HTTP web server for the shop. Every shopper request enters here, so most user-facing symptoms show up here first. Written in Go.

**Calls:** productcatalogservice, currencyservice, recommendationservice, checkoutservice (traced); cartservice, shippingservice, adservice (not traced).
**Called by:** the load generator, through `frontend-external`.

## Telemetry
- Metrics: `cpu`, `mem`, `socket`, `workload`, `latency-50`, `latency-90`, `error`. `frontend-external` adds request `error` and `workload` as seen from outside the cluster.
- Logs: very high volume (one line per HTTP request).
- Traces: root span for every request, plus client spans for each downstream call.

## Reading its signals
- `frontend` latency or errors are a **symptom**, almost never the cause. They reflect the slowest or failing backend on the request path.
- Check which downstream edge got slower in `analyze_traces` before blaming `frontend` itself. Its own `self_time` stays flat when the problem is downstream.
- A drop in `frontend` `socket` or `workload` usually means requests are stuck waiting on a backend, not that traffic fell.
