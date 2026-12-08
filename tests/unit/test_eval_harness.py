"""Evaluation harness: scoring, conversion from agent results, and the safety guards."""

import argparse
from typing import Any

import pytest

from eval.configs import from_agent
from eval.metrics import Prediction, distinct_services, score_one, summarize
from eval.run_eval import render_markdown, run, select_incidents
from incidentlens.agents.schemas import Hypothesis, RCAReport
from incidentlens.agents.single_agent import AgentResult
from incidentlens.evidence.store import Evidence
from incidentlens.evidence.validator import Issue, Verdict

TRUTH = {"root_cause_service": "cartservice", "fault": "mem", "split": "dev"}


def pred(*services_faults: tuple[str, str], **kw: Any) -> Prediction:
    ranked = [{"service": s, "fault_type": f, "confidence": None} for s, f in services_faults]
    return Prediction("inc-1", ranked, **kw)


def test_accuracy_metrics() -> None:
    first = score_one(pred(("cartservice", "memory")), TRUTH)
    assert (first["ac@1"], first["ac@3"], first["avg@5"]) == (1.0, 1.0, 1.0)
    assert first["fault@1"] == 1.0 and first["joint@1"] == 1.0  # "mem" label -> "memory"

    third = score_one(pred(("a", "cpu"), ("a", "disk"), ("b", "cpu"), ("cartservice", "x")), TRUTH)
    assert third["rank"] == 3  # duplicates of "a" count once
    assert (third["ac@1"], third["ac@3"], third["avg@5"]) == (0.0, 1.0, 0.6)

    right_fault_wrong_service = score_one(pred(("a", "memory")), TRUTH)
    assert right_fault_wrong_service["fault@1"] == 1.0
    assert right_fault_wrong_service["joint@1"] == 0.0

    empty = score_one(pred(), TRUTH)
    assert empty["rank"] is None and empty["ac@3"] == 0.0 and empty["fault@1"] == 0.0


def test_distinct_services_keeps_order() -> None:
    ranked = [{"service": s} for s in ["b", "a", "b", "c"]]
    assert distinct_services(ranked) == ["b", "a", "c"]


def test_summary_statistics() -> None:
    rows = [
        score_one(pred(("cartservice", "memory"), cost_usd=0.01, report_valid=True,
                       citations_total=2, citations_ok=2, support_top="yes", latency_s=10), TRUTH),
        score_one(pred(("x", "cpu"), cost_usd=0.03, report_valid=False, citations_total=2,
                       citations_ok=1, stop_reason="invalid_report", latency_s=30), TRUTH),
    ]  # fmt: skip
    s = summarize(rows)
    assert s["ac@1"] == 0.5 and s["completed"] == 0.5 and s["report_valid"] == 0.5
    assert s["citation_ok_rate"] == 0.75
    assert s["cost_usd"] == pytest.approx(0.04) and s["cost_per_correct"] == pytest.approx(0.04)
    assert s["support_top"] == {"yes": 1, "partly": 0, "no": 0}
    assert s["latency_p50_s"] in (10.0, 30.0)


def test_from_agent_result() -> None:
    report = RCAReport(
        incident_id="inc-1",
        hypotheses=[
            Hypothesis(component="cartservice", fault_type="memory", confidence=0.7,
                       evidence_ids=["E2", "E9"], reasoning="r"),
            Hypothesis(component="redis", fault_type="disk", confidence=0.2,
                       evidence_ids=["E2"], reasoning="r"),
        ],
    )  # fmt: skip
    verdict = Verdict(
        valid=False,
        issues=[Issue("UNKNOWN_EVIDENCE", "error", "E9"),
                Issue("UNKNOWN_SERVICE_MENTION", "warning", "x", 0)],
    )  # fmt: skip
    r = AgentResult("inc-1", "run-1", "m", "h", report=report, verdict=verdict,
                    stop_reason="invalid_report", cost_usd=0.02)  # fmt: skip
    r.evidence = [Evidence("E1", "t", {}, "{}", False), Evidence("E2", "t", {}, "{}", False)]
    r.extra = {"critique": {"claims": [{"hypothesis": 1, "supported": "partly"}]}, "replans": 1}
    p = from_agent(r)
    assert [x["service"] for x in p.ranked] == ["cartservice", "redis"]
    assert (p.citations_total, p.citations_ok) == (3, 2)
    assert p.report_valid is False and p.unknown_service_mentions == 1
    assert p.support_top == "partly" and p.replans == 1 and p.cost_usd == 0.02


def _args(**kw: Any) -> argparse.Namespace:
    base = {"config": "C0", "split": "dev", "limit": 0, "incidents": None, "live": False,
            "cache_only": False, "final": False, "max_cost": 0.5, "label": ""}  # fmt: skip
    return argparse.Namespace(**(base | kw))


@pytest.mark.anyio
async def test_test_split_needs_final() -> None:
    with pytest.raises(SystemExit, match="--final"):
        await run(_args(split="test"))


@pytest.mark.anyio
async def test_llm_configs_need_live_or_cache_only() -> None:
    with pytest.raises(SystemExit, match="--live"):
        await run(_args(config="C1"))


def test_unprepared_split_is_refused() -> None:
    # test-split telemetry is deliberately not downloaded while tuning
    with pytest.raises(SystemExit, match="not prepared"):
        select_incidents("test", 0, None)


def test_incidents_outside_the_split_are_refused() -> None:
    with pytest.raises(SystemExit, match="not in the dev split"):
        select_incidents("dev", 0, ["inc-00000000"])


def test_markdown_report_renders() -> None:
    rows = [score_one(pred(("cartservice", "memory")), TRUTH)]
    meta = {"config": "C0", "split": "dev", "description": "d", "started": "now", "git_sha": "abc",
            "git_dirty": False, "prompt_hash": "none", "model": "none",
            "reasoning_effort": "none", "dataset_hash": "x", "mode": "no-llm",
            "stopped_early": None}  # fmt: skip
    md = render_markdown({"meta": meta, "summary": summarize(rows), "rows": rows})
    assert "| inc-1 | cartservice / memory | cartservice / memory | 1 | yes |" in md
