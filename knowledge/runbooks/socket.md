---
doc_type: runbook
service: all
fault_type: socket
title: Runbook - socket exhaustion
source: written from measured signals in the 8 train-split socket incidents
synthetic: true
---

# Runbook: socket exhaustion

A process in the service's container opens many sockets (network connections). The service struggles to accept or open connections, so calls to and from it slow down.

## Signals seen in the train incidents (8 cases)

- `socket` count up in **8/8** cases, median about **2.8x**, for example 9 → 22, 4 → 18, 5 → 49. It changes within about 20 seconds, often before latency does.
- `cpu` up in 8/8 cases, often strongly (median about 22x), because the stressor burns CPU.
- `mem` up a little (median about 1.5x).
- `latency-90` up only moderately (median about 4x).
- The service was ranked first by the metric scan in **8/8** cases.
- Only 2/8 alerts showed a clear frontend symptom; most were generic.

## Telling it apart

| If you also see | It is more likely |
|---|---|
| `socket` up by only one or two, CPU up | CPU saturation |
| `mem` up several times | memory pressure |

In CPU faults the socket count moves by one or two connections. A socket count several times its baseline is the deciding signal, even when CPU has the higher anomaly score.

## Investigation steps

1. `scan_metric_anomalies`: look at the `socket` metric of the top services, not just the highest score.
2. `analyze_traces`: edges into the service and its own outgoing calls both slow.

## Remediation

1. Check open connections and file descriptors; restart the pod to release them.
2. Look for connection leaks and set connection limits or pooling.
3. Alert on socket count against the file-descriptor limit.
