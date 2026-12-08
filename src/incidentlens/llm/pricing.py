"""Model prices, read live from OpenRouter's public model list (no key, no cost).

Used only for the budget guard's worst-case estimate before a call. The cost actually
recorded is the one OpenRouter reports for each call.
"""

from dataclasses import dataclass
from functools import lru_cache

import httpx

# Fallback if the model list can't be fetched: Claude Haiku 5.5 on 2026-12-08.
FALLBACK = {"anthropic/claude-haiku-5.5": (0.10e-6, 0.50e-6)}


@dataclass(frozen=True)
class Price:
    model: str
    input_per_token: float
    output_per_token: float

    def cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        return prompt_tokens * self.input_per_token + completion_tokens * self.output_per_token


@lru_cache
def get_price(model: str, base_url: str = "https://openrouter.ai/api/v1") -> Price:
    try:
        data = httpx.get(f"{base_url}/models", timeout=15).json()["data"]
        p = next(m["pricing"] for m in data if m["id"] == model)
        return Price(model, float(p["prompt"]), float(p["completion"]))
    except (httpx.HTTPError, KeyError, StopIteration, ValueError):
        if model in FALLBACK:
            return Price(model, *FALLBACK[model])
        raise LookupError(f"no price known for {model}") from None
