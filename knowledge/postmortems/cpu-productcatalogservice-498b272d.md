---
doc_type: postmortem
service: productcatalogservice
fault_type: cpu
source_incident: inc-498b272d
title: productcatalogservice CPU saturation, seen first at recommendationservice
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: productcatalogservice CPU saturation, seen first at recommendationservice

**Incident:** inc-498b272d (train split) · **Root cause:** `productcatalogservice` · **Fault type:** cpu

## Summary

productcatalogservice CPU rose about 5x within 10 seconds of the fault, and its p90 latency went from about 4 ms to about 80 ms. All three callers slowed.

## Alert

> Frontend p50 latency is 4.0x its baseline (0.0455 -> 0.18).

## Timeline

Times are seconds after the fault started.

- **+9 s:** `productcatalogservice` cpu goes up
- **+9 s:** `productcatalogservice` mem goes up
- **+9 s:** `productcatalogservice` socket goes up
- **+32 s:** `productcatalogservice` latency-90 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| recommendationservice | latency-90 | up | 0.00958 → 0.0917 | 82.1 |
| productcatalogservice | cpu | up | 3.92 → 20 | 81.6 |
| productcatalogservice | latency-90 | up | 0.00442 → 0.0817 | 77.2 |
| frontend | latency-50 | up | 0.0455 → 0.18 | 59.1 |
| recommendationservice | latency-50 | up | 0.00746 → 0.0586 | 51.1 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| frontend → productcatalogservice | 3.21 → 84.5 ms | 3.19 → 84.3 ms | 3,667 → 3,579 |
| checkoutservice → productcatalogservice | 3.51 → 82.3 ms | 3.5 → 82 ms | 64.2 → 66 |
| recommendationservice → productcatalogservice | 4.03 → 81.4 ms | 4 → 81.4 ms | 564 → 546 |

Self time of `productcatalogservice` (p90): 0.02 → 0.02 ms (1.05x).

## Root cause

CPU saturation in `productcatalogservice`.

## What misled

recommendationservice had the highest anomaly score, because every recommendation lists the whole catalog. Looking only at the metric ranking would blame recommendationservice.

## How to recognise it next time

All edges into productcatalogservice (from frontend, checkout and recommendation) degraded together by about 80 ms. The service that all degraded edges have in common is the cause. Its own CPU confirms it.

## Remediation

1. Find and stop the process using the CPU (in a real system: a runaway job, a hot loop, a noisy neighbour).
2. Short term: restart the pod or scale out the service; raise its CPU limit if it is throttled.
3. Follow-up: add an alert on per-service CPU against its limit.
