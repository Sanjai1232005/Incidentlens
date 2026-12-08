"""Citation validator: the code half of the verifier (the LLM critique comes on Day 13).

Checks an RCAReport against the run's evidence store. Errors make the report invalid;
warnings are recorded but do not reject it.

The incident's facts (its services and "now") are read from the run's own
get_incident_context evidence, i.e. from what the agent was shown through MCP.
"""

import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from incidentlens.agents.schemas import RCAReport
from incidentlens.evidence.store import Evidence

Severity = Literal["error", "warning"]

_TS = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?\b"
)
_SERVICE_WORD = re.compile(r"\b[a-z][a-z-]*service\b")


@dataclass(frozen=True)
class Issue:
    code: str
    severity: Severity
    detail: str
    hypothesis: int | None = None  # index in report.hypotheses, None for report-level


@dataclass
class Verdict:
    valid: bool
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    def to_dict(self) -> dict[str, Any]:
        return {"valid": self.valid, "issues": [asdict(i) for i in self.issues]}

    def feedback(self) -> str:
        """The errors in words, for asking the agent to fix its report."""
        return "; ".join(
            f"hypothesis {i.hypothesis + 1 if i.hypothesis is not None else '-'}: {i.detail}"
            for i in self.errors
        )


@dataclass(frozen=True)
class IncidentFacts:
    services: frozenset[str]
    now: datetime


def facts_from_evidence(evidence: list[Evidence]) -> IncidentFacts | None:
    ctx = next((e for e in evidence if e.tool == "get_incident_context" and not e.is_error), None)
    if ctx is None:
        return None
    data = ctx.data
    try:
        return IncidentFacts(frozenset(data["services"]), datetime.fromisoformat(data["now"]))
    except (KeyError, TypeError, ValueError):
        return None


def _parse_ts(text: str) -> datetime | None:
    try:
        ts = datetime.fromisoformat(text.replace(" ", "T").replace("Z", "+00:00"))
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def validate_report(report: RCAReport, evidence: list[Evidence]) -> Verdict:
    issues: list[Issue] = []
    by_id = {e.evidence_id: e for e in evidence}
    facts = facts_from_evidence(evidence)
    if facts is None:
        issues.append(
            Issue("NO_CONTEXT", "warning", "no incident context evidence; services and "
                  "timestamps not checked")
        )  # fmt: skip

    def add(code: str, severity: Severity, detail: str, h: int) -> None:
        issues.append(Issue(code, severity, detail, h))

    seen: set[tuple[str, str]] = set()
    for i, h in enumerate(report.hypotheses):
        cited = list(dict.fromkeys([*h.evidence_ids, *h.counter_evidence_ids]))
        if not h.evidence_ids:
            add("NO_EVIDENCE", "error", f"{h.component}/{h.fault_type} cites no evidence", i)
        for eid in cited:
            if eid not in by_id:
                add("UNKNOWN_EVIDENCE", "error", f"cites {eid}, which does not exist", i)
            elif by_id[eid].is_error:
                add("CITES_FAILED_TOOL", "error", f"cites {eid}, a failed tool call", i)
        support = [by_id[e] for e in h.evidence_ids if e in by_id and not by_id[e].is_error]
        if h.evidence_ids and not any(
            e.is_telemetry and e.tool != "get_incident_context" for e in support
        ):
            add(
                "NO_TELEMETRY_EVIDENCE", "error",
                "supporting evidence must include at least one telemetry result about this "
                "incident (knowledge documents and the alert alone are not enough)", i,
            )  # fmt: skip
        if support and not any(h.component in e.result for e in support):
            add(
                "UNRELATED_EVIDENCE", "warning",
                f"none of the cited evidence mentions {h.component}", i,
            )  # fmt: skip
        if facts is not None:
            if h.component not in facts.services:
                add("UNKNOWN_SERVICE", "error", f"{h.component!r} is not a service here", i)
            for word in sorted(set(_SERVICE_WORD.findall(h.reasoning))):
                if word not in facts.services:
                    add("UNKNOWN_SERVICE_MENTION", "warning", f"reasoning mentions {word!r}", i)
            for m in _TS.finditer(h.reasoning):
                ts = _parse_ts(m.group(0))
                if ts is not None and ts > facts.now:
                    add(
                        "FUTURE_TIMESTAMP", "error",
                        f"{m.group(0)} is after the incident's now ({facts.now.isoformat()})", i,
                    )  # fmt: skip
        key = (h.component, h.fault_type)
        if key in seen:
            add("DUPLICATE_HYPOTHESIS", "warning", f"{key[0]}/{key[1]} listed twice", i)
        seen.add(key)
        if i and h.confidence > report.hypotheses[i - 1].confidence:
            add("CONFIDENCE_ORDER", "warning", "ranked above a more confident hypothesis", i)
    return Verdict(valid=not any(x.severity == "error" for x in issues), issues=issues)
