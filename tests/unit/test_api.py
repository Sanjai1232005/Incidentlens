"""HTTP API end to end with a fake LLM, in-memory store and in-memory checkpointer ($0)."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from mcp import Client

from incidentlens.agents.actions import DryRunExecutor
from incidentlens.agents.executors import ActionRouter, PostmortemExecutor
from incidentlens.api.app import Services, create_app, latest_results, load_manifests
from incidentlens.evidence.store import MemoryEvidenceStore
from incidentlens.mcp_server.server import build_server
from incidentlens.retrieval.chunking import chunk_corpus
from incidentlens.retrieval.corpus import load_corpus
from incidentlens.retrieval.search import HybridRetriever
from tests.unit.test_multi_agent import RoleTransport, llm

IID = "inc-0000beef"


@pytest.fixture
async def api(
    data_dir: Path, tmp_path: Path, make_retriever: Callable[..., HybridRetriever]
) -> AsyncIterator[tuple[httpx.AsyncClient, Services]]:
    kb = make_retriever(chunk_corpus(load_corpus()))
    holder: dict[str, Services] = {}

    @asynccontextmanager
    async def services() -> AsyncIterator[Services]:
        async with Client(build_server(data_dir, lambda: kb)) as mcp:
            holder["svc"] = Services(
                llm=llm(tmp_path, RoleTransport()), mcp=mcp, store=MemoryEvidenceStore(),
                checkpointer=InMemorySaver(), executor=DryRunExecutor(), incidents=[IID],
                manifests=load_manifests(data_dir), results_dir=tmp_path / "results",
                postmortems=PostmortemExecutor(tmp_path / "postmortems"),
            )  # fmt: skip
            yield holder["svc"]

    app = create_app(services)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c,
    ):
        yield c, holder["svc"]


async def wait_status(c: httpx.AsyncClient, run_id: str, want: str) -> dict[str, Any]:
    for _ in range(200):
        r = await c.get(f"/investigations/{run_id}")
        if r.status_code == 200 and r.json()["status"] == want:
            return dict(r.json())
        await asyncio.sleep(0.05)
    raise AssertionError(f"{run_id} never reached {want}: {r.json()}")


def sse_events(body: str) -> list[dict[str, Any]]:
    return [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")]


@pytest.mark.anyio
async def test_full_journey(api: tuple[httpx.AsyncClient, Services]) -> None:
    c, svc = api
    assert (await c.get("/health")).json() == {"ok": True}
    assert (await c.get("/config")).json() == {
        "llm_mode": "cache-only", "invite_required": False,
        "actions": {"github_issue": "dry run", "postmortem_draft": "dry run"},
    }  # fmt: skip
    [inc] = (await c.get("/incidents")).json()
    assert inc["incident_id"] == IID and "fault_ts" in inc and "services" in inc
    assert set(inc) <= {"incident_id", "split", "system", "time_start", "time_end", "fault_ts",
                        "services"}  # fmt: skip

    r = await c.post("/investigations", json={"incident_id": IID})
    assert r.status_code == 202
    run_id = r.json()["run_id"]

    paused = await wait_status(c, run_id, "awaiting_approval")
    kinds = [p["kind"] for p in paused["pending_approval"]["proposals"]]
    assert kinds == ["github_issue", "postmortem_draft"]
    assert paused["report"]["hypotheses"][0]["component"] == "paymentservice"
    assert {e["tool"] for e in paused["evidence"]} >= {"get_incident_context", "analyze_traces"}
    assert svc.executor.calls == []  # type: ignore[attr-defined]  # nothing ran yet
    progress = paused["progress"]
    assert progress["plan"]["tasks"] and progress["findings"]
    assert {f["specialist"] for f in progress["findings"]} <= {"metrics", "logs", "traces"}
    listed = (await c.get("/investigations")).json()
    assert [r["run_id"] for r in listed] == [run_id]
    assert listed[0]["status"] == "awaiting_approval"
    assert listed[0]["top"]["component"] == "paymentservice"

    ev = await c.get(f"/investigations/{run_id}/evidence/M1")
    assert ev.status_code == 200 and ev.json()["tool"] == "scan_metric_anomalies"
    assert ev.json()["untrusted"] is True

    bad = await c.post(f"/investigations/{run_id}/decision", json={"decision": "maybe"})
    assert bad.status_code == 422
    ok = await c.post(
        f"/investigations/{run_id}/decision",
        json={"decision": "approve", "approved": [1], "actor": "sre-1", "comment": "lgtm"},
    )
    assert ok.status_code == 202
    again = await c.post(f"/investigations/{run_id}/decision", json={"decision": "approve"})
    assert again.status_code == 409  # one decision only

    done = await wait_status(c, run_id, "completed")
    assert [a["event"] for a in done["approvals"]] == ["requested", "approved", "executed"]
    assert done["approvals"][1]["actor"] == "sre-1"
    assert [p.kind for _, p in svc.executor.calls] == ["postmortem_draft"]  # type: ignore[attr-defined]
    assert done["pending_approval"] is None

    stream = await c.get(f"/investigations/{run_id}/stream")
    types = [e["type"] for e in sse_events(stream.text)]
    assert types[0] == "started" and types[-1] == "finished"
    assert {"evidence", "step", "awaiting_approval", "decision", "action"} <= set(types)


@pytest.mark.anyio
async def test_reject_runs_nothing(api: tuple[httpx.AsyncClient, Services]) -> None:
    c, svc = api
    run_id = (await c.post("/investigations", json={"incident_id": IID})).json()["run_id"]
    await wait_status(c, run_id, "awaiting_approval")
    await c.post(f"/investigations/{run_id}/decision", json={"decision": "reject"})
    done = await wait_status(c, run_id, "rejected")
    assert svc.executor.calls == []  # type: ignore[attr-defined]
    assert [a["event"] for a in done["approvals"]] == ["requested", "rejected"]


@pytest.mark.anyio
async def test_approved_postmortem_can_be_read_back(
    api: tuple[httpx.AsyncClient, Services],
) -> None:
    c, svc = api
    svc.executor = ActionRouter({"postmortem_draft": svc.postmortems})
    run_id = (await c.post("/investigations", json={"incident_id": IID})).json()["run_id"]
    await wait_status(c, run_id, "awaiting_approval")
    url = f"/investigations/{run_id}/postmortem"
    assert (await c.get(url)).status_code == 404  # nothing is written before approval
    await c.post(f"/investigations/{run_id}/decision", json={"decision": "approve"})
    done = await wait_status(c, run_id, "completed")
    assert [a["status"] for a in done["progress"]["actions"]] == ["dry_run", "executed"]
    r = await c.get(url)
    assert r.status_code == 200 and r.text.startswith("# Postmortem draft")
    assert r.headers["content-type"].startswith("text/plain")


@pytest.mark.anyio
async def test_errors(api: tuple[httpx.AsyncClient, Services]) -> None:
    c, _ = api

    async def code(method: str, path: str, body: Any = None) -> int:
        return (await c.request(method, path, json=body)).status_code

    assert await code("POST", "/investigations", {"incident_id": "inc-12345678"}) == 404
    assert await code("POST", "/investigations", {"incident_id": "../x"}) == 422
    assert await code("GET", "/investigations/nope") == 404
    assert await code("GET", "/investigations/nope/stream") == 404
    assert await code("POST", "/investigations/nope/decision", {"decision": "approve"}) == 404


@pytest.mark.anyio
async def test_invite_code_guards_spending_endpoints(
    api: tuple[httpx.AsyncClient, Services],
) -> None:
    c, svc = api
    svc.invite_code = "letmein"
    assert (await c.post("/investigations", json={"incident_id": IID})).status_code == 403
    r = await c.post(
        "/investigations", json={"incident_id": IID}, headers={"X-Invite-Code": "letmein"}
    )
    assert r.status_code == 202
    assert (await c.get("/incidents")).status_code == 200  # reading stays open


def test_latest_results_hides_answer_rows(tmp_path: Path) -> None:
    def write(name: str, config: str, partial: bool = False, ac1: float = 0.5) -> None:
        meta = {"config": config, "split": "dev", "partial": partial, "git_sha": "abc"}
        rows = [{"incident_id": IID, "true_service": "cartservice", "true_fault": "cpu"}]
        record = {"meta": meta, "summary": {"ac@1": ac1}, "rows": rows}
        (tmp_path / f"{name}.json").write_text(json.dumps(record), encoding="utf-8")

    write("C1_dev_20260101T000000", "C1", ac1=0.1)
    write("C1_dev_20260102T000000", "C1", ac1=0.9)
    write("C1_dev_20260103T000000", "C1", partial=True, ac1=0.0)  # incomplete: ignored
    write("C0_dev_20260101T000000", "C0")
    out = latest_results(tmp_path)
    assert [(r["meta"]["config"], r["summary"]["ac@1"]) for r in out] == [("C0", 0.5), ("C1", 0.9)]
    assert "true_service" not in json.dumps(out) and "rows" not in out[0]


def test_test_split_incidents_are_not_offered(tmp_path: Path) -> None:
    for name, split in (("inc-a", "dev"), ("inc-b", "test")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "manifest.json").write_text(json.dumps({"split": split}))
    assert list(load_manifests(tmp_path)) == ["inc-a"]
