"""llm_calls in Postgres, in a throwaway schema (the real ledger is never touched)."""

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from incidentlens.config import get_settings
from incidentlens.llm.ledger import CallRecord, PostgresLedger

pytestmark = pytest.mark.integration


@pytest.fixture
def ledger() -> Iterator[PostgresLedger]:
    schema = f"test_llm_{uuid.uuid4().hex[:8]}"
    yield PostgresLedger(get_settings().database_url, schema)
    with psycopg.connect(get_settings().database_url, autocommit=True) as conn:
        conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def _rec(run: str, cost: float, hit: bool = False) -> CallRecord:
    return CallRecord(run, "node", "m", 100, 20, 0, cost, 50, hit, "h")


def test_spend_and_run_totals(ledger: PostgresLedger) -> None:
    assert ledger.spent_usd() == 0.0
    ledger.record(_rec("a", 0.0012))
    ledger.record(_rec("a", 0.0, hit=True))
    ledger.record(_rec("b", 0.0030))
    assert ledger.spent_usd() == pytest.approx(0.0042)
    t = ledger.run_totals("a")
    assert (t["calls"], t["cache_hits"], t["prompt_tokens"]) == (2, 1, 200)
    assert t["cost_usd"] == pytest.approx(0.0012)
