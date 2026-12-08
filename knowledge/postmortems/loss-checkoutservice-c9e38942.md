---
doc_type: postmortem
service: checkoutservice
fault_type: loss
source_incident: inc-c9e38942
title: Packet loss at checkoutservice delays orders by seconds
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Packet loss at checkoutservice delays orders by seconds

**Incident:** inc-c9e38942 (train split) · **Root cause:** `checkoutservice` · **Fault type:** loss

## Summary

checkoutservice p90 latency rose from about 0.2 s to about 3.8 s. Its calls to productcatalogservice and emailservice also slowed to over 400 ms, because the lost packets were on checkoutservice's own network.

## Alert

> Anomaly detector: 2 metric(s) across 1 service(s) deviate from their baseline. No clear user-facing symptom at the frontend.

## Timeline

Times are seconds after the fault started.

- **+21 s:** `checkoutservice` latency-90 goes up
- **+36 s:** `checkoutservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| checkoutservice | latency-90 | up | 0.23 → 3.75 | 306.1 |
| checkoutservice | latency-50 | up | 0.118 → 1.55 | 68.3 |
| frontend | socket | up | 24 → 26 | 1.7 |
| paymentservice | workload | down | 0.933 → 0.467 | -1.6 |
| checkoutservice | workload | down | 0.9 → 0.533 | -1.5 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| checkoutservice → productcatalogservice | 3.15 → 418 ms | 3.12 → 418 ms | 69.5 → 74 |
| checkoutservice → emailservice | 4.77 → 441 ms | 4.51 → 440 ms | 26.8 → 27.2 |
| frontend → checkoutservice | 202 → 3,620 ms | 4.42 → 314 ms | 26.8 → 27.2 |

Self time of `checkoutservice` (p90): 47.7 → 436 ms (9.13x).

## Root cause

Packet loss on calls to and from `checkoutservice`.

## What misled

Several of checkoutservice's outgoing edges degraded, which suggests its callees. The edges into checkoutservice ranked only third among degraded edges.

## How to recognise it next time

When every edge touching one service degrades (incoming and outgoing), the problem is that service's network. Latency of whole seconds with no CPU rise points at packet loss and retransmission, not overload.

## Remediation

1. Check the network path to the service for packet loss: node network interface, CNI, proxy, recent network changes.
2. Reschedule the pod to another node; make sure callers use deadlines and retries with backoff.
3. Follow-up: alert on caller timeouts and on throughput drops per dependency.
