---
doc_type: postmortem
service: productcatalogservice
fault_type: loss
source_incident: inc-6f03d011
title: Packet loss at productcatalogservice breaks recommendations
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Packet loss at productcatalogservice breaks recommendations

**Incident:** inc-6f03d011 (train split) · **Root cause:** `productcatalogservice` · **Fault type:** loss

## Summary

Calls to productcatalogservice took about 3.5-4 s at p90 and its throughput fell about 85%. Its CPU fell, because it received fewer requests. recommendationservice failed and frontend logged 'failed to get product recommendations'.

## Alert

> Frontend p50 latency is 98.0x its baseline (0.0445 -> 4.37).

## Timeline

Times are seconds after the fault started.

- **+22 s:** `productcatalogservice` workload goes down
- **+23 s:** `productcatalogservice` cpu goes down
- **+47 s:** `productcatalogservice` latency-50 goes up
- **+47 s:** `productcatalogservice` latency-90 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| recommendationservice | latency-90 | up | 0.00951 → 8.23 | 1000.0 |
| productcatalogservice | latency-90 | up | 0.00435 → 2.33 | 1000.0 |
| frontend | latency-50 | up | 0.0445 → 4.37 | 1000.0 |
| recommendationservice | latency-50 | up | 0.00717 → 1.61 | 1000.0 |
| frontend | latency-90 | up | 0.164 → 25.4 | 1000.0 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| frontend → productcatalogservice | 3.12 → 3,946 ms | 3.1 → 3,946 ms | 3,670 → 593 |
| recommendationservice → productcatalogservice | 3.76 → 3,471 ms | 3.74 → 3,471 ms | 562 → 81.4 |
| frontend → recommendationservice | 8.73 → 4,502 ms | 4.48 → 2,497 ms | 563 → 132 |

Self time of `productcatalogservice` (p90): 0.02 → 0.02 ms (1.22x).

Error-like log templates that changed (untrusted text, masked):

- `frontend` (new, 0.0 → 42.0/min): `failed to get product recommendations`
- `productcatalogservice` (new, 0.0 → 1.4/min): `<NUM>/<NUM>/<NUM> <NUM>:<NUM>:<NUM> traces export: context deadline exceeded: rpc error: code = DeadlineExceeded desc = context deadline exc`
- `recommendationservice` (new, 0.0 → 1.2/min): `debug_error_string = "UNKNOWN:Error received from peer <*> <*> <*> <*> <*>`

## Root cause

Packet loss on calls to and from `productcatalogservice`.

## What misled

recommendationservice had the highest latency and new error logs (Python tracebacks). The catalog ranked second in the metric scan and normally writes no logs; here it logged only a trace-export timeout.

## How to recognise it next time

Edges into productcatalogservice show multi-second latency and a big drop in calls per minute, while its CPU goes down, not up. That combination points at packet loss on the callee.

## Remediation

1. Check the network path to the service for packet loss: node network interface, CNI, proxy, recent network changes.
2. Reschedule the pod to another node; make sure callers use deadlines and retries with backoff.
3. Follow-up: alert on caller timeouts and on throughput drops per dependency.
