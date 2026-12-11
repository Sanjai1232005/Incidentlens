"""Multi-agent investigation as a LangGraph workflow.

    START -> triage -> planner -> [metrics | logs | traces] -> synthesizer -> verify -> END
                         ^         (in parallel, via Send)          ^            |
                         |                                          +-- repair --+ (once)
                         +------------- re-plan with gaps (at most 2) -----------+

- triage (no LLM): fetches the incident context (E1, not counted against the tool budget)
  and similar past incidents (counted), through MCP.
- planner (LLM): writes a task per investigator. If its answer is unusable twice, a
  default plan with all three investigators keeps the run alive.
- investigators (LLM + tools): each runs a tool loop restricted to its own tools, with at
  most `per_specialist_calls` calls (2) in the first round, inside the run's overall
  tool budget (12); re-plan rounds share what is left. They return
  Findings that cite evidence IDs. Malformed individual findings are dropped.
- synthesizer (LLM): turns the findings into the final answer (RCAReport).
- verify: code checks (Day 11 validator; one repair round via the synthesizer), then an
  LLM critique of whether the cited evidence supports each claim. If not, and the critique
  names concrete gaps, the run goes back to the planner with those gaps (at most 2
  re-plans, within the remaining tool budget). See agents/verifier.py.

Same model, tool budget (12) and token cap as the single agent, so they are comparable.

    uv run python -m incidentlens.agents.multi_agent inc-011f3b9b --live
"""

import argparse
import asyncio
import json
import operator
import time
import uuid
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send, interrupt
from mcp import Client
from pydantic import ValidationError

from incidentlens.agents import prompts as P
from incidentlens.agents.actions import (
    ActionExecutor,
    Decision,
    DryRunExecutor,
    chosen,
    propose_actions,
    run_approved,
)
from incidentlens.agents.runtime import (
    EventSink,
    LoopError,
    RunContext,
    extract_json,
    tool_loop,
    wrap,
)
from incidentlens.agents.schemas import (
    ActionProposal,
    AgentAnswer,
    Finding,
    Plan,
    PlanTask,
    RCAReport,
    SpecialistReport,
)
from incidentlens.agents.single_agent import AgentResult
from incidentlens.agents.verifier import critique, critique_issues, should_replan
from incidentlens.config import get_settings
from incidentlens.evidence.store import EvidenceStore, MemoryEvidenceStore, RunInfo
from incidentlens.evidence.validator import validate_report
from incidentlens.llm.client import BudgetExceededError, LLMClient, LLMError, RunBudget
from incidentlens.llm.schema import response_format

AGENT = "multi_agent"
SPECIALIST_TOOLS: dict[str, set[str]] = {
    "metrics": {"scan_metric_anomalies", "query_telemetry_sql", "search_knowledge"},
    "logs": {"summarize_logs", "query_telemetry_sql", "search_knowledge"},
    "traces": {"analyze_traces", "get_service_graph", "query_telemetry_sql", "search_knowledge"},
}
DEFAULT_PLAN = Plan(
    tasks=[
        PlanTask(specialist="metrics", focus="Which service's own resources changed most?"),
        PlanTask(specialist="logs", focus="Which services log new or increased errors?"),
        PlanTask(specialist="traces", focus="Which call edges degraded, and what do they share?"),
    ],
    rationale="default plan (planner output unusable)",
)
ID_PREFIX = {"metrics": "M", "logs": "L", "traces": "T"}  # triage keeps E1, E2
SPECIALIST_NUDGE = (
    "Your tool budget is used up. Reply now with ONLY the JSON findings, using the "
    "evidence you already have."
)


def prompts_hash() -> str:
    return P.prompt_hash(
        P.PLANNER_SYSTEM, P.SPECIALIST_SYSTEM, *P.SPECIALIST_GUIDANCE.values(),
        P.SYNTHESIZER_SYSTEM, P.CRITIC_SYSTEM, P.REPLAN_CONTEXT,
    )  # fmt: skip


