"""FastAPI service: start investigations, stream them live, and record human decisions.

    GET  /health
    GET  /config                               LLM mode, whether an invite code is needed, and
                                               what approving each action really does
    GET  /incidents                            IDs with public manifest fields (never answers)
    GET  /results                              latest eval summary per config and split
    GET  /investigations                       recent multi-agent runs, newest first
    POST /investigations                       {"incident_id": "inc-..."}   -> 202
    GET  /investigations/{run_id}              status, report, verdict, progress, pending
                                               approval, audit log
    GET  /investigations/{run_id}/stream       Server-Sent Events (history, then live)
    GET  /investigations/{run_id}/evidence/{id}   one stored tool result (clickable citations)
    GET  /investigations/{run_id}/postmortem   the approved postmortem draft (plain text)
    POST /investigations/{run_id}/decision     {"decision": "approve"|"reject", ...} -> 202

Investigations use the multi-agent workflow with the approval step: the graph pauses
after a verified report, its state is checkpointed in Postgres, and a decision, even one
made after a server restart, resumes it.

Spending is off by default: API_LLM_MODE=cache-only replays cached model replies only.
Set API_LLM_MODE=live to allow paid calls (the client's budget guard still applies).
If API_INVITE_CODE is set, starting runs and deciding need the X-Invite-Code header.
"""

import asyncio
import contextlib
import hmac
import json
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from mcp import Client
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from incidentlens.agents.actions import ActionExecutor, Decision
from incidentlens.agents.executors import PostmortemExecutor, build_executor, describe_actions
from incidentlens.agents.multi_agent import AGENT, MultiAgent, NotAwaitingApprovalError
from incidentlens.api.events import EventBus
from incidentlens.config import get_settings
from incidentlens.data.paths import PROCESSED_DIR, ROOT
from incidentlens.evidence.store import EvidenceStore
from incidentlens.llm.client import LLMClient

IID_PATTERN = r"^inc-[0-9a-f]{8}$"
RESULTS_DIR = ROOT / "eval" / "results"
# Manifest fields safe to show: the manifest holds no answers, and only these are passed on.
PUBLIC_MANIFEST_FIELDS = ("split", "system", "time_start", "time_end", "fault_ts", "services")


@dataclass
class Services:
    llm: LLMClient
    mcp: Client
    store: EvidenceStore
    checkpointer: Any
    executor: ActionExecutor
    incidents: list[str]
    invite_code: str = ""
    manifests: dict[str, dict[str, Any]] = field(default_factory=dict)
    llm_mode: str = "cache-only"
    results_dir: Path = RESULTS_DIR
    postmortems: PostmortemExecutor = field(default_factory=PostmortemExecutor)
    bus: EventBus = field(default_factory=EventBus)
    tasks: set[asyncio.Task[Any]] = field(default_factory=set)

    def agent(self, run_id: str) -> MultiAgent:
        return MultiAgent(
            self.llm, self.mcp, self.store, approval=True, checkpointer=self.checkpointer,
            executor=self.executor, on_event=lambda e: self.bus.publish(run_id, e),
        )  # fmt: skip


ServicesFactory = Callable[[], AbstractAsyncContextManager[Services]]


class StartRequest(BaseModel):
    incident_id: str = Field(pattern=IID_PATTERN)


