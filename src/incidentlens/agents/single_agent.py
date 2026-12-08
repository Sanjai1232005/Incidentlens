"""Single-agent baseline: one tool-using (ReAct-style) agent with every tool.

This is the experimental control for the multi-agent system: same tools, same budgets,
same model. Tools are reached only through MCP; the LLM only through LLMClient.

    uv run python -m incidentlens.agents.single_agent inc-011f3b9b --live

Loop: the incident context is fetched first (evidence E1). Then the model either asks
for tool calls (each result is stored as a new evidence ID) or gives its final JSON
answer. When the tool budget is used up it must answer. The answer becomes an RCAReport
and is checked by the citation validator. Invalid JSON gets one retry, and a report
with validation errors gets one repair round; after that it is kept but rejected.
"""

import argparse
import asyncio
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from mcp import Client
from pydantic import ValidationError

from incidentlens.agents.prompts import (
    FINAL_ANSWER_NUDGE,
    FIX_JSON,
    FIX_REPORT,
    SINGLE_AGENT_SYSTEM,
    prompt_hash,
)
from incidentlens.agents.schemas import AgentAnswer, RCAReport
from incidentlens.config import get_settings
from incidentlens.evidence.store import Evidence, EvidenceStore, MemoryEvidenceStore, RunInfo
from incidentlens.evidence.validator import Verdict, validate_report
from incidentlens.llm.client import BudgetExceededError, LLMClient, RunBudget

NODE = "single_agent"
HIDDEN_TOOLS = {"list_incidents", "get_incident_context"}  # context is pre-fetched as E1
MAX_RESULT_CHARS = 12_000
MAX_TURNS = 30  # hard stop against a model that never answers
STAT_FIELDS = (
    "repairs", "tool_calls", "llm_calls", "cache_hits", "tokens", "cost_usd", "latency_s",
    "error",
)  # fmt: skip


@dataclass
class AgentResult:
    incident_id: str
    run_id: str
    model: str
    prompt_hash: str
    report: RCAReport | None = None
    verdict: Verdict | None = None
    # answered | invalid_report | parse_error | budget | max_turns
    stop_reason: str = "budget"
    evidence: list[Evidence] = field(default_factory=list)
    repairs: int = 0
    tool_calls: int = 0
    llm_calls: int = 0
    cache_hits: int = 0
    tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    error: str | None = None

    @property
    def valid(self) -> bool:
        return self.stop_reason == "answered"

    def summary(self) -> dict[str, Any]:
        return {
            "incident_id": self.incident_id,
            "run_id": self.run_id,
            "model": self.model,
            "prompt_hash": self.prompt_hash,
            "stop_reason": self.stop_reason,
            "report": self.report.model_dump() if self.report else None,
            "verdict": self.verdict.to_dict() if self.verdict else None,
            "evidence": [
                {"id": e.evidence_id, "tool": e.tool, "args": e.args, "error": e.is_error}
                for e in self.evidence
            ],
            **{k: getattr(self, k) for k in STAT_FIELDS},
        }


def wrap(ev: Evidence) -> str:
    """Tool output as clearly labelled, untrusted data."""
    return (
        f'<tool_result evidence_id="{ev.evidence_id}" tool="{ev.tool}">\n'
        f"{ev.result}\n</tool_result>"
    )


def to_openai_tools(mcp_tools: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.input_schema,
            },
        }
        for t in mcp_tools
        if t.name not in HIDDEN_TOOLS
    ]


