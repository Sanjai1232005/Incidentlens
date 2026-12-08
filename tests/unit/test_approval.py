"""Approval workflow: the graph pauses for a human, and only approved actions run ($0)."""

from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from pydantic import ValidationError

from incidentlens.agents.actions import (
    ActionResult,
    Decision,
    DryRunExecutor,
    chosen,
    propose_actions,
    run_approved,
)
from incidentlens.agents.multi_agent import MultiAgent, NotAwaitingApprovalError
from incidentlens.agents.schemas import ActionProposal, Hypothesis, RCAReport
from incidentlens.evidence.store import MemoryEvidenceStore
from incidentlens.mcp_server.server import build_server
from incidentlens.retrieval.chunking import chunk_corpus
from incidentlens.retrieval.corpus import load_corpus
from incidentlens.retrieval.search import HybridRetriever
from tests.unit.test_multi_agent import RoleTransport, llm

IID = "inc-0000beef"


@pytest.fixture
async def mcp(
    data_dir: Path, make_retriever: Callable[..., HybridRetriever]
) -> AsyncIterator[Client]:
    kb = make_retriever(chunk_corpus(load_corpus()))
    async with Client(build_server(data_dir, lambda: kb)) as c:
        yield c


def agent(tmp_path: Path, mcp: Client, **kw: Any) -> tuple[MultiAgent, list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []
    a = MultiAgent(llm(tmp_path, RoleTransport()), mcp, approval=True, on_event=events.append, **kw)
    return a, events


REPORT = RCAReport(
    incident_id="inc-1",
    hypotheses=[Hypothesis(component="paymentservice", fault_type="cpu", confidence=0.8,
                           evidence_ids=["M1"], reasoning="cpu up 10x")],
    open_questions=["why now?"],
)  # fmt: skip


def test_proposals_are_allowlisted_and_grounded_in_the_report() -> None:
    props = propose_actions(REPORT, {"issues": [{"severity": "warning", "detail": "partly"}]})
    assert [p.kind for p in props] == ["github_issue", "postmortem_draft"]
    assert "paymentservice" in props[0].title and "M1" in props[0].body
    assert "partly" in props[0].body  # verifier caveats travel with the proposal
    with pytest.raises(ValidationError):
        ActionProposal(kind="restart_database", title="x", body="y")


def test_decision_selection() -> None:
    props = propose_actions(REPORT, None)
    assert chosen(Decision(decision="reject"), props) == []
    assert chosen(Decision(decision="approve"), props) == props
    assert chosen(Decision(decision="approve", approved=[1, 1, 7]), props) == [props[1]]
    edited = [props[0].model_copy(update={"title": "edited"})]
    assert chosen(Decision(decision="approve", proposals=edited), props)[0].title == "edited"


def test_executor_failures_are_contained() -> None:
    class Boom:
        def execute(self, run_id: str, proposal: ActionProposal) -> ActionResult:
            raise RuntimeError("github down")

    results = run_approved(Boom(), "r", propose_actions(REPORT, None))
    assert [r.status for r in results] == ["failed", "failed"]


@pytest.mark.anyio
async def test_run_pauses_for_approval_and_runs_nothing(tmp_path: Path, mcp: Client) -> None:
    executor = DryRunExecutor()
    store = MemoryEvidenceStore()
    a, events = agent(tmp_path, mcp, executor=executor, store=store)
    r = await a.run(IID)

    assert r.valid and executor.calls == []  # zero actions before a human decides
    assert store.runs[r.run_id]["status"] == "awaiting_approval"
    pending = await a.pending_approval(r.run_id)
    assert pending is not None and pending["type"] == "approval"
    assert [p["kind"] for p in pending["proposals"]] == ["github_issue", "postmortem_draft"]
    assert [e["event"] for e in store.get_approvals(r.run_id)] == ["requested"]
    kinds = [e["type"] for e in events]
    assert kinds[0] == "started" and "evidence" in kinds and kinds[-1] == "awaiting_approval"


@pytest.mark.anyio
async def test_approve_runs_the_approved_actions_and_audits_them(
    tmp_path: Path, mcp: Client
) -> None:
    executor = DryRunExecutor()
    store = MemoryEvidenceStore()
    a, events = agent(tmp_path, mcp, executor=executor, store=store)
    r = await a.run(IID)
    done = await a.resume(r.run_id, Decision(decision="approve", approved=[0], actor="sre-1"))

    assert [p.kind for _, p in executor.calls] == ["github_issue"]  # only the approved one
    assert done.extra["outcome"] == "completed"
    assert store.runs[r.run_id]["status"] == "completed"
    log = store.get_approvals(r.run_id)
    assert [e["event"] for e in log] == ["requested", "approved", "executed"]
    assert log[1]["actor"] == "sre-1"
    assert events[-1] == {"type": "finished", "run_id": r.run_id, "status": "completed"}
    assert await a.pending_approval(r.run_id) is None


@pytest.mark.anyio
async def test_reject_runs_nothing(tmp_path: Path, mcp: Client) -> None:
    executor = DryRunExecutor()
    store = MemoryEvidenceStore()
    a, _ = agent(tmp_path, mcp, executor=executor, store=store)
    r = await a.run(IID)
    done = await a.resume(r.run_id, Decision(decision="reject", comment="wrong service"))
    assert executor.calls == [] and done.extra["outcome"] == "rejected"
    assert [e["event"] for e in store.get_approvals(r.run_id)] == ["requested", "rejected"]


@pytest.mark.anyio
async def test_cannot_decide_twice_or_on_unknown_runs(tmp_path: Path, mcp: Client) -> None:
    a, _ = agent(tmp_path, mcp)
    r = await a.run(IID)
    await a.resume(r.run_id, Decision(decision="reject"))
    with pytest.raises(NotAwaitingApprovalError):
        await a.resume(r.run_id, Decision(decision="approve"))
    with pytest.raises(NotAwaitingApprovalError):
        await a.resume("no-such-run", Decision(decision="approve"))


@pytest.mark.anyio
async def test_without_approval_the_graph_never_pauses(tmp_path: Path, mcp: Client) -> None:
    executor = DryRunExecutor()
    a = MultiAgent(llm(tmp_path, RoleTransport()), mcp, executor=executor)  # evaluation mode
    r = await a.run(IID)
    assert r.valid and executor.calls == [] and r.extra["proposals"] is None
