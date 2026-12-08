---
doc_type: service
service: productcatalogservice
title: productcatalogservice
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# productcatalogservice

**Role:** returns the product list and product details from a catalog file loaded into memory. Written in Go. The most-called backend in the system.

**Calls:** nothing.
**Called by:** frontend (ListProducts, GetProduct), recommendationservice (ListProducts), checkoutservice (GetProduct).

## Telemetry
- Metrics: `cpu`, `mem`, `diskio`, `socket`, `workload`, `latency-50`, `latency-90`, `error`.
- Logs: **none in normal operation.** Under trouble it may log a few errors (for example trace-export timeouts), but silence in `summarize_logs` is not evidence that it is healthy.
- Traces: server spans for GetProduct and ListProducts. Its own processing is very fast (well under 1 ms at p90), so any real slowdown shows as a large ratio.

## Reading its signals
- Because three services call it, a problem here shows up as latency at all three callers. `recommendationservice` often shows the biggest jump, since every recommendation request lists the catalog.
- Before blaming a caller, check the caller→productcatalogservice edges in `analyze_traces`. If all edges into the catalog degrade together, the catalog (or the network to it) is the likely cause.
