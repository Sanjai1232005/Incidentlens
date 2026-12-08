---
doc_type: architecture
service: all
title: Online Boutique system overview
source: curated from the Online Boutique architecture and RCAEval RE2 train-split telemetry
synthetic: true
---

# Online Boutique system overview

Online Boutique is a web shop made of small services that talk to each other over gRPC. A load generator sends steady shopper traffic to `frontend`. All services run as containers on one Kubernetes cluster.

## Call graph

Edges marked *traced* appear in `analyze_traces` and `get_service_graph`. The rest are real calls that the tracing setup does not record, so they only show up indirectly through metrics and logs.

| Caller | Callee | Traced | Purpose |
|---|---|---|---|
| frontend | productcatalogservice | yes | List and show products (highest call volume) |
| frontend | currencyservice | yes | Convert prices, list currencies |
| frontend | recommendationservice | yes | "You may also like" on product pages |
| frontend | checkoutservice | yes | Place an order |
| frontend | cartservice | no | Show and change the cart |
| frontend | shippingservice | no | Shipping quote |
| frontend | adservice | no | Text ads |
| recommendationservice | productcatalogservice | yes | Pick products to recommend |
| checkoutservice | productcatalogservice | yes | Price the items in the order |
| checkoutservice | currencyservice | yes | Convert order totals |
| checkoutservice | paymentservice | yes | Charge the card |
| checkoutservice | emailservice | yes | Send the order confirmation |
| checkoutservice | cartservice | no | Read and empty the cart |
| checkoutservice | shippingservice | no | Quote and ship the order |
| cartservice | redis | no | Cart storage |

## Telemetry available

- **Metrics (1 per second):** `cpu`, `mem`, `diskio`, `socket`, `workload`, `latency-50`, `latency-90` for most services. `error` exists for `frontend`, `frontend-external` and `productcatalogservice`. `redis` has only `cpu`, `mem`, `diskio` and `socket`. `cartservice`, `paymentservice` and `shippingservice` have no `diskio`.
- **Logs:** all services except `productcatalogservice`, which writes no logs in normal operation. Volume ranges from very high (`frontend`, `currencyservice`) to very low (`emailservice`, `paymentservice`, `redis`).
- **Traces:** `frontend`, `checkoutservice`, `currencyservice`, `emailservice`, `paymentservice`, `productcatalogservice`, `recommendationservice`.

## How problems spread

A caller's latency includes the time spent waiting for its callees. A slow service therefore makes every service above it slower too, and the biggest number is not always at the cause. Two common patterns:

- **Shared dependency:** `productcatalogservice` is called by `frontend`, `recommendationservice` and `checkoutservice`. If it slows down, all three callers slow down. `recommendationservice` can show the larger latency jump because each of its requests calls the catalog.
- **Checkout chain:** `checkoutservice` calls six services in sequence for each order. A problem in any of them raises `checkoutservice` latency and then `frontend` checkout latency.

To find the cause, compare a caller's latency with the callee's own time. `analyze_traces` reports `network_gap` (caller-observed minus callee-internal time) and `self_time` for this purpose.
