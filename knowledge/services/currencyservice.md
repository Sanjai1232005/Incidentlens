---
doc_type: service
service: currencyservice
title: currencyservice
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# currencyservice

**Role:** converts money between currencies using fixed exchange rates, and lists supported currencies. Written in Node.js. The second most-called backend.

**Calls:** nothing.
**Called by:** frontend (Convert, GetSupportedCurrencies), checkoutservice (Convert).

## Telemetry
- Metrics: `cpu`, `mem`, `diskio`, `socket`, `workload`, `latency-50`, `latency-90`.
- Logs: very high volume, a line per conversion request.
- Traces: server spans for Convert and GetSupportedCurrencies.

## Reading its signals
- Every page view converts prices, so a problem here raises `frontend` latency on almost all pages, not just checkout.
- Node.js runs on one main thread, so CPU starvation shows quickly as higher latency.
- Its high log volume makes log-volume ratios stable: a real drop or rise is meaningful.
