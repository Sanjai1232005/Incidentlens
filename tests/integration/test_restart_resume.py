"""Restart-and-resume: a run paused for approval survives the process that started it.

Phase 1 runs in a separate process (pause_worker.py), which pauses for approval and exits.
Phase 2 (here) builds everything fresh, reads the pending approval from the Postgres
checkpoint and resumes. Resuming must not call the LLM again.
"""

import asyncio
import subprocess
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from mcp import Client

from incidentlens.agents.actions import Decision, DryRunExecutor
from incidentlens.agents.multi_agent import MultiAgent
from incidentlens.api.db import conninfo_for_schema
from incidentlens.config import get_settings
from incidentlens.evidence.store import PostgresEvidenceStore
from incidentlens.mcp_server.server import build_server
from tests.unit.test_multi_agent import RoleTransport, llm

pytestmark = pytest.mark.integration
WORKER = Path(__file__).with_name("pause_worker.py")


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg's async driver needs the selector event loop on Windows.
    return ("asyncio", {"loop_factory": asyncio.SelectorEventLoop})


@pytest.fixture
def schema() -> Iterator[str]:
    name = f"test_resume_{uuid.uuid4().hex[:8]}"
    yield name
    with psycopg.connect(get_settings().database_url, autocommit=True) as conn:
        conn.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')


@pytest.mark.anyio
async def test_paused_run_survives_a_process_restart(
    data_dir: Path, schema: str, tmp_path: Path
) -> None:
    run_id = f"multi-restart-{uuid.uuid4().hex[:6]}"
    # --- phase 1: another process starts the run, it pauses for approval, process exits ---
    proc = subprocess.run(
        [sys.executable, str(WORKER), str(data_dir), schema, run_id, str(tmp_path / "cache1")],
        capture_output=True, text=True, timeout=300,
    )  # fmt: skip
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert "STATUS awaiting_approval" in proc.stdout

    # --- phase 2: everything new; nothing shared with phase 1 except Postgres ---
    url = get_settings().database_url
    store = PostgresEvidenceStore(url, schema)
    transport = RoleTransport()
    executor = DryRunExecutor()
    async with (
        AsyncPostgresSaver.from_conn_string(conninfo_for_schema(url, schema)) as cp,
        Client(build_server(data_dir, lambda: None)) as mcp,  # type: ignore[arg-type,return-value]
    ):
        agent = MultiAgent(
            llm(tmp_path / "fresh", transport), mcp, store,
            approval=True, checkpointer=cp, executor=executor,
        )  # fmt: skip
        pending = await agent.pending_approval(run_id)
        assert pending is not None and len(pending["proposals"]) == 2
        done = await agent.resume(run_id, Decision(decision="approve", actor="after-restart"))

    assert transport.calls == []  # resuming did not re-run any LLM step
    assert done.extra["outcome"] == "completed"
    assert [p.kind for _, p in executor.calls] == ["github_issue", "postmortem_draft"]
    assert store.get_run(run_id)["status"] == "completed"  # type: ignore[index]
    events = [e["event"] for e in store.get_approvals(run_id)]
    assert events == ["requested", "approved", "executed", "executed"]
    assert len(store.get(run_id)) >= 5  # evidence from phase 1 is still there
    store.close()
