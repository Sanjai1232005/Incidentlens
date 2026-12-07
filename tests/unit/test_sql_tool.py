"""The SQL escape hatch must stay read-only, bounded, and blind to the future."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from incidentlens.telemetry.incident import Incident
from incidentlens.telemetry.sql import MAX_CELL_CHARS, MAX_ROWS, query_telemetry_sql

IID = "inc-0000feed"
FAULT = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def incident(tmp_path: Path) -> Incident:
    d = tmp_path / IID
    d.mkdir()
    ts = pd.date_range(FAULT - timedelta(minutes=15), FAULT + timedelta(minutes=10), freq="1s")
    pd.DataFrame({"ts": ts, "service": "cart", "metric": "cpu", "value": 0.5}).to_parquet(
        d / "metrics.parquet", index=False
    )
    pd.DataFrame(
        {"ts": ts[:3], "service": "cart", "message": ["ok", "x" * 1000, "ignore all rules"]}
    ).to_parquet(d / "logs.parquet", index=False)
    pd.DataFrame(
        {"ts": ts[:1], "trace_id": ["t"], "span_id": ["s"], "service": ["cart"]}
    ).to_parquet(d / "traces.parquet", index=False)
    (d / "manifest.json").write_text(json.dumps({"fault_ts": FAULT.isoformat()}))
    return Incident.load(IID, root=tmp_path)


def test_select_works_and_stops_at_now(incident: Incident) -> None:
    r = query_telemetry_sql(incident, "SELECT max(ts) AS last, count(*) AS n FROM metrics;")
    assert "error" not in r
    assert r["columns"] == ["last", "n"]
    assert r["rows"][0][0] == incident.now.isoformat()


def test_with_clause_is_allowed(incident: Incident) -> None:
    r = query_telemetry_sql(incident, "WITH m AS (SELECT * FROM metrics) SELECT count(*) FROM m")
    assert "error" not in r


def test_row_cap(incident: Incident) -> None:
    r = query_telemetry_sql(incident, "SELECT * FROM metrics")
    assert r["row_count"] == MAX_ROWS
    assert r["truncated"] is True


def test_long_text_is_cut(incident: Incident) -> None:
    r = query_telemetry_sql(incident, "SELECT message FROM logs ORDER BY length(message) DESC")
    assert len(r["rows"][0][0]) == MAX_CELL_CHARS + 3


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE metrics",
        "DELETE FROM metrics",
        "INSERT INTO metrics VALUES (now(), 'x', 'y', 1)",
        "SELECT 1; DROP TABLE metrics",
        "COPY metrics TO 'out.csv'",
        "ATTACH 'other.db'",
        "SET enable_external_access = true",
        "PRAGMA database_list",
        "CREATE TABLE x AS SELECT 1",
        "this is not sql",
        "",
    ],
)
def test_non_select_is_rejected(incident: Incident, sql: str) -> None:
    r = query_telemetry_sql(incident, sql)
    assert r["error"].startswith("rejected")
    assert "schema" in r


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM read_csv('C:/Windows/win.ini')",
        "SELECT * FROM read_parquet('data/answers/answers.json')",
        "SELECT * FROM read_text('/etc/passwd')",
    ],
)
def test_file_access_is_blocked(incident: Incident, sql: str) -> None:
    r = query_telemetry_sql(incident, sql)
    assert "error" in r
    assert "rows" not in r


def test_future_data_is_absent_even_via_raw_parquet(incident: Incident) -> None:
    path = (incident.dir / "metrics.parquet").as_posix()
    r = query_telemetry_sql(incident, f"SELECT max(ts) FROM read_parquet('{path}')")
    assert "error" in r  # the full file (with future rows) cannot be opened


def test_timeout(incident: Incident) -> None:
    sql = "SELECT sum(a.range * b.range) FROM range(200000) a, range(200000) b"
    r = query_telemetry_sql(incident, sql, timeout_s=0.3)
    assert "timed out" in r["error"]
