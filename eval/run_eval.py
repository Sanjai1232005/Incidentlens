"""Run one configuration on one split and score it against the hidden answers.

    uv run python -m eval.run_eval --config C0 --split dev
    uv run python -m eval.run_eval --config C1 --split dev --live --max-cost 0.30
    uv run python -m eval.run_eval --config C2 --split dev --cache-only     # $0 replay
    uv run python -m eval.run_eval --config C2 --split test --live --final  # once, frozen

Writes eval/results/<config>_<split>_<time>.{json,md}, rows in Postgres (eval_runs,
eval_results), and regenerates eval/results/summary.md.

Integrity rules enforced here:
- Answers are read only by this evaluator, after the run has produced its predictions.
- LLM configs need --live (paid) or --cache-only ($0, fails on any uncached request).
- --max-cost stops the run before the next incident once the spend reaches it.
- The test split needs --final AND a clean git tree (code and prompts frozen and
  committed), and every result row carries git SHA, prompt hash, model and dataset hash.
- A configuration with a complete test result can't be run live on test again. A run that
  stopped early can be continued: finished incidents are served from the cache.
- --repeat N measures run-to-run variance: it uses its own empty cache, so every reply is
  new. Never on test, and kept out of the summary.
"""

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from eval.configs import describe, make_runner
from eval.metrics import score_one, summarize
from eval.storage import save_to_postgres
from incidentlens.config import get_settings
from incidentlens.data.paths import ANSWERS_DIR, PROCESSED_DIR, ROOT, SPLITS_FILE

RESULTS_DIR = ROOT / "eval" / "results"
CONFIGS = ("C0", "C1", "C2")


def git_state() -> tuple[str, bool]:
    def git(*a: str) -> str:
        return subprocess.run(["git", *a], capture_output=True, text=True, cwd=ROOT).stdout.strip()

    # Result files written by earlier runs don't change the code under test.
    dirty = git("status", "--porcelain", "--", ".", ":(exclude)eval/results")
    return git("rev-parse", "--short", "HEAD"), bool(dirty)


def dataset_hash(ids: list[str]) -> str:
    h = hashlib.sha256()
    for iid in sorted(ids):
        d = PROCESSED_DIR / iid
        h.update(iid.encode())
        h.update((d / "manifest.json").read_bytes())
        for f in sorted(d.glob("*.parquet")):
            h.update(f"{f.name}:{f.stat().st_size}".encode())
    return h.hexdigest()[:12]


def select_incidents(split: str, limit: int, only: list[str] | None) -> list[str]:
    ids: list[str] = json.loads(SPLITS_FILE.read_text())[split]
    if only:
        unknown = set(only) - set(ids)
        if unknown:
            raise SystemExit(f"not in the {split} split: {sorted(unknown)}")
        ids = [i for i in ids if i in only]
    missing = [i for i in ids if not (PROCESSED_DIR / i / "manifest.json").is_file()]
    if missing:
        raise SystemExit(
            f"{len(missing)} {split} incidents are not prepared; run "
            f"`uv run python -m incidentlens.data.prepare --splits {split} --limit 0`"
        )
    ids = sorted(ids)
    return ids[:limit] if limit else ids


def already_final(config: str, results_dir: Path = RESULTS_DIR) -> str | None:
    """The complete test result for this configuration, if there is one."""
    for f in sorted(results_dir.glob(f"{config}_test_*.json")):
        if not json.loads(f.read_text(encoding="utf-8"))["meta"].get("partial"):
            return f.name
    return None


