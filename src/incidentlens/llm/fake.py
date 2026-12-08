"""A scripted stand-in for OpenRouter, for tests and CI ($0).

It plugs into LLMClient as a Transport, so budget checks, caching, the ledger and the
agent loop all run for real; only the model's replies are scripted.
"""

import json
from collections.abc import Callable
from typing import Any

Reply = dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]]


def tool_call(name: str, args: dict[str, Any], call_id: str | None = None) -> dict[str, Any]:
    """An assistant message asking for one tool call."""
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": call_id or f"call_{name}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
        ],
    }


def answer(content: str | dict[str, Any]) -> dict[str, Any]:
    """An assistant message with a final text (or JSON) answer."""
    text = content if isinstance(content, str) else json.dumps(content)
    return {"role": "assistant", "content": text}


class FakeTransport:
    def __init__(self, replies: list[Reply], cost_per_call: float = 0.001) -> None:
        self._replies = list(replies)
        self.payloads: list[dict[str, Any]] = []
        self.cost_per_call = cost_per_call

    def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.payloads.append(payload)
        if not self._replies:
            raise AssertionError("FakeTransport: no scripted reply left")
        reply = self._replies.pop(0)
        message = reply(payload) if callable(reply) else reply
        prompt = len(json.dumps(payload["messages"])) // 4
        completion = len(json.dumps(message)) // 4
        return {
            "choices": [{"message": message, "finish_reason": "stop"}],
            "usage": {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "cost": self.cost_per_call,
            },
        }

    @property
    def calls(self) -> int:
        return len(self.payloads)
