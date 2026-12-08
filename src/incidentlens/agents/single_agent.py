"""Single-agent baseline: one tool-using (ReAct-style) agent with every tool.

This is the experimental control for the multi-agent system: same tools, same budgets,
same model. Tools are reached only through MCP; the LLM only through LLMClient.

    uv run python -m incidentlens.agents.single_agent inc-011f3b9b --live

Loop: the incident context is fetched first (evidence E1). Then the model either asks
for tool calls (each result becomes a new evidence ID) or gives its final JSON answer.
When the tool budget is used up it must answer. An invalid answer gets one retry.
"""

import argparse
import asyncio
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from mcp import Client
from pydantic import ValidationError

from incidentlens.agents.prompts import (
    FINAL_ANSWER_NUDGE,
    FIX_JSON,
    SINGLE_AGENT_SYSTEM,
    prompt_hash,
)
from incidentlens.agents.schemas import AgentAnswer
from incidentlens.config import get_settings
from incidentlens.llm.client import BudgetExceededError, LLMClient, RunBudget

NODE = "single_agent"
HIDDEN_TOOLS = {"list_incidents", "get_incident_context"}  # context is pre-fetched as E1
MAX_RESULT_CHARS = 12_000
MAX_TURNS = 30  # hard stop against a model that never answers


@dataclass
class Evidence:
    evidence_id: str
    tool: str
    args: dict[str, Any]
    result: str
    is_error: bool


@dataclass
class AgentResult:
    incident_id: str
    run_id: str
    model: str
    prompt_hash: str
    answer: AgentAnswer | None
    stop_reason: str  # answered | parse_error | budget | max_turns
    evidence: list[Evidence] = field(default_factory=list)
    invalid_citations: list[str] = field(default_factory=list)
    tool_calls: int = 0
    llm_calls: int = 0
    cache_hits: int = 0
    tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    error: str | None = None

    def summary(self) -> dict[str, Any]:
        d = asdict(self)
        d["answer"] = self.answer.model_dump() if self.answer else None
        d["evidence"] = [
            {"id": e.evidence_id, "tool": e.tool, "args": e.args, "error": e.is_error}
            for e in self.evidence
        ]
        return d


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
        max_tool_calls: int | None = None,
        max_tokens: int | None = None,
    ) -> None:
        s = get_settings()
        self.llm = llm
        self.mcp = mcp
        self.max_tool_calls = max_tool_calls or s.run_max_tool_calls
        self.max_tokens = max_tokens or s.run_max_tokens
        self.system = SINGLE_AGENT_SYSTEM.format(max_tool_calls=self.max_tool_calls)

    async def _call_tool(
        self, evidence: list[Evidence], name: str, args: dict[str, Any]
    ) -> Evidence:
        r = await self.mcp.call_tool(name, args)
        text = "".join(getattr(c, "text", "") for c in r.content)[:MAX_RESULT_CHARS]
        ev = Evidence(f"E{len(evidence) + 1}", name, args, text, bool(r.is_error))
        evidence.append(ev)
        return ev

    async def run(self, incident_id: str, run_id: str | None = None) -> AgentResult:
        run = RunBudget(run_id or f"single-{uuid.uuid4().hex[:12]}", self.max_tokens)
        result = AgentResult(
            incident_id, run.run_id, self.llm.model, prompt_hash(self.system), None, "budget"
        )
        t_start = time.perf_counter()
        tracer = self.llm.tracer
        tracer.trace(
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
            tracer.trace(
                run.run_id,
                "single_agent",
                output=result.answer.model_dump() if result.answer else {"error": result.error},
                metadata={
                    "stop_reason": result.stop_reason,
                    "tool_calls": result.tool_calls,
                    "cost_usd": result.cost_usd,
                },
            )
            tracer.flush()
        return result

    async def _loop(self, incident_id: str, run: RunBudget, result: AgentResult) -> None:
        tools = to_openai_tools((await self.mcp.list_tools()).tools)
        evidence = result.evidence
        ctx = await self._call_tool(evidence, "get_incident_context", {"incident_id": incident_id})
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.system},
            {
                "role": "user",
                "content": f"Investigate incident {incident_id}. Its context and alert:\n"
                f"{wrap(ctx)}",
            },
        ]
        retried = False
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
                        t0 = self.llm.tracer.now()
                        ev = await self._call_tool(evidence, fn["name"], args)
                        self.llm.tracer.span(
                            run.run_id, f"tool:{ev.tool}", ev.args,
                            {"evidence_id": ev.evidence_id, "error": ev.is_error,
                             "chars": len(ev.result)},
                            t0, self.llm.tracer.now(),
                        )  # fmt: skip
                        result.tool_calls += 1
                        content = wrap(ev)
                    messages.append(
                        {"role": "tool", "tool_call_id": call["id"], "content": content}
                    )
                if result.tool_calls >= self.max_tool_calls:
                    messages.append({"role": "user", "content": FINAL_ANSWER_NUDGE})
                continue

            try:
                result.answer = parse_answer(res.content)
            except (ValueError, ValidationError) as e:
                if retried:
                    result.stop_reason, result.error = "parse_error", str(e)[:500]
                    return
                retried = True
                messages.append({"role": "user", "content": FIX_JSON.format(error=str(e)[:300])})
                continue
            known = {e.evidence_id for e in evidence}
            result.invalid_citations = sorted(
                {c for h in result.answer.hypotheses for c in h.evidence_ids} - known
            )
            result.stop_reason = "answered"
            return
        result.stop_reason = "max_turns"


async def _main() -> None:
    from incidentlens.llm.client import default_client
    from incidentlens.mcp_server.server import build_server

    parser = argparse.ArgumentParser()
    parser.add_argument("incident_id")
    parser.add_argument("--live", action="store_true", help="allow paid calls to OpenRouter")
    args = parser.parse_args()
    if not args.live:
        raise SystemExit("Refusing to call a paid LLM without --live.")
    llm = default_client()
    async with Client(build_server()) as mcp:
        result = await SingleAgent(llm, mcp).run(args.incident_id)
    print(json.dumps(result.summary(), indent=1, default=str))
    if llm.tracer.errors:
        print("tracing problems:", llm.tracer.errors)


if __name__ == "__main__":
    asyncio.run(_main())
