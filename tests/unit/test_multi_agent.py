"""Multi-agent graph with a role-aware fake LLM and the real MCP server ($0).

With three investigators in parallel, the order of LLM calls is not fixed, so the fake
answers by role (recognised from the system prompt) and cites the evidence IDs it was
actually given. The synthetic incident (conftest.data_dir) has a CPU fault in
paymentservice.
"""

import json
import random
import re
import threading
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from incidentlens.agents.multi_agent import DEFAULT_PLAN, SPECIALIST_TOOLS, MultiAgent
from incidentlens.evidence.store import MemoryEvidenceStore
from incidentlens.llm.cache import DiskCache
from incidentlens.llm.client import LLMClient
from incidentlens.llm.fake import answer, tool_call
from incidentlens.llm.ledger import MemoryLedger
from incidentlens.llm.pricing import Price
from incidentlens.llm.tracing import Tracer
from incidentlens.mcp_server.server import build_server
from incidentlens.retrieval.chunking import chunk_corpus
from incidentlens.retrieval.corpus import load_corpus
from incidentlens.retrieval.search import HybridRetriever

IID = "inc-0000beef"
PLAN = {
    "tasks": [
        {"specialist": "metrics", "focus": "resources", "suspects": ["paymentservice"]},
        {"specialist": "logs", "focus": "errors", "suspects": []},
        {"specialist": "traces", "focus": "edges", "suspects": []},
    ],
    "rationale": "check everything",
}
FIRST_TOOL = {"metrics": "scan_metric_anomalies", "logs": "summarize_logs",
              "traces": "analyze_traces"}  # fmt: skip

Reply = Callable[[dict[str, Any]], dict[str, Any]]


def role_of(payload: dict[str, Any]) -> str:
    system: str = payload["messages"][0]["content"]
    if system.startswith("You are the "):
        return system.split()[3]  # metrics | logs | traces
    if system.startswith("You review"):
        return "verifier"
    return "planner" if "Write a plan" in system else "synthesizer"


def last_evidence_id(payload: dict[str, Any]) -> str:
    text = " ".join(str(m.get("content") or "") for m in payload["messages"])
    ids: list[str] = re.findall(r'evidence_id="([EMLT]\d+)"', text)
    return ids[-1]


def specialist_default(payload: dict[str, Any]) -> dict[str, Any]:
    """First turn: call its main tool. Second turn: report one finding citing it."""
    role = role_of(payload)
    if not any(m["role"] == "tool" for m in payload["messages"]):
        return tool_call(FIRST_TOOL[role], {"incident_id": IID}, call_id=f"c-{role}")
    comp, fault = ("paymentservice", "cpu") if role == "metrics" else (None, None)
    return answer({"findings": [{"claim": f"{role} saw something", "component": comp,
                   "fault_type": fault, "evidence_ids": [last_evidence_id(payload)],
                   "severity": "high"}]})  # fmt: skip


def critic_default(payload: dict[str, Any]) -> dict[str, Any]:
    """A fake critic that really reads its input: a hypothesis is supported only if its
    component is named in the evidence text it cites."""
    user = payload["messages"][1]["content"]
    hyps = json.loads(user.split("Hypotheses:\n", 1)[1].split("\n\nCited evidence:", 1)[0])
    claims = []
    for h in hyps:
        blocks = [b for b in user.split("<tool_result")[1:]
                  if any(f'evidence_id="{e}"' in b for e in h["evidence_ids"])]  # fmt: skip
        ok = any(h["component"] in b for b in blocks)
        claims.append(
            {
                "hypothesis": h["hypothesis"],
                "supported": "yes" if ok else "no",
                "problem": "" if ok else f"evidence never mentions {h['component']}",
            }
        )
    bad = claims[0]["supported"] == "no"
    return answer({"claims": claims, "decision": "replan" if bad else "accept",
                   "gaps": ["check which service's own cpu rose"] if bad else [],
                   "summary": "reviewed"})  # fmt: skip


def synth_default(payload: dict[str, Any]) -> dict[str, Any]:
    user = payload["messages"][1]["content"]
    scan = re.search(r"([EMLT]\d+): scan_metric_anomalies", user)
    eid = scan.group(1) if scan else "E1"
    return answer({"hypotheses": [{"component": "paymentservice", "fault_type": "cpu",
                   "confidence": 0.8, "evidence_ids": [eid], "reasoning": "cpu up"}]})  # fmt: skip


