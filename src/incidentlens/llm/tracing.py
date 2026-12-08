"""Langfuse tracing through the official SDK (OpenTelemetry under the hood).

One trace per run (root observation of type "agent"); each LLM call is a "generation"
(model, tokens, cost, latency) and each tool call a "tool" observation. Observations are
started before the work and ended after it, so Langfuse shows real timings.

Tracing is best-effort: with no keys, or if Langfuse rejects the keys, it does nothing,
and it never raises into an investigation. (The SDK replaced the legacy ingestion API,
which Langfuse Cloud shut down on 2026-11-16.)
"""

import logging
from typing import Any

log = logging.getLogger(__name__)


class Observation:
    """A started observation; `end()` it once the work is done. No-op when tracing is off."""

    def __init__(self, obs: Any = None) -> None:
        self._obs = obs

    def end(self, **fields: Any) -> None:
        if self._obs is None:
            return
        try:
            if fields:
                self._obs.update(**fields)
            self._obs.end()
        except Exception as e:  # tracing must never break a run
            log.warning("langfuse: %s", e)


class Tracer:
    def __init__(self, host: str, public_key: str, secret_key: str, client: Any = None) -> None:
        self.errors: list[str] = []
        self._roots: dict[str, Any] = {}
        self._lf = client
        if self._lf is None and public_key and secret_key:
            from langfuse import Langfuse

            self._lf = Langfuse(public_key=public_key, secret_key=secret_key, host=host)
        self.enabled = self._lf is not None
        self._checked = False

    def _ready(self) -> bool:
        """Verify the keys once; on failure, switch tracing off for this process."""
        if not self.enabled:
            return False
        if not self._checked:
            self._checked = True
            try:
                ok = bool(self._lf.auth_check())
            except Exception as e:
                ok = False
                self.errors.append(f"langfuse auth check failed: {type(e).__name__}")
            if not ok:
                self.enabled = False
                self.errors.append("langfuse disabled: keys rejected or host unreachable")
        return self.enabled

    def start_trace(
        self, run_id: str, name: str, input: Any, metadata: dict[str, Any], tags: list[str]
    ) -> None:
        if not self._ready():
            return
        from langfuse import propagate_attributes

        trace_id = self._lf.create_trace_id(seed=run_id)
        with propagate_attributes(trace_name=name, tags=tags, metadata={"run_id": run_id}):
            self._roots[run_id] = self._lf.start_observation(
                trace_context={"trace_id": trace_id},
                name=name,
                as_type="agent",
                input=input,
                metadata=metadata,
            )

    def end_trace(self, run_id: str, output: Any, metadata: dict[str, Any]) -> None:
        root = self._roots.pop(run_id, None)
        Observation(root).end(output=output, metadata=metadata)

    def _child(self, run_id: str, **kwargs: Any) -> Observation:
        root = self._roots.get(run_id)
        if root is None:
            return Observation()
        try:
            return Observation(root.start_observation(**kwargs))
        except Exception as e:
            log.warning("langfuse: %s", e)
            return Observation()

    def start_generation(
        self, run_id: str, name: str, model: str, messages: list[dict[str, Any]]
    ) -> Observation:
        return self._child(run_id, name=name, as_type="generation", model=model, input=messages)

    def start_tool(self, run_id: str, name: str, args: dict[str, Any]) -> Observation:
        return self._child(run_id, name=name, as_type="tool", input=args)

    def trace_url(self, run_id: str) -> str | None:
        if not self.enabled:
            return None
        try:
            url: str | None = self._lf.get_trace_url(trace_id=self._lf.create_trace_id(seed=run_id))
            return url
        except Exception:
            return None

    def flush(self) -> None:
        if self.enabled:
            try:
                self._lf.flush()
            except Exception as e:
                self.errors.append(f"langfuse flush failed: {type(e).__name__}")
