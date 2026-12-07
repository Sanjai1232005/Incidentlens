import json
from pathlib import Path

import pandas as pd
import pytest

from incidentlens.data.loader import incident_id, process_case
from incidentlens.data.splits import make_splits

CASE = "re2ob_checkoutservice_cpu_1"
T0 = 1_700_000_000


@pytest.fixture
def raw_case(tmp_path: Path) -> Path:
    d = tmp_path / "raw" / CASE
    d.mkdir(parents=True)
    (d / "inject_time.txt").write_text(str(T0 + 2))
    pd.DataFrame(
        {
            "time": [T0, T0 + 1, T0 + 2],
            "checkoutservice_cpu": [0.1, 0.2, 0.9],
            "frontend-external_workload": [5.0, None, 7.0],
            "frontend_latency-90": [10.0, 11.0, 50.0],
        }
    ).to_parquet(d / "metrics.parquet")
    pd.DataFrame(
        {
            "timestamp": pd.array([T0, T0 + 1], dtype="Int64"),
            "container_name": ["frontend", "checkoutservice"],
            "message": ["request started", "error: timeout"],
        }
    ).to_parquet(d / "logs.parquet")
    pd.DataFrame(
        {
            "time": ["21:24", "21:24"],
            "traceID": ["t1", "t1"],
            "spanID": ["s1", "s2"],
            "serviceName": ["frontendservice", "checkoutservice"],
            "methodName": ["PlaceOrder", "PlaceOrder"],
            "operationName": ["op", "op"],
            "parentSpanID": ["", "s1"],
            "startTimeMillis": pd.array([T0 * 1000, T0 * 1000], dtype="Int64"),
            "startTime": pd.array([T0 * 1_000_000, T0 * 1_000_000 + 5], dtype="Int64"),
            "duration": pd.array([100, 80], dtype="Int64"),
            "statusCode": pd.array([0, None], dtype="Int64"),
        }
    ).to_parquet(d / "traces.parquet")
    return d


def test_process_case_writes_common_schema(raw_case: Path, tmp_path: Path) -> None:
    out = tmp_path / "processed"
    manifest = process_case(CASE, raw_case, out, "dev")
    d = out / manifest["incident_id"]

    metrics = pd.read_parquet(d / "metrics.parquet")
    assert list(metrics.columns) == ["ts", "service", "metric", "value"]
    assert len(metrics) == 8  # 9 cells minus 1 missing value
    assert set(metrics["service"]) == {"checkoutservice", "frontend-external", "frontend"}
    assert "latency-90" in set(metrics["metric"])
    assert str(metrics["ts"].dt.tz) == "UTC"

    traces = pd.read_parquet(d / "traces.parquet")
    assert set(traces["service"]) == {"frontend", "checkoutservice"}  # alias applied
    assert traces["parent_span_id"].isna().sum() == 1  # "" -> null

    logs = pd.read_parquet(d / "logs.parquet")
    assert list(logs.columns) == ["ts", "service", "message"]

    assert manifest["fault_ts"].startswith(pd.Timestamp(T0 + 2, unit="s", tz="UTC").isoformat())
    assert json.loads((d / "manifest.json").read_text()) == manifest


def test_processed_output_does_not_reveal_answer(raw_case: Path, tmp_path: Path) -> None:
    out = tmp_path / "processed"
    manifest = process_case(CASE, raw_case, out, "dev")
    iid = manifest["incident_id"]
    assert iid == incident_id(CASE)
    assert "checkout" not in iid and "cpu" not in iid
    text = json.dumps(manifest)
    assert CASE not in text and '"cpu"' not in text


def test_splits_are_stratified_and_deterministic() -> None:
    faults = ["cpu", "mem", "disk", "delay", "loss", "socket"]
    index = pd.DataFrame(
        [{"case": f"re2ob_svc{i % 5}_{f}_{i}", "fault": f} for f in faults for i in range(15)]
    )
    splits = make_splits(index)
    assert splits == make_splits(index)

    counts = pd.Series(splits.values()).value_counts().to_dict()
    assert counts == {"train": 45, "test": 30, "dev": 15}

    per_fault = index.assign(split=index["case"].map(splits)).groupby("fault")["split"]
    for _, s in per_fault:
        assert (s == "test").sum() == 5
        assert (s == "dev").sum() in (2, 3)
