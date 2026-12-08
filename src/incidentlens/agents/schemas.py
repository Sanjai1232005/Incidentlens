"""Structured agent output, following the plan's design (docs/plan/2-design.md).

The agent returns an `AgentAnswer`; the system wraps it into an `RCAReport` for one
incident. Remediation proposals are typed and limited to an allowlist of action kinds:
they are proposals only and run only after human approval (Days 16-18).
"""

from typing import Literal

from pydantic import BaseModel, Field

FaultType = Literal["cpu", "memory", "disk", "delay", "loss", "socket", "code", "unknown"]
ActionKind = Literal["github_issue", "postmortem_draft"]  # the allowlist; nothing else exists


class Hypothesis(BaseModel):
    component: str = Field(description="Root-cause service name, e.g. cartservice")
    fault_type: FaultType
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str] = Field(description="IDs (E1, E2, ...) of supporting tool results")
    counter_evidence_ids: list[str] = []
    reasoning: str


class ActionProposal(BaseModel):
    kind: ActionKind
    title: str = Field(max_length=200)
    body: str = Field(max_length=4000)
    rationale: str = ""


class AgentAnswer(BaseModel):
    hypotheses: list[Hypothesis] = Field(min_length=1, max_length=5)  # ranked, best first
    open_questions: list[str] = []


class RCAReport(BaseModel):
    incident_id: str
    hypotheses: list[Hypothesis] = Field(min_length=1, max_length=5)
    remediation: list[ActionProposal] = []
    open_questions: list[str] = []

    @classmethod
    def from_answer(cls, incident_id: str, answer: AgentAnswer) -> "RCAReport":
        return cls(
            incident_id=incident_id,
            hypotheses=answer.hypotheses,
            open_questions=answer.open_questions,
        )


# --- multi-agent workflow -------------------------------------------------------------

Specialist = Literal["metrics", "logs", "traces"]


class PlanTask(BaseModel):
    specialist: Specialist
    focus: str = Field(max_length=500, description="What this investigator should check")
    suspects: list[str] = Field(default=[], max_length=5)


class Plan(BaseModel):
    tasks: list[PlanTask] = Field(min_length=1, max_length=3)
    rationale: str = ""


class Finding(BaseModel):
    claim: str
    component: str | None = None
    fault_type: FaultType | None = None
    evidence_ids: list[str] = Field(min_length=1)
    severity: Literal["high", "medium", "low"]


class SpecialistReport(BaseModel):
    findings: list[Finding] = Field(default=[], max_length=5)
    notes: str = ""
