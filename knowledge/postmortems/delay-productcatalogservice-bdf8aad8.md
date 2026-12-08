---
doc_type: postmortem
service: productcatalogservice
fault_type: delay
source_incident: inc-bdf8aad8
title: Network delay to productcatalogservice, the most-called backend
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Network delay to productcatalogservice, the most-called backend

**Incident:** inc-bdf8aad8 (train split) · **Root cause:** `productcatalogservice` · **Fault type:** delay

## Summary

Every call into productcatalogservice gained about 200 ms at p90. Product pages make many catalog calls, so frontend median latency rose about 26x.

## Alert

> Frontend p50 latency is 26.2x its baseline (0.0549 -> 1.44).

## Timeline

Times are seconds after the fault started.

- **+20 s:** `productcatalogservice` workload goes down
- **+35 s:** `productcatalogservice` latency-90 goes up
- **+65 s:** `productcatalogservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| frontend | latency-50 | up | 0.0549 → 1.44 | 382.1 |
| recommendationservice | latency-90 | up | 0.00958 → 0.235 | 225.4 |
| productcatalogservice | latency-90 | up | 0.00436 → 0.22 | 215.5 |
| frontend | latency-90 | up | 0.212 → 2.29 | 196.6 |
| recommendationservice | latency-50 | up | 0.00747 → 0.175 | 167.5 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| frontend → productcatalogservice | 3.24 → 204 ms | 3.22 → 204 ms | 3,705 → 2,852 |
| checkoutservice → productcatalogservice | 3.46 → 204 ms | 3.43 → 204 ms | 73.6 → 59.4 |
| recommendationservice → productcatalogservice | 4.13 → 204 ms | 4.11 → 204 ms | 568 → 439 |

Self time of `productcatalogservice` (p90): 0.02 → 0.02 ms (1.21x).

## Root cause

Added network delay on calls to and from `productcatalogservice`.

## What misled

The frontend and recommendationservice both scored higher than the catalog, which ranked third. productcatalogservice normally writes no logs, so log tools showed nothing for it.

## How to recognise it next time

The two most degraded edges both go into productcatalogservice and both gained about the same delay, while its self time stayed at a few microseconds. Throughput into it dropped because callers were waiting.

## Remediation

1. Check the network path to the service: node network, service mesh or proxy, recent network policy or traffic-shaping changes.
2. Reschedule the pod to another node if one node's network is slow.
3. Follow-up: alert on caller-observed edge latency (p90) per dependency.
