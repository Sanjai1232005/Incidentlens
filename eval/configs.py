"""The configurations compared (docs/plan/3-evaluation-and-safety.md).

  C0  statistical baseline (BARO-style RobustScorer), no LLM
  C1  single ReAct agent with every tool (the control)
  C2  multi-agent workflow + verifier (code checks + LLM critique + re-plan)

Every config turns its output into the same Prediction, so all are scored identically.
C3 (C2 + statistical ranker as an MCP tool) and C4 (+ memory) come later.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from mcp import Client

from eval.metrics import Prediction
from incidentlens.agents.multi_agent import MultiAgent, prompts_hash
from incidentlens.agents.prompts import SINGLE_AGENT_SYSTEM, prompt_hash
from incidentlens.agents.single_agent import AgentResult, SingleAgent
from incidentlens.config import get_settings
from incidentlens.evidence.store import EvidenceStore
from incidentlens.llm.client import LLMClient
from incidentlens.telemetry.baseline import rank_root_causes_baseline
from incidentlens.telemetry.incident import Incident

Runner = Callable[[str], Awaitable[Prediction]]


@dataclass(frozen=True)
class ConfigInfo:
    name: str
    description: str
    uses_llm: bool
    prompt_hash: str


def describe(name: str) -> ConfigInfo:
    s = get_settings()
    if name == "C0":
        return ConfigInfo("C0", "BARO-style statistical ranking, no LLM", False, "none")
    if name == "C1":
        system = SINGLE_AGENT_SYSTEM.format(max_tool_calls=s.run_max_tool_calls)
        return ConfigInfo("C1", "single agent, all tools", True, prompt_hash(system))
    if name == "C2":
        return ConfigInfo("C2", "multi-agent + verifier", True, prompts_hash())
    raise ValueError(f"unknown config {name}")


def from_agent(result: AgentResult) -> Prediction:
    report, verdict = result.report, result.verdict
    ranked = (
        [{"service": h.component, "fault_type": h.fault_type, "confidence": h.confidence}
         for h in report.hypotheses]
        if report else []
    )  # fmt: skip
    known = {e.evidence_id for e in result.evidence}
    cited = [c for h in report.hypotheses for c in h.evidence_ids] if report else []
    critique = result.extra.get("critique") or {}
    top = next((c for c in critique.get("claims", []) if c.get("hypothesis") == 1), None)
    return Prediction(
        incident_id=result.incident_id,
        ranked=ranked,
        run_id=result.run_id,
        stop_reason=result.stop_reason,
        report_valid=bool(verdict and verdict.valid),
        citations_total=len(cited),
        citations_ok=sum(c in known for c in cited),
        unknown_service_mentions=sum(
            i.code == "UNKNOWN_SERVICE_MENTION" for i in (verdict.issues if verdict else [])
        ),
        support_top=top.get("supported") if top else None,
        replans=int(result.extra.get("replans") or 0),
        cost_usd=result.cost_usd,
        tokens=result.tokens,
        llm_calls=result.llm_calls,
        tool_calls=result.tool_calls,
        cache_hits=result.cache_hits,
        truncated=result.truncated,
        latency_s=result.latency_s,
        error=result.error,
    )


def make_runner(
    name: str, llm: LLMClient | None, mcp: Client | None, store: EvidenceStore | None
) -> Runner:
    if name == "C0":

        async def c0(incident_id: str) -> Prediction:
            import time

            t0 = time.perf_counter()
            out: dict[str, Any] = rank_root_causes_baseline(Incident.load(incident_id))
            ranked = [
                {"service": r["service"], "fault_type": r["fault_guess"], "confidence": None}
                for r in out["ranking"]
            ]
            return Prediction(incident_id, ranked, latency_s=round(time.perf_counter() - t0, 2))

        return c0
    assert llm is not None and mcp is not None and store is not None
    if name == "C1":
        agent: SingleAgent | MultiAgent = SingleAgent(llm, mcp, store)
    elif name == "C2":
        agent = MultiAgent(llm, mcp, store)
    else:
        raise ValueError(f"unknown config {name}")

    async def run(incident_id: str) -> Prediction:
        return from_agent(await agent.run(incident_id))

    return run
