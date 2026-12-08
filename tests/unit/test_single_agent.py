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
    r = await SingleAgent(client, mcp).run(IID)

    assert r.stop_reason == "answered" and r.error is None
    assert r.answer is not None and r.answer.hypotheses[0].component == "paymentservice"
    assert [e.evidence_id for e in r.evidence] == ["E1", "E2", "E3"]
    assert [e.tool for e in r.evidence] == [
        "get_incident_context", "scan_metric_anomalies", "search_knowledge"
    ]  # fmt: skip
    assert r.tool_calls == 2 and r.llm_calls == 3 and r.invalid_citations == []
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
async def test_citations_of_missing_evidence_are_flagged(tmp_path: Path, mcp: Client) -> None:
    bad = json.loads(json.dumps(GOOD))
    bad["hypotheses"][0]["evidence_ids"] = ["E1", "E9"]
    client, _ = llm(tmp_path, [answer(bad)])
    r = await SingleAgent(client, mcp).run(IID)
    assert r.stop_reason == "answered" and r.invalid_citations == ["E9"]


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
    client, t = llm(tmp_path, [answer("I think it is payment"), fenced])
    r = await SingleAgent(client, mcp).run(IID)
    assert r.stop_reason == "answered" and r.llm_calls == 2
    assert "not valid JSON" in t.payloads[1]["messages"][-1]["content"]

    client2, _ = llm(tmp_path / "b", [answer("nope"), answer({"hypotheses": []})])
    r2 = await SingleAgent(client2, mcp).run(IID)
    assert r2.stop_reason == "parse_error" and r2.answer is None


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
    assert again.answer == first.answer
