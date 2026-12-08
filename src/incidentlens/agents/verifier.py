"""The verifier: code checks first, then a short LLM critique of evidence support.

1. Code (evidence/validator.py): do the citations exist, are they telemetry, do services
   and timestamps make sense? Failures go back to the synthesizer (one repair).
2. LLM critique: given each hypothesis and the full text of the evidence it cites, does
   the evidence actually show what is claimed? This catches claims that cite real
   evidence which says something else, which code cannot check.

The decision to re-plan is made in code, from the critique: only when the top hypothesis
is rated unsupported, the critique names concrete gaps, and rounds and tool budget
remain. A critic that fails never blocks a run: its result is recorded as
unavailable and the report stands on the code checks.
"""

import json
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from incidentlens.agents import prompts as P
from incidentlens.agents.runtime import RunContext, extract_json
from incidentlens.agents.schemas import RCAReport
from incidentlens.llm.schema import response_format

MAX_REPLANS = 2
EVIDENCE_CHARS = 3000  # per cited evidence item shown to the critic


class ClaimCheck(BaseModel):
    hypothesis: int = Field(ge=1)
    supported: Literal["yes", "partly", "no"]
    problem: str = ""


class CritiqueReply(BaseModel):
    """What the critic returns (also its structured-output schema)."""

    claims: list[ClaimCheck] = []
    gaps: list[str] = Field(default=[], max_length=3)
    decision: Literal["accept", "replan"] = "accept"
    summary: str = ""


class Critique(CritiqueReply):
    available: bool = True  # False when the critic's reply could not be used


def critic_input(report: RCAReport, ctx: RunContext) -> str:
    by_id = {e.evidence_id: e for e in ctx.evidence}
    cited: list[str] = []
    for h in report.hypotheses:
        for eid in [*h.evidence_ids, *h.counter_evidence_ids]:
            if eid in by_id and eid not in cited:
                cited.append(eid)
    hyps = [
        {
            "hypothesis": i + 1,
            "component": h.component,
            "fault_type": h.fault_type,
            "confidence": h.confidence,
            "reasoning": h.reasoning,
            "evidence_ids": h.evidence_ids,
            "counter_evidence_ids": h.counter_evidence_ids,
        }
        for i, h in enumerate(report.hypotheses)
    ]
    evidence = "\n\n".join(
        f'<tool_result evidence_id="{eid}" tool="{by_id[eid].tool}">\n'
        f"{by_id[eid].result[:EVIDENCE_CHARS]}\n</tool_result>"
        for eid in cited
    )
    return f"Hypotheses:\n{json.dumps(hyps, indent=1)}\n\nCited evidence:\n{evidence}"


async def critique(ctx: RunContext, report: RCAReport) -> Critique:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": P.CRITIC_SYSTEM.format(safety=P.SAFETY)},
        {"role": "user", "content": critic_input(report, ctx)},
    ]
    for attempt in range(2):
        res = await ctx.chat(
            "verifier", messages, max_tokens=2500, response_format=response_format(CritiqueReply)
        )
        try:
            reply = CritiqueReply.model_validate(extract_json(res.content))
            return Critique(**reply.model_dump(), available=True)
        except (ValueError, ValidationError) as e:
            if attempt:
                break
            messages += [
                {"role": "assistant", "content": res.content},
                {"role": "user", "content": P.FIX_JSON.format(error=str(e)[:300])},
            ]
    return Critique(summary="critique unavailable (unparseable)", available=False)


def top_supported(c: Critique) -> str | None:
    return next((x.supported for x in c.claims if x.hypothesis == 1), None)


def should_replan(c: Critique, replans: int, tools_left: int) -> bool:
    """Re-plan only when the top hypothesis is rated unsupported ("no"). On the Day 15 dev
    run, every re-plan came from "partly" ratings; they never changed a wrong fault type,
    and they caused all three token-cap failures. "Partly" is now accepted and recorded
    as a warning."""
    unsupported = top_supported(c) == "no"
    return c.available and unsupported and bool(c.gaps) and replans < MAX_REPLANS and tools_left > 0


def critique_issues(c: Critique) -> list[dict[str, Any]]:
    """Unsupported claims as verdict warnings (the code checks already passed)."""
    return [
        {
            "code": "UNSUPPORTED_CLAIM" if x.supported == "no" else "PARTLY_SUPPORTED",
            "severity": "warning",
            "detail": x.problem or f"evidence {x.supported} supports the claim",
            "hypothesis": x.hypothesis - 1,
        }
        for x in c.claims
        if x.supported != "yes"
    ]
