"""Verifier decision rules: when to re-plan, and how critique results are recorded."""

import pytest

from incidentlens.agents.verifier import (
    MAX_REPLANS,
    ClaimCheck,
    Critique,
    critique_issues,
    should_replan,
)

BAD = Critique(
    claims=[ClaimCheck(hypothesis=1, supported="no", problem="not shown")],
    gaps=["check cpu"],
    decision="replan",
)


def test_replans_when_top_claim_unsupported_and_gaps_given() -> None:
    assert should_replan(BAD, replans=0, tools_left=5)


@pytest.mark.parametrize(
    ("critique", "replans", "tools_left"),
    [
        (BAD.model_copy(update={"gaps": []}), 0, 5),  # nothing concrete to check
        (BAD, MAX_REPLANS, 5),  # rounds used up
        (BAD, 0, 0),  # no tool budget left
        (BAD.model_copy(update={"available": False}), 0, 5),  # critic failed: never blocks
        (Critique(claims=[ClaimCheck(hypothesis=1, supported="yes")], gaps=["x"]), 0, 5),
    ],
)
def test_does_not_replan(critique: Critique, replans: int, tools_left: int) -> None:
    assert not should_replan(critique, replans, tools_left)


def test_unsupported_top_claim_replans_even_if_critic_said_accept() -> None:
    c = BAD.model_copy(update={"decision": "accept"})
    assert should_replan(c, replans=0, tools_left=5)


def test_critique_becomes_warnings_on_the_right_hypothesis() -> None:
    c = Critique(
        claims=[
            ClaimCheck(hypothesis=1, supported="yes"),
            ClaimCheck(hypothesis=2, supported="partly", problem="no throughput data"),
            ClaimCheck(hypothesis=3, supported="no"),
        ]
    )
    issues = critique_issues(c)
    assert [(i["code"], i["hypothesis"]) for i in issues] == [
        ("PARTLY_SUPPORTED", 1), ("UNSUPPORTED_CLAIM", 2)
    ]  # fmt: skip
    assert all(i["severity"] == "warning" for i in issues)


def test_partly_supported_does_not_replan_even_if_critic_asks() -> None:
    """Day 15 dev: all re-plans came from 'partly'; they cost the token cap without
    fixing a wrong fault type. Only an unsupported ('no') top claim re-plans now."""
    c = Critique(
        claims=[ClaimCheck(hypothesis=1, supported="partly", problem="no throughput check")],
        gaps=["compare throughput"],
        decision="replan",
    )
    assert not should_replan(c, replans=0, tools_left=5)
