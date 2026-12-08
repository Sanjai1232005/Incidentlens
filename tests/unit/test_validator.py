"""Citation validator: every rule, on a hand-built evidence list."""

import json
from typing import Any

import pytest

from incidentlens.agents.schemas import Hypothesis, RCAReport
from incidentlens.evidence.store import Evidence, MemoryEvidenceStore, RunInfo
from incidentlens.evidence.validator import facts_from_evidence, validate_report

NOW = "2024-01-01T12:05:00+00:00"
CONTEXT = {"tool": "get_incident_context", "services": ["cartservice", "paymentservice",
           "frontend"], "now": NOW}  # fmt: skip

EVIDENCE = [
    Evidence("E1", "get_incident_context", {}, json.dumps(CONTEXT), False),
    Evidence(
        "E2", "scan_metric_anomalies", {}, '{"anomalies":[{"service":"paymentservice"}]}', False
    ),
    Evidence("E3", "search_knowledge", {}, '{"results":[{"text":"cpu runbook"}]}', False),
    Evidence("E4", "query_telemetry_sql", {}, '{"error":"rejected"}', True),
    Evidence("E5", "analyze_traces", {}, '{"degraded_edges":[{"callee":"cartservice"}]}', False),
]  # fmt: skip


def hyp(**kw: Any) -> Hypothesis:
    base: dict[str, Any] = {
        "component": "paymentservice", "fault_type": "cpu", "confidence": 0.8,
        "evidence_ids": ["E2"], "reasoning": "paymentservice cpu rose 10x",
    }  # fmt: skip
    base.update(kw)
    return Hypothesis(**base)


def codes(*hyps: Hypothesis, evidence: list[Evidence] = EVIDENCE) -> set[str]:
    verdict = validate_report(RCAReport(incident_id="inc-1", hypotheses=list(hyps)), evidence)
    return {i.code for i in verdict.issues}


def test_valid_report_passes_cleanly() -> None:
    v = validate_report(RCAReport(incident_id="inc-1", hypotheses=[hyp()]), EVIDENCE)
    assert v.valid and v.issues == []


@pytest.mark.parametrize(
    ("h", "code"),
    [
        (hyp(evidence_ids=["E9"]), "UNKNOWN_EVIDENCE"),
        (hyp(evidence_ids=["E2"], counter_evidence_ids=["E7"]), "UNKNOWN_EVIDENCE"),
        (hyp(evidence_ids=[]), "NO_EVIDENCE"),
        (hyp(evidence_ids=["E2", "E4"]), "CITES_FAILED_TOOL"),
        (hyp(evidence_ids=["E3"]), "NO_TELEMETRY_EVIDENCE"),  # knowledge only
        (hyp(evidence_ids=["E1"]), "NO_TELEMETRY_EVIDENCE"),  # alert only
        (hyp(component="paymentsvc"), "UNKNOWN_SERVICE"),
        (hyp(reasoning="cpu jumped at 2024-01-01T12:09:00Z"), "FUTURE_TIMESTAMP"),
        (hyp(reasoning="cpu jumped at 2024-01-01 12:30"), "FUTURE_TIMESTAMP"),
    ],
)
def test_errors_reject_the_report(h: Hypothesis, code: str) -> None:
    v = validate_report(RCAReport(incident_id="inc-1", hypotheses=[h]), EVIDENCE)
    assert not v.valid
    assert code in {i.code for i in v.errors}
    assert v.feedback()  # explains the problem to the agent


def test_past_timestamps_are_fine() -> None:
    assert codes(hyp(reasoning="cpu jumped at 2024-01-01T12:01:30+00:00")) == set()


@pytest.mark.parametrize(
    ("hyps", "code"),
    [
        ((hyp(evidence_ids=["E5"]),), "UNRELATED_EVIDENCE"),  # edge data is about cartservice
        ((hyp(reasoning="the shippingservice and paymentservice"),), "UNKNOWN_SERVICE_MENTION"),
        ((hyp(), hyp(confidence=0.5)), "DUPLICATE_HYPOTHESIS"),
        ((hyp(confidence=0.3), hyp(component="cartservice", confidence=0.6, evidence_ids=["E5"],
                                   reasoning="cartservice edges")), "CONFIDENCE_ORDER"),
    ],
)  # fmt: skip
def test_warnings_do_not_reject(hyps: tuple[Hypothesis, ...], code: str) -> None:
    v = validate_report(RCAReport(incident_id="inc-1", hypotheses=list(hyps)), EVIDENCE)
    assert v.valid and code in {i.code for i in v.issues}


def test_errors_are_located_per_hypothesis() -> None:
    v = validate_report(
        RCAReport(incident_id="inc-1", hypotheses=[hyp(), hyp(component="x", fault_type="loss")]),
        EVIDENCE,
    )
    assert [i.hypothesis for i in v.errors] == [1]
    assert "hypothesis 2" in v.feedback()


def test_without_context_service_and_time_checks_are_skipped() -> None:
    no_ctx = [e for e in EVIDENCE if e.evidence_id != "E1"]
    assert facts_from_evidence(no_ctx) is None
    v = validate_report(RCAReport(incident_id="inc-1", hypotheses=[hyp(component="x")]), no_ctx)
    assert {i.code for i in v.issues} == {"NO_CONTEXT", "UNRELATED_EVIDENCE"}
    assert v.valid  # NO_CONTEXT is a warning; nothing else can be checked


def test_memory_store_rejects_duplicates() -> None:
    s = MemoryEvidenceStore()
    s.start(RunInfo("r", "inc-1", "a", "m", "h"))
    s.add("r", EVIDENCE[0])
    with pytest.raises(ValueError, match="duplicate"):
        s.add("r", EVIDENCE[0])
    with pytest.raises(ValueError, match="already exists"):
        s.start(RunInfo("r", "inc-1", "a", "m", "h"))


def test_evidence_data_parses_json_or_wraps_text() -> None:
    assert EVIDENCE[1].data["anomalies"][0]["service"] == "paymentservice"
    assert Evidence("E9", "t", {}, "plain words", False).data == {"text": "plain words"}
    assert EVIDENCE[1].is_telemetry and not EVIDENCE[2].is_telemetry
