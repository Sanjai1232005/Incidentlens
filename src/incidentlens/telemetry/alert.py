"""Alert rule: the text that starts an investigation.

1. If frontend latency or error rate rose clearly (score >= 5 and ratio >= 1.5),
   the alert describes that user-facing symptom.
2. Otherwise a generic anomaly alert fires. It deliberately names no service:
   naming the most anomalous service would hand the agent the answer.
"""

from typing import Any

from incidentlens.telemetry.incident import Incident
from incidentlens.telemetry.metrics import score_series
from incidentlens.telemetry.store import connect

FRONTEND_METRICS = {
    "latency-50": "p50 latency",
    "latency-90": "p90 latency",
    "error": "error rate",
}
MIN_SCORE = 5.0
MIN_RATIO = 1.5
GENERIC_SCORE = 5.0


def build_alert(incident: Incident) -> dict[str, Any]:
    base_start, base_end = incident.baseline
    win_start, now = incident.window
    with connect(incident) as con:
        df = con.execute(
            "SELECT ts, service, metric, value FROM metrics WHERE ts >= ?", [base_start]
        ).df()

    in_base = (df["ts"] >= base_start) & (df["ts"] < base_end)
    in_win = df["ts"] >= win_start

    best: tuple[float, str, float, float, Any] | None = None
    anomalous: set[tuple[str, str]] = set()
    first_change = None
    for (service, metric), g in df.groupby(["service", "metric"], sort=False):
        b, w = in_base[g.index], in_win[g.index]
        r = score_series(g.loc[b, "value"], g.loc[w, "value"], g.loc[w, "ts"])
        if r is None:
            continue
        if abs(r["score"]) >= GENERIC_SCORE:
            anomalous.add((str(service), str(metric)))
            if r["change_ts"] is not None and (
                first_change is None or r["change_ts"] < first_change
            ):
                first_change = r["change_ts"]
        if service == "frontend" and metric in FRONTEND_METRICS and r["baseline_median"] > 0:
            ratio = r["window_median"] / r["baseline_median"]
            if (
                r["score"] >= MIN_SCORE
                and ratio >= MIN_RATIO
                and (best is None or r["score"] > best[0])
            ):
                best = (
                    r["score"],
                    str(metric),
                    r["baseline_median"],
                    r["window_median"],
                    r["change_ts"],
                )

    if best is not None:
        _, metric, before, after, change_ts = best
        text = (
            f"Frontend {FRONTEND_METRICS[metric]} is {after / before:.1f}x its baseline "
            f"({before:.3g} -> {after:.3g})."
        )
        kind, since = "frontend_symptom", change_ts
    else:
        n_services = len({s for s, _ in anomalous})
        text = (
            f"Anomaly detector: {len(anomalous)} metric(s) across {n_services} service(s) "
            "deviate from their baseline. No clear user-facing symptom at the frontend."
        )
        kind, since = "generic_anomaly", first_change

    return {
        "incident_id": incident.incident_id,
        "system": incident.manifest["system"],
        "kind": kind,
        "text": text,
        "since": since.isoformat() if since is not None else None,
        "now": now.isoformat(),
    }
