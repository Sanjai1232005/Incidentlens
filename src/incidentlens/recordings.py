"""Record finished investigations as static JSON, so the UI can replay them with no backend.

    uv run python -m incidentlens.recordings                 all dev incidents
    uv run python -m incidentlens.recordings inc-1234abcd    just these

Always cache-only, so recording never spends. It writes web/public/recordings/<id>.json and
index.json, which the web build copies as static files.

A recording is a list of frames, {"t": ms, "event"?: ..., "patch"?: ...}: the events the API
would have streamed, and the changes to the run state it would have returned, each at the
time it happened. The real workflow runs; only three things differ from the API:
- the store and checkpointer are in memory, so the database's run history stays clean;
- actions are always a dry run: recording can never open a GitHub issue;
- the "human" is this script, which approves everything. The UI says so.

Every dev incident is recorded, whether or not the verdict is right: picking only good ones
would mislead. Recordings never contain the answers; this module doesn't read them.
"""

import argparse
import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from mcp import Client

from incidentlens.agents.actions import Decision, DryRunExecutor
from incidentlens.agents.multi_agent import AGENT, MultiAgent
from incidentlens.data.paths import PROCESSED_DIR, ROOT
from incidentlens.evidence.store import MemoryEvidenceStore
from incidentlens.llm.client import CacheOnlyTransport, LLMClient, default_client

OUT_DIR = ROOT / "web" / "public" / "recordings"
ACTOR = "recording-script"
PROGRESS_KEYS = ("plan", "findings", "notes", "critique", "replans", "actions", "outcome")


class RecordingError(RuntimeError):
    pass


class Recorder:
    """Turns events and store changes into timed frames."""

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self.store = MemoryEvidenceStore()
        self.frames: list[dict[str, Any]] = []
        self._t0 = time.time()
        self._seen: dict[str, Any] = {}

    def _at(self, epoch_s: float) -> int:
        return max(0, round((epoch_s - self._t0) * 1000))

    def _changes(self, state: dict[str, Any]) -> dict[str, Any]:
        """Only the fields that differ from the last frame."""
        patch = {}
        for k, v in state.items():
            text = json.dumps(v, sort_keys=True, default=str)
            if self._seen.get(k) != text:
                self._seen[k] = text
                patch[k] = json.loads(json.dumps(v, default=str))  # a copy: state keeps changing
        return patch

    def _state(self) -> dict[str, Any]:
        refs = [{"id": e.evidence_id, "tool": e.tool, "args": e.args, "error": e.is_error}
                for e in self.store.get(self.run_id)]  # fmt: skip
        return {**(self.store.get_run(self.run_id) or {}), "evidence": refs,
                "approvals": self.store.get_approvals(self.run_id)}  # fmt: skip

    def on_event(self, event: dict[str, Any]) -> None:
        if not self.frames:
            self._t0 = time.time()  # t = 0 is the first event
        seq = sum("event" in f for f in self.frames)
        frame = {"t": self._at(time.time()), "event": {"seq": seq, **event}}
        self.frames.append({**frame, "patch": self._changes(self._state())})

    def mark(self, patch: dict[str, Any]) -> None:
        self.frames.append({"t": self._at(time.time()), "patch": patch})

    async def add_progress(self, checkpointer: Any) -> None:
        """Plan, findings and critique as they appeared, from the checkpoints' timestamps."""
        config: Any = {"configurable": {"thread_id": self.run_id}}
        checkpoints = [c async for c in checkpointer.alist(config)]
        last = ""
        for c in reversed(checkpoints):  # oldest first
            values = c.checkpoint["channel_values"]
            progress = {k: values.get(k) for k in PROGRESS_KEYS}
            text = json.dumps(progress, sort_keys=True, default=str)
            if text != last:
                last = text
                ts = datetime.fromisoformat(c.checkpoint["ts"]).timestamp()
                self.frames.append({"t": self._at(ts), "patch": {"progress": json.loads(text)}})
        self.frames.sort(key=lambda f: f["t"])  # stable: events keep their order


async def record(llm: LLMClient, mcp: Client, incident_id: str) -> dict[str, Any]:
    if not isinstance(llm.transport, CacheOnlyTransport):
        raise RecordingError("recordings are cache-only: refusing a transport that can spend")
    run_id = f"rec-{incident_id.removeprefix('inc-')}"
    rec = Recorder(run_id)
    cp = InMemorySaver()
    agent = MultiAgent(llm, mcp, rec.store, approval=True, checkpointer=cp,
                       executor=DryRunExecutor(), on_event=rec.on_event)  # fmt: skip
    result = await agent.run(incident_id, run_id)
    pending = await agent.pending_approval(run_id)
    if pending is None:
        raise RecordingError(f"{incident_id}: no verified report ({result.stop_reason}: "
                             f"{result.error})")  # fmt: skip
    rec.mark({"pending_approval": {"proposals": pending["proposals"]}})
    rec.mark({"pending_approval": None})
    await agent.resume(run_id, Decision(decision="approve", actor=ACTOR))
    await rec.add_progress(cp)
    [summary] = rec.store.list_runs(AGENT)
    return {
        "version": 1,
        "id": run_id,
        "incident_id": incident_id,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": llm.model,
        "duration_ms": rec.frames[-1]["t"],
        "status": rec.store.runs[run_id]["status"],
        "top": summary["top"],
        "frames": rec.frames,
        "evidence": {
            e.evidence_id: {"id": e.evidence_id, "tool": e.tool, "args": e.args, "data": e.data,
                            "untrusted": True}
            for e in rec.store.get(run_id)
        },
    }  # fmt: skip


def write_index(out: Path) -> list[dict[str, Any]]:
    """One line per recording file, without the frames and evidence."""
    index = []
    for f in sorted(out.glob("rec-*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        entry = {k: v for k, v in r.items() if k not in ("frames", "evidence", "version")}
        index.append({**entry, "evidence_count": len(r["evidence"])})
    _write(out / "index.json", index)
    return index


def _write(path: Path, data: Any) -> None:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def dev_incidents(root: Path) -> list[str]:
    manifests = {m.parent.name: json.loads(m.read_text(encoding="utf-8"))
                 for m in sorted(root.glob("inc-*/manifest.json"))}  # fmt: skip
    return [i for i, m in manifests.items() if m.get("split") == "dev"]


async def _main() -> None:
    from incidentlens.mcp_server.server import build_server

    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("incident_ids", nargs="*", help="dev incidents (default: all)")
    args = parser.parse_args()
    dev = dev_incidents(PROCESSED_DIR)
    if unknown := set(args.incident_ids) - set(dev):
        raise SystemExit(f"not prepared dev incidents: {sorted(unknown)}")

    llm = default_client()
    llm.transport = CacheOnlyTransport()
    llm._credit_check = None
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    failed = []
    async with Client(build_server()) as mcp:
        for incident_id in args.incident_ids or dev:
            try:
                r = await record(llm, mcp, incident_id)
            except RecordingError as e:
                failed.append(str(e))
                continue
            path = OUT_DIR / f"{r['id']}.json"
            _write(path, r)
            print(f"{r['id']}  {r['duration_ms'] / 1000:.1f}s  {len(r['frames'])} frames  "
                  f"{path.stat().st_size // 1024} KB  {r['top']}")  # fmt: skip
    print(f"{len(write_index(OUT_DIR))} recordings in {OUT_DIR}")
    if failed:
        raise SystemExit("not recorded:\n" + "\n".join(failed))


if __name__ == "__main__":
    asyncio.run(_main())
