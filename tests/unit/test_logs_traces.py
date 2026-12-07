"""Logs, traces and service-graph tools on a tiny synthetic incident.

Timeline: baseline 11:50-11:55... fault at 12:00, now = 12:05. In the window,
calls from checkout to payment take 50 ms of network time instead of 1 ms,
payment logs a new error, and every row after now must stay invisible.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from incidentlens.telemetry.graph import get_service_graph
from incidentlens.telemetry.incident import Incident
from incidentlens.telemetry.logs import summarize_logs
from incidentlens.telemetry.traces import analyze_traces

IID = "inc-00001234"
FAULT = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)


def _spans(ts: datetime, i: int, gap_us: int) -> list[dict[str, object]]:
    """One request: frontend -> checkout (client+server) -> payment (client+server)."""
    t = f"t{i}"
    return [
        {"ts": ts, "trace_id": t, "span_id": f"{t}a", "parent_span_id": None,
         "service": "frontend", "duration_us": 5000 + gap_us, "status_code": 0},
        {"ts": ts, "trace_id": t, "span_id": f"{t}b", "parent_span_id": f"{t}a",
         "service": "checkoutservice", "duration_us": 4000 + gap_us, "status_code": 0},
        {"ts": ts, "trace_id": t, "span_id": f"{t}c", "parent_span_id": f"{t}b",
         "service": "checkoutservice", "duration_us": 1000 + gap_us, "status_code": 0},
        {"ts": ts, "trace_id": t, "span_id": f"{t}d", "parent_span_id": f"{t}c",
         "service": "paymentservice", "duration_us": 1000, "status_code": 0},
    ]  # fmt: skip


@pytest.fixture
def incident(tmp_path: Path) -> Incident:
    d = tmp_path / IID
    d.mkdir()
    times = pd.date_range(FAULT - timedelta(minutes=15), FAULT + timedelta(minutes=10), freq="2s")

    spans = []
    logs = []
    for i, ts in enumerate(times):
        in_fault = ts >= FAULT
        spans += _spans(ts.to_pydatetime(), i, 50_000 if in_fault else 1_000)
        logs.append({"ts": ts, "service": "checkoutservice", "message": f"order {i} placed"})
        if in_fault:
            logs.append(
                {"ts": ts, "service": "paymentservice", "message": f"charge failed: timeout {i}ms"}
            )
        if ts > FAULT + timedelta(minutes=5):
            logs.append({"ts": ts, "service": "cartservice", "message": "FUTURE should be hidden"})

    pd.DataFrame(spans).to_parquet(d / "traces.parquet", index=False)
    pd.DataFrame(logs).to_parquet(d / "logs.parquet", index=False)
    pd.DataFrame({"ts": times[:1], "service": ["x"], "metric": ["cpu"], "value": [1.0]}).to_parquet(
        d / "metrics.parquet", index=False
    )
    manifest = {
        "incident_id": IID,
        "system": "online-boutique",
        "fault_ts": FAULT.isoformat(),
        "services": ["cartservice", "checkoutservice", "frontend", "paymentservice", "redis"],
    }
    (d / "manifest.json").write_text(json.dumps(manifest))
    return Incident.load(IID, root=tmp_path)


def test_logs_new_error_template_ranked_first_and_masked(incident: Incident) -> None:
    result = summarize_logs(incident)
    top = result["changed_templates"][0]
    assert top["service"] == "paymentservice"
    assert top["change"] == "new"
    assert top["error_like"] is True
    assert "<NUM>" in top["template"]  # raw numbers masked
    assert "FUTURE" not in json.dumps(result)  # clock respected


def test_logs_are_deterministic(incident: Incident) -> None:
    assert summarize_logs(incident) == summarize_logs(incident)


def test_traces_find_network_gap_on_the_faulty_edge(incident: Incident) -> None:
    result = analyze_traces(incident)
    top = result["degraded_edges"][0]
    assert (top["caller"], top["callee"]) == ("checkoutservice", "paymentservice")
    before, after = top["network_gap_p90_ms"]
    assert before == pytest.approx(1.0, abs=0.1)
    assert after == pytest.approx(50.0, abs=1)
    assert all(e["caller"] != e["callee"] for e in result["degraded_edges"])


def test_service_graph(incident: Incident) -> None:
    g = get_service_graph(incident)
    pairs = {(e["caller"], e["callee"]) for e in g["edges"]}
    assert pairs == {("frontend", "checkoutservice"), ("checkoutservice", "paymentservice")}
    assert g["untraced_services"] == ["cartservice", "redis"]
