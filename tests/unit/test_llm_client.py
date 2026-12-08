"""LLMClient: budget guard, disk cache, ledger, cost accounting, retries, tracing ($0)."""

from pathlib import Path
from typing import Any

import httpx
import pytest

from incidentlens.llm.cache import DiskCache, request_hash
from incidentlens.llm.client import (
    BudgetExceededError,
    LLMClient,
    LLMError,
    OpenRouterTransport,
    RunBudget,
    RunBudgetExceededError,
)
from incidentlens.llm.fake import FakeTransport, answer
from incidentlens.llm.ledger import MemoryLedger
from incidentlens.llm.pricing import Price
from incidentlens.llm.tracing import Tracer

PRICE = Price("test/model", 0.10e-6, 0.50e-6)
MSGS = [{"role": "user", "content": "hello"}]


def make(
    tmp_path: Path,
    replies: list[Any],
    spent: float = 0.0,
    budget: float = 4.0,
    credit: float | None = None,
) -> tuple[LLMClient, FakeTransport, MemoryLedger]:
    transport = FakeTransport(replies)
    ledger = MemoryLedger(spent)
    client = LLMClient(
        transport, ledger, DiskCache(tmp_path / "cache"), Tracer("http://x", "", ""), PRICE,
        budget_usd=budget, min_credit_usd=0.25,
        credit_check=(lambda: credit) if credit is not None else None,
    )  # fmt: skip
    return client, transport, ledger


def test_call_is_recorded_with_reported_cost(tmp_path: Path) -> None:
    client, transport, ledger = make(tmp_path, [answer("hi")])
    run = RunBudget("r1", 10_000)
    res = client.chat(run, "node", MSGS)
    assert res.content == "hi" and not res.cache_hit
    assert transport.payloads[0]["temperature"] == 0
    assert transport.payloads[0]["usage"] == {"include": True}
    rec = ledger.records[0]
    assert (rec.run_id, rec.node, rec.cost_usd, rec.cache_hit) == ("r1", "node", 0.001, False)
    assert run.calls == 1 and run.tokens_used == res.prompt_tokens + res.completion_tokens


def test_identical_request_is_served_from_cache_for_free(tmp_path: Path) -> None:
    client, transport, ledger = make(tmp_path, [answer("hi")])
    client.chat(RunBudget("r1", 10_000), "n", MSGS)
    run2 = RunBudget("r2", 10_000)
    res = client.chat(run2, "n", MSGS)
    assert res.cache_hit and res.content == "hi" and res.cost_usd == 0
    assert transport.calls == 1  # second call never left the machine
    assert [r.cache_hit for r in ledger.records] == [False, True]
    assert run2.cache_hits == 1 and run2.tokens_used > 0  # tokens still count for the run


def test_different_request_misses_cache(tmp_path: Path) -> None:
    client, transport, _ = make(tmp_path, [answer("a"), answer("b")])
    client.chat(RunBudget("r", 10_000), "n", MSGS)
    client.chat(RunBudget("r", 10_000), "n", [{"role": "user", "content": "other"}])
    assert transport.calls == 2


def test_run_token_cap_stops_before_calling(tmp_path: Path) -> None:
    client, transport, ledger = make(tmp_path, [answer("x")])
    with pytest.raises(RunBudgetExceededError):
        client.chat(RunBudget("r", 500), "n", MSGS, max_tokens=1000)
    assert transport.calls == 0 and ledger.records == []


def test_global_budget_stops_before_calling(tmp_path: Path) -> None:
    client, transport, _ = make(tmp_path, [answer("x")], spent=3.9999999, budget=4.0)
    with pytest.raises(BudgetExceededError, match="budget"):
        client.chat(RunBudget("r", 10_000), "n", MSGS, max_tokens=1000)
    assert transport.calls == 0


def test_cache_hits_are_allowed_even_when_budget_is_spent(tmp_path: Path) -> None:
    client, _, ledger = make(tmp_path, [answer("x")])
    client.chat(RunBudget("r", 10_000), "n", MSGS)
    ledger._base = 100.0  # budget now exhausted
    assert client.chat(RunBudget("r", 10_000), "n", MSGS).cache_hit


