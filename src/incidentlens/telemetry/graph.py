"""get_service_graph: who calls whom, built from traces up to now."""

from typing import Any

from incidentlens.telemetry.incident import Incident
from incidentlens.telemetry.store import connect

GRAPH_SQL = """
SELECT p.service AS caller, c.service AS callee, count(*) AS calls
FROM traces c
JOIN traces p ON c.parent_span_id = p.span_id AND c.trace_id = p.trace_id
WHERE c.ts >= $start AND p.service <> c.service
GROUP BY ALL
ORDER BY calls DESC, caller, callee
"""


def get_service_graph(incident: Incident) -> dict[str, Any]:
    start, _ = incident.baseline
    with connect(incident) as con:
        rows = con.execute(GRAPH_SQL, {"start": start}).fetchall()

    traced = sorted({r[0] for r in rows} | {r[1] for r in rows})
    untraced = sorted(set(incident.manifest.get("services", [])) - set(traced))
    return {
        "tool": "get_service_graph",
        "incident_id": incident.incident_id,
        "edges": [{"caller": a, "callee": b, "calls": int(n)} for a, b, n in rows],
        "traced_services": traced,
        "untraced_services": untraced,
        "note": "Untraced services emit metrics/logs only; their calls are not visible here.",
    }
