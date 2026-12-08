"""analyze_traces: which service-to-service calls got slower, rarer or failed.

Edges join each span to its parent span. A caller's span includes the time of
everything it calls, so a slow leaf makes every edge above it slow too. The
`self_time` section subtracts children's time from each span, which points at
the service where the time is actually spent.
"""

import math
from typing import Any

from incidentlens.telemetry.incident import BASELINE, WINDOW, Incident
from incidentlens.telemetry.store import connect

# The parent of a callee's server span is the caller's client span, so its duration
# is what the caller observes (network + callee). The gap between the two is the
# time spent on the network, where delay and packet-loss faults show up.
EDGES_SQL = """
SELECT p.service AS caller, c.service AS callee, c.ts >= $win AS in_window,
       count(*) AS calls,
       quantile_cont(p.duration_us, 0.5) AS p50,
       quantile_cont(p.duration_us, 0.9) AS p90,
       count(*) FILTER (WHERE c.status_code IS NOT NULL AND c.status_code <> 0) AS errors,
       quantile_cont(greatest(p.duration_us - c.duration_us, 0), 0.9) AS gap_p90
FROM traces c
JOIN traces p ON c.parent_span_id = p.span_id AND c.trace_id = p.trace_id
WHERE c.ts >= $base AND p.service <> c.service
GROUP BY ALL
"""

SELF_TIME_SQL = """
WITH child AS (
    SELECT trace_id, parent_span_id AS span_id, sum(duration_us) AS child_us
    FROM traces WHERE ts >= $base AND parent_span_id IS NOT NULL
    GROUP BY ALL
)
SELECT s.service, s.ts >= $win AS in_window,
       quantile_cont(greatest(s.duration_us - coalesce(child.child_us, 0), 0), 0.9) AS self_p90,
       count(*) AS spans
FROM traces s LEFT JOIN child USING (trace_id, span_id)
WHERE s.ts >= $base
GROUP BY ALL
"""


def _ms(us: float | None) -> float | None:
    return None if us is None else round(us / 1000, 2)


def _ratio(before: float | None, after: float | None) -> float | None:
    if not before or after is None:
        return None
    return round(after / before, 2)


def analyze_traces(incident: Incident, top_k: int = 8) -> dict[str, Any]:
    base_start, _ = incident.baseline
    win_start, now = incident.window
    params = {"base": base_start, "win": win_start}
    with connect(incident) as con:
        edge_rows = con.execute(EDGES_SQL, params).fetchall()
        self_rows = con.execute(SELF_TIME_SQL, params).fetchall()

    base_min, win_min = BASELINE.total_seconds() / 60, WINDOW.total_seconds() / 60

    Row = tuple[int, float | None, float | None, int, float | None]
    edges: dict[tuple[str, str], dict[bool, Row]] = {}
    for caller, callee, in_window, calls, p50, p90, errors, gap in edge_rows:
        edges.setdefault((caller, callee), {})[bool(in_window)] = (calls, p50, p90, errors, gap)

    empty: Row = (0, None, None, 0, None)
    edge_out: list[dict[str, Any]] = []
    for (caller, callee), periods in edges.items():
        b = periods.get(False, empty)
        w = periods.get(True, empty)
        p90_ratio = _ratio(b[2], w[2])
        p50_ratio = _ratio(b[1], w[1])
        # Floor the gap at 1 ms so sub-millisecond noise can't produce huge ratios.
        gap_ratio = _ratio(max(b[4] or 0, 1000), max(w[4] or 0, 1000))
        b_rate, w_rate = b[0] / base_min, w[0] / win_min
        rate_ratio = _ratio(b_rate, w_rate)
        b_err = b[3] / b[0] if b[0] else 0.0
        w_err = w[3] / w[0] if w[0] else 0.0
        score = max(
            abs(math.log2(p90_ratio)) if p90_ratio else 0.0,
            abs(math.log2(p50_ratio)) if p50_ratio else 0.0,
            abs(math.log2(gap_ratio)) if gap_ratio else 0.0,
            abs(math.log2(rate_ratio)) if rate_ratio else (3.0 if b[0] and not w[0] else 0.0),
        ) + 10 * max(w_err - b_err, 0.0)
        edge_out.append(
            {
                "caller": caller,
                "callee": callee,
                "calls_per_min": [round(b_rate, 1), round(w_rate, 1)],
                "p50_ms": [_ms(b[1]), _ms(w[1])],
                "p90_ms": [_ms(b[2]), _ms(w[2])],
                "network_gap_p90_ms": [_ms(b[4]), _ms(w[4])],
                "error_rate": [round(b_err, 3), round(w_err, 3)],
                "score": round(score, 2),
            }
        )
    # Ties are broken by name so the output never depends on row order (reproducibility).
    edge_out.sort(key=lambda e: (-e["score"], e["caller"], e["callee"]))

    selfs: dict[str, dict[bool, float]] = {}
    for service, in_window, self_p90, _ in self_rows:
        selfs.setdefault(service, {})[bool(in_window)] = self_p90
    self_out: list[dict[str, Any]] = []
    for service, by_period in selfs.items():
        r = _ratio(by_period.get(False), by_period.get(True))
        self_out.append(
            {
                "service": service,
                "self_p90_ms": [_ms(by_period.get(False)), _ms(by_period.get(True))],
                "ratio": r,
            }
        )
    self_out.sort(
        key=lambda s: (-(abs(math.log2(s["ratio"])) if s["ratio"] else 0.0), s["service"])
    )

    return {
        "tool": "analyze_traces",
        "incident_id": incident.incident_id,
        "window": [win_start.isoformat(), now.isoformat()],
        "note": (
            "Pairs are [baseline, window]. Edge latency is what the caller observes; "
            "network_gap is caller-observed minus callee-internal time. "
            "A caller's latency includes its callees'."
        ),
        "degraded_edges": edge_out[:top_k],
        "self_time": self_out,
    }
