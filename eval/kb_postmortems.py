"""Write knowledge/postmortems/*.md for selected TRAIN incidents.

    uv run python -m eval.kb_facts          # first: measure the train incidents
    uv run python -m eval.kb_postmortems    # then: write the postmortems

The evidence sections (alert, timeline, tables) are generated from the
deterministic tool outputs, so no number is typed by hand. The analysis (summary,
what misled, how to recognise it, remediation) is written by hand below. Only
train incidents are allowed.
"""

import json
from typing import Any

from eval.kb_facts import FACTS_FILE
from incidentlens.data.paths import ROOT, SPLITS_FILE
from incidentlens.retrieval.corpus import KNOWLEDGE_DIR

OUT_DIR = KNOWLEDGE_DIR / "postmortems"

REMEDIATION = {
    "cpu": [
        "Find and stop the process using the CPU (in a real system: a runaway job, a hot loop, "
        "a noisy neighbour).",
        "Short term: restart the pod or scale out the service; raise its CPU limit if it is "
        "throttled.",
        "Follow-up: add an alert on per-service CPU against its limit.",
    ],
    "memory": [
        "Restart the pod to release memory; check for an out-of-memory kill.",
        "Find what is allocating (leak, unbounded cache, large request) before raising the "
        "memory limit.",
        "Follow-up: alert on memory growth rate, not just an absolute threshold.",
    ],
    "disk": [
        "Find the process doing heavy disk I/O (log flood, temp files, batch job) and stop it.",
        "Move heavy I/O off the request path; check the node's disk throttling.",
        "Follow-up: alert on per-container disk I/O.",
    ],
    "socket": [
        "Check open connections and file descriptors for the service; restart the pod to "
        "release them.",
        "Look for connection leaks (clients not closed, no pooling) and set connection limits.",
        "Follow-up: alert on socket count against the file-descriptor limit.",
    ],
    "delay": [
        "Check the network path to the service: node network, service mesh or proxy, recent "
        "network policy or traffic-shaping changes.",
        "Reschedule the pod to another node if one node's network is slow.",
        "Follow-up: alert on caller-observed edge latency (p90) per dependency.",
    ],
    "loss": [
        "Check the network path to the service for packet loss: node network interface, CNI, "
        "proxy, recent network changes.",
        "Reschedule the pod to another node; make sure callers use deadlines and retries with "
        "backoff.",
        "Follow-up: alert on caller timeouts and on throughput drops per dependency.",
    ],
}

CAUSE = {
    "cpu": "CPU saturation in",
    "memory": "Memory pressure in",
    "disk": "Disk I/O stress in",
    "socket": "Socket exhaustion in",
    "delay": "Added network delay on calls to and from",
    "loss": "Packet loss on calls to and from",
}