def test_low_openrouter_credit_stops_and_is_checked_once(tmp_path: Path) -> None:
    client, transport, _ = make(tmp_path, [answer("x")], credit=0.10)
    with pytest.raises(BudgetExceededError, match="credit"):
        client.chat(RunBudget("r", 10_000), "n", MSGS)
    assert transport.calls == 0

    checks: list[int] = []
    ok, transport2, _ = make(tmp_path / "b", [answer("1"), answer("2")])

    def credit() -> float:
        checks.append(1)
        return 3.0

    ok._credit_check = credit
    ok.chat(RunBudget("r", 10_000), "n", MSGS)
    ok.chat(RunBudget("r", 10_000), "n", [{"role": "user", "content": "2"}])
    assert checks == [1] and transport2.calls == 2


def test_cost_falls_back_to_price_when_not_reported(tmp_path: Path) -> None:
    client, transport, ledger = make(tmp_path, [answer("x")])
    original = transport.complete

    def no_cost(payload: dict[str, Any]) -> dict[str, Any]:
        r = original(payload)
        del r["usage"]["cost"]
        return r

    transport.complete = no_cost  # type: ignore[method-assign]
    res = client.chat(RunBudget("r", 10_000), "n", MSGS)
    expected = PRICE.cost(res.prompt_tokens, res.completion_tokens)
    assert ledger.records[0].cost_usd == pytest.approx(expected)


def test_request_hash_ignores_key_order() -> None:
    assert request_hash({"a": 1, "b": [1, 2]}) == request_hash({"b": [1, 2], "a": 1})
    assert request_hash({"a": 1}) != request_hash({"a": 2})


# --- OpenRouter transport -------------------------------------------------------------


class _Resp:
    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status_code, self._body, self.text = status, body, str(body)

    def json(self) -> dict[str, Any]:
        return self._body


OK = {"choices": [{"message": {"role": "assistant", "content": "ok"}}], "usage": {}}


def test_transport_retries_transient_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    responses = [_Resp(429, {}), _Resp(503, {}), _Resp(200, OK)]
    monkeypatch.setattr(httpx, "post", lambda *a, **k: responses.pop(0))
    sleeps: list[float] = []
    t = OpenRouterTransport("key", sleep=sleeps.append)
    assert t.complete({"model": "m"}) == OK
    assert sleeps == [2.0, 4.0]


def test_transport_fails_fast_on_client_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp(401, {"error": "bad key"}))
    with pytest.raises(LLMError, match="401"):
        OpenRouterTransport("key", sleep=lambda s: None).complete({})


def test_transport_gives_up_after_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: Any, **k: Any) -> Any:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "post", boom)
    with pytest.raises(LLMError, match="3 attempts"):
        OpenRouterTransport("key", sleep=lambda s: None).complete({})


def test_transport_requires_key() -> None:
    with pytest.raises(LLMError, match="OPENROUTER_API_KEY"):
        OpenRouterTransport("").complete({})


# --- tracing ------------------------------------------------------------------------


def test_tracer_disabled_without_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("must not send"))
    t = Tracer("http://x", "", "")
    t.trace("t1", "run")
    t.flush()
    assert not t.enabled


def test_tracer_batches_and_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict[str, Any]] = []

    def post(url: str, json: dict[str, Any], **k: Any) -> _Resp:
        sent.append(json)
        return _Resp(207, {"errors": [{"id": "x"}]})

    monkeypatch.setattr(httpx, "post", post)
    t = Tracer("http://lf", "pk", "sk")
    t.trace("t1", "run")
    t.span("t1", "tool", {}, {}, t.now(), t.now())
    t.flush()
    assert [e["type"] for e in sent[0]["batch"]] == ["trace-create", "span-create"]
    assert t.errors  # partial failure reported, not raised

    def down(*a: Any, **k: Any) -> Any:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "post", down)
    t.trace("t2", "run")
    t.flush()
    assert len(t.errors) == 2


def test_request_is_a_snapshot_of_the_conversation(tmp_path: Path) -> None:
    """Regression: the caller appends to its message list after a call; what was sent
    (and traced) must not change."""
    client, transport, _ = make(tmp_path, [answer("x")])
    convo = [{"role": "user", "content": "first"}]
    client.chat(RunBudget("r", 10_000), "n", convo)
    convo.append({"role": "user", "content": "later"})
    assert transport.payloads[0]["messages"] == [{"role": "user", "content": "first"}]
