"""Shared runtime for agents that run inside the LangGraph workflow.

RunContext is everything one investigation shares: the LLM client, the MCP client, the
evidence store, the run budget and the evidence list. It lives outside the graph state
(which must stay plain data for checkpointing, Day 16) and is captured by the nodes.

tool_loop is the ReAct loop each investigator runs: ask the model, run the tool calls it
requests (only from its allowed set, within its own and the run's tool budget), until it
returns a final JSON answer that parses.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import anyio
from mcp import Client
from pydantic import ValidationError

from incidentlens.evidence.store import Evidence, EvidenceStore
from incidentlens.llm.client import ChatResult, LLMClient, RunBudget

EventSink = Callable[[dict[str, Any]], None]  # receives progress events (API streaming)
MAX_RESULT_CHARS = 12_000
MAX_TURNS = 12


class LoopError(RuntimeError):
    pass


def wrap(ev: Evidence) -> str:
    """Tool output as clearly labelled, untrusted data."""
    return (
        f'<tool_result evidence_id="{ev.evidence_id}" tool="{ev.tool}">\n'
        f"{ev.result}\n</tool_result>"
    )


def to_openai_tools(mcp_tools: list[Any], allowed: set[str] | None = None) -> list[dict[str, Any]]:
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
        if allowed is None or t.name in allowed
    ]


def extract_json(text: str) -> Any:
    """The JSON object in a reply, even if wrapped in a code fence or prose."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object found")
    return json.loads(text[start : end + 1])


@dataclass
class RunContext:
    incident_id: str
    llm: LLMClient
    mcp: Client
    store: EvidenceStore
    run: RunBudget
    max_tool_calls: int
    evidence: list[Evidence] = field(default_factory=list)
    tool_calls: int = 0
    executor: Any = None  # ActionExecutor for approved actions (approval workflow only)
    on_event: EventSink | None = None
    _mcp_tools: list[Any] | None = None

    @property
    def tools_left(self) -> int:
        return self.max_tool_calls - self.tool_calls

    async def mcp_tools(self) -> list[Any]:
        if self._mcp_tools is None:
            self._mcp_tools = list((await self.mcp.list_tools()).tools)
        return self._mcp_tools

    def _next_id(self, prefix: str) -> str:
        n = sum(1 for e in self.evidence if e.evidence_id.rstrip("0123456789") == prefix)
        return f"{prefix}{n + 1}"

    async def call_tool(
        self, name: str, args: dict[str, Any], count: bool = True, prefix: str = "E"
    ) -> Evidence:
        """Run one MCP tool and store its result as the next evidence ID in `prefix`'s
        series. Parallel agents use their own prefix (M, L, T), so the IDs an agent sees
        never depend on how the parallel branches interleave: runs stay reproducible and
        cacheable."""
        if count:
            self.tool_calls += 1  # reserve before awaiting, so parallel agents can't overrun
        obs = self.llm.tracer.start_tool(self.run.run_id, name, args)
        r = await self.mcp.call_tool(name, args)
        text = "".join(getattr(c, "text", "") for c in r.content)[:MAX_RESULT_CHARS]
        # No await between numbering and appending: IDs stay unique under asyncio concurrency.
        ev = Evidence(self._next_id(prefix), name, args, text, bool(r.is_error))
        self.evidence.append(ev)
        self.store.add(self.run.run_id, ev)
        obs.end(output=text, metadata={"evidence_id": ev.evidence_id, "error": ev.is_error})
        if self.on_event is not None:
            self.on_event({"type": "evidence", "run_id": self.run.run_id, "id": ev.evidence_id,
                           "tool": name, "args": args, "error": ev.is_error})  # fmt: skip
        return ev

    async def chat(
        self,
        node: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 2000,
        response_format: dict[str, Any] | None = None,
    ) -> ChatResult:
        """LLM call in a worker thread, so parallel graph branches really run in parallel."""
        return await anyio.to_thread.run_sync(
            lambda: self.llm.chat(
                self.run,
                node,
                messages,
                tools=tools,
                max_tokens=max_tokens,
                response_format=response_format,
            )
        )


async def tool_loop[T](
    ctx: RunContext,
    node: str,
    system: str,
    user: str,
    allowed_tools: set[str],
    max_calls: int,
    parse: Callable[[Any], T],
    final_nudge: str,
    fix_json: str,
    prefix: str = "E",
) -> tuple[T, list[str]]:
    """Returns the parsed answer and the evidence IDs this agent produced."""
    tools = to_openai_tools(await ctx.mcp_tools(), allowed_tools)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    mine: list[str] = []
    retried = False
    for _ in range(MAX_TURNS):
        can_call = len(mine) < max_calls and ctx.tools_left > 0
        res = await ctx.chat(node, messages, tools=tools if can_call else None)
        msg: dict[str, Any] = {"role": "assistant", "content": res.content}
        if res.tool_calls:
            msg["tool_calls"] = res.tool_calls
        messages.append(msg)
        if res.tool_calls:
            for call in res.tool_calls:
                fn = call["function"]
                if fn["name"] not in allowed_tools:
                    content = f"not executed: {fn['name']} is not one of your tools"
                elif len(mine) >= max_calls or ctx.tools_left <= 0:
                    content = "not executed: the tool budget is used up"
                else:
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    ev = await ctx.call_tool(fn["name"], args, prefix=prefix)
                    mine.append(ev.evidence_id)
                    content = wrap(ev)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
            if len(mine) >= max_calls or ctx.tools_left <= 0:
                messages.append({"role": "user", "content": final_nudge})
            continue
        try:
            return parse(extract_json(res.content)), mine
        except (ValueError, ValidationError) as e:
            if retried:
                raise LoopError(f"{node}: unparseable answer: {str(e)[:300]}") from None
            retried = True
            messages.append({"role": "user", "content": fix_json.format(error=str(e)[:300])})
    raise LoopError(f"{node}: no answer after {MAX_TURNS} turns")
