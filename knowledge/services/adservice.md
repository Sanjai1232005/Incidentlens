---
doc_type: service
service: adservice
title: adservice
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# adservice

**Role:** returns text ads based on page context. Written in Java (JVM).

**Calls:** nothing.
**Called by:** frontend (GetAds).

## Telemetry
- Metrics: `cpu`, `mem`, `diskio`, `socket`, `workload`, `latency-50`, `latency-90`.
- Logs: moderate volume.
- Traces: **not traced**; visible only as client spans in frontend.

## Reading its signals
- JVM memory (`mem`) naturally moves in a sawtooth with garbage collection. A single rise is weak evidence; a steady climb is stronger.
