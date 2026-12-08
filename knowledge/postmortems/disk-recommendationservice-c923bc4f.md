---
doc_type: postmortem
service: recommendationservice
fault_type: disk
source_incident: inc-c923bc4f
title: Disk I/O stress on recommendationservice
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Disk I/O stress on recommendationservice

**Incident:** inc-c923bc4f (train split) · **Root cause:** `recommendationservice` · **Fault type:** disk

## Summary

recommendationservice disk I/O went from zero to a very high rate, its memory rose about 10x and its own processing time about 27x. Product pages waited for recommendations.

## Alert

> Frontend p50 latency is 2.0x its baseline (0.048 -> 0.0981).

## Timeline

Times are seconds after the fault started.

- **+25 s:** `recommendationservice` cpu goes up
- **+25 s:** `recommendationservice` diskio goes up
- **+25 s:** `recommendationservice` latency-90 goes up
- **+25 s:** `recommendationservice` mem goes up
- **+50 s:** `recommendationservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| recommendationservice | diskio | up | 0 → 9,670.0M | 1000.0 |
| recommendationservice | latency-90 | up | 0.00954 → 0.194 | 184.9 |
| recommendationservice | mem | up | 47.2M → 472.0M | 179.8 |
| recommendationservice | cpu | up | 2.8 → 19.7 | 107.4 |
| recommendationservice | latency-50 | up | 0.00736 → 0.0487 | 41.4 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| recommendationservice → productcatalogservice | 3.84 → 96.9 ms | 3.82 → 96.9 ms | 572 → 553 |
| frontend → recommendationservice | 9.17 → 151 ms | 4.78 → 83.3 ms | 572 → 553 |
| frontend → checkoutservice | 133 → 128 ms | 4.09 → 3.9 ms | 29.6 → 31 |

Self time of `recommendationservice` (p90): 3.4 → 92.9 ms (27.33x).

## Root cause

Disk I/O stress in `recommendationservice`.

## What misled

The recommendationservice→productcatalogservice edge also slowed, which can suggest the catalog is at fault. The slowdown was on recommendationservice's side of that call.

## How to recognise it next time

Self time of recommendationservice rose sharply, and its diskio jumped from zero. A callee problem would show the callee's self time rising instead.

## Remediation

1. Find the process doing heavy disk I/O (log flood, temp files, batch job) and stop it.
2. Move heavy I/O off the request path; check the node's disk throttling.
3. Follow-up: alert on per-container disk I/O.
