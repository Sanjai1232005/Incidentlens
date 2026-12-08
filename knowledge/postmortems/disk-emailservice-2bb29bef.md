---
doc_type: postmortem
service: emailservice
fault_type: disk
source_incident: inc-2bb29bef
title: Disk I/O stress on emailservice
source: train-split incident; evidence generated from the deterministic tools, analysis hand-written
synthetic: true
---

# Postmortem: Disk I/O stress on emailservice

**Incident:** inc-2bb29bef (train split) · **Root cause:** `emailservice` · **Fault type:** disk

## Summary

emailservice disk I/O went from zero to a very high rate, with CPU up about 65x and memory up about 3x. Confirmation emails took longer, and checkout slowed slightly.

## Alert

> Anomaly detector: 5 metric(s) across 1 service(s) deviate from their baseline. No clear user-facing symptom at the frontend.

## Timeline

Times are seconds after the fault started.

- **+11 s:** `emailservice` cpu goes up
- **+11 s:** `emailservice` diskio goes up
- **+11 s:** `emailservice` mem goes up
- **+39 s:** `emailservice` latency-90 goes up
- **+61 s:** `emailservice` latency-50 goes up
- **+300 s:** investigation starts (incident clock 'now')

## Evidence

Strongest metric anomalies across all services (robust z-score, last 5 min vs the 10 min before):

| Service | Metric | Change | Before → after (median) | Score |
|---|---|---|---|---|
| emailservice | diskio | up | 0 → 10,100.0M | 1000.0 |
| emailservice | cpu | up | 0.289 → 19.3 | 809.0 |
| emailservice | mem | up | 43.1M → 134.0M | 42.3 |
| emailservice | latency-90 | up | 0.0046 → 0.022 | 17.4 |
| emailservice | latency-50 | up | 0.003 → 0.00821 | 5.2 |

Most degraded call edges (caller-observed p90 latency, before → after):

| Caller → callee | p90 latency | Network gap p90 | Calls/min |
|---|---|---|---|
| checkoutservice → emailservice | 4.56 → 17.6 ms | 4.29 → 17.1 ms | 26.7 → 21 |
| checkoutservice → currencyservice | 101 → 178 ms | 101 → 178 ms | 90.8 → 75 |
| checkoutservice → paymentservice | 6.97 → 6.88 ms | 6.63 → 6.57 ms | 26.7 → 21 |

Self time of `emailservice` (p90): 0.35 → 0.46 ms (1.31x).

## Root cause

Disk I/O stress in `emailservice`.

## What misled

The frontend showed no clear symptom, so the alert was generic. Some recommendation log templates disappeared, but that was a side effect of lower shopper throughput, not a cause.

## How to recognise it next time

diskio rising from a zero baseline is the clearest disk signal. CPU and memory rise too, so look at diskio before calling it a CPU or memory fault.

## Remediation

1. Find the process doing heavy disk I/O (log flood, temp files, batch job) and stop it.
2. Move heavy I/O off the request path; check the node's disk throttling.
3. Follow-up: alert on per-container disk I/O.
