---
doc_type: postmortem
service: productcatalogservice
fault_type: disk
source_incident: inc-407a9f7e
title: Disk stress on productcatalogservice that looked like a memory fault
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Disk stress on productcatalogservice that looked like a memory fault

**Incident:** inc-407a9f7e (train split) · **Root cause:** `productcatalogservice` · **Fault type:** disk

## Summary

productcatalogservice memory rose about 13x and CPU about 6x within 21 seconds of the fault, and its latency rose about 17x at p90. All callers slowed.

## Alert

> Frontend p50 latency is 1.8x its baseline (0.183 -> 0.336).

## Timeline

Times are seconds after the fault started.

- **+21 s:** `productcatalogservice` cpu goes up
- **+21 s:** `productcatalogservice` mem goes up
- **+21 s:** `productcatalogservice` socket goes up
- **+30 s:** `productcatalogservice` latency-90 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| productcatalogservice | mem | up | 10.6M → 134.0M | 232.5 |
| productcatalogservice | cpu | up | 3.35 → 19.9 | 89.6 |
| productcatalogservice | latency-90 | up | 0.00442 → 0.0758 | 71.4 |
| recommendationservice | latency-90 | up | 0.00961 → 0.0552 | 45.6 |
| frontend | latency-50 | up | 0.183 → 0.336 | 15.6 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| frontend → productcatalogservice | 3.46 → 92.6 ms | 3.44 → 92.5 ms | 3,517 → 3,351 |
| checkoutservice → productcatalogservice | 3.24 → 74.2 ms | 3.23 → 74.2 ms | 65.1 → 67.2 |
| recommendationservice → productcatalogservice | 4.08 → 64.5 ms | 4.06 → 64.3 ms | 540 → 516 |

Self time of `productcatalogservice` (p90): 0.02 → 0.02 ms (1.06x).

## Root cause

Disk I/O stress in `productcatalogservice`.

## What misled

The scan did not flag diskio for this incident; memory was the top signal. On its own the evidence looks the same as a memory fault on this service.

## How to recognise it next time

When memory and CPU jump together, check diskio explicitly (for example with query_telemetry_sql). A likely reason memory rises is that disk writes fill the page cache, which counts as container memory. Treat memory versus disk as uncertain unless diskio confirms it, and say so in the report.

## Remediation

1. Find the process doing heavy disk I/O (log flood, temp files, batch job) and stop it.
2. Move heavy I/O off the request path; check the node's disk throttling.
3. Follow-up: alert on per-container disk I/O.
