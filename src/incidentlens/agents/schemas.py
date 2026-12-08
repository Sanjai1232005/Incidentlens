"""Structured agent output. `Hypothesis` follows the plan; Day 11 extends the answer
into the full RCAReport (remediation, verifier result) and persists evidence."""

from typing import Literal

from pydantic import BaseModel, Field

FaultType = Literal["cpu", "memory", "disk", "delay", "loss", "socket", "code", "unknown"]


class Hypothesis(BaseModel):
    component: str = Field(description="Root-cause service name, e.g. cartservice")
    fault_type: FaultType
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str] = Field(description="IDs (E1, E2, ...) of supporting tool results")
    counter_evidence_ids: list[str] = []
    reasoning: str


class AgentAnswer(BaseModel):
    hypotheses: list[Hypothesis] = Field(min_length=1, max_length=5)  # ranked, best first
    open_questions: list[str] = []