def render_markdown(record: dict[str, Any]) -> str:
    m, s = record["meta"], record["summary"]
    lines = [
        f"# {m['config']} on {m['split']}: {m['description']}",
        "",
        f"{s['n']} incidents · {m['started']} · git `{m['git_sha']}`"
        + (" (uncommitted changes)" if m["git_dirty"] else "")
        + f" · prompts `{m['prompt_hash']}` · model `{m['model']}` · reasoning "
        f"`{m['reasoning_effort']}` · dataset `{m['dataset_hash']}` · mode `{m['mode']}`",
        "",
        "| AC@1 | AC@3 | Avg@5 | Fault@1 | Joint@1 | Completed | Report valid | Cost | $/run "
        "| Tokens/run | Latency p50 / p95 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
        "| " + " | ".join(
            "-" if s[k] is None else f"{s[k]:.3f}" if isinstance(s[k], float) else str(s[k])
            for k in ("ac@1", "ac@3", "avg@5", "fault@1", "joint@1", "completed", "report_valid")
        ) + f" | ${s['cost_usd']:.4f} | ${s['cost_per_run'] or 0:.4f} | "
        f"{s['tokens_per_run'] or 0:.0f} | {s['latency_p50_s']} s / {s['latency_p95_s']} s |",
        "",
        f"Citations valid: {s['citation_ok_rate']} · unknown-service mentions: "
        f"{s['unknown_service_mentions']} · critic on top hypothesis: {s['support_top']} · "
        f"re-plans: {s['replans']} · truncated calls: {s['truncated']} · cache hits: "
        f"{s['cache_hits']} · LLM calls/run: {s['llm_calls_per_run']} · tool calls/run: "
        f"{s['tool_calls_per_run']}",
    ]  # fmt: skip
    if m.get("stopped_early"):
        lines += ["", f"**Stopped early:** {m['stopped_early']}"]
    lines += [
        "",
        "| Incident | Truth | Predicted (top) | Rank of truth | Fault ok | Stop | Cost | Latency |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in record["rows"]:
        lines.append(
            f"| {r['incident_id']} | {r['true_service']} / {r['true_fault']} | "
            f"{r['pred_service']} / {r['pred_fault']} | {r['rank'] or '-'} | "
            f"{'yes' if r['fault@1'] else 'no'} | {r['stop_reason']} | "
            f"${r['cost_usd']:.4f} | {r['latency_s']} s |"
        )
    return "\n".join(lines) + "\n"


def write_summary() -> None:
    """eval/results/summary.md: the latest result per (config, split)."""
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for f in sorted(RESULTS_DIR.glob("*_*_*.json")):
        rec = json.loads(f.read_text(encoding="utf-8"))
        m = rec["meta"]
        if m.get("partial"):
            continue
        latest[(m["split"], m["config"])] = rec | {"file": f.with_suffix(".md").name}
    lines = [
        "# Evaluation summary",
        "",
        "Latest complete run per configuration and split. Generated by eval/run_eval.py; "
        "numbers come only from completed runs.",
        "",
        "| Split | Config | n | AC@1 | AC@3 | Avg@5 | Fault@1 | Report valid | $/run | "
        "Latency p50 | Git | Details |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for (split, config), rec in sorted(latest.items()):
        s, m = rec["summary"], rec["meta"]

        def fmt(k: str, s: dict[str, Any] = s) -> str:
            return "-" if s[k] is None else f"{s[k]:.3f}"

        lines.append(
            f"| {split} | {config} | {s['n']} | {fmt('ac@1')} | {fmt('ac@3')} | {fmt('avg@5')} | "
            f"{fmt('fault@1')} | {fmt('report_valid')} | ${s['cost_per_run'] or 0:.4f} | "
            f"{s['latency_p50_s']} s | `{m['git_sha']}` | [{rec['file']}]({rec['file']}) |"
        )
    (RESULTS_DIR / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


async def run(args: argparse.Namespace) -> dict[str, Any]:
    from mcp import Client

    from incidentlens.evidence.store import PostgresEvidenceStore
    from incidentlens.llm.cache import CACHE_DIR, DiskCache
    from incidentlens.llm.client import CacheOnlyTransport, default_client
    from incidentlens.mcp_server.server import build_server

    settings = get_settings()
    info = describe(args.config)
    sha, dirty = git_state()
    if args.split == "test":
        if not args.final:
            raise SystemExit("The test split is for the final, frozen evaluation: add --final.")
        if dirty:
            raise SystemExit("Refusing a test run with uncommitted changes (code must be frozen).")
        if args.repeat:
            raise SystemExit("--repeat is for variance on dev; test runs once.")
        if not args.cache_only and (done := already_final(info.name)):
            raise SystemExit(f"{info.name} already has its final test result: {done}")
    if args.repeat and not (info.uses_llm and args.live):
        raise SystemExit("--repeat needs an LLM configuration and --live.")
    if info.uses_llm and not (args.live or args.cache_only):
        raise SystemExit(f"{args.config} calls an LLM: pass --live (paid) or --cache-only ($0).")

    ids = select_incidents(args.split, args.limit, args.incidents)
    llm = default_client() if info.uses_llm else None
    if llm is not None and args.cache_only:
        llm.transport = CacheOnlyTransport()
        llm._credit_check = None  # nothing is spent; no need to ask OpenRouter
    if llm is not None and args.repeat:
        llm.cache = DiskCache(CACHE_DIR.parent / f"llm-repeat-{args.repeat}")
    store = PostgresEvidenceStore(settings.database_url) if info.uses_llm else None

    eval_id = f"eval-{datetime.now(UTC):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:4]}"
    meta: dict[str, Any] = {
        "eval_id": eval_id,
        "config": info.name,
        "description": info.description,
        "split": args.split,
        "started": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": sha,
        "git_dirty": dirty,
        "prompt_hash": info.prompt_hash,
        "model": settings.llm_model if info.uses_llm else "none",
        "reasoning_effort": settings.llm_reasoning_effort if info.uses_llm else "none",
        "dataset_hash": dataset_hash(ids),
        "mode": "live" if args.live else "cache-only" if args.cache_only else "no-llm",
        "max_tool_calls": settings.run_max_tool_calls,
        "label": args.label,
        "stopped_early": None,
        "repeat": args.repeat,
        "partial": bool(args.limit or args.incidents or args.repeat),
    }
    preds = []
    spent = 0.0
    async with Client(build_server()) as mcp:
        runner = make_runner(info.name, llm, mcp, store)
        for i, iid in enumerate(ids, 1):
            if spent >= args.max_cost:
                meta["stopped_early"] = f"spend ${spent:.4f} reached --max-cost ${args.max_cost}"
                meta["partial"] = True
                break
            pred = await runner(iid)
            spent += pred.cost_usd
            preds.append(pred)
            print(
                f"[{i}/{len(ids)}] {iid} {pred.stop_reason:14} top="
                f"{pred.ranked[0]['service'] if pred.ranked else '-'} ${pred.cost_usd:.4f} "
                f"{pred.latency_s}s",
                flush=True,
            )
    # Answers are opened only now, after every prediction exists.
    answers = json.loads((ANSWERS_DIR / "answers.json").read_text())
    assert all(answers[p.incident_id]["split"] == args.split for p in preds)
    rows = [score_one(p, answers[p.incident_id]) for p in preds]
    record = {"meta": meta | {"finished": datetime.now(UTC).isoformat(timespec="seconds")},
              "summary": summarize(rows), "rows": rows}  # fmt: skip

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"{info.name}_{args.split}_{datetime.now(UTC):%Y%m%dT%H%M%S}"
    (RESULTS_DIR / f"{stem}.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    (RESULTS_DIR / f"{stem}.md").write_text(render_markdown(record), encoding="utf-8")
    write_summary()
    try:
        save_to_postgres(settings.database_url, record)
    except Exception as e:  # files are the primary record; the DB copy is a convenience
        print(f"warning: could not save to Postgres: {e}", file=sys.stderr)
    if llm is not None:
        llm.tracer.flush()
    print(f"\n{json.dumps(record['summary'], indent=1)}\n-> {RESULTS_DIR / stem}.md")
    return record


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True, choices=CONFIGS)
    p.add_argument("--split", required=True, choices=("train", "dev", "test"))
    p.add_argument("--limit", type=int, default=0, help="first N incidents only (partial)")
    p.add_argument("--incidents", nargs="+", help="specific incident IDs (partial)")
    p.add_argument("--live", action="store_true", help="allow paid LLM calls")
    p.add_argument("--cache-only", action="store_true", help="replay from cache, $0")
    p.add_argument("--final", action="store_true", help="required for the test split")
    p.add_argument("--repeat", type=int, default=0, help="variance run N, with a fresh cache")
    p.add_argument("--max-cost", type=float, default=0.50, help="stop once spend reaches this")
    p.add_argument("--label", default="", help="free-text note stored with the run")
    args = p.parse_args()
    if args.live and args.cache_only:
        raise SystemExit("choose --live or --cache-only, not both")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
