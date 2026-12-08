---
doc_type: service
service: recommendationservice
title: recommendationservice
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# recommendationservice

**Role:** suggests products on product and cart pages. It lists the catalog, removes products already shown, and returns a few at random. Written in Python.

**Calls:** productcatalogservice (ListProducts, once per request).
**Called by:** frontend (ListRecommendations).

## Telemetry
- Metrics: `cpu`, `mem`, `diskio`, `socket`, `workload`, `latency-50`, `latency-90`.
- Logs: moderate volume, one line per request (`[Recv ListRecommendations] product_ids=[...]`).
- Traces: server spans, plus client spans for its catalog calls.

## Reading its signals
- Its latency includes its call to productcatalogservice. A latency spike here with an equally slow recommendationservice→productcatalogservice edge points **downstream** at the catalog.
- If its own `self_time` rises while the catalog edge stays normal, the problem is inside recommendationservice.
- Python services are sensitive to CPU limits: CPU starvation raises latency sharply.
