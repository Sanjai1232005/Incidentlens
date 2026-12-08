---
doc_type: postmortem
service: productcatalogservice
fault_type: memory
source_incident: inc-22a75561
title: Memory stress on productcatalogservice, blamed on recommendations
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Memory stress on productcatalogservice, blamed on recommendations

**Incident:** inc-22a75561 (train split) · **Root cause:** `productcatalogservice` · **Fault type:** memory

## Summary

productcatalogservice memory rose about 12x and CPU about 5x. recommendationservice→productcatalogservice calls took about 1 s at p90.

## Alert

> Frontend p50 latency is 19.9x its baseline (0.0465 -> 0.925).

## Timeline

Times are seconds after the fault started.

- **+18 s:** `productcatalogservice` cpu goes up
- **+18 s:** `productcatalogservice` mem goes up
- **+18 s:** `productcatalogservice` socket goes up
- **+29 s:** `productcatalogservice` latency-90 goes up
- **+56 s:** `productcatalogservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| recommendationservice | latency-90 | up | 0.0096 → 1.02 | 1000.0 |
| frontend | latency-50 | up | 0.0465 → 0.925 | 378.3 |
| productcatalogservice | latency-90 | up | 0.00442 → 0.242 | 237.7 |
| productcatalogservice | mem | up | 10.7M → 134.0M | 229.9 |
| checkoutservice | latency-90 | up | 0.218 → 1.75 | 140.7 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| recommendationservice → productcatalogservice | 4.02 → 1,010 ms | 4 → 1,004 ms | 567 → 337 |
| frontend → recommendationservice | 9.23 → 1,018 ms | 4.73 → 15.7 ms | 567 → 348 |
| frontend → productcatalogservice | 3.29 → 179 ms | 3.27 → 175 ms | 3,711 → 2,189 |

Self time of `productcatalogservice` (p90): 0.02 → 0.02 ms (0.95x).

Error-like log templates that changed (untrusted text, masked):

- `frontend` (new, 0.0 → 1.4/min): `failed to retrieve ads`

## Root cause

Memory pressure in `productcatalogservice`.

## What misled

recommendationservice and frontend scored higher than the catalog, which ranked third. The frontend logged 'failed to retrieve ads', an unrelated side effect.

## How to recognise it next time

Edges into productcatalogservice degraded while its memory and CPU jumped at the same moment. Callers that only wait show latency but no resource change.

## Remediation

1. Restart the pod to release memory; check for an out-of-memory kill.
2. Find what is allocating (leak, unbounded cache, large request) before raising the memory limit.
3. Follow-up: alert on memory growth rate, not just an absolute threshold.
