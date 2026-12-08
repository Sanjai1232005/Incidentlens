"""BARO-style statistical root-cause ranking (no LLM): the C0 baseline.

Follows BARO's RobustScorer (Pham, Ha, Zhang, FSE 2024). For every (service, metric):

    score = max over the incident window of |x - median(baseline)| / IQR(baseline)

with IQR = q75 - q25 of the baseline, and scale 1 when the IQR is 0 (the scikit-learn
RobustScaler convention BARO builds on). A service's score is its highest metric score;
services are ranked by it.

Differences from BARO, stated plainly:
- The anomalous period is the incident clock's window (last 5 minutes before "now")
  instead of BARO's Bayesian change-point detection, so every method sees the same data.
- BARO ranks services only. For the fault-type comparison, a minimal rule maps the
  service's top metric to a fault: cpu, mem -> memory, diskio -> disk, socket; latency,
  error or workload -> loss if throughput (workload) fell below 70% of baseline, else
  delay.
"""

from typing import Any

import numpy as np

from incidentlens.telemetry.incident import Incident
from incidentlens.telemetry.store import connect

RESOURCE_FAULT = {"cpu": "cpu", "mem": "memory", "diskio": "disk", "socket": "socket"}
LOSS_THROUGHPUT_RATIO = 0.7
MIN_POINTS = 30


def robust_score(base: np.ndarray, win: np.ndarray) -> float | None:
    if len(base) < MIN_POINTS or len(win) < MIN_POINTS:
        return None
    med = float(np.median(base))
    q75, q25 = np.percentile(base, [75, 25])
    iqr = float(q75 - q25) or 1.0
    return float(np.max(np.abs(win - med)) / iqr)


def _fault_guess(top_metric: str, workload_ratio: float | None) -> str:
    if top_metric in RESOURCE_FAULT:
        return RESOURCE_FAULT[top_metric]
    if workload_ratio is not None and workload_ratio < LOSS_THROUGHPUT_RATIO:
        return "loss"
    return "delay"


def rank_root_causes_baseline(incident: Incident, top_k: int = 5) -> dict[str, Any]:
    base_start, base_end = incident.baseline
    win_start, _ = incident.window
    with connect(incident) as con:
        df = con.execute(
            "SELECT ts, service, metric, value FROM metrics WHERE ts >= ? "
            "ORDER BY service, metric, ts",
            [base_start],
        ).df()
    in_base = (df["ts"] >= base_start) & (df["ts"] < base_end)
    in_win = df["ts"] >= win_start

    best: dict[str, tuple[float, str]] = {}
    workload_ratio: dict[str, float] = {}
    for (service, metric), g in df.groupby(["service", "metric"], sort=True):
        b = g.loc[in_base[g.index], "value"].to_numpy(dtype=float)
        w = g.loc[in_win[g.index], "value"].to_numpy(dtype=float)
        s = robust_score(b, w)
        if s is None:
            continue
        svc, met = str(service), str(metric)
        if met == "workload" and len(b) and float(np.median(b)) > 0:
            workload_ratio[svc] = float(np.median(w)) / float(np.median(b))
        if svc not in best or s > best[svc][0]:
            best[svc] = (s, met)

    ranked = sorted(best.items(), key=lambda kv: (-kv[1][0], kv[0]))[:top_k]
    return {
        "tool": "rank_root_causes_baseline",
        "incident_id": incident.incident_id,
        "method": "BARO-style RobustScorer: max |x - median| / IQR, incident window vs baseline",
        "ranking": [
            {
                "service": svc,
                "score": round(score, 2),
                "top_metric": met,
                "fault_guess": _fault_guess(met, workload_ratio.get(svc)),
            }
            for svc, (score, met) in ranked
        ],
    }
