---
doc_type: postmortem
service: checkoutservice
fault_type: cpu
source_incident: inc-3cc10ccc
title: checkoutservice CPU saturation slows order placement
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: checkoutservice CPU saturation slows order placement

**Incident:** inc-3cc10ccc (train split) · **Root cause:** `checkoutservice` · **Fault type:** cpu

## Summary

checkoutservice CPU went from about 0.4 to about 17 units within half a minute of the fault. Its own processing time (self time p90) rose about 5x, so orders took longer, and checkout traffic seen by the frontend dropped.

## Alert

> Anomaly detector: 4 metric(s) across 1 service(s) deviate from their baseline. No clear user-facing symptom at the frontend.

## Timeline

Times are seconds after the fault started.

- **+24 s:** `checkoutservice` latency-90 goes up
- **+31 s:** `checkoutservice` cpu goes up
- **+31 s:** `checkoutservice` mem goes up
- **+31 s:** `checkoutservice` socket goes up
- **+35 s:** `checkoutservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| checkoutservice | cpu | up | 0.399 → 16.8 | 204.2 |
| checkoutservice | latency-90 | up | 0.213 → 0.395 | 17.2 |
| checkoutservice | latency-50 | up | 0.0809 → 0.19 | 9.3 |
| checkoutservice | mem | up | 13.2M → 17.9M | 7.0 |
| checkoutservice | socket | up | 9 → 11 | 4.4 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| frontend → checkoutservice | 126 → 307 ms | 3.81 → 70.5 ms | 29.5 → 3.2 |
| checkoutservice → emailservice | 4.28 → 4.54 ms | 4.02 → 4.23 ms | 29.5 → 3.2 |
| checkoutservice → paymentservice | 8.7 → 47 ms | 8.12 → 45.6 ms | 29.4 → 3.2 |

Self time of `checkoutservice` (p90): 15.2 → 81.7 ms (5.39x).

## Root cause

CPU saturation in `checkoutservice`.

## What misled

The alert was generic: the frontend's overall latency barely moved, because checkout is a small share of shop traffic. Other services logged less (cart, shipping, ads) simply because fewer shoppers completed their journeys.

## How to recognise it next time

A large CPU rise in one service, with its self time rising while its outgoing edges stay normal. Memory rises only slightly and diskio does not change, which separates CPU stress from memory or disk stress.

## Remediation

1. Find and stop the process using the CPU (in a real system: a runaway job, a hot loop, a noisy neighbour).
2. Short term: restart the pod or scale out the service; raise its CPU limit if it is throttled.
3. Follow-up: add an alert on per-service CPU against its limit.
