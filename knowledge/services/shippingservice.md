---
doc_type: service
service: shippingservice
title: shippingservice
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# shippingservice

**Role:** gives shipping quotes and "ships" orders (returns a fake tracking ID). Written in Go.

**Calls:** nothing.
**Called by:** frontend (GetQuote), checkoutservice (GetQuote, ShipOrder).

## Telemetry
- Metrics: `cpu`, `mem`, `socket`, `workload`, `latency-50`, `latency-90` (no `diskio`).
- Logs: moderate volume.
- Traces: **not traced**; visible only as client spans in its callers.
