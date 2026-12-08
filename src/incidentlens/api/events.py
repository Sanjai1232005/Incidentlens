"""In-memory event log per investigation, for live streaming (SSE).

Every event is appended to the run's list, so a client that connects late first gets
the history, then live events. Events live in memory only. After a server restart the
durable state (status, report, approvals) comes from Postgres, and the stream starts
with a snapshot instead of the history.
"""

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any

TERMINAL = {"finished", "error"}


class EventBus:
    def __init__(self) -> None:
        self._events: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._changed: dict[str, asyncio.Event] = defaultdict(asyncio.Event)

    def publish(self, run_id: str, event: dict[str, Any]) -> None:
        events = self._events[run_id]
        events.append({"seq": len(events), **event})
        waiter = self._changed.pop(run_id, None)
        if waiter is not None:
            waiter.set()  # wake every subscriber; the next wait gets a fresh Event

    def history(self, run_id: str) -> list[dict[str, Any]]:
        return list(self._events.get(run_id, []))

    def known(self, run_id: str) -> bool:
        return run_id in self._events

    async def subscribe(
        self, run_id: str, timeout_s: float = 15.0
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield all past events, then new ones, until a terminal event. Yields a
        {"type": "ping"} after `timeout_s` of silence so proxies keep the stream open."""
        sent = 0
        while True:
            events = self._events.get(run_id, [])
            while sent < len(events):
                event = events[sent]
                sent += 1
                yield event
                if event["type"] in TERMINAL:
                    return
            waiter = self._changed[run_id]
            try:
                await asyncio.wait_for(waiter.wait(), timeout_s)
            except TimeoutError:
                yield {"type": "ping"}
