"""Single-agent loop with a scripted fake LLM and the real MCP server ($0).

The synthetic incident (conftest.data_dir) has a CPU fault in paymentservice.
"""

import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from incidentlens.agents.prompts import FINAL_ANSWER_NUDGE
from incidentlens.agents.single_agent import HIDDEN_TOOLS, SingleAgent
from incidentlens.evidence.store import MemoryEvidenceStore
from incidentlens.llm.cache import DiskCache
from incidentlens.llm.client import LLMClient
from incidentlens.llm.fake import FakeTransport, answer, tool_call
from incidentlens.llm.ledger import MemoryLedger
from incidentlens.llm.pricing import Price
from incidentlens.llm.tracing import Tracer
from incidentlens.mcp_server.server import build_server
from incidentlens.retrieval.chunking import chunk_corpus
from incidentlens.retrieval.corpus import load_corpus
from incidentlens.retrieval.search import HybridRetriever

IID = "inc-0000beef"
GOOD = {
    "hypotheses": [
        {"component": "paymentservice", "fault_type": "cpu", "confidence": 0.8,
         "evidence_ids": ["E2"], "reasoning": "cpu up 10x"},
    ],
    "open_questions": [],
}  # fmt: skip


@pytest.fixture
async def mcp(
    data_dir: Path, make_retriever: Callable[..., HybridRetriever]
) -> AsyncIterator[Client]:
    kb = make_retriever(chunk_corpus(load_corpus()))
    async with Client(build_server(data_dir, lambda: kb)) as c:
        yield c


def llm(tmp_path: Path, replies: list[Any]) -> tuple[LLMClient, FakeTransport]:
    t = FakeTransport(replies)
    client = LLMClient(
        t, MemoryLedger(), DiskCache(tmp_path / "cache"), Tracer("http://x", "", ""),
        Price("fake/model", 1e-7, 5e-7), budget_usd=4.0,
    )  # fmt: skip
    return client, t


@pytest.mark.anyio
async def test_happy_path(tmp_path: Path, mcp: Client) -> None:
    client, t = llm(tmp_path, [
        tool_call("scan_metric_anomalies", {"incident_id": IID, "top_k": 3}),
        tool_call("search_knowledge", {"query": "cpu up on one service", "k": 2}),
        answer(GOOD),
    ])  # fmt: skip
    store = MemoryEvidenceStore()
    r = await SingleAgent(client, mcp, store).run(IID)

    assert r.stop_reason == "answered" and r.error is None and r.valid
    assert r.report is not None and r.report.hypotheses[0].component == "paymentservice"
    assert r.report.incident_id == IID
    assert r.verdict is not None and r.verdict.errors == []
    assert [e.evidence_id for e in r.evidence] == ["E1", "E2", "E3"]
    assert [e.tool for e in r.evidence] == [
        "get_incident_context", "scan_metric_anomalies", "search_knowledge"
    ]  # fmt: skip
    assert r.tool_calls == 2 and r.llm_calls == 3
    assert [e.evidence_id for e in store.get(r.run_id)] == ["E1", "E2", "E3"]
    assert store.runs[r.run_id]["status"] == "completed"
    saved_report, saved_verdict = store.reports[r.run_id]
    assert saved_report["hypotheses"][0]["component"] == "paymentservice"
    assert saved_verdict["valid"] is True
    assert r.cost_usd == pytest.approx(0.003)

    first = t.payloads[0]
    assert "at most 12 tool calls" in first["messages"][0]["content"]
    opening = '<tool_result evidence_id="E1" tool="get_incident_context">'
    assert opening in first["messages"][1]["content"]
    offered = {tool["function"]["name"] for tool in first["tools"]}
    assert not offered & HIDDEN_TOOLS and "analyze_traces" in offered
    tool_msg = t.payloads[1]["messages"][-1]
    assert tool_msg["role"] == "tool" and 'evidence_id="E2"' in tool_msg["content"]
    assert "paymentservice" in tool_msg["content"]  # real tool output reached the model


