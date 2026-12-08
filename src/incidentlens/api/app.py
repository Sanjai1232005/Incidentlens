"""FastAPI service: start investigations, stream them live, and record human decisions.

    GET  /health
    GET  /incidents
    POST /investigations                       {"incident_id": "inc-..."}   -> 202
    GET  /investigations/{run_id}              status, report, verdict, pending approval, audit log
    GET  /investigations/{run_id}/stream       Server-Sent Events (history, then live)
    GET  /investigations/{run_id}/evidence/{id}   one stored tool result (clickable citations)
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
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException
from mcp import Client
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from incidentlens.agents.actions import ActionExecutor, Decision, DryRunExecutor
from incidentlens.agents.multi_agent import MultiAgent, NotAwaitingApprovalError
from incidentlens.api.events import EventBus
from incidentlens.config import get_settings
from incidentlens.data.paths import PROCESSED_DIR
from incidentlens.evidence.store import EvidenceStore
from incidentlens.llm.client import LLMClient

IID_PATTERN = r"^inc-[0-9a-f]{8}$"


@dataclass
class Services:
    llm: LLMClient
    mcp: Client
    store: EvidenceStore
    checkpointer: Any
    executor: ActionExecutor
    incidents: list[str]
    invite_code: str = ""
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
    incidents = sorted(
        p.name for p in PROCESSED_DIR.iterdir() if (p / "manifest.json").is_file()
    ) if PROCESSED_DIR.is_dir() else []  # fmt: skip
    async with (
        AsyncPostgresSaver.from_conn_string(s.database_url) as cp,
        Client(build_server()) as mcp,
    ):
        await cp.setup()
        yield Services(llm, mcp, store, cp, DryRunExecutor(), incidents, s.api_invite_code)
        store.close()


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

    @app.get("/incidents")
    def incidents(s: Svc) -> list[dict[str, str]]:
        return [{"incident_id": i} for i in s.incidents]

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
        pending = None
        if run["status"] == "awaiting_approval":
            pending = await s.agent(run_id).pending_approval(run_id)
        return {
            **run,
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