class RoleTransport:
    """Replies by role; per-role overrides are consumed in order, then defaults apply."""

    def __init__(
        self,
        overrides: dict[str, list[Reply]] | None = None,
        delay: float = 0,
        jitter: float = 0,
    ) -> None:
        self.overrides = {k: list(v) for k, v in (overrides or {}).items()}
        self.delay = delay
        self.jitter = jitter
        self.calls: list[str] = []
        self.payloads: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        role = role_of(payload)
        with self._lock:
            self.calls.append(role)
            self.payloads.append(payload)
            queue = self.overrides.get(role)
            reply = queue.pop(0) if queue else None
        if self.delay and role in SPECIALIST_TOOLS:
            time.sleep(self.delay)
        if self.jitter:
            time.sleep(random.uniform(0, self.jitter))  # shuffle parallel completion order
        if reply is None:
            reply = {
                "planner": lambda p: answer(PLAN),
                "synthesizer": synth_default,
                "verifier": critic_default,
            }.get(role, specialist_default)
        message = reply(payload)
        return {"choices": [{"message": message}], "usage": {"prompt_tokens": 100,
                "completion_tokens": 20, "cost": 0.001}}  # fmt: skip


@pytest.fixture
async def mcp(
    data_dir: Path, make_retriever: Callable[..., HybridRetriever]
) -> AsyncIterator[Client]:
    kb = make_retriever(chunk_corpus(load_corpus()))
    async with Client(build_server(data_dir, lambda: kb)) as c:
        yield c


def llm(tmp_path: Path, transport: RoleTransport) -> LLMClient:
    return LLMClient(
        transport, MemoryLedger(), DiskCache(tmp_path / "cache"), Tracer("http://x", "", ""),
        Price("fake/model", 1e-7, 5e-7), budget_usd=4.0,
    )  # fmt: skip


@pytest.mark.anyio
async def test_end_to_end(tmp_path: Path, mcp: Client) -> None:
    t = RoleTransport()
    store = MemoryEvidenceStore()
    r = await MultiAgent(llm(tmp_path, t), mcp, store).run(IID)

    assert r.stop_reason == "answered" and r.valid and r.error is None
    assert r.report is not None and r.report.hypotheses[0].component == "paymentservice"
    tools = [e.tool for e in r.evidence]
    assert tools[:2] == ["get_incident_context", "find_similar_incidents"]
    assert sorted(tools[2:]) == ["analyze_traces", "scan_metric_anomalies", "summarize_logs"]
    ids = {e.tool: e.evidence_id for e in r.evidence}
    assert (ids["get_incident_context"], ids["find_similar_incidents"]) == ("E1", "E2")
    assert ids["scan_metric_anomalies"] == "M1" and ids["summarize_logs"] == "L1"
    assert ids["analyze_traces"] == "T1"  # one ID series per investigator
    assert r.tool_calls == 4  # similar incidents + one per investigator (context not counted)
    expected = ["planner", "synthesizer", "verifier"] + 2 * ["metrics", "logs", "traces"]
    assert sorted(t.calls) == sorted(expected)
    assert r.llm_calls == 9 and r.cost_usd == pytest.approx(0.009)
    assert r.extra["replans"] == 0 and r.extra["critique"]["decision"] == "accept"
    findings = r.extra["findings"]
    assert sorted(f["specialist"] for f in findings) == ["logs", "metrics", "traces"]
    assert all(f["citations_ok"] for f in findings)
    synth = next(p for p in t.payloads if role_of(p) == "synthesizer")
    synth_user = synth["messages"][1]["content"]
    assert "Findings:" in synth_user and "Evidence index:" in synth_user
    assert store.runs[r.run_id]["status"] == "completed" and r.run_id in store.reports


@pytest.mark.anyio
async def test_investigators_run_in_parallel(tmp_path: Path, mcp: Client) -> None:
    t = RoleTransport(delay=0.4)  # each of the 6 investigator calls takes 0.4 s
    start = time.perf_counter()
    r = await MultiAgent(llm(tmp_path, t), mcp).run(IID)
    elapsed = time.perf_counter() - start
    assert r.valid
    assert elapsed < 0.4 * 6 * 0.6  # serial would be >= 2.4 s; parallel is about 0.8 s


