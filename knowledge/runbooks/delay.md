---
doc_type: runbook
service: all
fault_type: delay
title: Runbook - network delay
source: written from measured signals in the 8 train-split delay incidents
synthetic: true
---

# Runbook: network delay

Network traffic to and from the service is held back by a fixed delay. The service itself is healthy and fast, but everyone talking to it waits longer.

## Signals seen in the train incidents (8 cases)

- `latency-90` up in **8/8** cases, median about **47x**; `latency-50` median about 23x.
- **CPU, memory and diskio stay flat.** CPU moved a median of about 1.1x.
- Edges into the service gain about **+200 ms** of network gap at p90 (median), while the service's own `self_time` does not change.
- Throughput (`workload`) dips a little (median about 0.9x) because callers wait.
- Traced error rates stayed at 0.
- The cause ranked first by the metric scan in only 5/8 cases: its callers can show bigger latency jumps.

## Telling it apart

| If you also see | It is more likely |
|---|---|
| Multi-second latency, throughput down by half, CPU down | packet loss |
| CPU, memory or socket up on the service | a resource fault |

Delay adds about the same fixed time to every call. Loss adds irregular, much larger time (retransmissions) and cuts throughput.

## Investigation steps

1. `analyze_traces`: find the callee whose incoming edges gained the most network gap. When several edges degrade, the service they **share** is the cause.
2. Check that callee's `self_time` and resource metrics: flat values confirm network delay.
3. Don't blame callers: their latency includes the delayed calls.

## Remediation

1. Check the network path to the service (node network, proxy or mesh, recent traffic-shaping or policy changes).
2. Reschedule the pod to another node if one node's network is slow.
3. Alert on caller-observed edge latency per dependency.
