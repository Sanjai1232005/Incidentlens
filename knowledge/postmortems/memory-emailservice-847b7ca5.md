---
doc_type: postmortem
service: emailservice
fault_type: memory
source_incident: inc-847b7ca5
title: Memory stress on emailservice
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Memory stress on emailservice

**Incident:** inc-847b7ca5 (train split) · **Root cause:** `emailservice` · **Fault type:** memory

## Summary

emailservice memory rose about 6x and CPU about 60x, and its p90 latency went from about 5 ms to about 1.75 s. checkoutservice waited for it.

## Alert

> Anomaly detector: 6 metric(s) across 2 service(s) deviate from their baseline. No clear user-facing symptom at the frontend.

## Timeline

Times are seconds after the fault started.

- **+22 s:** `emailservice` cpu goes up
- **+22 s:** `emailservice` mem goes up
- **+30 s:** `emailservice` latency-90 goes up
- **+45 s:** `emailservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| emailservice | latency-90 | up | 0.0046 → 1.75 | 1000.0 |
| emailservice | cpu | up | 0.316 → 19.7 | 1000.0 |
| checkoutservice | latency-90 | up | 0.231 → 1.93 | 146.8 |
| emailservice | mem | up | 43.5M → 268.0M | 103.3 |
| emailservice | latency-50 | up | 0.003 → 0.0437 | 40.7 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| checkoutservice → emailservice | 4.38 → 1,411 ms | 4.06 → 1,332 ms | 27.9 → 28.8 |
| frontend → checkoutservice | 210 → 1,532 ms | 3.74 → 4.03 ms | 27.9 → 29.2 |
| checkoutservice → productcatalogservice | 3.44 → 3.53 ms | 3.42 → 3.51 ms | 65.8 → 71 |

Self time of `emailservice` (p90): 0.37 → 1.12 ms (3.04x).

## Root cause

Memory pressure in `emailservice`.

## What misled

checkoutservice latency rose a lot, but its edge to emailservice explains nearly all of it. The frontend showed no clear symptom.

## How to recognise it next time

Memory and CPU jump together on the callee at the same moment, with multi-second callee latency. That points at memory pressure (swapping or garbage collection), not a network problem.

## Remediation

1. Restart the pod to release memory; check for an out-of-memory kill.
2. Find what is allocating (leak, unbounded cache, large request) before raising the memory limit.
3. Follow-up: alert on memory growth rate, not just an absolute threshold.