@pytest.mark.anyio
async def test_investigators_only_get_their_own_tools(tmp_path: Path, mcp: Client) -> None:
    sneaky = tool_call("analyze_traces", {"incident_id": IID}, call_id="sneak")
    t = RoleTransport({"metrics": [lambda p: sneaky]})
    r = await MultiAgent(llm(tmp_path, t), mcp).run(IID)
    metrics_payloads = [p for p in t.payloads if role_of(p) == "metrics"]
    offered = {x["function"]["name"] for x in metrics_payloads[0]["tools"]}
    assert offered == SPECIALIST_TOOLS["metrics"]
    refused = [m for m in metrics_payloads[1]["messages"] if m["role"] == "tool"]
    assert "not one of your tools" in refused[0]["content"]
    assert [e.tool for e in r.evidence].count("analyze_traces") == 1  # only the traces one


@pytest.mark.anyio
async def test_unusable_plan_falls_back_to_default(tmp_path: Path, mcp: Client) -> None:
    t = RoleTransport({"planner": [lambda p: answer("no plan"), lambda p: answer("still no")]})
    r = await MultiAgent(llm(tmp_path, t), mcp).run(IID)
    assert r.valid and r.extra["plan"] == DEFAULT_PLAN.model_dump()
    assert "planner: used default plan" in r.extra["notes"]


@pytest.mark.anyio
async def test_one_failing_investigator_does_not_stop_the_run(tmp_path: Path, mcp: Client) -> None:
    garbage = [lambda p: answer("?"), lambda p: answer("??")]
    t = RoleTransport({"logs": garbage})
    r = await MultiAgent(llm(tmp_path, t), mcp).run(IID)
    assert r.valid
    assert sorted(f["specialist"] for f in r.extra["findings"]) == ["metrics", "traces"]
    assert any(n.startswith("logs_investigator") for n in r.extra["notes"])


@pytest.mark.anyio
async def test_invalid_report_gets_one_repair(tmp_path: Path, mcp: Client) -> None:
    bad = answer({"hypotheses": [{"component": "paymentservice", "fault_type": "cpu",
                  "confidence": 0.8, "evidence_ids": ["E99"], "reasoning": "x"}]})  # fmt: skip
    t = RoleTransport({"synthesizer": [lambda p: bad]})
    r = await MultiAgent(llm(tmp_path, t), mcp).run(IID)
    assert r.stop_reason == "answered" and r.repairs == 1
    repair = [p for p in t.payloads if role_of(p) == "synthesizer"][1]
    assert "E99" in repair["messages"][-1]["content"]


@pytest.mark.anyio
async def test_still_invalid_after_repair_is_rejected(tmp_path: Path, mcp: Client) -> None:
    bad = answer({"hypotheses": [{"component": "nosuchservice", "fault_type": "cpu",
                  "confidence": 0.8, "evidence_ids": ["E3"], "reasoning": "x"}]})  # fmt: skip
    t = RoleTransport({"synthesizer": [lambda p: bad, lambda p: bad]})
    store = MemoryEvidenceStore()
    r = await MultiAgent(llm(tmp_path, t), mcp, store).run(IID)
    assert r.stop_reason == "invalid_report" and not r.valid
    assert store.runs[r.run_id]["status"] == "failed"


@pytest.mark.anyio
async def test_per_investigator_tool_cap(tmp_path: Path, mcp: Client) -> None:
    def graph_call(i: int) -> Reply:
        return lambda p: tool_call("get_service_graph", {"incident_id": IID}, f"g{i}")

    loop = [graph_call(i) for i in range(5)]
    t = RoleTransport({"traces": loop})
    r = await MultiAgent(llm(tmp_path, t), mcp, per_specialist_calls=2).run(IID)
    assert [e.tool for e in r.evidence].count("get_service_graph") == 2
    assert r.valid


@pytest.mark.anyio
async def test_run_budget_ends_cleanly(tmp_path: Path, mcp: Client) -> None:
    t = RoleTransport()
    r = await MultiAgent(llm(tmp_path, t), mcp, max_tokens=800).run(IID)
    assert r.stop_reason == "budget" and "cap" in (r.error or "")


