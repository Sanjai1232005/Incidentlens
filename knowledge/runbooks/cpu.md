---
doc_type: runbook
service: all
fault_type: cpu
title: Runbook - CPU saturation
source: written from measured signals in the 7 train-split CPU incidents
synthetic: true
---

# Runbook: CPU saturation

A process in the service's container uses most of the CPU it is allowed. Requests queue for CPU time, so the service answers slowly but keeps answering.

## Signals seen in the train incidents (7 cases)

- `cpu` up in **7/7** cases, median about **7x** its baseline. It rises within about 20 seconds of the fault.
- `latency-90` up in 7/7 cases (median about 9x), `latency-50` less (about 2.7x).
- `mem` rises only slightly (median about **1.3x**). `socket` moves by only one or two connections.
- `diskio` does not change.
- Edges into the service slow down (median about +77 ms network gap at p90), and its own `self_time` often rises.
- Traced error rates stayed at 0.

## Telling it apart

| If you also see | It is more likely |
|---|---|
| `mem` up several times (5x or more) | memory pressure, not CPU |
| `diskio` up from about zero | disk I/O stress |
| `socket` count up several times | socket exhaustion |
| CPU flat but latency up sharply | network delay or loss |

**CPU rises in every stress fault** (memory, disk and socket stressors also burn CPU). A CPU rise only means "CPU fault" when memory, diskio and socket stay close to normal.

## Investigation steps

1. `get_incident_context`: read the alert. CPU faults in checkout-only services often give a generic alert.
2. `scan_metric_anomalies`: find the service whose `cpu` rose most, and check its `mem`, `diskio` and `socket`.
3. `analyze_traces`: confirm the edges into that service slowed while its callers' other edges did not.
4. If a caller ranks above it (common with productcatalogservice and currencyservice), check whether that caller's latency is explained by its call into the CPU-saturated service.

## Remediation

1. Find the process using the CPU and stop it.
2. Short term: restart or scale out the service; raise its CPU limit if it is throttled.
3. Add an alert on per-service CPU against its limit.
