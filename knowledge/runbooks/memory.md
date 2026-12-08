---
doc_type: runbook
service: all
fault_type: memory
title: Runbook - memory pressure
source: written from measured signals in the 7 train-split memory incidents
synthetic: true
---

# Runbook: memory pressure

Something in the service's container allocates a lot of memory. The service slows down from swapping, garbage collection or reclaim pressure, and can be killed when it reaches its limit.

## Signals seen in the train incidents (7 cases)

- `mem` up in **7/7** cases, median about **7x**. It rises within about 20 seconds of the fault.
- `cpu` also up in 7/7 cases (median about 7x): the allocating process also burns CPU.
- `latency-90` up very sharply, median about **130x**. Callee latency reaches whole seconds.
- Edges into the service gain a lot of time (median about +900 ms network gap at p90).
- Traced error rates stayed at 0.

## Telling it apart

| If you also see | It is more likely |
|---|---|
| `mem` only slightly up (about 1.3x) with CPU up | CPU saturation |
| `diskio` up from about zero | disk I/O stress (disk writes also raise memory) |
| `socket` count up several times | socket exhaustion |

Memory and disk stress can look the same when diskio is not flagged. In one train case (disk fault on productcatalogservice) memory was the top signal and diskio did not show. Check `diskio` explicitly before concluding, and report the uncertainty.

## Investigation steps

1. `scan_metric_anomalies`: look for a service where `mem` and `cpu` jump at the same second.
2. Check its `diskio` (with `query_telemetry_sql` if it is not in the scan) to rule out disk.
3. `analyze_traces`: confirm the edges into it are the slowest and its callers only wait.

## Remediation

1. Restart the pod to release memory; check for an out-of-memory kill.
2. Find what is allocating before raising the memory limit.
3. Alert on memory growth rate, not only on an absolute threshold.
