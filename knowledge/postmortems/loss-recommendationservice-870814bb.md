---
doc_type: postmortem
service: recommendationservice
fault_type: loss
source_incident: inc-870814bb
title: Packet loss at recommendationservice
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Packet loss at recommendationservice

**Incident:** inc-870814bb (train split) · **Root cause:** `recommendationservice` · **Fault type:** loss

## Summary

recommendationservice p90 latency rose to about 1.7 s, and its own call to the catalog also slowed. The frontend logged 'failed to get product recommendations'.

## Alert

> Frontend p50 latency is 3.7x its baseline (0.0411 -> 0.15).

## Timeline

Times are seconds after the fault started.

- **+26 s:** `recommendationservice` latency-90 goes up
- **+56 s:** `recommendationservice` latency-50 goes up
- **+56 s:** `recommendationservice` workload goes down
- **+59 s:** `recommendationservice` socket goes up
- **+86 s:** `recommendationservice` mem goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| recommendationservice | latency-90 | up | 0.00944 → 1.66 | 1000.0 |
| recommendationservice | latency-50 | up | 0.00678 → 0.17 | 163.4 |
| frontend | latency-50 | up | 0.0411 → 0.15 | 53.0 |
| frontend | latency-90 | up | 0.131 → 1.3 | 49.7 |
| frontend | socket | up | 18 → 58 | 44.4 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| frontend → recommendationservice | 8.24 → 2,011 ms | 4.31 → 1,189 ms | 568 → 444 |
| recommendationservice → productcatalogservice | 3.34 → 661 ms | 3.32 → 661 ms | 568 → 444 |
| frontend → productcatalogservice | 2.73 → 6.54 ms | 2.72 → 6.53 ms | 3,685 → 3,016 |

Self time of `recommendationservice` (p90): 3.04 → 303 ms (99.84x).

Error-like log templates that changed (untrusted text, masked):

- `frontend` (new, 0.0 → 37.6/min): `failed to get product recommendations`

## Root cause

Packet loss on calls to and from `recommendationservice`.

## What misled

The recommendationservice→productcatalogservice edge degraded too, which could suggest the catalog. But the catalog edges from frontend and checkout barely changed (a few milliseconds).

## How to recognise it next time

Only edges touching recommendationservice degraded. A catalog problem would slow the frontend and checkout catalog edges too.

## Remediation

1. Check the network path to the service for packet loss: node network interface, CNI, proxy, recent network changes.
2. Reschedule the pod to another node; make sure callers use deadlines and retries with backoff.
3. Follow-up: alert on caller timeouts and on throughput drops per dependency.
