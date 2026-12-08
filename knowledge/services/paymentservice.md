---
doc_type: service
service: paymentservice
title: paymentservice
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# paymentservice

**Role:** validates the card and "charges" it (no real payment). Written in Node.js.

**Calls:** nothing.
**Called by:** checkoutservice (Charge), once per order.

## Telemetry
- Metrics: `cpu`, `mem`, `socket`, `workload`, `latency-50`, `latency-90` (no `diskio`).
- Logs: low volume, a line per charge. Card numbers are synthetic and masked by the log tool.
- Traces: server span for Charge.

## Reading its signals
- Like emailservice, it is on the checkout path only. Look at the checkoutservice→paymentservice edge and at checkout errors mentioning the charge.
