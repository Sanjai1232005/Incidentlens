---
doc_type: postmortem
service: checkoutservice
fault_type: memory
source_incident: inc-1d28b067
title: Memory stress on checkoutservice
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Memory stress on checkoutservice

**Incident:** inc-1d28b067 (train split) · **Root cause:** `checkoutservice` · **Fault type:** memory

## Summary

checkoutservice memory rose about 17x and CPU about 50x within 11 seconds of the fault, and orders took up to 2 s at p90.

## Alert

> Anomaly detector: 5 metric(s) across 1 service(s) deviate from their baseline. No clear user-facing symptom at the frontend.

## Timeline

Times are seconds after the fault started.

- **+11 s:** `checkoutservice` cpu goes up
- **+11 s:** `checkoutservice` mem goes up
- **+11 s:** `checkoutservice` socket goes up
- **+24 s:** `checkoutservice` latency-90 goes up
- **+39 s:** `checkoutservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| checkoutservice | cpu | up | 0.407 → 19.6 | 363.5 |
| checkoutservice | mem | up | 14.3M → 243.0M | 320.4 |
| checkoutservice | latency-90 | up | 0.216 → 2.17 | 168.2 |
| checkoutservice | latency-50 | up | 0.0857 → 0.844 | 37.9 |
| checkoutservice | socket | up | 9 → 12 | 6.7 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| frontend → checkoutservice | 147 → 1,999 ms | 4.09 → 1,120 ms | 29.2 → 31.4 |
| checkoutservice → productcatalogservice | 3.58 → 64.9 ms | 3.55 → 64.9 ms | 68.2 → 78 |
| checkoutservice → emailservice | 5.24 → 80.1 ms | 4.84 → 79.8 ms | 29.2 → 31.2 |

Self time of `checkoutservice` (p90): 16.8 → 87.4 ms (5.2x).

## Root cause

Memory pressure in `checkoutservice`.

## What misled

CPU had the highest score, which suggests a CPU fault. The alert was generic because checkout is a small share of frontend traffic.

## How to recognise it next time

A large memory rise together with the CPU rise. A pure CPU fault moves memory only slightly (about 1.3x in the train cases).

## Remediation

1. Restart the pod to release memory; check for an out-of-memory kill.
2. Find what is allocating (leak, unbounded cache, large request) before raising the memory limit.
3. Follow-up: alert on memory growth rate, not just an absolute threshold.
