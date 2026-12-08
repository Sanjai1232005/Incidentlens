---
doc_type: service
service: cartservice
title: cartservice
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# cartservice

**Role:** stores each shopper's cart in Redis. Written in C#.

**Calls:** redis.
**Called by:** frontend (GetCart, AddItem), checkoutservice (GetCart, EmptyCart).

## Telemetry
- Metrics: `cpu`, `mem`, `socket`, `workload`, `latency-50`, `latency-90` (no `diskio`).
- Logs: moderate volume.
- Traces: **not traced.** Calls to it appear only as client spans in its callers (for example `hipstershop.CartService/GetCart` inside frontend and checkoutservice traces). `get_service_graph` lists it as untraced.

## Reading its signals
- Without its own spans, use its metrics and logs plus the latency of GetCart/AddItem client spans in callers (via `query_telemetry_sql` on `traces.operation`).
- A redis problem shows up here first, as cart errors or latency.
