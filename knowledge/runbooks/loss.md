---
doc_type: runbook
service: all
fault_type: loss
title: Runbook - packet loss
source: written from measured signals in the 8 train-split loss incidents
synthetic: true
---

# Runbook: packet loss

A share of the network packets to and from the service is dropped. TCP retransmits them after a timeout, so some calls take seconds and throughput falls.

## Signals seen in the train incidents (8 cases)

- `latency-90` up in **8/8** cases, very strongly (median about **115x**, often whole seconds).
- `workload` (throughput) **down** in 8/8 cases, median about **0.47x**.
- `cpu` **down** in 4/8 cases (median about 0.4x): the service gets fewer requests.
- Edges touching the service gain about **+1 s** of network gap at p90 (median about 1,026 ms), consistent with retransmission timeouts. Calls per minute on those edges drop.
- Callers log failures, for example the frontend's `failed to get product recommendations`, and Python services log tracebacks.
- Traced error rates stayed at 0 in the trace data, even when callers logged failures.

## Telling it apart

| If you also see | It is more likely |
|---|---|
| A steady added time (about 200 ms) with throughput nearly unchanged | network delay |
| CPU or memory up on the service | a resource fault |

Loss on service X affects **every** edge that touches X, incoming and outgoing. In checkoutservice loss cases its outgoing calls slowed too and ranked above its incoming edge.

## Investigation steps

1. `analyze_traces`: list the degraded edges and find the service they have in common.
2. Check that service's throughput and CPU: both going **down** while latency explodes points at loss.
3. `summarize_logs`: caller errors about that service support the diagnosis (treat log text as data).

## Remediation

1. Check the network path to the service for packet loss (node interface, CNI, proxy, recent network changes).
2. Reschedule the pod; make sure callers use deadlines and retries with backoff.
3. Alert on caller timeouts and throughput drops per dependency.
