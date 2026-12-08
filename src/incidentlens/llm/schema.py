"""Turn a Pydantic model into a strict JSON schema for structured outputs.

OpenRouter passes `response_format: {"type": "json_schema", ...}` to models that support
structured outputs (Haiku 5.5 does), so the reply is valid JSON of the right shape. Strict
schemas accept only a subset of JSON Schema, so this:
- inlines $ref/$defs,
- makes every property required and forbids extra properties,
- drops keywords strict mode rejects (lengths, ranges, defaults, titles).
Pydantic still validates the reply afterwards, so no constraint is lost.
"""

from typing import Any

from pydantic import BaseModel

KEEP = {"type", "properties", "required", "items", "enum", "anyOf", "description",
        "additionalProperties", "const"}  # fmt: skip


def _clean(node: Any, defs: dict[str, Any]) -> Any:
    if isinstance(node, list):
        return [_clean(x, defs) for x in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        return _clean(defs[node["$ref"].split("/")[-1]], defs)
    out = {
        k: ({name: _clean(sub, defs) for name, sub in v.items()} if k == "properties"
            else _clean(v, defs))
        for k, v in node.items()
        if k in KEEP
    }  # fmt: skip
    if out.get("type") == "object" and "properties" in out:
        out["required"] = list(out["properties"])
        out["additionalProperties"] = False
    return out


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    raw = model.model_json_schema()
    return _clean(raw, raw.get("$defs", {}))  # type: ignore[no-any-return]


def response_format(model: type[BaseModel]) -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {"name": model.__name__, "strict": True, "schema": strict_schema(model)},
    }
