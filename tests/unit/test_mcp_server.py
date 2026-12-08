"""MCP server: tool contract, calls through a real MCP client, and bearer-token auth.

The synthetic incident: payment CPU jumps 10x at the fault (12:00), now = 12:05,
and rows after now exist on disk but must never come back from any tool.
"""

import json
import socket
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import numpy as np
import pandas as pd
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from incidentlens.mcp_server.__main__ import http_app
from incidentlens.mcp_server.auth import BearerTokenMiddleware, TokenTooWeakError
from incidentlens.mcp_server.server import build_server
from incidentlens.retrieval.chunking import chunk_corpus
from incidentlens.retrieval.corpus import load_corpus
from incidentlens.retrieval.search import HybridRetriever

IID = "inc-0000beef"
FAULT = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)
TOKEN = "t" * 40

EXPECTED_TOOLS = {
    "list_incidents": set(),
    "get_incident_context": {"incident_id"},
    "scan_metric_anomalies": {"incident_id", "top_k"},
    "summarize_logs": {"incident_id", "top_k"},
    "analyze_traces": {"incident_id", "top_k"},
    "get_service_graph": {"incident_id"},
    "query_telemetry_sql": {"incident_id", "query"},
    "search_knowledge": {"query", "service", "doc_type", "fault_type", "k"},
    "find_similar_incidents": {"symptoms", "k"},
}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    rng = np.random.default_rng(0)
    ts = pd.date_range(FAULT - timedelta(minutes=15), FAULT + timedelta(minutes=10), freq="1s")
    after = ts >= pd.Timestamp(FAULT)
    metrics = pd.concat(
        [
            pd.DataFrame(
                {"ts": ts, "service": "paymentservice", "metric": "cpu",
                 "value": np.where(after, 1.0, 0.1) + rng.normal(0, 0.01, len(ts))}
            ),
            pd.DataFrame(
                {"ts": ts, "service": "cartservice", "metric": "cpu",
                 "value": 0.2 + rng.normal(0, 0.01, len(ts))}
            ),
        ]
    )  # fmt: skip
    logs = pd.DataFrame(
        {
            "ts": ts,
            "service": "cartservice",
            "message": ["FUTURE row" if t > FAULT + timedelta(minutes=5) else "ok" for t in ts],
        }
    )
    traces = pd.DataFrame(
        {"ts": ts, "trace_id": [f"t{i}" for i in range(len(ts))],
         "span_id": [f"s{i}" for i in range(len(ts))], "parent_span_id": None,
         "service": "frontend", "duration_us": 1000, "status_code": 0}
    )  # fmt: skip
    d = tmp_path / IID
    d.mkdir()
    metrics.to_parquet(d / "metrics.parquet", index=False)
    logs.to_parquet(d / "logs.parquet", index=False)
    traces.to_parquet(d / "traces.parquet", index=False)
    manifest = {
        "incident_id": IID,
        "system": "online-boutique",
        "split": "dev",
        "time_end": (FAULT + timedelta(minutes=10)).isoformat(),
        "fault_ts": FAULT.isoformat(),
        "services": ["cartservice", "frontend", "paymentservice"],
    }
    (d / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "not-an-incident").mkdir()
    return tmp_path


@pytest.fixture
def kb_retriever(make_retriever: Callable[..., HybridRetriever]) -> HybridRetriever:
    """The real knowledge base, searched with the fake models."""
    return make_retriever(chunk_corpus(load_corpus()))


@pytest.fixture
async def client(data_dir: Path, kb_retriever: HybridRetriever) -> AsyncIterator[Client]:
    async with Client(build_server(data_dir, lambda: kb_retriever)) as c:
        yield c


async def _call(client: Client, tool: str, **args: Any) -> dict[str, Any]:
    r = await client.call_tool(tool, args)
    assert not r.is_error, r.content
    text = r.content[0].text  # type: ignore[union-attr]
    assert "\n" not in text  # compact JSON, not the SDK's indented default
    data: dict[str, Any] = json.loads(text)
    assert data == r.structured_content
    return data


# --- contract -------------------------------------------------------------------


@pytest.mark.anyio
async def test_tool_contract(client: Client) -> None:
    tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == set(EXPECTED_TOOLS)
    for name, tool in tools.items():
        assert set(tool.input_schema.get("properties", {})) == EXPECTED_TOOLS[name], name
        assert tool.annotations is not None and tool.annotations.read_only_hint, name
        assert tool.description and "\n" not in tool.description, name


@pytest.mark.anyio
async def test_bad_arguments_are_tool_errors(client: Client) -> None:
    bad_args: list[dict[str, Any]] = [
        {"incident_id": "../answers"},
        {"incident_id": "inc-deadbeef"},
        {"incident_id": IID, "top_k": 999},
    ]
    for args in bad_args:
        r = await client.call_tool("scan_metric_anomalies", args)
        assert r.is_error, args


# --- tools through MCP ------------------------------------------------------------


@pytest.mark.anyio
async def test_list_incidents_skips_non_incident_dirs(client: Client) -> None:
    assert (await _call(client, "list_incidents"))["incident_ids"] == [IID]