class State(TypedDict, total=False):
    incident_id: str
    plan: dict[str, Any]
    findings: Annotated[list[dict[str, Any]], operator.add]  # merged from parallel branches
    notes: Annotated[list[str], operator.add]
    answer: dict[str, Any] | None
    verdict: dict[str, Any] | None
    repairs: int
    feedback: str
    status: str  # repairing | replanning | answered | invalid_report | parse_error
    replans: int
    gaps: list[str]
    critique: dict[str, Any] | None
    proposals: list[dict[str, Any]]  # remediation proposals awaiting a human decision
    decision: dict[str, Any] | None  # the human's decision (approval workflow only)
    actions: list[dict[str, Any]]  # results of approved actions
    outcome: str  # completed | rejected (approval workflow only)
    task: dict[str, Any]  # only in an investigator's Send payload
    max_calls: int  # only in an investigator's Send payload


def evidence_order(e: Any) -> tuple[int, int]:
    prefix = e.evidence_id.rstrip("0123456789")
    return ("EMLT".find(prefix), int(e.evidence_id[len(prefix) :]))


def parse_specialist(obj: Any) -> SpecialistReport:
    """Keep the well-formed findings; drop malformed ones instead of failing them all."""
    if not isinstance(obj, dict) or not isinstance(obj.get("findings"), list):
        raise ValueError('expected {"findings": [...]}')
    good = []
    for f in obj["findings"]:
        try:
            good.append(Finding.model_validate(f))
        except ValidationError:
            continue
    return SpecialistReport(findings=good[:5], notes=str(obj.get("notes") or ""))


