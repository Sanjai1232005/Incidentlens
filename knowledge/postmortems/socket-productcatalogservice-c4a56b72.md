---
doc_type: postmortem
service: productcatalogservice
fault_type: socket
source_incident: inc-c4a56b72
title: Socket exhaustion on productcatalogservice
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Socket exhaustion on productcatalogservice

**Incident:** inc-c4a56b72 (train split) · **Root cause:** `productcatalogservice` · **Fault type:** socket

## Summary

productcatalogservice open sockets went from 5 to 49 within 5 seconds of the fault, and every caller's edge into it slowed by about 100 ms.

## Alert

> Frontend p50 latency is 11.4x its baseline (0.0545 -> 0.621).

## Timeline

Times are seconds after the fault started.

- **+5 s:** `productcatalogservice` mem goes up
- **+5 s:** `productcatalogservice` socket goes up
- **+21 s:** `productcatalogservice` cpu goes up
- **+25 s:** `productcatalogservice` latency-90 goes up
- **+30 s:** `productcatalogservice` workload goes down
- **+45 s:** `productcatalogservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| productcatalogservice | socket | up | 5 → 49 | 176.0 |
| frontend | latency-50 | up | 0.0545 → 0.621 | 126.4 |
| productcatalogservice | latency-90 | up | 0.00438 → 0.0978 | 93.5 |
| recommendationservice | latency-90 | up | 0.0096 → 0.0963 | 86.7 |
| productcatalogservice | cpu | up | 3.64 → 20 | 76.6 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| frontend → productcatalogservice | 3.32 → 102 ms | 3.31 → 102 ms | 3,660 → 3,196 |
| checkoutservice → productcatalogservice | 3.5 → 95.4 ms | 3.47 → 95.4 ms | 71.4 → 58.4 |
| recommendationservice → productcatalogservice | 4.14 → 84.7 ms | 4.13 → 84.6 ms | 564 → 493 |

Self time of `productcatalogservice` (p90): 0.02 → 0.02 ms (0.95x).

## Root cause

Socket exhaustion in `productcatalogservice`.

## What misled

recommendationservice latency rose, as it does for any catalog problem. CPU on the catalog also rose to about 20 units.

## How to recognise it next time

The socket metric was the top anomaly, and it changed before the latency did. A socket count around 10x its baseline is a strong socket-exhaustion signal.

## Remediation

1. Check open connections and file descriptors for the service; restart the pod to release them.
2. Look for connection leaks (clients not closed, no pooling) and set connection limits.
3. Follow-up: alert on socket count against the file-descriptor limit.
