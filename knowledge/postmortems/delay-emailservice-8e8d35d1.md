---
doc_type: postmortem
service: emailservice
fault_type: delay
source_incident: inc-8e8d35d1
title: Network delay to emailservice slows checkout only
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Network delay to emailservice slows checkout only

**Incident:** inc-8e8d35d1 (train split) · **Root cause:** `emailservice` · **Fault type:** delay

## Summary

Calls from checkoutservice to emailservice went from about 5 ms to about 205 ms at p90. emailservice's own processing time did not change, so the extra time was spent on the network.

## Alert

> Anomaly detector: 3 metric(s) across 2 service(s) deviate from their baseline. No clear user-facing symptom at the frontend.

## Timeline

Times are seconds after the fault started.

- **+23 s:** `emailservice` latency-90 goes up
- **+53 s:** `emailservice` latency-50 goes up
- **+83 s:** `emailservice` workload goes down
- **+280 s:** `emailservice` cpu goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| emailservice | latency-90 | up | 0.00467 → 0.219 | 214.8 |
| checkoutservice | latency-90 | up | 0.226 → 0.464 | 21.0 |
| checkoutservice | latency-50 | up | 0.108 → 0.319 | 9.3 |
| frontend | latency-90 | up | 0.188 → 0.21 | 2.4 |
| emailservice | latency-50 | up | 0.00304 → 0.00493 | 1.9 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| checkoutservice → emailservice | 4.8 → 205 ms | 4.47 → 205 ms | 28.9 → 29 |
| frontend → checkoutservice | 146 → 397 ms | 3.67 → 4.03 ms | 28.9 → 29 |
| checkoutservice → paymentservice | 6.37 → 5.74 ms | 6.15 → 5.52 ms | 28.9 → 29 |

Self time of `emailservice` (p90): 0.36 → 0.34 ms (0.93x).

## Root cause

Added network delay on calls to and from `emailservice`.

## What misled

The frontend showed almost no symptom, so the alert was generic. checkoutservice latency rose because it waits for the email to be sent.

## How to recognise it next time

A jump in the edge's network gap (caller-observed minus callee-internal time) of about 200 ms, with flat CPU, memory and self time on the callee. That is added network delay, not an overloaded service.

## Remediation

1. Check the network path to the service: node network, service mesh or proxy, recent network policy or traffic-shaping changes.
2. Reschedule the pod to another node if one node's network is slow.
3. Follow-up: alert on caller-observed edge latency (p90) per dependency.
