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


class FakeObs:
    def __init__(self, log: list[Any], **kw: Any) -> None:
        self.log, self.kw = log, kw
        log.append(("start", kw.get("as_type"), kw.get("name")))

    def start_observation(self, **kw: Any) -> "FakeObs":
        return FakeObs(self.log, **kw)

    def update(self, **kw: Any) -> None:
        self.log.append(("update", self.kw.get("name"), sorted(kw)))

    def end(self) -> None:
        self.log.append(("end", self.kw.get("name")))


class FakeLangfuse:
    def __init__(self, auth: bool = True) -> None:
        self.log: list[Any] = []
        self.auth = auth
        self.flushed = 0

    def auth_check(self) -> bool:
        return self.auth

    def create_trace_id(self, seed: str) -> str:
        return "0" * 32

    def start_observation(self, **kw: Any) -> FakeObs:
        return FakeObs(self.log, **kw)

    def flush(self) -> None:
        self.flushed += 1


def test_tracer_disabled_without_keys() -> None:
    t = Tracer("http://x", "", "")
    t.start_trace("r", "run", {}, {}, [])
    t.start_generation("r", "n", "m", []).end(output={})
    t.flush()
    assert not t.enabled and t.errors == []


def test_tracer_records_trace_generation_and_tool() -> None:
    lf = FakeLangfuse()
    t = Tracer("http://x", "", "", client=lf)
    t.start_trace("r1", "single_agent", {"incident_id": "i"}, {}, ["single_agent"])
    t.start_generation("r1", "node", "m", [{"role": "user"}]).end(output={}, cost_details={})
    t.start_tool("r1", "scan", {"a": 1}).end(output="x")
    t.end_trace("r1", output={"ok": 1}, metadata={})
    t.flush()
    starts = [e for e in lf.log if e[0] == "start"]
    assert starts == [
        ("start", "agent", "single_agent"), ("start", "generation", "node"),
        ("start", "tool", "scan"),
    ]  # fmt: skip
    assert ("end", "single_agent") in lf.log and lf.flushed == 1


def test_tracer_switches_off_when_keys_are_rejected() -> None:
    lf = FakeLangfuse(auth=False)
    t = Tracer("http://x", "", "", client=lf)
    t.start_trace("r1", "run", {}, {}, [])
    assert not t.enabled and lf.log == [] and t.errors


def test_llm_call_is_traced_as_a_generation(tmp_path: Path) -> None:
    lf = FakeLangfuse()
    client, _, _ = make(tmp_path, [answer("hi")])
    client.tracer = Tracer("http://x", "", "", client=lf)
    client.tracer.start_trace("r1", "run", {}, {}, [])
    client.chat(RunBudget("r1", 10_000), "node", MSGS)
    assert ("start", "generation", "node") in lf.log
    update = next(e for e in lf.log if e[0] == "update" and e[1] == "node")
    assert {"usage_details", "cost_details", "output"} <= set(update[2])


def test_request_is_a_snapshot_of_the_conversation(tmp_path: Path) -> None:
    """Regression: the caller appends to its message list after a call; what was sent
    (and traced) must not change."""
    client, transport, _ = make(tmp_path, [answer("x")])
    convo = [{"role": "user", "content": "first"}]
    client.chat(RunBudget("r", 10_000), "n", convo)
    convo.append({"role": "user", "content": "later"})
    assert transport.payloads[0]["messages"] == [{"role": "user", "content": "first"}]


# --- reasoning and truncation -----------------------------------------------------------

EMPTY_CUTOFF = {"role": "assistant", "content": ""}


def _truncate_first(transport: FakeTransport) -> None:
    """Make the first reply look like reasoning that ate the whole output limit."""
    original = transport.complete

    def complete(payload: dict[str, Any]) -> dict[str, Any]:
        r = original(payload)
        if transport.calls == 1:
            r["choices"][0]["finish_reason"] = "length"
            r["usage"]["completion_tokens_details"] = {"reasoning_tokens": payload["max_tokens"]}
        return r

    transport.complete = complete  # type: ignore[method-assign]


def test_reasoning_effort_is_sent_and_part_of_the_cache_key(tmp_path: Path) -> None:
    client, transport, _ = make(tmp_path, [answer("a"), answer("b")])
    client.reasoning_effort = "low"
    client.chat(RunBudget("r", 10_000), "n", MSGS)
    assert transport.payloads[0]["reasoning"] == {"effort": "low"}
    client.reasoning_effort = "medium"
    client.chat(RunBudget("r", 10_000), "n", MSGS)  # different effort -> not a cache hit
    assert transport.calls == 2


def test_empty_truncated_reply_is_retried_with_more_room(tmp_path: Path) -> None:
    client, transport, ledger = make(tmp_path, [EMPTY_CUTOFF, answer("done")])
    _truncate_first(transport)
    run = RunBudget("r", 50_000)
    res = client.chat(run, "n", MSGS, max_tokens=800)
    assert res.content == "done"
    assert [p["max_tokens"] for p in transport.payloads] == [800, 1600]
    assert run.truncated == 1 and run.calls == 2
    assert ledger.records[0].finish_reason == "length"
    assert ledger.records[0].reasoning_tokens == 800  # the wasted thinking is on record


def test_truncation_retry_is_bounded(tmp_path: Path) -> None:
    replies = [EMPTY_CUTOFF] * 3

    client, transport, _ = make(tmp_path, replies)
    original = transport.complete

    def always_cut(payload: dict[str, Any]) -> dict[str, Any]:
        r = original(payload)
        r["choices"][0]["finish_reason"] = "length"
        return r

    transport.complete = always_cut  # type: ignore[method-assign]
    res = client.chat(RunBudget("r", 100_000), "n", MSGS, max_tokens=3000)
    assert [p["max_tokens"] for p in transport.payloads] == [3000, 6000, 8000]
    assert res.content == "" and res.finish_reason == "length"  # caller sees the failure


def test_half_written_truncated_reply_is_also_retried(tmp_path: Path) -> None:
    half = {"role": "assistant", "content": '{"claims": [{"hypothesis": 1, "supp'}
    client, transport, _ = make(tmp_path, [half, answer("done")])
    _truncate_first(transport)
    run = RunBudget("r", 50_000)
    assert client.chat(run, "n", MSGS, max_tokens=800).content == "done"
    assert run.truncated == 1
