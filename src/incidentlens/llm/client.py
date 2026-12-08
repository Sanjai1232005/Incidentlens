"""The only way any code in IncidentLens talks to an LLM.

Every call goes through the same steps:

1. Run cap: refuse if this run would exceed its token budget.
2. Disk cache: an identical request returns the stored response for $0.
3. Global budget: refuse if total recorded spend + this call's worst case > budget.
4. Real credit: once per client, refuse if OpenRouter reports too little credit left.
5. Call OpenRouter (OpenAI-compatible API), with retries for transient errors.
6. Record the call (tokens, cost OpenRouter reports, latency, cache hit) in llm_calls
   and as a Langfuse generation.

Agents never import an LLM SDK; they get an LLMClient.
"""

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from incidentlens.config import Settings, get_settings
from incidentlens.llm.cache import DiskCache, request_hash
from incidentlens.llm.ledger import CallRecord, Ledger, PostgresLedger
from incidentlens.llm.pricing import Price, get_price
from incidentlens.llm.tracing import Tracer

RETRY_STATUS = {408, 429, 500, 502, 503, 504}
CHARS_PER_TOKEN = 3.0  # deliberately pessimistic estimate for the pre-call budget check
MAX_OUTPUT_RETRY = 8000  # a truncated call is retried with doubled room up to this


class LLMError(RuntimeError):
    pass


class BudgetExceededError(LLMError):
    pass


class RunBudgetExceededError(BudgetExceededError):
    pass


@dataclass
class RunBudget:
    run_id: str
    max_tokens: int
    tokens_used: int = 0
    cost_usd: float = 0.0
    calls: int = 0
    cache_hits: int = 0
    truncated: int = 0  # calls cut off at the output limit (empty or half-written answer)


@dataclass(frozen=True)
class ChatResult:
    message: dict[str, Any]
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    cache_hit: bool
    latency_ms: int
    finish_reason: str | None = None

    @property
    def tool_calls(self) -> list[dict[str, Any]]:
        return list(self.message.get("tool_calls") or [])

    @property
    def content(self) -> str:
        return str(self.message.get("content") or "")


class Transport(Protocol):
    def complete(self, payload: dict[str, Any]) -> dict[str, Any]: ...


@dataclass
class OpenRouterTransport:
    api_key: str
    base_url: str = "https://openrouter.ai/api/v1"
    timeout_s: float = 120.0
    attempts: int = 3
    sleep: Callable[[float], None] = field(default=time.sleep, repr=False)

    def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.api_key:
            raise LLMError("OPENROUTER_API_KEY is not set")
        headers = {"Authorization": f"Bearer {self.api_key}", "X-Title": "IncidentLens"}
        last = ""
        for attempt in range(self.attempts):
            try:
                r = httpx.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=self.timeout_s,
                )
            except httpx.TransportError as e:
                last = f"{type(e).__name__}"
            else:
                if r.status_code == 200:
                    data: dict[str, Any] = r.json()
                    if data.get("choices"):
                        return data
                    last = f"no choices: {str(data.get('error'))[:200]}"
                elif r.status_code not in RETRY_STATUS:
                    raise LLMError(f"OpenRouter HTTP {r.status_code}: {r.text[:300]}")
                else:
                    last = f"HTTP {r.status_code}"
            if attempt + 1 < self.attempts:
                self.sleep(2.0 * 2**attempt)
        raise LLMError(f"OpenRouter failed after {self.attempts} attempts: {last}")

    def credit_remaining(self) -> float:
        r = httpx.get(
            f"{self.base_url}/credits",
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=15,
        )
        r.raise_for_status()
        d = r.json()["data"]
        return float(d["total_credits"]) - float(d["total_usage"])


class CacheOnlyTransport:
    """Never calls a model: every request must already be in the disk cache. Used for $0
    replays (CI smoke tests). A miss raises instead of spending money."""

    def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise LLMError("cache-only mode: this request has no cached response")


def estimate_tokens(payload: dict[str, Any]) -> int:
    return int(len(json.dumps(payload, ensure_ascii=False)) / CHARS_PER_TOKEN) + 1


