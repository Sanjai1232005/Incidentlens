"""Extract per-incident facts from the TRAIN split, for writing the knowledge base.

    uv run python -m eval.kb_facts            # writes knowledge/_facts/train_facts.json
    uv run python -m eval.kb_facts --summary  # also prints per-fault-type statistics

Runs the deterministic tools on every prepared train incident and joins them with
the train answers. Runbooks and postmortems are then written from these measured
facts, so the knowledge base describes what the tools really show.

Reads answers, so it lives with the evaluator. It refuses anything but the train
split: the knowledge base must never contain dev or test information.
"""

import argparse
import json
import statistics
from collections import defaultdict
from datetime import datetime
from typing import Any

from incidentlens.data.paths import ANSWERS_DIR, PROCESSED_DIR, ROOT
from incidentlens.telemetry.alert import build_alert
from incidentlens.telemetry.incident import Incident
from incidentlens.telemetry.logs import summarize_logs
from incidentlens.telemetry.metrics import scan_metric_anomalies
from incidentlens.telemetry.traces import analyze_traces

FACTS_FILE = ROOT / "knowledge" / "_facts" / "train_facts.json"
SPLIT = "train"
FAULT_NAMES = {"mem": "memory"}  # benchmark label -> project fault type


def _rank(services: list[str], target: str) -> int | None:
    ordered = list(dict.fromkeys(services))
    return ordered.index(target) + 1 if target in ordered else None


def _secs_after(ts: str | None, fault: datetime) -> float | None:
    return None if ts is None else (datetime.fromisoformat(ts) - fault).total_seconds()


def incident_facts(iid: str, truth: dict[str, Any]) -> dict[str, Any]:
    inc = Incident.load(iid)
    rc = truth["root_cause_service"]
    m = scan_metric_anomalies(inc, top_k=20)
    t = analyze_traces(inc, top_k=20)
    lg = summarize_logs(inc, top_k=20)

    rc_metrics = [
        {**a, "change_after_fault_s": _secs_after(a.get("change_ts"), inc.fault_ts)}
        for a in m["anomalies"]
        if a["service"] == rc
    ]
    return {
        "incident_id": iid,
        "root_cause_service": rc,
        "fault": FAULT_NAMES.get(truth["fault"], truth["fault"]),
        "alert": build_alert(inc),
        "metric_rank": _rank([s["service"] for s in m["services_ranked"]], rc),
        "edge_rank": _rank([e["callee"] for e in t["degraded_edges"]], rc),
        "top_anomalies": m["anomalies"][:5],
        "root_cause_metrics": rc_metrics,
        "edges_into_root_cause": [e for e in t["degraded_edges"] if e["callee"] == rc],
        "top_edges": t["degraded_edges"][:3],
        "root_cause_self_time": next((s for s in t["self_time"] if s["service"] == rc), None),
        "changed_logs": lg["changed_templates"][:6],
    }


def _median(xs: list[float]) -> float | None:
    return round(statistics.median(xs), 2) if xs else None


def _metric_stats(hits: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "cases": len(hits),
        "median_ratio": _median([h["ratio"] for h in hits if h["ratio"] is not None]),
        "median_abs_score": _median([abs(h["score"]) for h in hits]),
        "median_change_after_fault_s": _median(
            [h["change_after_fault_s"] for h in hits if h["change_after_fault_s"] is not None]
        ),
    }


def summarize(facts: list[dict[str, Any]]) -> dict[str, Any]:
    """Per fault type: how often each root-cause metric is anomalous, typical ratios,
    edge behaviour and ranks. Used to write the runbooks."""
    by_fault: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in facts:
        by_fault[f["fault"]].append(f)
    out: dict[str, Any] = {}
    for fault, cases in sorted(by_fault.items()):
        metric_hits: dict[str, list[dict[str, Any]]] = defaultdict(list)
        top_metric: dict[str, int] = defaultdict(int)
        for c in cases:
            rcm = c["root_cause_metrics"]
            if rcm:
                top_metric[rcm[0]["metric"] + ":" + rcm[0]["direction"]] += 1
            for a in rcm:
                metric_hits[a["metric"] + ":" + a["direction"]].append(a)
        gaps, errs, p90s = [], [], []
        for c in cases:
            for e in c["edges_into_root_cause"]:
                p90s.append((e["p90_ms"][0], e["p90_ms"][1]))
                if e.get("network_gap_p90_ms"):
                    gaps.append(e["network_gap_p90_ms"][1] - e["network_gap_p90_ms"][0])
                errs.append(e["error_rate"][1])
        out[fault] = {
            "cases": len(cases),
            "services": sorted({c["root_cause_service"] for c in cases}),
            "metric_rank_1": sum(c["metric_rank"] == 1 for c in cases),
            "edge_rank_1": sum(c["edge_rank"] == 1 for c in cases),
            "top_root_cause_metric": dict(sorted(top_metric.items(), key=lambda kv: -kv[1])),
            "root_cause_metric_seen": {
                k: _metric_stats(v)
                for k, v in sorted(metric_hits.items(), key=lambda kv: -len(kv[1]))
            },
            "edge_gap_increase_ms_median": round(statistics.median(gaps), 1) if gaps else None,
            "edge_error_rate_max": max(errs) if errs else None,
            "frontend_alert": sum(c["alert"].get("kind") == "frontend_symptom" for c in cases),
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()

    answers = json.loads((ANSWERS_DIR / "answers.json").read_text())
    ids = sorted(
        p.name
        for p in PROCESSED_DIR.iterdir()
        if p.is_dir() and answers.get(p.name, {}).get("split") == SPLIT
    )
    facts = []
    for iid in ids:
        assert answers[iid]["split"] == SPLIT  # never let dev/test into the KB
        facts.append(incident_facts(iid, answers[iid]))
        print(f"  {iid}", flush=True)
    summary = summarize(facts)
    FACTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    FACTS_FILE.write_text(
        json.dumps({"split": SPLIT, "summary": summary, "incidents": facts}, indent=1, default=str)
    )
    print(f"{len(facts)} train incidents -> {FACTS_FILE}")
    if args.summary:
        print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
