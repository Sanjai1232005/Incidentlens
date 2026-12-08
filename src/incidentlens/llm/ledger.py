"""The llm_calls table: one row per LLM call, the source of truth for spend.

The budget guard reads total spend from here, so it survives restarts. If Postgres
is unreachable, paid calls are refused (the guard fails closed).
"""

from dataclasses import dataclass
from typing import Any, Protocol

import psycopg

SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_calls (
    id                   bigserial PRIMARY KEY,
    run_id               text NOT NULL,
    node                 text NOT NULL,
    model                text NOT NULL,
    prompt_tokens        integer NOT NULL,
    completion_tokens    integer NOT NULL,
    cached_prompt_tokens integer NOT NULL DEFAULT 0,
    reasoning_tokens     integer NOT NULL DEFAULT 0,
    finish_reason        text,
    cost_usd             numeric(12, 8) NOT NULL,
    latency_ms           integer NOT NULL,
    cache_hit            boolean NOT NULL,
    request_hash         text NOT NULL,
    created_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS llm_calls_run_id ON llm_calls (run_id);
ALTER TABLE llm_calls ADD COLUMN IF NOT EXISTS reasoning_tokens integer NOT NULL DEFAULT 0;
ALTER TABLE llm_calls ADD COLUMN IF NOT EXISTS finish_reason text;
"""


@dataclass(frozen=True)
class CallRecord:
    run_id: str
    node: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cached_prompt_tokens: int
    cost_usd: float
    latency_ms: int
    cache_hit: bool
    request_hash: str
    reasoning_tokens: int = 0
    finish_reason: str | None = None


class Ledger(Protocol):
    def spent_usd(self) -> float: ...
    def record(self, rec: CallRecord) -> None: ...


class PostgresLedger:
    def __init__(self, url: str, schema: str | None = None) -> None:
        """`schema` isolates the table (tests); never point tests at the real ledger."""
        self._url = url
        self._schema = schema
        self._conn: psycopg.Connection[Any] | None = None

    def _connection(self) -> psycopg.Connection[Any]:
        if self._conn is None or self._conn.closed:
            options = f"-c search_path={self._schema},public" if self._schema else ""
            self._conn = psycopg.connect(
                self._url, connect_timeout=5, autocommit=True, options=options
            )
            if self._schema:
                self._conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{self._schema}"')
            self._conn.execute(SCHEMA)
        return self._conn

    def spent_usd(self) -> float:
        sql = "SELECT coalesce(sum(cost_usd), 0) FROM llm_calls"
        row = self._connection().execute(sql).fetchone()
        return float(row[0]) if row else 0.0

    def run_totals(self, run_id: str) -> dict[str, float]:
        row = (
            self._connection()
            .execute(
                """SELECT count(*), coalesce(sum(prompt_tokens), 0),
                      coalesce(sum(completion_tokens), 0), coalesce(sum(cost_usd), 0),
                      count(*) FILTER (WHERE cache_hit)
               FROM llm_calls WHERE run_id = %s""",
                (run_id,),
            )
            .fetchone()
        )
        assert row is not None
        keys = ("calls", "prompt_tokens", "completion_tokens", "cost_usd", "cache_hits")
        return {k: float(v) for k, v in zip(keys, row, strict=True)}

    def record(self, rec: CallRecord) -> None:
        self._connection().execute(
            """INSERT INTO llm_calls (run_id, node, model, prompt_tokens, completion_tokens,
                 cached_prompt_tokens, cost_usd, latency_ms, cache_hit, request_hash,
                 reasoning_tokens, finish_reason)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                rec.run_id, rec.node, rec.model, rec.prompt_tokens, rec.completion_tokens,
                rec.cached_prompt_tokens, rec.cost_usd, rec.latency_ms, rec.cache_hit,
                rec.request_hash, rec.reasoning_tokens, rec.finish_reason,
            ),
        )  # fmt: skip


class MemoryLedger:
    """For tests: same behaviour, no database."""

    def __init__(self, spent: float = 0.0) -> None:
        self.records: list[CallRecord] = []
        self._base = spent

    def spent_usd(self) -> float:
        return self._base + sum(r.cost_usd for r in self.records)

    def record(self, rec: CallRecord) -> None:
        self.records.append(rec)
