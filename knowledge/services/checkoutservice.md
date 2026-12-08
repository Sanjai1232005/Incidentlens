---
doc_type: service
service: checkoutservice
title: checkoutservice
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# checkoutservice

**Role:** places an order. For each PlaceOrder it reads the cart, prices the items, converts currency, gets a shipping quote, charges the card, ships, empties the cart and sends a confirmation email. Written in Go.

**Calls:** productcatalogservice, currencyservice, paymentservice, emailservice (traced); cartservice, shippingservice (not traced).
**Called by:** frontend (PlaceOrder).

## Telemetry
- Metrics: `cpu`, `mem`, `diskio`, `socket`, `workload`, `latency-50`, `latency-90`.
- Logs: low to moderate volume, a few lines per order (`payment went through`, `order confirmation email sent`, errors from downstream calls).
- Traces: server span for PlaceOrder plus client spans for every downstream call.

## Reading its signals
- It sits in the middle of the checkout chain, so it is slowed by any of its six callees. Compare its edges in `analyze_traces`: one degraded edge points at that callee.
- Errors logged by checkoutservice about a callee (`failed to send order confirmation`, `failed to charge card`) are evidence about **the callee**, not checkoutservice itself.
- When all its outgoing edges stay normal but its `self_time`, `cpu`, `mem` or `diskio` change, the problem is inside checkoutservice.
- Order traffic is low (about 25 orders per minute), so its per-minute counts are small and noisy.
