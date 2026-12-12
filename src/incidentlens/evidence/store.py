"""The evidence store: every tool result of every investigation, with a stable ID.

Agents cite evidence by its per-run ID (E1, E2, ...). The store keeps the tool name,
arguments and the (compact) result, so a report's claims can be checked in code and
shown to a human. Tables:

  investigations  one row per run (incident, agent kind, model, prompt hash, status, cost)
  evidence        one row per tool result, unique per (run_id, evidence_id)
  reports         the final report and its validation result
  approvals       audit log of the human approval step and every action executed
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

import psycopg
from psycopg.types.json import Jsonb

SCHEMA = """
CREATE TABLE IF NOT EXISTS investigations (
    run_id       text PRIMARY KEY,
    incident_id  text NOT NULL,
    agent        text NOT NULL,
    model        text NOT NULL,
    prompt_hash  text NOT NULL,
    status       text NOT NULL,
    stop_reason  text,
    tool_calls   integer NOT NULL DEFAULT 0,
    llm_calls    integer NOT NULL DEFAULT 0,
    tokens       integer NOT NULL DEFAULT 0,
    cost_usd     numeric(12, 8) NOT NULL DEFAULT 0,
    started_at   timestamptz NOT NULL DEFAULT now(),
    finished_at  timestamptz
);
CREATE TABLE IF NOT EXISTS evidence (
    id            bigserial PRIMARY KEY,
    run_id        text NOT NULL REFERENCES investigations (run_id) ON DELETE CASCADE,
    evidence_id   text NOT NULL,
    tool          text NOT NULL,
    args_json     jsonb NOT NULL,
    summary_json  jsonb NOT NULL,
    is_error      boolean NOT NULL,
    content_hash  text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, evidence_id)
);
CREATE TABLE IF NOT EXISTS approvals (
    id          bigserial PRIMARY KEY,
    run_id      text NOT NULL REFERENCES investigations (run_id) ON DELETE CASCADE,
    event       text NOT NULL,  -- requested | approved | rejected | executed | failed
    actor       text NOT NULL,
    detail      jsonb NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS reports (
    run_id          text PRIMARY KEY REFERENCES investigations (run_id) ON DELETE CASCADE,
    report_json     jsonb NOT NULL,
    verifier_result jsonb NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
"""

TELEMETRY_TOOLS = {
    "get_incident_context",
    "scan_metric_anomalies",
    "summarize_logs",
    "analyze_traces",
    "get_service_graph",
    "query_telemetry_sql",
}
KNOWLEDGE_TOOLS = {"search_knowledge", "find_similar_incidents"}


@dataclass
class Evidence:
    evidence_id: str
    tool: str
    args: dict[str, Any]
    result: str  # the tool's text output (compact JSON for every IncidentLens tool)
    is_error: bool
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def data(self) -> dict[str, Any]:
        """The result as JSON if it is JSON, else wrapped as {"text": ...}."""
        try:
            parsed = json.loads(self.result)
        except json.JSONDecodeError:
            return {"text": self.result}
        return parsed if isinstance(parsed, dict) else {"value": parsed}

    @property
    def is_telemetry(self) -> bool:
        return self.tool in TELEMETRY_TOOLS

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.result.encode()).hexdigest()


@dataclass(frozen=True)
class RunInfo:
    run_id: str
    incident_id: str
    agent: str
    model: str
    prompt_hash: str


class EvidenceStore(Protocol):
    def start(self, info: RunInfo) -> None: ...
    def add(self, run_id: str, ev: Evidence) -> None: ...
    def get(self, run_id: str) -> list[Evidence]: ...
    def finish(self, run_id: str, status: str, stats: dict[str, Any]) -> None: ...
    def save_report(self, run_id: str, report: dict[str, Any], verdict: dict[str, Any]) -> None: ...
    def set_status(self, run_id: str, status: str) -> None: ...
    def get_run(self, run_id: str) -> dict[str, Any] | None: ...
    def log_approval(self, run_id: str, event: str, actor: str, detail: dict[str, Any]) -> None: ...
    def get_approvals(self, run_id: str) -> list[dict[str, Any]]: ...
    def list_runs(self, agent: str, limit: int = 50) -> list[dict[str, Any]]: ...


def _top(report: dict[str, Any] | None) -> dict[str, Any] | None:
    """The top-ranked hypothesis, in brief, for run lists."""
    hyps = (report or {}).get("hypotheses") or []
    if not hyps:
        return None
    h = hyps[0]
    return {k: h.get(k) for k in ("component", "fault_type", "confidence")}


class MemoryEvidenceStore:
    def __init__(self) -> None:
        self.runs: dict[str, dict[str, Any]] = {}
        self.evidence: dict[str, list[Evidence]] = {}
        self.reports: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        self.approvals: dict[str, list[dict[str, Any]]] = {}

    def start(self, info: RunInfo) -> None:
        if info.run_id in self.runs:
            raise ValueError(f"run {info.run_id} already exists")
        self.runs[info.run_id] = {"info": info, "status": "running"}
        self.evidence[info.run_id] = []

    def add(self, run_id: str, ev: Evidence) -> None:
        if any(e.evidence_id == ev.evidence_id for e in self.evidence[run_id]):
            raise ValueError(f"duplicate evidence id {ev.evidence_id}")
        self.evidence[run_id].append(ev)

    def get(self, run_id: str) -> list[Evidence]:
        return list(self.evidence.get(run_id, []))

    def finish(self, run_id: str, status: str, stats: dict[str, Any]) -> None:
        self.runs[run_id].update(status=status, **stats)

    def save_report(self, run_id: str, report: dict[str, Any], verdict: dict[str, Any]) -> None:
        self.reports[run_id] = (report, verdict)

    def set_status(self, run_id: str, status: str) -> None:
        self.runs[run_id]["status"] = status

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        run = self.runs.get(run_id)
        if run is None:
            return None
        info: RunInfo = run["info"]
        report = self.reports.get(run_id)
        return {
            "run_id": run_id, "incident_id": info.incident_id, "agent": info.agent,
            "status": run["status"], "stop_reason": run.get("stop_reason"),
            **{k: run[k] for k in ("tool_calls", "llm_calls", "tokens", "cost_usd") if k in run},
            "report": report[0] if report else None, "verdict": report[1] if report else None,
        }  # fmt: skip

    def log_approval(self, run_id: str, event: str, actor: str, detail: dict[str, Any]) -> None:
        self.approvals.setdefault(run_id, []).append(
            {"event": event, "actor": actor, "detail": detail}
        )

    def get_approvals(self, run_id: str) -> list[dict[str, Any]]:
        return list(self.approvals.get(run_id, []))

    def list_runs(self, agent: str, limit: int = 50) -> list[dict[str, Any]]:
        """Newest first (insertion order stands in for start time here)."""
        out = []
        for run_id, run in reversed(self.runs.items()):
            info: RunInfo = run["info"]
            if info.agent == agent:
                report = self.reports.get(run_id)
                out.append({"run_id": run_id, "incident_id": info.incident_id,
                            "status": run["status"], "cost_usd": run.get("cost_usd", 0.0),
                            "started_at": None,
                            "top": _top(report[0] if report else None)})  # fmt: skip
        return out[:limit]


class PostgresEvidenceStore:
    def __init__(self, url: str, schema: str | None = None) -> None:
        """`schema` isolates the tables (tests use a throwaway one)."""
        self._url = url
        self._schema = schema
        self._conn: psycopg.Connection[Any] | None = None

    def _c(self) -> psycopg.Connection[Any]:
        if self._conn is None or self._conn.closed:
            options = f"-c search_path={self._schema},public" if self._schema else ""
            self._conn = psycopg.connect(
                self._url, connect_timeout=5, autocommit=True, options=options
            )
            if self._schema:
                self._conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{self._schema}"')
            self._conn.execute(SCHEMA)
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()

    def start(self, info: RunInfo) -> None:
        self._c().execute(
            """INSERT INTO investigations (run_id, incident_id, agent, model, prompt_hash, status)
               VALUES (%s, %s, %s, %s, %s, 'running')""",
            (info.run_id, info.incident_id, info.agent, info.model, info.prompt_hash),
        )

    def add(self, run_id: str, ev: Evidence) -> None:
        self._c().execute(
            """INSERT INTO evidence (run_id, evidence_id, tool, args_json, summary_json,
                 is_error, content_hash, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                run_id, ev.evidence_id, ev.tool, Jsonb(ev.args), Jsonb(ev.data), ev.is_error,
                ev.content_hash, ev.created_at,
            ),
        )  # fmt: skip

    def get(self, run_id: str) -> list[Evidence]:
        rows = (
            self._c()
            .execute(
                """SELECT evidence_id, tool, args_json, summary_json, is_error, created_at
               FROM evidence WHERE run_id = %s ORDER BY id""",
                (run_id,),
            )
            .fetchall()
        )
        return [
            Evidence(eid, tool, args, json.dumps(data, separators=(",", ":")), err, ts)
            for eid, tool, args, data, err, ts in rows
        ]

    def finish(self, run_id: str, status: str, stats: dict[str, Any]) -> None:
        self._c().execute(
            """UPDATE investigations SET status = %s, stop_reason = %s, tool_calls = %s,
                 llm_calls = %s, tokens = %s, cost_usd = %s, finished_at = now()
               WHERE run_id = %s""",
            (
                status, stats.get("stop_reason"), stats.get("tool_calls", 0),
                stats.get("llm_calls", 0), stats.get("tokens", 0), stats.get("cost_usd", 0),
                run_id,
            ),
        )  # fmt: skip

    def save_report(self, run_id: str, report: dict[str, Any], verdict: dict[str, Any]) -> None:
        self._c().execute(
            """INSERT INTO reports (run_id, report_json, verifier_result) VALUES (%s, %s, %s)
               ON CONFLICT (run_id) DO UPDATE SET report_json = EXCLUDED.report_json,
                 verifier_result = EXCLUDED.verifier_result, created_at = now()""",
            (run_id, Jsonb(report), Jsonb(verdict)),
        )

    def set_status(self, run_id: str, status: str) -> None:
        sql = "UPDATE investigations SET status = %s WHERE run_id = %s"
        self._c().execute(sql, (status, run_id))

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = (
            self._c()
            .execute(
                """SELECT i.run_id, i.incident_id, i.agent, i.status, i.stop_reason, i.tool_calls,
                      i.llm_calls, i.tokens, i.cost_usd, i.started_at, i.finished_at,
                      r.report_json, r.verifier_result
               FROM investigations i LEFT JOIN reports r USING (run_id)
               WHERE i.run_id = %s""",
                (run_id,),
            )
            .fetchone()
        )
        if row is None:
            return None
        keys = ("run_id", "incident_id", "agent", "status", "stop_reason", "tool_calls",
                "llm_calls", "tokens", "cost_usd", "started_at", "finished_at", "report",
                "verdict")  # fmt: skip
        out = dict(zip(keys, row, strict=True))
        out["cost_usd"] = float(out["cost_usd"])
        return out

    def log_approval(self, run_id: str, event: str, actor: str, detail: dict[str, Any]) -> None:
        self._c().execute(
            "INSERT INTO approvals (run_id, event, actor, detail) VALUES (%s, %s, %s, %s)",
            (run_id, event, actor, Jsonb(detail)),
        )

    def get_approvals(self, run_id: str) -> list[dict[str, Any]]:
        rows = (
            self._c()
            .execute(
                "SELECT event, actor, detail, created_at FROM approvals "
                "WHERE run_id = %s ORDER BY id",
                (run_id,),
            )
            .fetchall()
        )
        return [{"event": e, "actor": a, "detail": d, "at": t.isoformat()} for e, a, d, t in rows]

    def list_runs(self, agent: str, limit: int = 50) -> list[dict[str, Any]]:
        rows = (
            self._c()
            .execute(
                """SELECT i.run_id, i.incident_id, i.status, i.cost_usd, i.started_at,
                      r.report_json -> 'hypotheses' -> 0
               FROM investigations i LEFT JOIN reports r USING (run_id)
               WHERE i.agent = %s ORDER BY i.started_at DESC, i.run_id LIMIT %s""",
                (agent, limit),
            )
            .fetchall()
        )
        return [
            {"run_id": r, "incident_id": i, "status": st, "cost_usd": float(c),
             "started_at": t.isoformat(), "top": _top({"hypotheses": [h]} if h else None)}
            for r, i, st, c, t, h in rows
        ]  # fmt: skip
