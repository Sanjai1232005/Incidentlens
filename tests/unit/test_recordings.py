"""Recording a run to static JSON, from a pre-filled cache ($0)."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from mcp import Client

from incidentlens.agents.multi_agent import MultiAgent
from incidentlens.llm.client import CacheOnlyTransport
from incidentlens.mcp_server.server import build_server
from incidentlens.recordings import ACTOR, RecordingError, dev_incidents, record, write_index
from incidentlens.retrieval.chunking import chunk_corpus
from incidentlens.retrieval.corpus import load_corpus
from incidentlens.retrieval.search import HybridRetriever
from tests.unit.test_multi_agent import RoleTransport, llm

IID = "inc-0000beef"


@pytest.mark.anyio
async def test_record_captures_the_whole_journey(
    data_dir: Path, tmp_path: Path, make_retriever: Callable[..., HybridRetriever]
) -> None:
    kb = make_retriever(chunk_corpus(load_corpus()))
    client = llm(tmp_path, RoleTransport())
    async with Client(build_server(data_dir, lambda: kb)) as mcp:
        with pytest.raises(RecordingError, match="cache-only"):
            await record(client, mcp, IID)  # a transport that could spend is refused
        assert (await MultiAgent(client, mcp, approval=True).run(IID)).valid  # fills the cache
        client.transport = CacheOnlyTransport()
        rec = await record(client, mcp, IID)

    frames = rec["frames"]
    assert [f["t"] for f in frames] == sorted(f["t"] for f in frames) and frames[0]["t"] == 0
    events = [f["event"] for f in frames if "event" in f]
    assert [e["seq"] for e in events] == list(range(len(events)))
    assert events[0]["type"] == "started" and events[-1]["type"] == "finished"

    # Applying every patch gives the final state; the pause and the proposals appear once.
    state: dict[str, object] = {}
    pauses = 0
    for f in frames:
        state |= f.get("patch", {})
        pauses += bool(f.get("patch", {}).get("pending_approval"))
    assert pauses == 1 and state["pending_approval"] is None
    assert state["status"] == rec["status"] == "completed"
    assert state["progress"]["findings"] and state["progress"]["plan"]  # type: ignore[index]
    audit = state["approvals"]
    assert [a["event"] for a in audit] == ["requested", "approved", "executed", "executed"]  # type: ignore[attr-defined]
    assert audit[1]["actor"] == ACTOR  # type: ignore[index]
    assert all(a["detail"]["status"] == "dry_run" for a in audit[2:])  # type: ignore[index]
    # Every evidence ID shown can be opened without a backend.
    assert {e["id"] for e in state["evidence"]} == set(rec["evidence"])  # type: ignore[attr-defined]

    (tmp_path / "out").mkdir()
    (tmp_path / "out" / f"{rec['id']}.json").write_text(json.dumps(rec), encoding="utf-8")
    [entry] = write_index(tmp_path / "out")
    assert entry["top"]["component"] == "paymentservice" and "frames" not in entry


def test_only_dev_incidents_are_offered(tmp_path: Path) -> None:
    for name, split in (("inc-a", "dev"), ("inc-b", "train"), ("inc-c", "test")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "manifest.json").write_text(json.dumps({"split": split}))
    assert dev_incidents(tmp_path) == ["inc-a"]