@pytest.mark.anyio
async def test_rerun_is_identical_and_free_despite_parallel_timing(
    tmp_path: Path, mcp: Client
) -> None:
    """Evidence IDs must not depend on which parallel branch finishes first; otherwise
    prompts differ between runs and the disk cache (and CI on cached replies) breaks."""
    first_t = RoleTransport(jitter=0.05)
    client = llm(tmp_path, first_t)
    first = await MultiAgent(client, mcp).run(IID)
    client.transport = RoleTransport(jitter=0.05)
    again = await MultiAgent(client, mcp).run(IID)
    assert again.cache_hits == again.llm_calls == first.llm_calls
    assert client.transport.calls == []
    assert again.cost_usd == 0 and again.report == first.report


# --- verifier (Day 13) -------------------------------------------------------------------

BAD_CLAIM = {"hypotheses": [{"component": "frontend", "fault_type": "memory",
             "confidence": 0.9, "evidence_ids": ["M1"],
             "reasoning": "frontend memory exploded"}]}  # fmt: skip


@pytest.mark.anyio
async def test_verifier_catches_a_planted_bad_claim_and_replans(
    tmp_path: Path, mcp: Client
) -> None:
    """The bad claim passes the code checks (M1 exists, is telemetry, frontend is a real
    service), but M1 never mentions frontend. The critic flags it, the run re-plans, and
    round 2 fixes it."""
    t = RoleTransport({"synthesizer": [lambda p: answer(BAD_CLAIM)]})
    store = MemoryEvidenceStore()
    r = await MultiAgent(llm(tmp_path, t), mcp, store).run(IID)

    assert r.stop_reason == "answered" and r.extra["replans"] == 1
    assert r.report is not None and r.report.hypotheses[0].component == "paymentservice"
    planner_calls = [p for p in t.payloads if role_of(p) == "planner"]
    assert len(planner_calls) == 2
    assert "check which service's own cpu rose" in planner_calls[1]["messages"][1]["content"]
    assert {f["round"] for f in r.extra["findings"]} == {0, 1}
    assert "M2" in {e.evidence_id for e in r.evidence}  # round 2 continues the series
    first_critique = next(p for p in t.payloads if role_of(p) == "verifier")
    assert "frontend memory exploded" in first_critique["messages"][1]["content"]
    assert 'evidence_id="M1"' in first_critique["messages"][1]["content"]  # real evidence text
    assert store.reports[r.run_id][1]["critique"]["decision"] == "accept"


@pytest.mark.anyio
async def test_replans_stop_after_two(tmp_path: Path, mcp: Client) -> None:
    t = RoleTransport({"synthesizer": [lambda p: answer(BAD_CLAIM)] * 3})
    client = llm(tmp_path, t)
    r = await MultiAgent(client, mcp).run(IID)
    assert r.extra["replans"] == 2
    nodes = [rec.node for rec in client.ledger.records]  # type: ignore[attr-defined]
    assert nodes.count("planner") == 3 and nodes.count("verifier") == 3
    # identical critiques (same report, same evidence) are served from the cache for free
    assert t.calls.count("verifier") < 3
    assert r.stop_reason == "answered"  # accepted with the problem recorded, not hidden
    assert r.report is not None and r.report.hypotheses[0].component == "frontend"


@pytest.mark.anyio
async def test_unsupported_claim_is_recorded_when_no_budget_is_left(
    tmp_path: Path, mcp: Client
) -> None:
    t = RoleTransport({"synthesizer": [lambda p: answer(BAD_CLAIM)]})
    store = MemoryEvidenceStore()
    r = await MultiAgent(llm(tmp_path, t), mcp, store, max_tool_calls=4).run(IID)
    assert r.extra["replans"] == 0 and t.calls.count("planner") == 1
    issues = store.reports[r.run_id][1]["issues"]
    assert "UNSUPPORTED_CLAIM" in {i["code"] for i in issues}


@pytest.mark.anyio
async def test_broken_critic_never_blocks_a_run(tmp_path: Path, mcp: Client) -> None:
    t = RoleTransport({"verifier": [lambda p: answer("??"), lambda p: answer("???")]})
    r = await MultiAgent(llm(tmp_path, t), mcp).run(IID)
    assert r.stop_reason == "answered" and r.extra["replans"] == 0
    assert r.extra["critique"]["available"] is False