# Hand-written analysis per train incident: title, summary, what misled, how to recognise.
ANALYSIS: dict[str, dict[str, str]] = {
    "inc-3cc10ccc": {
        "title": "checkoutservice CPU saturation slows order placement",
        "summary": "checkoutservice CPU went from about 0.4 to about 17 units within half a "
        "minute of the fault. Its own processing time (self time p90) rose about 5x, so "
        "orders took longer, and checkout traffic seen by the frontend dropped.",
        "misled": "The alert was generic: the frontend's overall latency barely moved, "
        "because checkout is a small share of shop traffic. Other services logged less "
        "(cart, shipping, ads) simply because fewer shoppers completed their journeys.",
        "recognise": "A large CPU rise in one service, with its self time rising while its "
        "outgoing edges stay normal. Memory rises only slightly and diskio does not "
        "change, which separates CPU stress from memory or disk stress.",
    },
    "inc-e5abfe8e": {
        "title": "currencyservice CPU saturation raises latency on every page",
        "summary": "currencyservice CPU rose from about 33 to 50 units and its median "
        "latency rose about 9x. Every page converts prices, so frontend p50 latency "
        "tripled and the alert fired on the frontend.",
        "misled": "The frontend was the most anomalous service by score, because the "
        "currency slowdown was spread across almost every request. The cause ranked second "
        "in the metric scan.",
        "recognise": "Both edges into currencyservice (from frontend and from checkout) "
        "slowed by about the same amount, while currencyservice's own self time stayed "
        "flat. Slower responses with high CPU on the callee point at a CPU-starved callee.",
    },
    "inc-498b272d": {
        "title": "productcatalogservice CPU saturation, seen first at recommendationservice",
        "summary": "productcatalogservice CPU rose about 5x within 10 seconds of the fault, "
        "and its p90 latency went from about 4 ms to about 80 ms. All three callers slowed.",
        "misled": "recommendationservice had the highest anomaly score, because every "
        "recommendation lists the whole catalog. Looking only at the metric ranking would "
        "blame recommendationservice.",
        "recognise": "All edges into productcatalogservice (from frontend, checkout and "
        "recommendation) degraded together by about 80 ms. The service that all degraded "
        "edges have in common is the cause. Its own CPU confirms it.",
    },
    "inc-8e8d35d1": {
        "title": "Network delay to emailservice slows checkout only",
        "summary": "Calls from checkoutservice to emailservice went from about 5 ms to about "
        "205 ms at p90. emailservice's own processing time did not change, so the extra "
        "time was spent on the network.",
        "misled": "The frontend showed almost no symptom, so the alert was generic. "
        "checkoutservice latency rose because it waits for the email to be sent.",
        "recognise": "A jump in the edge's network gap (caller-observed minus callee-internal "
        "time) of about 200 ms, with flat CPU, memory and self time on the callee. That is "
        "added network delay, not an overloaded service.",
    },
    "inc-d20ce821": {
        "title": "Network delay to currencyservice slows the whole shop",
        "summary": "Every call to currencyservice gained about 150-160 ms at p90, from both "
        "frontend and checkout. Because pages make several conversions, frontend p90 "
        "latency rose 8x.",
        "misled": "checkoutservice and frontend had higher anomaly scores than "
        "currencyservice, which ranked third in the metric scan. Their latency includes "
        "the delayed currency calls.",
        "recognise": "The edges into currencyservice are the most degraded edges, their "
        "network gap rose by the same amount, and currencyservice's CPU and self time "
        "stayed flat. That pattern means network delay to the callee.",
    },
    "inc-bdf8aad8": {
        "title": "Network delay to productcatalogservice, the most-called backend",
        "summary": "Every call into productcatalogservice gained about 200 ms at p90. Product "
        "pages make many catalog calls, so frontend median latency rose about 26x.",
        "misled": "The frontend and recommendationservice both scored higher than the "
        "catalog, which ranked third. productcatalogservice normally writes no logs, so "
        "log tools showed nothing for it.",
        "recognise": "The two most degraded edges both go into productcatalogservice and "
        "both gained about the same delay, while its self time stayed at a few "
        "microseconds. Throughput into it dropped because callers were waiting.",
    },
    "inc-2bb29bef": {
        "title": "Disk I/O stress on emailservice",
        "summary": "emailservice disk I/O went from zero to a very high rate, with CPU up "
        "about 65x and memory up about 3x. Confirmation emails took longer, and checkout "
        "slowed slightly.",
        "misled": "The frontend showed no clear symptom, so the alert was generic. Some "
        "recommendation log templates disappeared, but that was a side effect of lower "
        "shopper throughput, not a cause.",
        "recognise": "diskio rising from a zero baseline is the clearest disk signal. CPU and "
        "memory rise too, so look at diskio before calling it a CPU or memory fault.",
    },
    "inc-407a9f7e": {
        "title": "Disk stress on productcatalogservice that looked like a memory fault",
        "summary": "productcatalogservice memory rose about 13x and CPU about 6x within "
        "21 seconds of the fault, and its latency rose about 17x at p90. All callers slowed.",
        "misled": "The scan did not flag diskio for this incident; memory was the top "
        "signal. On its own the evidence looks the same as a memory fault on this service.",
        "recognise": "When memory and CPU jump together, check diskio explicitly (for "
        "example with query_telemetry_sql). A likely reason memory rises is that disk "
        "writes fill the page cache, which counts as container memory. Treat memory versus "
        "disk as uncertain unless diskio confirms it, and say so in the report.",
    },
    "inc-c923bc4f": {
        "title": "Disk I/O stress on recommendationservice",
        "summary": "recommendationservice disk I/O went from zero to a very high rate, its "
        "memory rose about 10x and its own processing time about 27x. Product pages waited "
        "for recommendations.",
        "misled": "The recommendationservice→productcatalogservice edge also slowed, which "
        "can suggest the catalog is at fault. The slowdown was on recommendationservice's "
        "side of that call.",
        "recognise": "Self time of recommendationservice rose sharply, and its diskio jumped "
        "from zero. A callee problem would show the callee's self time rising instead.",
    },
    "inc-c9e38942": {
        "title": "Packet loss at checkoutservice delays orders by seconds",
        "summary": "checkoutservice p90 latency rose from about 0.2 s to about 3.8 s. Its "
        "calls to productcatalogservice and emailservice also slowed to over 400 ms, "
        "because the lost packets were on checkoutservice's own network.",
        "misled": "Several of checkoutservice's outgoing edges degraded, which suggests its "
        "callees. The edges into checkoutservice ranked only third among degraded edges.",
        "recognise": "When every edge touching one service degrades (incoming and outgoing), "
        "the problem is that service's network. Latency of whole seconds with no CPU rise "
        "points at packet loss and retransmission, not overload.",
    },
    "inc-6f03d011": {
        "title": "Packet loss at productcatalogservice breaks recommendations",
        "summary": "Calls to productcatalogservice took about 3.5-4 s at p90 and its "
        "throughput fell about 85%. Its CPU fell, because it received fewer requests. "
        "recommendationservice failed and frontend logged 'failed to get product "
        "recommendations'.",
        "misled": "recommendationservice had the highest latency and new error logs (Python "
        "tracebacks). The catalog ranked second in the metric scan and normally writes "
        "no logs; here it logged only a trace-export timeout.",
        "recognise": "Edges into productcatalogservice show multi-second latency and a big "
        "drop in calls per minute, while its CPU goes down, not up. That combination points "
        "at packet loss on the callee.",
    },
    "inc-870814bb": {
        "title": "Packet loss at recommendationservice",
        "summary": "recommendationservice p90 latency rose to about 1.7 s, and its own call "
        "to the catalog also slowed. The frontend logged 'failed to get product "
        "recommendations'.",
        "misled": "The recommendationservice→productcatalogservice edge degraded too, which "
        "could suggest the catalog. But the catalog edges from frontend and checkout "
        "barely changed (a few milliseconds).",
        "recognise": "Only edges touching recommendationservice degraded. A catalog problem "
        "would slow the frontend and checkout catalog edges too.",
    },
    "inc-1d28b067": {
        "title": "Memory stress on checkoutservice",
        "summary": "checkoutservice memory rose about 17x and CPU about 50x within "
        "11 seconds of the fault, and orders took up to 2 s at p90.",
        "misled": "CPU had the highest score, which suggests a CPU fault. The alert was "
        "generic because checkout is a small share of frontend traffic.",
        "recognise": "A large memory rise together with the CPU rise. A pure CPU fault moves "
        "memory only slightly (about 1.3x in the train cases).",
    },
    "inc-847b7ca5": {
        "title": "Memory stress on emailservice",
        "summary": "emailservice memory rose about 6x and CPU about 60x, and its p90 latency "
        "went from about 5 ms to about 1.75 s. checkoutservice waited for it.",
        "misled": "checkoutservice latency rose a lot, but its edge to emailservice explains "
        "nearly all of it. The frontend showed no clear symptom.",
        "recognise": "Memory and CPU jump together on the callee at the same moment, with "
        "multi-second callee latency. That points at memory pressure (swapping or garbage "
        "collection), not a network problem.",
    },
    "inc-22a75561": {
        "title": "Memory stress on productcatalogservice, blamed on recommendations",
        "summary": "productcatalogservice memory rose about 12x and CPU about 5x. "
        "recommendationservice→productcatalogservice calls took about 1 s at p90.",
        "misled": "recommendationservice and frontend scored higher than the catalog, which "
        "ranked third. The frontend logged 'failed to retrieve ads', an unrelated side "
        "effect.",
        "recognise": "Edges into productcatalogservice degraded while its memory and CPU "
        "jumped at the same moment. Callers that only wait show latency but no resource "
        "change.",
    },
    "inc-0776f54c": {
        "title": "Socket exhaustion on checkoutservice",
        "summary": "checkoutservice open sockets rose from 9 to 22, and its memory nearly "
        "doubled. Order latency rose at the frontend edge.",
        "misled": "Latency barely moved in the service's own metrics and CPU rose only a "
        "little, so the anomaly was easy to dismiss. The alert was generic.",
        "recognise": "A sharp rise in the socket count of one service is the main signal. "
        "Its outgoing call to paymentservice also slowed, which fits a service struggling to "
        "open connections.",
    },
    "inc-a28d1285": {
        "title": "Socket exhaustion on currencyservice",
        "summary": "currencyservice open sockets rose from 4 to 18 and its median latency "
        "about 18x. Frontend latency rose about 4x because every page converts prices.",
        "misled": "CPU also rose (about 1.5x), which might suggest a CPU fault.",
        "recognise": "The socket count rose far more, in relative terms, than CPU. In CPU "
        "faults the socket count moves by only one or two.",
    },
    "inc-c4a56b72": {
        "title": "Socket exhaustion on productcatalogservice",
        "summary": "productcatalogservice open sockets went from 5 to 49 within 5 seconds of "
        "the fault, and every caller's edge into it slowed by about 100 ms.",
        "misled": "recommendationservice latency rose, as it does for any catalog problem. "
        "CPU on the catalog also rose to about 20 units.",
        "recognise": "The socket metric was the top anomaly, and it changed before the latency "
        "did. A socket count around 10x its baseline is a strong socket-exhaustion signal.",
    },
}


