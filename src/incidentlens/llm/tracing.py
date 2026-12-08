"""Langfuse tracing through its public ingestion API.

One trace per run; each LLM call is a "generation" (model, tokens, cost, latency) and
each tool call a "span". Events are buffered and sent in one batch at flush(). Tracing
is best-effort: with no keys it does nothing, and errors are reported, never raised.
"""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(UTC).isoformat()


class Tracer:
    def __init__(self, host: str, public_key: str, secret_key: str) -> None:
        self.enabled = bool(public_key and secret_key)
        self._url = host.rstrip("/") + "/api/public/ingestion"
        self._auth = (public_key, secret_key)
        self._events: list[dict[str, Any]] = []
        self.errors: list[str] = []

    def _add(self, kind: str, body: dict[str, Any]) -> None:
        if self.enabled:
            self._events.append(
                {"id": str(uuid.uuid4()), "type": kind, "timestamp": _now(), "body": body}
            )

    def trace(self, trace_id: str, name: str, **fields: Any) -> None:
        """Create or update the run's trace (input, output, metadata, tags)."""
        self._add("trace-create", {"id": trace_id, "name": name, **fields})

    def generation(
        self,
        trace_id: str,
        name: str,
        model: str,
        messages: list[dict[str, Any]],
        output: dict[str, Any],
        usage: tuple[int, int],
        cost_usd: float,
        start: str,
        end: str,
        metadata: dict[str, Any],
    ) -> None:
        self._add(
            "generation-create",
            {
                "id": str(uuid.uuid4()),
                "traceId": trace_id,
                "name": name,
                "model": model,
                "input": messages,
                "output": output,
                "startTime": start,
                "endTime": end,
                "usageDetails": {"input": usage[0], "output": usage[1]},
                "costDetails": {"total": cost_usd},
                "metadata": metadata,
            },
        )

    def span(self, trace_id: str, name: str, input: Any, output: Any, start: str, end: str) -> None:
        self._add(
            "span-create",
            {
                "id": str(uuid.uuid4()),
                "traceId": trace_id,
                "name": name,
                "input": input,
                "output": output,
                "startTime": start,
                "endTime": end,
            },
        )

    def flush(self) -> None:
        if not self._events:
            return
        batch, self._events = self._events, []
        try:
            r = httpx.post(self._url, json={"batch": batch}, auth=self._auth, timeout=20)
            failed = r.json().get("errors", []) if r.status_code in (200, 207) else []
            if r.status_code not in (200, 207) or failed:
                msg = f"langfuse ingestion: HTTP {r.status_code}, {len(failed)} event errors"
                self.errors.append(msg)
                log.warning("%s %s", msg, str(failed)[:300])
        except (httpx.HTTPError, ValueError) as e:
            self.errors.append(f"langfuse ingestion failed: {type(e).__name__}")
            log.warning("langfuse ingestion failed: %s", e)

    @staticmethod
    def now() -> str:
        return _now()
