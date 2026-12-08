"""Strict JSON schemas for structured outputs."""

from typing import Any

from incidentlens.agents.schemas import AgentAnswer, Plan
from incidentlens.agents.verifier import CritiqueReply
from incidentlens.llm.schema import response_format, strict_schema


def _objects(node: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if node.get("type") == "object":
            found.append(node)
        for v in node.values():
            found += _objects(v)
    elif isinstance(node, list):
        for v in node:
            found += _objects(v)
    return found


def test_every_object_is_strict_and_refs_are_inlined() -> None:
    for model in (AgentAnswer, Plan, CritiqueReply):
        schema = strict_schema(model)
        assert "$ref" not in str(schema) and "$defs" not in schema
        objects = _objects(schema)
        assert objects
        for obj in objects:
            assert obj["additionalProperties"] is False
            assert sorted(obj["required"]) == sorted(obj["properties"])


def test_field_names_survive_and_unsupported_keywords_are_dropped() -> None:
    schema = strict_schema(AgentAnswer)
    hyp = schema["properties"]["hypotheses"]["items"]
    assert set(hyp["properties"]) >= {"component", "fault_type", "confidence", "evidence_ids"}
    assert hyp["properties"]["fault_type"]["enum"][0] == "cpu"
    text = str(schema)
    for kw in ("minItems", "maxItems", "minimum", "maximum", "default", "title"):
        assert kw not in text


def test_critic_schema_excludes_internal_fields() -> None:
    assert "available" not in strict_schema(CritiqueReply)["properties"]
    rf = response_format(Plan)
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
