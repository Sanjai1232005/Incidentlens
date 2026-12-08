---
doc_type: postmortem
service: currencyservice
fault_type: socket
source_incident: inc-a28d1285
title: Socket exhaustion on currencyservice
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Socket exhaustion on currencyservice

**Incident:** inc-a28d1285 (train split) · **Root cause:** `currencyservice` · **Fault type:** socket

## Summary

currencyservice open sockets rose from 4 to 18 and its median latency about 18x. Frontend latency rose about 4x because every page converts prices.

## Alert

> Frontend p50 latency is 4.3x its baseline (0.0503 -> 0.217).

## Timeline

Times are seconds after the fault started.

- **+19 s:** `currencyservice` cpu goes up
- **+19 s:** `currencyservice` mem goes up
- **+19 s:** `currencyservice` socket goes up
- **+24 s:** `currencyservice` latency-90 goes up
- **+39 s:** `currencyservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| currencyservice | socket | up | 4 → 18 | 70.0 |
| currencyservice | latency-50 | up | 0.00402 → 0.0715 | 67.4 |
| frontend | latency-50 | up | 0.0503 → 0.217 | 60.4 |
| frontend | latency-90 | up | 0.203 → 0.777 | 56.7 |
| checkoutservice | latency-90 | up | 0.222 → 0.815 | 53.5 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| checkoutservice → currencyservice | 67 → 184 ms | 63.9 → 184 ms | 106 → 88.4 |
| frontend → currencyservice | 50.1 → 184 ms | 48.4 → 184 ms | 2,257 → 2,176 |
| frontend → checkoutservice | 173 → 802 ms | 4.3 → 5.08 ms | 32.1 → 26.2 |

Self time of `currencyservice` (p90): 0.2 → 0.22 ms (1.08x).

## Root cause

Socket exhaustion in `currencyservice`.

## What misled

CPU also rose (about 1.5x), which might suggest a CPU fault.

## How to recognise it next time

The socket count rose far more, in relative terms, than CPU. In CPU faults the socket count moves by only one or two.

## Remediation

1. Check open connections and file descriptors for the service; restart the pod to release them.
2. Look for connection leaks (clients not closed, no pooling) and set connection limits.
3. Follow-up: alert on socket count against the file-descriptor limit.
