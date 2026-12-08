"""Evaluation results in Postgres (the JSON/Markdown files are the primary record)."""

from typing import Any

import psycopg
from psycopg.types.json import Jsonb

SCHEMA = """
CREATE TABLE IF NOT EXISTS eval_runs (
    eval_id          text PRIMARY KEY,
    config           text NOT NULL,
    split            text NOT NULL,
    git_sha          text NOT NULL,
    git_dirty        boolean NOT NULL,
    prompt_hash      text NOT NULL,
    model            text NOT NULL,
    reasoning_effort text NOT NULL,
    dataset_hash     text NOT NULL,
    mode             text NOT NULL,
    partial          boolean NOT NULL,
    started_at       timestamptz NOT NULL,
    finished_at      timestamptz,
    summary          jsonb NOT NULL,
    meta             jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS eval_results (
    eval_id      text NOT NULL REFERENCES eval_runs (eval_id) ON DELETE CASCADE,
    incident_id  text NOT NULL,
    run_id       text,
    pred_service text,
    pred_fault   text,
    true_service text NOT NULL,
    true_fault   text NOT NULL,
    rank         integer,
    correct_at_1 boolean NOT NULL,
    correct_at_3 boolean NOT NULL,
    fault_ok     boolean NOT NULL,
    cost_usd     numeric(12, 8) NOT NULL,
    tokens       integer NOT NULL,
    latency_s    real NOT NULL,
    stop_reason  text NOT NULL,
    row_json     jsonb NOT NULL,
    PRIMARY KEY (eval_id, incident_id)
);
"""


def save_to_postgres(url: str, record: dict[str, Any], schema: str | None = None) -> None:
    m = record["meta"]
    options = f"-c search_path={schema},public" if schema else ""
    with psycopg.connect(url, connect_timeout=5, autocommit=True, options=options) as conn:
        if schema:
            conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
        conn.execute(SCHEMA)
        with conn.transaction():
            conn.execute(
                """INSERT INTO eval_runs (eval_id, config, split, git_sha, git_dirty, prompt_hash,
                     model, reasoning_effort, dataset_hash, mode, partial, started_at,
                     finished_at, summary, meta)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    m["eval_id"], m["config"], m["split"], m["git_sha"], m["git_dirty"],
                    m["prompt_hash"], m["model"], m["reasoning_effort"], m["dataset_hash"],
                    m["mode"], m["partial"], m["started"], m.get("finished"),
                    Jsonb(record["summary"]), Jsonb(m),
                ),
            )  # fmt: skip
            for r in record["rows"]:
                conn.execute(
                    """INSERT INTO eval_results (eval_id, incident_id, run_id, pred_service,
                         pred_fault, true_service, true_fault, rank, correct_at_1, correct_at_3,
                         fault_ok, cost_usd, tokens, latency_s, stop_reason, row_json)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (
                        m["eval_id"], r["incident_id"], r["run_id"], r["pred_service"],
                        r["pred_fault"], r["true_service"], r["true_fault"], r["rank"],
                        bool(r["ac@1"]), bool(r["ac@3"]), bool(r["fault@1"]), r["cost_usd"],
                        r["tokens"], r["latency_s"], r["stop_reason"], Jsonb(r),
                    ),
                )  # fmt: skip