@pytest.mark.anyio
async def test_context_hides_split_and_future(client: Client) -> None:
    ctx = await _call(client, "get_incident_context", incident_id=IID)
    assert ctx["now"] == (FAULT + timedelta(minutes=5)).isoformat()
    assert ctx["services"] == ["cartservice", "frontend", "paymentservice"]
    assert "alert" in ctx
    dumped = json.dumps(ctx)
    assert "split" not in dumped and '"dev"' not in dumped and "time_end" not in dumped


@pytest.mark.anyio
async def test_every_tool_runs_and_respects_clock(client: Client) -> None:
    calls: dict[str, dict[str, Any]] = {
        "scan_metric_anomalies": {},
        "summarize_logs": {},
        "analyze_traces": {},
        "get_service_graph": {},
        "query_telemetry_sql": {"query": "SELECT max(ts) AS m, count(*) AS n FROM logs"},
    }
    for tool, extra in calls.items():
        out = await _call(client, tool, incident_id=IID, **extra)
        assert out["tool"] == tool
        assert "FUTURE" not in json.dumps(out), tool
    metrics = await _call(client, "scan_metric_anomalies", incident_id=IID, top_k=1)
    assert metrics["anomalies"][0]["service"] == "paymentservice"


@pytest.mark.anyio
async def test_sql_rejection_comes_back_as_data(client: Client) -> None:
    out = await _call(client, "query_telemetry_sql", incident_id=IID, query="DROP TABLE logs")
    assert out["error"].startswith("rejected") and "schema" in out


# --- knowledge tools through MCP ----------------------------------------------------


@pytest.mark.anyio
async def test_search_knowledge_with_filters(client: Client) -> None:
    out = await _call(
        client, "search_knowledge", query="how to fix it", fault_type="socket",
        doc_type="runbook", k=2,
    )  # fmt: skip
    assert len(out["results"]) == 2
    assert {r["chunk_id"].split("#")[0] for r in out["results"]} == {"runbooks/socket"}
    assert len(json.dumps(out)) // 4 < 2000  # token budget


@pytest.mark.anyio
async def test_find_similar_incidents_returns_train_postmortems(client: Client) -> None:
    out = await _call(client, "find_similar_incidents", symptoms="socket count jumped", k=3)
    assert len(out["incidents"]) == 3
    assert all(i["postmortem"].startswith("postmortems/") for i in out["incidents"])
    assert len({i["past_incident"] for i in out["incidents"]}) == 3


@pytest.mark.anyio
async def test_knowledge_filter_values_are_validated(client: Client) -> None:
    r = await client.call_tool("search_knowledge", {"query": "x y z", "fault_type": "fire"})
    assert r.is_error


@pytest.mark.anyio
async def test_knowledge_unavailable_is_a_tool_error(data_dir: Path) -> None:
    def broken() -> HybridRetriever:
        raise ConnectionError("db down")

    async with Client(build_server(data_dir, broken)) as c:
        r = await c.call_tool("search_knowledge", {"query": "anything"})
        assert r.is_error and "unavailable" in r.content[0].text  # type: ignore[union-attr]
        ok = await c.call_tool("get_service_graph", {"incident_id": IID})
        assert not ok.is_error  # telemetry tools keep working


@pytest.mark.anyio
async def test_empty_knowledge_base_is_a_tool_error(
    data_dir: Path, make_retriever: Callable[..., HybridRetriever]
) -> None:
    async with Client(build_server(data_dir, lambda: make_retriever([]))) as c:
        r = await c.call_tool("find_similar_incidents", {"symptoms": "anything"})
        assert r.is_error and "ingest" in r.content[0].text  # type: ignore[union-attr]


# --- auth -------------------------------------------------------------------------


def _echo_app() -> Starlette:
    return Starlette(routes=[Route("/", lambda r: PlainTextResponse("ok"), methods=["POST"])])


def test_weak_token_refused() -> None:
    for weak in ["", "short"]:
        with pytest.raises(TokenTooWeakError):
            BearerTokenMiddleware(_echo_app(), weak)


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 401),
        ({"Authorization": "Bearer wrong"}, 401),
        ({"Authorization": TOKEN}, 401),  # missing scheme
        ({"Authorization": f"Bearer {TOKEN}x"}, 401),
        ({"Authorization": f"Bearer {TOKEN}"}, 200),
    ],
)
def test_bearer_token(headers: dict[str, str], status: int) -> None:
    with TestClient(BearerTokenMiddleware(_echo_app(), TOKEN)) as tc:
        assert tc.post("/", headers=headers).status_code == status


@pytest.fixture
def http_url(data_dir: Path) -> Iterator[str]:
    """The real HTTP app (MCP + auth) served by uvicorn on a free local port."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(http_app(TOKEN, data_dir), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.mark.anyio
async def test_http_round_trip_with_token(http_url: str) -> None:
    auth = {"Authorization": f"Bearer {TOKEN}"}
    async with (
        httpx2.AsyncClient(headers=auth) as http,
        Client(streamable_http_client(http_url, http_client=http)) as c,
    ):
        r = await c.call_tool("get_service_graph", {"incident_id": IID})
        assert not r.is_error
    async with httpx2.AsyncClient() as http:
        assert (await http.post(http_url, json={})).status_code == 401