@pytest.mark.anyio
async def test_invalid_citation_gets_one_repair_round(tmp_path: Path, mcp: Client) -> None:
    bad = json.loads(json.dumps(GOOD))
    bad["hypotheses"][0]["evidence_ids"] = ["E2", "E9"]
    scan = tool_call("scan_metric_anomalies", {"incident_id": IID})
    client, t = llm(tmp_path, [scan, answer(bad), answer(GOOD)])
    r = await SingleAgent(client, mcp).run(IID)
    assert r.stop_reason == "answered" and r.repairs == 1 and r.valid
    feedback = t.payloads[2]["messages"][-1]["content"]
    assert "rejected by the citation check" in feedback and "E9" in feedback


@pytest.mark.anyio
async def test_report_still_invalid_after_repair_is_rejected(tmp_path: Path, mcp: Client) -> None:
    bad = json.loads(json.dumps(GOOD))
    bad["hypotheses"][0]["component"] = "notaservice"
    scan = tool_call("scan_metric_anomalies", {"incident_id": IID})
    store = MemoryEvidenceStore()
    client, _ = llm(tmp_path, [scan, answer(bad), answer(bad)])
    r = await SingleAgent(client, mcp, store).run(IID)
    assert r.stop_reason == "invalid_report" and not r.valid
    assert r.report is not None and r.verdict is not None
    assert "UNKNOWN_SERVICE" in {i.code for i in r.verdict.errors}
    assert store.runs[r.run_id]["status"] == "failed"
    assert store.reports[r.run_id][1]["valid"] is False  # kept, but marked invalid


@pytest.mark.anyio
async def test_tool_budget_forces_an_answer(tmp_path: Path, mcp: Client) -> None:
    call = tool_call("get_service_graph", {"incident_id": IID})
    two_at_once = {**call, "tool_calls": call["tool_calls"] * 2}
    client, t = llm(tmp_path, [call, two_at_once, answer(GOOD)])
    r = await SingleAgent(client, mcp, max_tool_calls=2).run(IID)

    assert r.stop_reason == "answered" and r.tool_calls == 2
    third = t.payloads[2]
    assert "tools" not in third  # no tools offered once the budget is used
    assert third["messages"][-1]["content"] == FINAL_ANSWER_NUDGE
    skipped = [m for m in third["messages"] if m["role"] == "tool"][-1]
    assert "not executed" in skipped["content"]


@pytest.mark.anyio
async def test_invalid_answer_gets_one_retry(tmp_path: Path, mcp: Client) -> None:
    fenced = answer(f"```json\n{json.dumps(GOOD)}\n```")
    scan = tool_call("scan_metric_anomalies", {"incident_id": IID})
    client, t = llm(tmp_path, [scan, answer("I think it is payment"), fenced])
    r = await SingleAgent(client, mcp).run(IID)
    assert r.stop_reason == "answered" and r.llm_calls == 3
    assert "not valid JSON" in t.payloads[2]["messages"][-1]["content"]

    client2, _ = llm(tmp_path / "b", [answer("nope"), answer({"hypotheses": []})])
    r2 = await SingleAgent(client2, mcp).run(IID)
    assert r2.stop_reason == "parse_error" and r2.report is None


@pytest.mark.anyio
async def test_run_token_cap_ends_the_run_cleanly(tmp_path: Path, mcp: Client) -> None:
    client, t = llm(tmp_path, [answer(GOOD)])
    r = await SingleAgent(client, mcp, max_tokens=1000).run(IID)
    assert r.stop_reason == "budget" and "cap" in (r.error or "")
    assert t.calls == 0


@pytest.mark.anyio
async def test_rerun_is_free_from_cache(tmp_path: Path, mcp: Client) -> None:
    script = [tool_call("scan_metric_anomalies", {"incident_id": IID}), answer(GOOD)]
    client, t = llm(tmp_path, script)
    first = await SingleAgent(client, mcp).run(IID)
    again = await SingleAgent(client, mcp).run(IID)  # no scripted replies left
    assert t.calls == 2
    assert again.cache_hits == 2 and again.cost_usd == 0
    assert again.report == first.report
