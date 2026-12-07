import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from incidentlens.telemetry.alert import build_alert
from incidentlens.telemetry.incident import Incident, UnknownIncidentError
from incidentlens.telemetry.metrics import scan_metric_anomalies
from incidentlens.telemetry.store import connect

IID = "inc-0000abcd"
FAULT = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)


def _write_incident(root: Path, *, frontend_jump: bool = False, iid: str = IID) -> Incident:
    """20 min of 1 Hz metrics: 15 min before the fault, 5 min after, plus 5 min of
    'future' data after now. `payment` CPU jumps 10x at the fault."""
    rng = np.random.default_rng(0)
    ts = pd.date_range(FAULT - timedelta(minutes=15), FAULT + timedelta(minutes=10), freq="1s")
    after = ts >= pd.Timestamp(FAULT)
    series = {
        ("payment", "cpu"): np.where(after, 1.0, 0.1) + rng.normal(0, 0.01, len(ts)),
        ("cart", "cpu"): 0.2 + rng.normal(0, 0.01, len(ts)),
        ("frontend", "latency-90"): np.where(after & frontend_jump, 0.8, 0.2)
        + rng.normal(0, 0.005, len(ts)),
    }
    metrics = pd.concat(
        pd.DataFrame({"ts": ts, "service": s, "metric": m, "value": v})
        for (s, m), v in series.items()
    )
    d = root / iid
    d.mkdir(parents=True)
    metrics.to_parquet(d / "metrics.parquet", index=False)
    pd.DataFrame({"ts": ts[:2], "service": "cart", "message": ["a", "b"]}).to_parquet(
        d / "logs.parquet", index=False
    )
    pd.DataFrame({"ts": ts[:1], "service": ["cart"], "trace_id": ["t"]}).to_parquet(
        d / "traces.parquet", index=False
    )
    manifest = {"incident_id": iid, "system": "online-boutique", "fault_ts": FAULT.isoformat()}
    (d / "manifest.json").write_text(json.dumps(manifest))
    return Incident.load(iid, root=root)


def test_clock_is_fault_plus_five_minutes(tmp_path: Path) -> None:
    inc = _write_incident(tmp_path)
    assert inc.now == FAULT + timedelta(minutes=5)
    assert inc.window == (FAULT, FAULT + timedelta(minutes=5))
    assert inc.baseline == (FAULT - timedelta(minutes=10), FAULT)


def test_store_hides_data_after_now(tmp_path: Path) -> None:
    inc = _write_incident(tmp_path)
    with connect(inc) as con:
        row = con.execute("SELECT max(ts) FROM metrics").fetchone()
    assert row is not None
    assert row[0] == inc.now  # 5 more minutes exist on disk but are invisible


@pytest.mark.parametrize("bad", ["../secret", "inc-XYZ", "inc-0000abcd/../x", ""])
def test_rejects_malformed_ids(tmp_path: Path, bad: str) -> None:
    with pytest.raises(UnknownIncidentError):
        Incident.load(bad, root=tmp_path)


def test_scan_ranks_faulty_service_first(tmp_path: Path) -> None:
    result = scan_metric_anomalies(_write_incident(tmp_path))
    top = result["anomalies"][0]
    assert (top["service"], top["metric"], top["direction"]) == ("payment", "cpu", "up")
    assert top["ratio"] == pytest.approx(10, rel=0.1)
    assert top["change_ts"].startswith("2024-01-01T12:00")
    assert result["services_ranked"][0]["service"] == "payment"
    assert len(json.dumps(result)) // 4 < 2000  # token budget


def test_alert_reports_frontend_symptom(tmp_path: Path) -> None:
    alert = build_alert(_write_incident(tmp_path, frontend_jump=True))
    assert alert["kind"] == "frontend_symptom"
    assert "p90 latency" in alert["text"]


def test_generic_alert_names_no_service(tmp_path: Path) -> None:
    alert = build_alert(_write_incident(tmp_path))
    assert alert["kind"] == "generic_anomaly"
    assert "payment" not in alert["text"]