class LLMClient:
    def __init__(
        self,
        transport: Transport,
        ledger: Ledger,
        cache: DiskCache,
        tracer: Tracer,
        price: Price,
        budget_usd: float,
        min_credit_usd: float = 0.0,
        credit_check: Callable[[], float] | None = None,
        reasoning_effort: str | None = None,
    ) -> None:
        self.transport = transport
        self.ledger = ledger
        self.cache = cache
        self.tracer = tracer
        self.price = price
        self.model = price.model
        self.budget_usd = budget_usd
        self.min_credit_usd = min_credit_usd
        self._credit_check = credit_check
        self._credit_checked = False
        self._run_lock = threading.Lock()
        self.reasoning_effort = reasoning_effort

    def _check_global(self, worst_case: float) -> None:
        spent = self.ledger.spent_usd()
        if spent + worst_case > self.budget_usd:
            raise BudgetExceededError(
                f"budget: spent ${spent:.4f} + up to ${worst_case:.4f} > ${self.budget_usd:.2f}"
            )
        if self._credit_check is not None and not self._credit_checked:
            remaining = self._credit_check()
            if remaining < self.min_credit_usd:
                raise BudgetExceededError(f"OpenRouter credit left ${remaining:.2f} is too low")
            self._credit_checked = True

    def chat(
        self,
        run: RunBudget,
        node: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        max_tokens: int = 2000,
        response_format: dict[str, Any] | None = None,
    ) -> ChatResult:
        # Snapshot the conversation: callers keep appending to their list, and the payload,
        # the cache key and the trace must show exactly what was sent in this call.
        messages = [dict(m) for m in messages]
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0,
        }
        if self.reasoning_effort:
            payload["reasoning"] = {"effort": self.reasoning_effort}
        if response_format:  # structured output: the reply must match this JSON schema
            payload["response_format"] = response_format
        if tools:
            payload["tools"] = tools
            if tool_choice:
                payload["tool_choice"] = tool_choice
        key = request_hash(payload)
        est_prompt = estimate_tokens(payload)
        if run.tokens_used + est_prompt + max_tokens > run.max_tokens:
            raise RunBudgetExceededError(
                f"run {run.run_id}: {run.tokens_used} tokens used, next call needs up to "
                f"{est_prompt + max_tokens}, cap {run.max_tokens}"
            )

        obs = self.tracer.start_generation(run.run_id, node, self.model, messages)
        t0 = time.perf_counter()
        response = self.cache.get(key)
        cache_hit = response is not None
        if response is None:
            try:
                self._check_global(self.price.cost(est_prompt, max_tokens))
                response = self.transport.complete({**payload, "usage": {"include": True}})
            except LLMError as e:
                obs.end(level="ERROR", status_message=str(e)[:300])
                raise
        latency_ms = int((time.perf_counter() - t0) * 1000)

        usage = response.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens", 0))
        completion_tokens = int(usage.get("completion_tokens", 0))
        cached_prompt = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0))
        reasoning = int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
        reported = usage.get("cost")
        cost = 0.0 if cache_hit else (
            float(reported) if reported is not None
            else self.price.cost(prompt_tokens, completion_tokens)
        )  # fmt: skip
        self.ledger.record(
            CallRecord(
                run_id=run.run_id,
                node=node,
                model=self.model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cached_prompt_tokens=cached_prompt,
                cost_usd=cost,
                latency_ms=latency_ms,
                cache_hit=cache_hit,
                request_hash=key,
                reasoning_tokens=reasoning,
                finish_reason=response["choices"][0].get("finish_reason"),
            )
        )
        if not cache_hit:
            self.cache.put(key, response)

        choice = response["choices"][0]
        message: dict[str, Any] = choice["message"]
        with self._run_lock:  # parallel agents share one RunBudget
            run.tokens_used += prompt_tokens + completion_tokens
            run.cost_usd += cost
            run.calls += 1
            run.cache_hits += int(cache_hit)
        obs.end(
            output=message,
            usage_details={"input": prompt_tokens, "output": completion_tokens},
            cost_details={"total": cost},
            metadata={
                "cache_hit": cache_hit,
                "latency_ms": latency_ms,
                "request_hash": key[:16],
                "finish_reason": choice.get("finish_reason"),
                "reasoning_tokens": reasoning,
            },
        )
        # Cut off at the output limit (reasoning can use most of it): an empty or half-written
        # answer is useless, so it counts as truncated. Tool-call replies are complete.
        truncated = choice.get("finish_reason") == "length" and not message.get("tool_calls")
        if truncated:
            with self._run_lock:
                run.truncated += 1
            if max_tokens < MAX_OUTPUT_RETRY:
                # Retry with twice the room (bounded); all budget checks apply again.
                return self.chat(
                    run, node, messages, tools=tools, tool_choice=tool_choice,
                    max_tokens=min(max_tokens * 2, MAX_OUTPUT_RETRY),
                    response_format=response_format,
                )  # fmt: skip
        return ChatResult(
            message, prompt_tokens, completion_tokens, cost, cache_hit, latency_ms,
            choice.get("finish_reason"),
        )  # fmt: skip


def default_client(settings: Settings | None = None) -> LLMClient:
    s = settings or get_settings()
    transport = OpenRouterTransport(s.openrouter_api_key, s.openrouter_base_url)
    return LLMClient(
        transport=transport,
        ledger=PostgresLedger(s.database_url),
        cache=DiskCache(),
        tracer=Tracer(s.langfuse_host, s.langfuse_public_key, s.langfuse_secret_key),
        price=get_price(s.llm_model, s.openrouter_base_url),
        budget_usd=s.llm_budget_usd,
        min_credit_usd=s.llm_min_credit_usd,
        credit_check=transport.credit_remaining,
        reasoning_effort=s.llm_reasoning_effort if s.llm_reasoning_effort != "default" else None,
    )
