---
doc_type: runbook
service: all
fault_type: disk
title: Runbook - disk I/O stress
source: written from measured signals in the 7 train-split disk incidents
synthetic: true
---

# Runbook: disk I/O stress

A process in the service's container reads and writes the disk heavily. The service's own disk access slows, and the writes fill memory with page cache.

## Signals seen in the train incidents (7 cases)

- `diskio` jumps from about **zero** to a very high rate in **5/7** cases. This is the clearest signal (the scan caps its score at 1000 because the baseline is zero).
- `mem` up in 7/7 cases, median about **10x**. `cpu` up in 7/7 cases, median about 7x.
- `latency-90` up (median about 19x).
- The service was ranked first by the metric scan in 7/7 cases.
- Traced error rates stayed at 0.

## Telling it apart

| If you also see | It is more likely |
|---|---|
| No `diskio` change, `mem` up several times | memory pressure (but see below) |
| Only `cpu` up, `mem` about 1.3x | CPU saturation |

In 2/7 cases `diskio` was not among the flagged anomalies, and memory was the top signal. Those cases look like memory pressure. When memory and CPU jump together, query `diskio` directly before deciding.

## Investigation steps

1. `scan_metric_anomalies`: look for `diskio` rising from zero.
2. If memory and CPU jump but `diskio` is not listed, run for example `SELECT ts, value FROM metrics WHERE service = '<service>' AND metric = 'diskio' ORDER BY ts DESC LIMIT 30`.
3. `analyze_traces`: the service's own `self_time` usually rises.

## Remediation

1. Find the process doing heavy disk I/O and stop it.
2. Move heavy I/O off the request path; check the node's disk throttling.
3. Alert on per-container disk I/O.
