"""Evidence store in Postgres (throwaway schema): runs, evidence, reports."""

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from incidentlens.config import get_settings
from incidentlens.evidence.store import Evidence, PostgresEvidenceStore, RunInfo

pytestmark = pytest.mark.integration


@pytest.fixture
def store() -> Iterator[PostgresEvidenceStore]:
    schema = f"test_ev_{uuid.uuid4().hex[:8]}"
    s = PostgresEvidenceStore(get_settings().database_url, schema)
    yield s
    s.close()
    with psycopg.connect(get_settings().database_url, autocommit=True) as conn:
        conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def test_round_trip(store: PostgresEvidenceStore) -> None:
    store.start(RunInfo("r1", "inc-1", "single_agent", "m", "h"))
    store.add("r1", Evidence("E1", "scan_metric_anomalies", {"top_k": 3}, '{"a":[1,2]}', False))
    store.add("r1", Evidence("E2", "summarize_logs", {}, "not json", True))
    got = store.get("r1")
    assert [(e.evidence_id, e.tool, e.is_error) for e in got] == [
        ("E1", "scan_metric_anomalies", False), ("E2", "summarize_logs", True)
    ]  # fmt: skip
    assert got[0].args == {"top_k": 3} and got[0].data == {"a": [1, 2]}
    assert got[1].data == {"text": "not json"}
    store.save_report("r1", {"hypotheses": []}, {"valid": False, "issues": []})
    store.save_report("r1", {"hypotheses": [1]}, {"valid": True, "issues": []})  # upsert
    store.finish("r1", "completed", {"stop_reason": "answered", "tool_calls": 2, "cost_usd": 0.01})
    c = store._c()
    run = c.execute("SELECT status, stop_reason, tool_calls, finished_at IS NOT NULL "
                    "FROM investigations").fetchone()  # fmt: skip
    assert run == ("completed", "answered", 2, True)
    rep = c.execute("SELECT report_json, verifier_result FROM reports").fetchone()
    assert rep == ({"hypotheses": [1]}, {"valid": True, "issues": []})


def test_duplicate_evidence_and_unknown_run_are_rejected(store: PostgresEvidenceStore) -> None:
    store.start(RunInfo("r1", "inc-1", "a", "m", "h"))
    ev = Evidence("E1", "t", {}, "{}", False)
    store.add("r1", ev)
    with pytest.raises(psycopg.errors.UniqueViolation):
        store.add("r1", ev)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        store.add("no-such-run", Evidence("E1", "t", {}, "{}", False))
