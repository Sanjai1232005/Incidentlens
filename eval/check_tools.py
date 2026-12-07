"""Check deterministic tools against hidden answers (evaluator only).

    uv run python -m eval.check_tools                 # dev split
    uv run python -m eval.check_tools --split train
    uv run python -m eval.check_tools --alerts        # also print alert text

For each tool, the "rank" is where the true root-cause service first appears in
that tool's ordered output. Refuses the test split: test answers are only for
the final, frozen evaluation.
"""

import argparse
import json
import time
from collections.abc import Callable
from typing import Any

from incidentlens.data.paths import ANSWERS_DIR, PROCESSED_DIR
from incidentlens.telemetry.alert import build_alert
from incidentlens.telemetry.graph import get_service_graph
from incidentlens.telemetry.incident import Incident
from incidentlens.telemetry.logs import summarize_logs
from incidentlens.telemetry.metrics import scan_metric_anomalies
from incidentlens.telemetry.traces import analyze_traces


def _ordered(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


# tool name -> (function, how to read an ordered service list from its output)
TOOLS: dict[
    str, tuple[Callable[[Incident], dict[str, Any]], Callable[[dict[str, Any]], list[str]]]
] = {
    "metrics": (scan_metric_anomalies, lambda r: [s["service"] for s in r["services_ranked"]]),
    "logs": (
        summarize_logs,
        lambda r: _ordered(
            [t["service"] for t in r["changed_templates"]]
            + [v["service"] for v in r["volume_by_service"]]
        ),
    ),
    "edges": (analyze_traces, lambda r: _ordered([e["callee"] for e in r["degraded_edges"]])),
    "self": (analyze_traces, lambda r: [s["service"] for s in r["self_time"]]),
    "graph": (get_service_graph, lambda r: []),
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="dev", choices=["train", "dev"])
    parser.add_argument("--alerts", action="store_true")
    args = parser.parse_args()

    answers = json.loads((ANSWERS_DIR / "answers.json").read_text())
    ids = sorted(
        p.name
        for p in PROCESSED_DIR.iterdir()
        if p.is_dir() and answers.get(p.name, {}).get("split") == args.split
    )

    ranked_tools = [t for t in TOOLS if t != "graph"]
    hits = {t: {1: 0, 3: 0} for t in ranked_tools}
    tokens: dict[str, int] = {}
    millis: dict[str, float] = {}
    print(
        f"{'incident':13} {'root cause':22} {'fault':6} "
        + " ".join(f"{t:>7}" for t in ranked_tools)
    )
    for iid in ids:
        truth = answers[iid]
        inc = Incident.load(iid)
        cache: dict[str, dict[str, Any]] = {}
        ranks = []
        for name, (fn, order) in TOOLS.items():
            key = fn.__name__
            if key not in cache:
                t0 = time.perf_counter()
                cache[key] = fn(inc)
                millis[key] = max(millis.get(key, 0.0), (time.perf_counter() - t0) * 1000)
                tokens[key] = max(tokens.get(key, 0), len(json.dumps(cache[key])) // 4)
            if name == "graph":
                continue
            services = order(cache[key])
            svc = truth["root_cause_service"]
            rank = services.index(svc) + 1 if svc in services else None
            for k in (1, 3):
                hits[name][k] += rank is not None and rank <= k
            ranks.append(f"{rank!s:>7}")
        print(f"{iid:13} {truth['root_cause_service']:22} {truth['fault']:6} " + " ".join(ranks))
        if args.alerts:
            alert = build_alert(inc)
            print(f"    alert[{alert['kind']}]: {alert['text']}")

    n = len(ids)
    print(f"\n{args.split}: {n} incidents")
    for t in ranked_tools:
        print(f"  {t:8} top-1 {hits[t][1]:2}/{n}   top-3 {hits[t][3]:2}/{n}")
    print("\nworst case per tool:")
    for key in tokens:
        print(f"  {key:22} ~{tokens[key]:5} tokens  {millis[key]:6.0f} ms")


if __name__ == "__main__":
    main()
