---
doc_type: service
service: emailservice
title: emailservice
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# emailservice

**Role:** "sends" an order confirmation email (renders a template; no real mail is sent). Written in Python.

**Calls:** nothing.
**Called by:** checkoutservice (SendOrderConfirmation), once per order.

## Telemetry
- Metrics: `cpu`, `mem`, `diskio`, `socket`, `workload`, `latency-50`, `latency-90`.
- Logs: very low volume, about one line per order.
- Traces: server span for SendOrderConfirmation.

## Reading its signals
- It is called only at checkout, so problems here often **do not reach the frontend's overall latency**. Alerts may be generic, with no clear user-facing symptom.
- The best evidence is usually the checkoutservice→emailservice edge in `analyze_traces`, and errors that checkoutservice logs about sending the confirmation.
- Its own metrics (`latency-90`, `socket`, `mem`) can change sharply because the baseline values are tiny.
