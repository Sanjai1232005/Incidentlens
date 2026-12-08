---
doc_type: postmortem
service: currencyservice
fault_type: cpu
source_incident: inc-e5abfe8e
title: currencyservice CPU saturation raises latency on every page
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: currencyservice CPU saturation raises latency on every page

**Incident:** inc-e5abfe8e (train split) · **Root cause:** `currencyservice` · **Fault type:** cpu

## Summary

currencyservice CPU rose from about 33 to 50 units and its median latency rose about 9x. Every page converts prices, so frontend p50 latency tripled and the alert fired on the frontend.

## Alert

> Frontend p50 latency is 3.0x its baseline (0.0501 -> 0.15).

## Timeline

Times are seconds after the fault started.

- **+18 s:** `currencyservice` socket goes up
- **+27 s:** `currencyservice` latency-90 goes up
- **+30 s:** `currencyservice` cpu goes up
- **+42 s:** `currencyservice` latency-50 goes up
- **+115 s:** `currencyservice` workload goes down
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| frontend | latency-50 | up | 0.0501 → 0.15 | 40.0 |
| currencyservice | latency-50 | up | 0.00407 → 0.038 | 33.9 |
| checkoutservice | latency-90 | up | 0.22 → 0.417 | 17.9 |
| frontend | latency-90 | up | 0.203 → 0.433 | 17.0 |
| currencyservice | socket | up | 4 → 6 | 10.0 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| checkoutservice → currencyservice | 67 → 90.8 ms | 66 → 90.6 ms | 100 → 89.2 |
| frontend → currencyservice | 51.8 → 91.3 ms | 50.2 → 90.9 ms | 2,322 → 2,142 |
| frontend → checkoutservice | 194 → 405 ms | 4.04 → 4.37 ms | 29.1 → 26.4 |

Self time of `currencyservice` (p90): 0.2 → 0.21 ms (1.01x).

## Root cause

CPU saturation in `currencyservice`.

## What misled

The frontend was the most anomalous service by score, because the currency slowdown was spread across almost every request. The cause ranked second in the metric scan.

## How to recognise it next time

Both edges into currencyservice (from frontend and from checkout) slowed by about the same amount, while currencyservice's own self time stayed flat. Slower responses with high CPU on the callee point at a CPU-starved callee.

## Remediation

1. Find and stop the process using the CPU (in a real system: a runaway job, a hot loop, a noisy neighbour).
2. Short term: restart the pod or scale out the service; raise its CPU limit if it is throttled.
3. Follow-up: add an alert on per-service CPU against its limit.
