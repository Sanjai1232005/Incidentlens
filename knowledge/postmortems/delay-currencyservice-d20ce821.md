---
doc_type: postmortem
service: currencyservice
fault_type: delay
source_incident: inc-d20ce821
title: Network delay to currencyservice slows the whole shop
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Network delay to currencyservice slows the whole shop

**Incident:** inc-d20ce821 (train split) · **Root cause:** `currencyservice` · **Fault type:** delay

## Summary

Every call to currencyservice gained about 150-160 ms at p90, from both frontend and checkout. Because pages make several conversions, frontend p90 latency rose 8x.

## Alert

> Frontend p90 latency is 8.0x its baseline (0.207 -> 1.65).

## Timeline

Times are seconds after the fault started.

- **+5 s:** `currencyservice` cpu goes up
- **+16 s:** `currencyservice` latency-90 goes up
- **+46 s:** `currencyservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| checkoutservice | latency-90 | up | 0.224 → 1.73 | 134.2 |
| frontend | latency-90 | up | 0.207 → 1.65 | 102.0 |
| currencyservice | latency-50 | up | 0.00405 → 0.1 | 96.4 |
| frontend | latency-50 | up | 0.0519 → 0.421 | 78.0 |
| currencyservice | latency-90 | up | 0.0511 → 0.223 | 35.0 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| frontend → currencyservice | 50.5 → 211 ms | 48.8 → 210 ms | 2,259 → 2,043 |
| checkoutservice → currencyservice | 66 → 213 ms | 65.3 → 213 ms | 99.4 → 95.2 |
| frontend → checkoutservice | 188 → 1,085 ms | 4.53 → 3.75 ms | 30.3 → 29 |

Self time of `currencyservice` (p90): 0.21 → 0.21 ms (1.04x).

## Root cause

Added network delay on calls to and from `currencyservice`.

## What misled

checkoutservice and frontend had higher anomaly scores than currencyservice, which ranked third in the metric scan. Their latency includes the delayed currency calls.

## How to recognise it next time

The edges into currencyservice are the most degraded edges, their network gap rose by the same amount, and currencyservice's CPU and self time stayed flat. That pattern means network delay to the callee.

## Remediation

1. Check the network path to the service: node network, service mesh or proxy, recent network policy or traffic-shaping changes.
2. Reschedule the pod to another node if one node's network is slow.
3. Follow-up: alert on caller-observed edge latency (p90) per dependency.