def parse_answer(text: str) -> AgentAnswer:
    """Accept the JSON object even if the model wrapped it in a code fence or prose."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object found")
    return AgentAnswer.model_validate(json.loads(text[start : end + 1]))


class SingleAgent:
    def __init__(
        self,
        llm: LLMClient,
        mcp: Client,
        store: EvidenceStore | None = None,
        max_tool_calls: int | None = None,
        max_tokens: int | None = None,
    ) -> None:
        s = get_settings()
        self.llm = llm
        self.mcp = mcp
        self.store: EvidenceStore = store or MemoryEvidenceStore()
        self.max_tool_calls = max_tool_calls or s.run_max_tool_calls
        self.max_tokens = max_tokens or s.run_max_tokens
        self.system = SINGLE_AGENT_SYSTEM.format(max_tool_calls=self.max_tool_calls)

    async def _call_tool(self, result: AgentResult, name: str, args: dict[str, Any]) -> Evidence:
        r = await self.mcp.call_tool(name, args)
        text = "".join(getattr(c, "text", "") for c in r.content)[:MAX_RESULT_CHARS]
        ev = Evidence(f"E{len(result.evidence) + 1}", name, args, text, bool(r.is_error))
        self.store.add(result.run_id, ev)
        result.evidence.append(ev)
        return ev

    async def run(self, incident_id: str, run_id: str | None = None) -> AgentResult:
        run = RunBudget(run_id or f"single-{uuid.uuid4().hex[:12]}", self.max_tokens)
        result = AgentResult(incident_id, run.run_id, self.llm.model, prompt_hash(self.system))
        self.store.start(RunInfo(run.run_id, incident_id, NODE, self.llm.model, result.prompt_hash))
        t_start = time.perf_counter()
        tracer = self.llm.tracer
        tracer.start_trace(
            run.run_id,
            "single_agent",
            input={"incident_id": incident_id},
            metadata={"prompt_hash": result.prompt_hash, "max_tool_calls": self.max_tool_calls},
            tags=["single_agent"],
        )
        try:
            await self._loop(incident_id, run, result)
        except BudgetExceededError as e:
            result.stop_reason, result.error = "budget", str(e)
        finally:
            result.llm_calls, result.cache_hits = run.calls, run.cache_hits
            result.tokens, result.cost_usd = run.tokens_used, round(run.cost_usd, 6)
            result.latency_s = round(time.perf_counter() - t_start, 2)
            if result.report is not None and result.verdict is not None:
                self.store.save_report(
                    run.run_id, result.report.model_dump(), result.verdict.to_dict()
                )
            self.store.finish(
                run.run_id,
                "completed" if result.valid else "failed",
                {k: getattr(result, k) for k in
                 ("stop_reason", "tool_calls", "llm_calls", "tokens", "cost_usd")},
            )  # fmt: skip
            tracer.end_trace(
                run.run_id,
                output=result.report.model_dump() if result.report else {"error": result.error},
                metadata={
                    "stop_reason": result.stop_reason,
                    "valid": result.valid,
                    "tool_calls": result.tool_calls,
                    "cost_usd": result.cost_usd,
                },
            )
            tracer.flush()
        return result

    async def _loop(self, incident_id: str, run: RunBudget, result: AgentResult) -> None:
        tracer = self.llm.tracer
        tools = to_openai_tools((await self.mcp.list_tools()).tools)
        ctx = await self._call_tool(result, "get_incident_context", {"incident_id": incident_id})
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.system},
            {
                "role": "user",
                "content": f"Investigate incident {incident_id}. Its context and alert:\n"
                f"{wrap(ctx)}",
            },
        ]
        json_retried = False
        for _ in range(MAX_TURNS):
            budget_left = self.max_tool_calls - result.tool_calls
            res = self.llm.chat(run, NODE, messages, tools=tools if budget_left > 0 else None)
            msg: dict[str, Any] = {"role": "assistant", "content": res.content}
            if res.tool_calls:
                msg["tool_calls"] = res.tool_calls
            messages.append(msg)

            if res.tool_calls:
                for call in res.tool_calls:
                    fn = call["function"]
                    if result.tool_calls >= self.max_tool_calls:
                        content = "not executed: the tool budget is used up"
                    else:
                        try:
                            args = json.loads(fn.get("arguments") or "{}")
                        except json.JSONDecodeError:
                            args = {}
                        obs = tracer.start_tool(run.run_id, fn["name"], args)
                        ev = await self._call_tool(result, fn["name"], args)
                        obs.end(
                            output=ev.result,
                            metadata={"evidence_id": ev.evidence_id, "error": ev.is_error},
                        )
                        result.tool_calls += 1
                        content = wrap(ev)
                    messages.append(
                        {"role": "tool", "tool_call_id": call["id"], "content": content}
                    )
                if result.tool_calls >= self.max_tool_calls:
                    messages.append({"role": "user", "content": FINAL_ANSWER_NUDGE})
                continue

            try:
                answer = parse_answer(res.content)
            except (ValueError, ValidationError) as e:
                if json_retried:
                    result.stop_reason, result.error = "parse_error", str(e)[:500]
                    return
                json_retried = True
                messages.append({"role": "user", "content": FIX_JSON.format(error=str(e)[:300])})
                continue

            result.report = RCAReport.from_answer(incident_id, answer)
            result.verdict = validate_report(result.report, result.evidence)
            if result.verdict.valid:
                result.stop_reason = "answered"
                return
            if result.repairs >= 1:
                result.stop_reason = "invalid_report"
                result.error = result.verdict.feedback()[:500]
                return
            result.repairs += 1
            messages.append(
                {"role": "user", "content": FIX_REPORT.format(problems=result.verdict.feedback())}
            )
        result.stop_reason = "max_turns"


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
        result = await SingleAgent(llm, mcp, store).run(args.incident_id)
    print(json.dumps(result.summary(), indent=1, default=str))
    print("langfuse trace:", llm.tracer.trace_url(result.run_id))
    if llm.tracer.errors:
        print("tracing problems:", llm.tracer.errors)


if __name__ == "__main__":
    asyncio.run(_main())
