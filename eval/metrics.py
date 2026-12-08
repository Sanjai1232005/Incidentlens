"""Scoring of predictions against the hidden answers (evaluator only).

Accuracy (RCAEval conventions):
  AC@k       the true root-cause service is among the first k distinct services
  Avg@5      mean of AC@1..AC@5
  fault@1    the top prediction's fault type equals the true fault type
  joint@1    both the top service and its fault type are right

Groundedness (LLM configs):
  report_valid      the report passed the code checks (citations exist, telemetry, ...)
  citation_ok_rate  share of cited evidence IDs that exist in the run's evidence store
  unknown_service   reasoning mentions a service name that does not exist (count)
  support_top       critic's rating of the top hypothesis (C2): yes / partly / no

Run statistics: completion (stop_reason == answered), cost, tokens, LLM and tool calls,
latency, truncated calls.
"""

import statistics
from dataclasses import asdict, dataclass, field
from typing import Any

FAULT_NAMES = {"mem": "memory"}  # benchmark label -> project fault type


@dataclass
class Prediction:
    incident_id: str
    ranked: list[dict[str, Any]]  # [{"service", "fault_type", "confidence"}], best first
    run_id: str | None = None
    stop_reason: str = "answered"
    report_valid: bool | None = None
    citations_total: int = 0
    citations_ok: int = 0
    unknown_service_mentions: int = 0
    support_top: str | None = None
    replans: int = 0
    cost_usd: float = 0.0
    tokens: int = 0
    llm_calls: int = 0
    tool_calls: int = 0
    cache_hits: int = 0
    truncated: int = 0
    latency_s: float = 0.0
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def distinct_services(ranked: list[dict[str, Any]]) -> list[str]:
    return list(dict.fromkeys(str(r["service"]) for r in ranked))


def score_one(pred: Prediction, truth: dict[str, Any]) -> dict[str, Any]:
    services = distinct_services(pred.ranked)
    true_service = truth["root_cause_service"]
    true_fault = FAULT_NAMES.get(truth["fault"], truth["fault"])
    top = pred.ranked[0] if pred.ranked else None
    ac = {k: float(true_service in services[:k]) for k in range(1, 6)}
    return {
        "incident_id": pred.incident_id,
        "true_service": true_service,
        "true_fault": true_fault,
        "pred_service": top["service"] if top else None,
        "pred_fault": top["fault_type"] if top else None,
        "rank": services.index(true_service) + 1 if true_service in services else None,
        "ac@1": ac[1],
        "ac@3": ac[3],
        "avg@5": sum(ac.values()) / 5,
        "fault@1": float(top is not None and top["fault_type"] == true_fault),
        "joint@1": float(top is not None and ac[1] == 1.0 and top["fault_type"] == true_fault),
        **{k: v for k, v in asdict(pred).items() if k not in ("ranked", "incident_id", "extra")},
    }


def _mean(rows: list[dict[str, Any]], key: str) -> float | None:
    vals = [float(r[key]) for r in rows if r.get(key) is not None]
    return round(statistics.fmean(vals), 4) if vals else None


def _pct(vals: list[float], q: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    return round(s[min(len(s) - 1, int(q * (len(s) - 1) + 0.5))], 2)


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    cost = sum(float(r["cost_usd"]) for r in rows)
    correct = sum(r["ac@1"] for r in rows)
    cited = sum(int(r["citations_total"]) for r in rows)
    valid = [r for r in rows if r["report_valid"] is not None]
    support = [r["support_top"] for r in rows if r["support_top"]]
    lat = [float(r["latency_s"]) for r in rows]
    return {
        "n": n,
        "ac@1": _mean(rows, "ac@1"),
        "ac@3": _mean(rows, "ac@3"),
        "avg@5": _mean(rows, "avg@5"),
        "fault@1": _mean(rows, "fault@1"),
        "joint@1": _mean(rows, "joint@1"),
        "completed": round(sum(r["stop_reason"] == "answered" for r in rows) / n, 4) if n else None,
        "report_valid": round(sum(bool(r["report_valid"]) for r in valid) / len(valid), 4)
        if valid
        else None,
        "citation_ok_rate": round(sum(int(r["citations_ok"]) for r in rows) / cited, 4)
        if cited
        else None,
        "unknown_service_mentions": sum(int(r["unknown_service_mentions"]) for r in rows),
        "support_top": {k: support.count(k) for k in ("yes", "partly", "no")} if support else None,
        "replans": sum(int(r["replans"]) for r in rows),
        "cost_usd": round(cost, 5),
        "cost_per_run": round(cost / n, 5) if n else None,
        "cost_per_correct": round(cost / correct, 5) if correct else None,
        "tokens_per_run": _mean(rows, "tokens"),
        "llm_calls_per_run": _mean(rows, "llm_calls"),
        "tool_calls_per_run": _mean(rows, "tool_calls"),
        "truncated": sum(int(r["truncated"]) for r in rows),
        "cache_hits": sum(int(r["cache_hits"]) for r in rows),
        "latency_p50_s": _pct(lat, 0.5),
        "latency_p95_s": _pct(lat, 0.95),
        "errors": sum(1 for r in rows if r.get("error")),
    }
