---
doc_type: postmortem
service: checkoutservice
fault_type: socket
source_incident: inc-0776f54c
title: Socket exhaustion on checkoutservice
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Socket exhaustion on checkoutservice

**Incident:** inc-0776f54c (train split) · **Root cause:** `checkoutservice` · **Fault type:** socket

## Summary

checkoutservice open sockets rose from 9 to 22, and its memory nearly doubled. Order latency rose at the frontend edge.

## Alert

> Anomaly detector: 2 metric(s) across 1 service(s) deviate from their baseline. No clear user-facing symptom at the frontend.

## Timeline

Times are seconds after the fault started.

- **+21 s:** `checkoutservice` cpu goes up
- **+21 s:** `checkoutservice` mem goes up
- **+21 s:** `checkoutservice` socket goes up
- **+25 s:** `checkoutservice` latency-90 goes up
- **+40 s:** `checkoutservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| checkoutservice | socket | up | 9 → 22 | 28.9 |
| checkoutservice | mem | up | 11.5M → 22.0M | 18.2 |
| paymentservice | mem | down | 42.1M → 34.6M | -3.6 |
| checkoutservice | cpu | up | 0.432 → 0.586 | 2.0 |
| paymentservice | latency-90 | up | 0.00667 → 0.00902 | 1.7 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| frontend → checkoutservice | 194 → 464 ms | 4.11 → 65.5 ms | 31 → 27.8 |
| checkoutservice → paymentservice | 6.91 → 78.2 ms | 6.56 → 78 ms | 31 → 27.8 |
| checkoutservice → productcatalogservice | 3.05 → 4.44 ms | 3.03 → 4.41 ms | 74.9 → 66.2 |

Self time of `checkoutservice` (p90): 47.6 → 79.3 ms (1.66x).

## Root cause

Socket exhaustion in `checkoutservice`.

## What misled

Latency barely moved in the service's own metrics and CPU rose only a little, so the anomaly was easy to dismiss. The alert was generic.

## How to recognise it next time

A sharp rise in the socket count of one service is the main signal. Its outgoing call to paymentservice also slowed, which fits a service struggling to open connections.

## Remediation

1. Check open connections and file descriptors for the service; restart the pod to release them.
2. Look for connection leaks (clients not closed, no pooling) and set connection limits.
3. Follow-up: alert on socket count against the file-descriptor limit.