def build_graph(
    ctx: RunContext,
    per_specialist_calls: int = 2,
    approval: bool = False,
    checkpointer: Any = None,
) -> Any:
    """The investigation graph. With `approval`, a verified report is followed by
    propose -> approval (interrupt; waits for a human) -> execute. A checkpointer is always
    attached (in-memory unless one is given), so the paused state can be read and resumed."""

    async def triage(state: State) -> State:
        ctx_ev = await ctx.call_tool(
            "get_incident_context", {"incident_id": state["incident_id"]}, count=False
        )
        alert = ctx_ev.data.get("alert", {}).get("text") or "incident alert"
        await ctx.call_tool("find_similar_incidents", {"symptoms": alert[:500], "k": 3})
        return {}

    async def planner(state: State) -> State:
        user = (
            f"Incident {state['incident_id']}.\n{wrap(ctx.evidence[0])}\n\n"
            f"Similar past incidents (knowledge, not evidence):\n{wrap(ctx.evidence[1])}"
        )
        if state.get("status") == "replanning":
            user += "\n\n" + P.REPLAN_CONTEXT.format(
                round=state.get("replans", 1),
                gaps="\n".join(f"- {g}" for g in state.get("gaps", [])),
                report=json.dumps(state.get("answer"), indent=1),
            )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": P.PLANNER_SYSTEM.format(safety=P.SAFETY)},
            {"role": "user", "content": user},
        ]
        for attempt in range(2):
            res = await ctx.chat(
                "planner", messages, max_tokens=1500, response_format=response_format(Plan)
            )
            try:
                plan = Plan.model_validate(extract_json(res.content))
                return {"plan": plan.model_dump()}
            except (ValueError, ValidationError) as e:
                messages += [
                    {"role": "assistant", "content": res.content},
                    {"role": "user", "content": P.FIX_JSON.format(error=str(e)[:300])},
                ]
                if attempt:
                    break
        return {"plan": DEFAULT_PLAN.model_dump(), "notes": ["planner: used default plan"]}

    def fan_out(state: State) -> list[Send]:
        tasks: list[dict[str, Any]] = []
        for t in state["plan"]["tasks"]:  # at most one task per investigator
            if t["specialist"] not in {x["specialist"] for x in tasks}:
                tasks.append(t)
        if state.get("replans", 0) == 0:
            calls = per_specialist_calls
        else:  # re-plan rounds share what is left of the run's tool budget
            calls = max(1, min(per_specialist_calls, ctx.tools_left // len(tasks)))
        round_ = state.get("replans", 0)
        return [
            Send("specialist", {"task": t, "max_calls": calls, "replans": round_}) for t in tasks
        ]

    async def specialist(state: State) -> State:
        task = PlanTask.model_validate(state["task"])
        max_calls = state.get("max_calls", per_specialist_calls)
        allowed = SPECIALIST_TOOLS[task.specialist]
        system = P.SPECIALIST_SYSTEM.format(
            specialist=task.specialist,
            focus=task.focus,
            suspects=", ".join(task.suspects) or "(none given)",
            guidance=P.SPECIALIST_GUIDANCE[task.specialist],
            tools=", ".join(sorted(allowed)),
            max_calls=max_calls,
            safety=P.SAFETY,
        )
        user = f"Incident {ctx.incident_id}.\n{wrap(ctx.evidence[0])}"
        node = f"{task.specialist}_investigator"
        try:
            report, _ = await tool_loop(
                ctx, node, system, user, allowed, max_calls,
                parse_specialist, SPECIALIST_NUDGE, P.FIX_JSON, ID_PREFIX[task.specialist],
            )  # fmt: skip
        except LoopError as e:
            return {"notes": [f"{node}: {e}"]}
        known = {e.evidence_id for e in ctx.evidence}
        findings = [
            {"specialist": task.specialist, "round": state.get("replans", 0), **f.model_dump(),
             "citations_ok": set(f.evidence_ids) <= known}
            for f in report.findings
        ]  # fmt: skip
        notes = [f"{node}: {report.notes}"] if report.notes else []
        return {"findings": findings, "notes": notes}

    async def synthesizer(state: State) -> State:
        # Fixed order (not arrival order), so the prompt is identical across reruns.
        index = "\n".join(
            f"{e.evidence_id}: {e.tool} {json.dumps(e.args, separators=(',', ':'))}"
            + (" (failed)" if e.is_error else "")
            for e in sorted(ctx.evidence, key=evidence_order)
        )
        findings = sorted(state.get("findings", []), key=lambda f: f["specialist"])
        notes = sorted(state.get("notes", []))
        user = (
            f"Incident {state['incident_id']}.\n{wrap(ctx.evidence[0])}\n\n"
            f"Plan:\n{json.dumps(state['plan'], indent=1)}\n\n"
            f"Findings:\n{json.dumps(findings, indent=1)}\n\n"
            f"Investigator notes: {json.dumps(notes)}\n\n"
            f"Evidence index:\n{index}"
        )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": P.SYNTHESIZER_SYSTEM.format(safety=P.SAFETY)},
            {"role": "user", "content": user},
        ]
        if state.get("status") == "repairing" and state.get("answer"):
            messages += [
                {"role": "assistant", "content": json.dumps(state["answer"])},
                {"role": "user", "content": P.FIX_REPORT.format(problems=state["feedback"])},
            ]
        for attempt in range(2):
            res = await ctx.chat(
                "synthesizer", messages, max_tokens=2500,
                response_format=response_format(AgentAnswer),
            )  # fmt: skip
            try:
                answer = AgentAnswer.model_validate(extract_json(res.content))
                return {"answer": answer.model_dump()}
            except (ValueError, ValidationError) as e:
                if attempt:
                    return {"answer": None, "status": "parse_error", "feedback": str(e)[:300]}
                messages += [
                    {"role": "assistant", "content": res.content},
                    {"role": "user", "content": P.FIX_JSON.format(error=str(e)[:300])},
                ]
        raise AssertionError("unreachable")

    async def verify(state: State) -> State:
        if state.get("answer") is None:
            return {"status": "parse_error"}
        report = RCAReport.from_answer(
            state["incident_id"], AgentAnswer.model_validate(state["answer"])
        )
        # 1. Code checks: citations must exist and be telemetry, etc.
        verdict = validate_report(report, ctx.evidence)
        if not verdict.valid:
            if state.get("repairs", 0) < 1:
                return {
                    "verdict": verdict.to_dict(),
                    "status": "repairing",
                    "repairs": state.get("repairs", 0) + 1,
                    "feedback": verdict.feedback(),
                }
            return {"verdict": verdict.to_dict(), "status": "invalid_report"}
        # 2. LLM critique: does the cited evidence show what is claimed?
        c = await critique(ctx, report)
        merged = verdict.to_dict()
        merged["issues"] += critique_issues(c)
        merged["critique"] = c.model_dump()
        merged["replans"] = state.get("replans", 0)
        if should_replan(c, state.get("replans", 0), ctx.tools_left):
            return {
                "verdict": merged,
                "critique": c.model_dump(),
                "status": "replanning",
                "replans": state.get("replans", 0) + 1,
                "gaps": c.gaps,
                "repairs": 0,
            }
        return {"verdict": merged, "critique": c.model_dump(), "status": "answered"}

    def after_verify(state: State) -> str:
        status = state.get("status", "")
        if status == "answered" and approval:
            return "propose"
        return {"repairing": "synthesizer", "replanning": "planner"}.get(status, END)

    run_id = ctx.run.run_id

    def propose(state: State) -> State:
        report = RCAReport.from_answer(
            state["incident_id"], AgentAnswer.model_validate(state["answer"])
        )
        proposals = [p.model_dump() for p in propose_actions(report, state.get("verdict"))]
        ctx.store.save_report(run_id, report.model_dump(), state.get("verdict") or {})
        ctx.store.log_approval(
            run_id, "requested", "system",
            {"proposals": [{"kind": p["kind"], "title": p["title"]} for p in proposals]},
        )  # fmt: skip
        # No status change here: run() sets "awaiting_approval" once the graph has really
        # paused, so a client never sees that status before the approval request exists.
        return {"proposals": proposals}

    def approval_gate(state: State) -> State:
        # Pauses the graph. The checkpoint is saved; a later Command(resume=...) carries the
        # human decision back here, even from a different process after a restart. This
        # node is re-run on resume, so it must stay free of side effects.
        decision = interrupt(
            {
                "type": "approval",
                "run_id": run_id,
                "proposals": state.get("proposals", []),
                "report": state.get("answer"),
                "verdict": state.get("verdict"),
            }
        )
        return {"decision": decision}

    def execute(state: State) -> State:
        decision = Decision.model_validate(state["decision"])
        proposals = [ActionProposal.model_validate(p) for p in state.get("proposals", [])]
        approved = chosen(decision, proposals)
        ctx.store.log_approval(
            run_id, "approved" if decision.decision == "approve" else "rejected", decision.actor,
            {"comment": decision.comment, "approved": [p.title for p in approved],
             "edited": decision.proposals is not None},
        )  # fmt: skip
        results = run_approved(ctx.executor or DryRunExecutor(), run_id, approved)
        for r in results:
            event = "executed" if r.status in ("executed", "dry_run") else r.status
            ctx.store.log_approval(run_id, event, "system", r.model_dump())
        outcome = "completed" if decision.decision == "approve" else "rejected"
        ctx.store.set_status(run_id, outcome)
        return {"actions": [r.model_dump() for r in results], "outcome": outcome}

    g = StateGraph(State)
    g.add_node("triage", triage)
    g.add_node("planner", planner)
    g.add_node("specialist", specialist)
    g.add_node("synthesizer", synthesizer)
    g.add_node("verify", verify)
    g.add_edge(START, "triage")
    g.add_edge("triage", "planner")
    g.add_conditional_edges("planner", fan_out, ["specialist"])
    g.add_edge("specialist", "synthesizer")
    g.add_edge("synthesizer", "verify")
    targets = ["synthesizer", "planner", END]
    if approval:
        g.add_node("propose", propose)
        g.add_node("approval", approval_gate)
        g.add_node("execute", execute)
        g.add_edge("propose", "approval")
        g.add_edge("approval", "execute")
        g.add_edge("execute", END)
        targets.append("propose")
    g.add_conditional_edges("verify", after_verify, targets)
    return g.compile(checkpointer=checkpointer or InMemorySaver())


class NotAwaitingApprovalError(RuntimeError):
    pass


class MultiAgent:
    def __init__(
        self,
        llm: LLMClient,
        mcp: Client,
        store: EvidenceStore | None = None,
        max_tool_calls: int | None = None,
        max_tokens: int | None = None,
        per_specialist_calls: int = 2,
        approval: bool = False,
        checkpointer: Any = None,
        executor: ActionExecutor | None = None,
        on_event: EventSink | None = None,
    ) -> None:
        s = get_settings()
        self.llm = llm
        self.mcp = mcp
        self.store: EvidenceStore = store or MemoryEvidenceStore()
        self.max_tool_calls = max_tool_calls or s.run_max_tool_calls
        self.max_tokens = max_tokens or s.run_max_tokens
        self.per_specialist_calls = per_specialist_calls
        self.approval = approval
        self.checkpointer = checkpointer or InMemorySaver()
        self.executor = executor
        self.on_event = on_event

    def _emit(self, event: dict[str, Any]) -> None:
        if self.on_event is not None:
            self.on_event(event)

    def _context(self, incident_id: str, run: RunBudget) -> RunContext:
        ctx = RunContext(incident_id, self.llm, self.mcp, self.store, run, self.max_tool_calls)
        ctx.executor = self.executor
        ctx.on_event = self.on_event
        return ctx

    def _graph(self, ctx: RunContext) -> Any:
        return build_graph(ctx, self.per_specialist_calls, self.approval, self.checkpointer)

    async def _drive(self, graph: Any, inp: Any, config: dict[str, Any]) -> None:
        """Run the graph, reporting each finished step as an event."""
        async for chunk in graph.astream(inp, config, stream_mode="updates"):
            for node, update in chunk.items():
                if node == "__interrupt__":
                    self._emit({"type": "awaiting_approval", "run_id": config["configurable"]
                                ["thread_id"]})  # fmt: skip
                else:
                    self._emit({"type": "step", "node": node, "keys": sorted(update or {})})

    async def run(self, incident_id: str, run_id: str | None = None) -> AgentResult:
        run = RunBudget(run_id or f"multi-{uuid.uuid4().hex[:12]}", self.max_tokens)
        result = AgentResult(incident_id, run.run_id, self.llm.model, prompts_hash())
        info = RunInfo(run.run_id, incident_id, AGENT, self.llm.model, result.prompt_hash)
        self.store.start(info)
        ctx = self._context(incident_id, run)
        config = {"configurable": {"thread_id": run.run_id}}
        tracer = self.llm.tracer
        tracer.start_trace(
            run.run_id, AGENT, input={"incident_id": incident_id},
            metadata={"prompt_hash": result.prompt_hash, "max_tool_calls": self.max_tool_calls},
            tags=[AGENT],
        )  # fmt: skip
        self._emit({"type": "started", "run_id": run.run_id, "incident_id": incident_id})
        t0 = time.perf_counter()
        state: dict[str, Any] = {}
        paused = False
        try:
            graph = self._graph(ctx)
            inp = {"incident_id": incident_id, "findings": [], "repairs": 0}
            await self._drive(graph, inp, config)
            snapshot = await graph.aget_state(config)
            state, paused = dict(snapshot.values), bool(snapshot.next)
            self._fill(result, state, ctx)
        except BudgetExceededError as e:
            result.stop_reason, result.error = "budget", str(e)
        except LLMError as e:  # model unreachable, or a cache miss in cache-only mode
            result.stop_reason, result.error = "llm_error", str(e)[:500]
        finally:
            result.evidence = list(ctx.evidence)
            result.tool_calls, result.repairs = ctx.tool_calls, state.get("repairs", 0)
            result.llm_calls, result.cache_hits = run.calls, run.cache_hits
            result.truncated = run.truncated
            result.tokens, result.cost_usd = run.tokens_used, round(run.cost_usd, 6)
            result.latency_s = round(time.perf_counter() - t0, 2)
            if result.report is not None and result.verdict is not None:
                stored = state.get("verdict") or result.verdict.to_dict()
                self.store.save_report(run.run_id, result.report.model_dump(), stored)
            status = "awaiting_approval" if paused else ("completed" if result.valid else "failed")
            self.store.finish(
                run.run_id, status,
                {k: getattr(result, k) for k in
                 ("stop_reason", "tool_calls", "llm_calls", "tokens", "cost_usd")},
            )  # fmt: skip
            tracer.end_trace(
                run.run_id,
                output=result.report.model_dump() if result.report else {"error": result.error},
                metadata={"stop_reason": result.stop_reason, "valid": result.valid,
                          "tool_calls": result.tool_calls, "cost_usd": result.cost_usd},
            )  # fmt: skip
            tracer.flush()
            self._emit({"type": "awaiting_approval" if paused else "finished",
                        "run_id": run.run_id, "status": status,
                        "stop_reason": result.stop_reason})  # fmt: skip
        return result

    def _fill(self, result: AgentResult, state: dict[str, Any], ctx: RunContext) -> None:
        result.stop_reason = state.get("status", "parse_error")
        if state.get("answer"):
            result.report = RCAReport.from_answer(
                state["incident_id"], AgentAnswer.model_validate(state["answer"])
            )
            result.verdict = validate_report(result.report, ctx.evidence)
        if result.stop_reason != "answered":
            result.error = state.get("feedback") or None
        result.extra = {
            "plan": state.get("plan"),
            "findings": state.get("findings", []),
            "notes": state.get("notes", []),
            "replans": state.get("replans", 0),
            "critique": state.get("critique"),
            "proposals": state.get("proposals"),
            "actions": state.get("actions"),
            "outcome": state.get("outcome"),
        }

    async def pending_approval(self, run_id: str) -> dict[str, Any] | None:
        """The approval request a paused run is waiting on, read from the checkpoint."""
        ctx = self._context("", RunBudget(run_id, self.max_tokens))
        snapshot = await self._graph(ctx).aget_state({"configurable": {"thread_id": run_id}})
        if "approval" not in (snapshot.next or ()):
            return None
        for task in snapshot.tasks:
            for intr in getattr(task, "interrupts", ()):
                return dict(intr.value)
        return None

    async def progress(self, run_id: str) -> dict[str, Any]:
        """Plan, investigator findings and critique so far, read from the checkpoint (works
        after a restart). Empty if the run has no checkpoint."""
        ctx = self._context("", RunBudget(run_id, self.max_tokens))
        snapshot = await self._graph(ctx).aget_state({"configurable": {"thread_id": run_id}})
        v = snapshot.values or {}
        keys = ("plan", "findings", "notes", "critique", "replans", "actions", "outcome")
        return {k: v.get(k) for k in keys}

    async def resume(self, run_id: str, decision: Decision) -> AgentResult:
        """Continue a paused run with a human decision. Works in a fresh process: the graph
        state comes from the checkpointer and the evidence from the store."""
        config = {"configurable": {"thread_id": run_id}}
        probe = self._graph(self._context("", RunBudget(run_id, self.max_tokens)))
        snapshot = await probe.aget_state(config)
        if "approval" not in (snapshot.next or ()):
            raise NotAwaitingApprovalError(f"run {run_id} is not waiting for approval")
        incident_id = snapshot.values["incident_id"]
        run = RunBudget(run_id, self.max_tokens)
        ctx = self._context(incident_id, run)
        ctx.evidence = self.store.get(run_id)
        graph = self._graph(ctx)
        result = AgentResult(incident_id, run_id, self.llm.model, prompts_hash())
        self._emit({"type": "decision", "run_id": run_id, "decision": decision.decision,
                    "actor": decision.actor})  # fmt: skip
        await self._drive(graph, Command(resume=decision.model_dump()), config)
        state = dict((await graph.aget_state(config)).values)
        self._fill(result, state, ctx)
        result.evidence = list(ctx.evidence)
        for a in state.get("actions") or []:
            self._emit({"type": "action", "run_id": run_id, **a})
        self._emit({"type": "finished", "run_id": run_id, "status": state.get("outcome")})
        return result


async def _main() -> None:
    from incidentlens.evidence.store import PostgresEvidenceStore
    from incidentlens.llm.client import default_client
    from incidentlens.mcp_server.server import build_server

    parser = argparse.ArgumentParser()
    parser.add_argument("incident_id")
    parser.add_argument("--live", action="store_true", help="allow paid calls to OpenRouter")
    args = parser.parse_args()
    if not args.live:
        raise SystemExit("Refusing to call a paid LLM without --live.")
    llm = default_client()
    store = PostgresEvidenceStore(get_settings().database_url)
    async with Client(build_server()) as mcp:
        result = await MultiAgent(llm, mcp, store).run(args.incident_id)
    print(json.dumps(result.summary(), indent=1, default=str))
    print("langfuse trace:", llm.tracer.trace_url(result.run_id))
    if llm.tracer.errors:
        print("tracing problems:", llm.tracer.errors)


if __name__ == "__main__":
    asyncio.run(_main())
