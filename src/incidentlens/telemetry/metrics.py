"""scan_metric_anomalies: which metrics changed most in the incident window.

For every (service, metric) series:
    score = (median(window) - median(baseline)) / scale(baseline)
where scale is the baseline's robust spread (1.4826 * MAD), floored so flat
series don't divide by zero. The change time is the first point in the window
where a 15-second rolling median leaves the baseline band.
"""

from typing import Any

import numpy as np
import pandas as pd

from incidentlens.telemetry.incident import Incident
from incidentlens.telemetry.store import connect

MAD_TO_SIGMA = 1.4826
REL_FLOOR = 0.05  # spread is at least 5% of the baseline level...
ABS_FLOOR = 1e-3  # ...and never below this
CHANGE_BAND = 3.0  # rolling median this many scales away = "changed"
ROLLING = 15  # seconds


def _scale(baseline: pd.Series) -> float:
    med = float(baseline.median())
    mad = float((baseline - med).abs().median())
    return max(MAD_TO_SIGMA * mad, REL_FLOOR * abs(med), ABS_FLOOR)


def score_series(base: pd.Series, win: pd.Series, win_ts: pd.Series) -> dict[str, Any] | None:
    """Score one series. Returns None if either window has too little data."""
    if len(base) < 30 or len(win) < 30:
        return None
    base_med = float(base.median())
    win_med = float(win.median())
    scale = _scale(base)
    score = (win_med - base_med) / scale

    rolling = win.rolling(ROLLING, min_periods=5).median()
    outside = (rolling - base_med).abs() > CHANGE_BAND * scale
    change_ts = win_ts[outside.to_numpy()].min() if bool(outside.any()) else None

    return {
        "score": score,
        "baseline_median": base_med,
        "window_median": win_med,
        "change_ts": change_ts,
    }


SCORE_CAP = 1000.0  # beyond this the exact number means nothing to a reader


def _fmt(x: float) -> float:
    return float(np.format_float_positional(x, precision=3, unique=False, fractional=False))


def _display_score(score: float) -> float:
    return round(max(-SCORE_CAP, min(SCORE_CAP, score)), 1)


def _ratio(before: float, after: float) -> float | None:
    return _fmt(after / before) if before > 0 else None


def scan_metric_anomalies(incident: Incident, top_k: int = 10) -> dict[str, Any]:
    base_start, base_end = incident.baseline
    win_start, now = incident.window
    with connect(incident) as con:
        df = con.execute(
            "SELECT ts, service, metric, value FROM metrics WHERE ts >= ? ORDER BY ts",
            [base_start],
        ).df()

    in_base = (df["ts"] >= base_start) & (df["ts"] < base_end)
    in_win = df["ts"] >= win_start

    rows: list[dict[str, Any]] = []
    for (service, metric), g in df.groupby(["service", "metric"], sort=False):
        b, w = in_base[g.index], in_win[g.index]
        r = score_series(g.loc[b, "value"], g.loc[w, "value"], g.loc[w, "ts"])
        if r is not None:
            rows.append({"service": service, "metric": metric, **r})

    # Ties are broken by name so the output never depends on row order (reproducibility).
    rows.sort(key=lambda r: (-abs(r["score"]), r["service"], r["metric"]))

    services: dict[str, float] = {}
    for r in rows:
        services.setdefault(r["service"], abs(r["score"]))

    return {
        "tool": "scan_metric_anomalies",
        "incident_id": incident.incident_id,
        "now": now.isoformat(),
        "baseline": [base_start.isoformat(), base_end.isoformat()],
        "window": [win_start.isoformat(), now.isoformat()],
        "anomalies": [
            {
                "service": r["service"],
                "metric": r["metric"],
                "score": _display_score(r["score"]),
                "direction": "up" if r["score"] > 0 else "down",
                "baseline_median": _fmt(r["baseline_median"]),
                "window_median": _fmt(r["window_median"]),
                "ratio": _ratio(r["baseline_median"], r["window_median"]),
                "change_ts": r["change_ts"].isoformat() if r["change_ts"] is not None else None,
            }
            for r in rows[:top_k]
        ],
        "services_ranked": [
            {"service": s, "max_abs_score": _display_score(v)}
            for s, v in list(services.items())[:top_k]
        ],
    }