def _fmt(x: Any) -> str:
    if isinstance(x, float):
        if abs(x) >= 1e6:
            return f"{x / 1e6:,.1f}M"
        if abs(x) >= 100:
            return f"{x:,.0f}"
        return f"{x:.3g}"
    return str(x)


def _ms(pair: list[float] | None) -> str:
    return "n/a" if pair is None else f"{_fmt(pair[0])} → {_fmt(pair[1])} ms"


def render(f: dict[str, Any], a: dict[str, str]) -> str:
    rc, fault, iid = f["root_cause_service"], f["fault"], f["incident_id"]
    lines = [
        "---",
        "doc_type: postmortem",
        f"service: {rc}",
        f"fault_type: {fault}",
        f"source_incident: {iid}",
        f"title: {a['title']}",
        "source: train-split incident; evidence generated from the deterministic tools, "
        "analysis hand-written",
        "synthetic: true",
        "---",
        "",
        f"# Postmortem: {a['title']}",
        "",
        f"**Incident:** {iid} (train split) · **Root cause:** `{rc}` · **Fault type:** {fault}",
        "",
        "## Summary",
        "",
        a["summary"],
        "",
        "## Alert",
        "",
        f"> {f['alert']['text']}",
        "",
        "## Timeline",
        "",
        "Times are seconds after the fault started.",
        "",
    ]
    events = sorted(
        (m["change_after_fault_s"], m["metric"], m["direction"])
        for m in f["root_cause_metrics"]
        if m["change_after_fault_s"] is not None
    )
    lines += [f"- **+{t:.0f} s:** `{rc}` {metric} goes {d}" for t, metric, d in events[:6]]
    lines += [
        "- **+300 s:** investigation starts (incident clock 'now')",
        "",
        "## Evidence",
        "",
        "Strongest metric anomalies across all services (robust z-score, last 5 min vs the "
        "10 min before):",
        "",
        "| Service | Metric | Change | Before → after (median) | Score |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {m['service']} | {m['metric']} | {m['direction']} | {_fmt(m['baseline_median'])} → "
        f"{_fmt(m['window_median'])} | {m['score']} |"
        for m in f["top_anomalies"][:5]
    ]
    lines += [
        "",
        "Most degraded call edges (caller-observed p90 latency, before → after):",
        "",
        "| Caller → callee | p90 latency | Network gap p90 | Calls/min |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {e['caller']} → {e['callee']} | {_ms(e['p90_ms'])} | "
        f"{_ms(e.get('network_gap_p90_ms'))} | {_fmt(e['calls_per_min'][0])} → "
        f"{_fmt(e['calls_per_min'][1])} |"
        for e in f["top_edges"][:3]
    ]
    st = f["root_cause_self_time"]
    if st:
        lines += ["", f"Self time of `{rc}` (p90): {_ms(st['self_p90_ms'])} ({st['ratio']}x)."]
    logs = [lg for lg in f["changed_logs"] if lg["error_like"]][:3]
    if logs:
        lines += ["", "Error-like log templates that changed (untrusted text, masked):", ""]
        lines += [
            f"- `{lg['service']}` ({lg['change']}, {lg['baseline_per_min']} → "
            f"{lg['window_per_min']}/min): `{lg['template'][:140]}`"
            for lg in logs
        ]
    lines += [
        "",
        "## Root cause",
        "",
        f"{CAUSE[fault]} `{rc}`.",
        "",
        "## What misled",
        "",
        a["misled"],
        "",
        "## How to recognise it next time",
        "",
        a["recognise"],
        "",
        "## Remediation",
        "",
    ]
    lines += [f"{i}. {step}" for i, step in enumerate(REMEDIATION[fault], 1)]
    return "\n".join(lines) + "\n"


def main() -> None:
    train = set(json.loads(SPLITS_FILE.read_text())["train"])
    facts = json.loads(FACTS_FILE.read_text())
    assert facts["split"] == "train"
    by_id = {f["incident_id"]: f for f in facts["incidents"]}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for iid, analysis in ANALYSIS.items():
        if iid not in train:
            raise SystemExit(f"{iid} is not a train incident")
        f = by_id[iid]
        name = f"{f['fault']}-{f['root_cause_service']}-{iid.removeprefix('inc-')}.md"
        (OUT_DIR / name).write_text(render(f, analysis), encoding="utf-8")
        print(f"  {name}")
    print(f"{len(ANALYSIS)} postmortems -> {OUT_DIR.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