@asynccontextmanager
async def default_services() -> AsyncIterator[Services]:
    """Production wiring: Postgres checkpointer and store, in-process MCP server."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    from incidentlens.evidence.store import PostgresEvidenceStore
    from incidentlens.llm.client import CacheOnlyTransport, default_client
    from incidentlens.mcp_server.server import build_server

    s = get_settings()
    llm = default_client(s)
    if s.api_llm_mode != "live":
        llm.transport = CacheOnlyTransport()
        llm._credit_check = None
    store = PostgresEvidenceStore(s.database_url)
    manifests = load_manifests(PROCESSED_DIR)
    postmortems = PostmortemExecutor()
    async with (
        AsyncPostgresSaver.from_conn_string(s.database_url) as cp,
        Client(build_server()) as mcp,
    ):
        await cp.setup()
        yield Services(
            llm, mcp, store, cp, build_executor(s, postmortems), sorted(manifests),
            s.api_invite_code, manifests=manifests, postmortems=postmortems,
            llm_mode="live" if s.api_llm_mode == "live" else "cache-only",
        )  # fmt: skip
        store.close()


def load_manifests(root: Path) -> dict[str, dict[str, Any]]:
    """Incidents the API offers. Test-split incidents are left out: they are for the final
    evaluation only, and must not be investigated from the UI."""
    out: dict[str, dict[str, Any]] = {}
    if root.is_dir():
        for m in sorted(root.glob("inc-*/manifest.json")):
            data = json.loads(m.read_text(encoding="utf-8"))
            if data.get("split") == "test":
                continue
            out[m.parent.name] = {k: data[k] for k in PUBLIC_MANIFEST_FIELDS if k in data}
    return out


def latest_results(results_dir: Path) -> list[dict[str, Any]]:
    """The newest complete eval per (config, split): meta and summary only. Per-incident
    rows are left out because they contain the ground-truth answers."""
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for f in sorted(results_dir.glob("C*_*_*.json")):  # names sort by time
        record = json.loads(f.read_text(encoding="utf-8"))
        meta = record.get("meta", {})
        if meta.get("partial") or "summary" not in record:
            continue
        latest[(meta["config"], meta["split"])] = {
            "file": f.stem, "summary": record["summary"],
            "meta": {k: meta.get(k) for k in ("config", "description", "split", "git_sha",
                     "git_dirty", "model", "prompt_hash", "dataset_hash", "mode", "finished")},
        }  # fmt: skip
    return [latest[k] for k in sorted(latest)]


def create_app(services: ServicesFactory = default_services) -> FastAPI:
    holder: dict[str, Services] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with services() as svc:
            holder["svc"] = svc
            yield
            for t in list(svc.tasks):
                t.cancel()

    app = FastAPI(title="IncidentLens", version="0.1.0", lifespan=lifespan)
    origins = [o.strip() for o in get_settings().api_cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "X-Invite-Code"],
        )  # fmt: skip

    def svc() -> Services:
        return holder["svc"]

    Svc = Annotated[Services, Depends(svc)]

    def require_invite(s: Svc, x_invite_code: Annotated[str | None, Header()] = None) -> None:
        if s.invite_code and not hmac.compare_digest(x_invite_code or "", s.invite_code):
            raise HTTPException(403, "an invite code is required for live investigations")

    def background(s: Services, run_id: str, coro: Any) -> None:
        async def guarded() -> None:
            try:
                await coro
            except Exception as e:  # report failures to the stream instead of losing them
                s.bus.publish(run_id, {"type": "error", "message": f"{type(e).__name__}: {e}"})
                if s.store.get_run(run_id) is not None:
                    s.store.set_status(run_id, "failed")

        task = asyncio.create_task(guarded())
        s.tasks.add(task)
        task.add_done_callback(s.tasks.discard)

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True}

    @app.get("/config")
    def config(s: Svc) -> dict[str, Any]:
        return {"llm_mode": s.llm_mode, "invite_required": bool(s.invite_code),
                "actions": describe_actions(s.executor)}  # fmt: skip

    @app.get("/incidents")
    def incidents(s: Svc) -> list[dict[str, Any]]:
        return [{"incident_id": i, **s.manifests.get(i, {})} for i in s.incidents]

    @app.get("/results")
    def results(s: Svc) -> list[dict[str, Any]]:
        return latest_results(s.results_dir)

    @app.get("/investigations")
    def investigations(
        s: Svc, limit: Annotated[int, Query(ge=1, le=200)] = 50
    ) -> list[dict[str, Any]]:
        return s.store.list_runs(AGENT, limit)

    @app.post("/investigations", status_code=202, dependencies=[Depends(require_invite)])
    async def start(req: StartRequest, s: Svc) -> dict[str, str]:  # needs the event loop
        if req.incident_id not in s.incidents:
            raise HTTPException(404, f"unknown incident {req.incident_id}")
        run_id = f"multi-{uuid.uuid4().hex[:12]}"
        background(s, run_id, s.agent(run_id).run(req.incident_id, run_id))
        return {"run_id": run_id, "stream": f"/investigations/{run_id}/stream"}

    @app.get("/investigations/{run_id}")
    async def status(run_id: str, s: Svc) -> dict[str, Any]:
        run = s.store.get_run(run_id)
        if run is None:
            raise HTTPException(404, "unknown investigation")
        agent = s.agent(run_id)
        pending = None
        if run["status"] == "awaiting_approval":
            pending = await agent.pending_approval(run_id)
        return {
            **run,
            "progress": await agent.progress(run_id),
            "pending_approval": pending,
            "approvals": s.store.get_approvals(run_id),
            "evidence": [
                {"id": e.evidence_id, "tool": e.tool, "args": e.args, "error": e.is_error}
                for e in s.store.get(run_id)
            ],
        }

    @app.get("/investigations/{run_id}/evidence/{evidence_id}")
    def evidence(run_id: str, evidence_id: str, s: Svc) -> dict[str, Any]:
        for e in s.store.get(run_id):
            if e.evidence_id == evidence_id:
                return {"id": e.evidence_id, "tool": e.tool, "args": e.args, "data": e.data,
                        "untrusted": True}  # fmt: skip
        raise HTTPException(404, "unknown evidence")

    @app.get("/investigations/{run_id}/postmortem", response_class=PlainTextResponse)
    def postmortem(run_id: str, s: Svc) -> PlainTextResponse:
        text = s.postmortems.read(run_id)
        if text is None:
            raise HTTPException(404, "no postmortem was saved for this investigation")
        # Plain text, never HTML: the content derives from untrusted telemetry.
        return PlainTextResponse(text, headers={"X-Content-Type-Options": "nosniff"})

    @app.get("/investigations/{run_id}/stream")
    async def stream(run_id: str, s: Svc) -> EventSourceResponse:
        if not s.bus.known(run_id):
            run = s.store.get_run(run_id)
            if run is None:
                raise HTTPException(404, "unknown investigation")
            # e.g. after a restart: no live history, so send the durable state once
            snapshot = {"type": "snapshot", "run_id": run_id, "status": run["status"]}

            async def once() -> AsyncIterator[dict[str, str]]:
                yield {"event": "snapshot", "data": json.dumps(snapshot, default=str)}

            return EventSourceResponse(once())

        async def events() -> AsyncIterator[dict[str, str]]:
            async for e in s.bus.subscribe(run_id):
                yield {"event": e["type"], "data": json.dumps(e, default=str)}

        return EventSourceResponse(events())

    @app.post(
        "/investigations/{run_id}/decision", status_code=202, dependencies=[Depends(require_invite)]
    )
    async def decide(run_id: str, decision: Decision, s: Svc) -> dict[str, str]:
        run = s.store.get_run(run_id)
        if run is None:
            raise HTTPException(404, "unknown investigation")
        if run["status"] != "awaiting_approval":
            raise HTTPException(409, "this investigation is not waiting for a decision")
        # Claim the run before any await: asyncio can't switch tasks in between, so a second
        # concurrent decision sees "executing" and gets 409. (Several API processes would
        # need a compare-and-set in SQL instead.)
        s.store.set_status(run_id, "executing")
        agent = s.agent(run_id)
        if await agent.pending_approval(run_id) is None:
            s.store.set_status(run_id, run["status"])
            raise HTTPException(409, "this investigation is not waiting for a decision")
        background(s, run_id, _resume(agent, run_id, decision))
        return {"run_id": run_id, "status": "accepted"}

    return app


async def _resume(agent: MultiAgent, run_id: str, decision: Decision) -> None:
    with contextlib.suppress(NotAwaitingApprovalError):  # a concurrent decision won
        await agent.resume(run_id, decision)
