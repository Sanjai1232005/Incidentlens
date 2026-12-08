"""Evaluate knowledge retrieval: 4 search modes x 3 variants on the labelled query set.

    uv run python -m eval.retrieval_eval              # writes eval/results/retrieval.{md,json}
    uv run python -m eval.retrieval_eval --variants default

Variants (ablations of two Day 8 design choices):
  default    context headers on chunks, bge query instruction on queries
  no_prefix  same chunks, queries embedded without the bge instruction
  no_header  chunks without the context header (re-embedded into a scratch schema)

Metrics per query, averaged (labels: grade 2 = answers it, grade 1 = partly useful):
  Recall@5   share of grade-2 chunks found in the top 5
  nDCG@10    graded gain (2/1) with log2 discount, normalized by the ideal ranking
  MRR        1 / rank of the first grade-2 chunk in the top 10 (0 if none)
  Hit@1      the top result is grade 2
  HardNeg@1  the top result is one of the query's hard negatives (lower is better)
"""

import argparse
import hashlib
import json
import math
import statistics
import subprocess
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from incidentlens.config import get_settings
from incidentlens.data.paths import ROOT
from incidentlens.retrieval.chunking import Chunk, chunk_corpus
from incidentlens.retrieval.corpus import load_corpus
from incidentlens.retrieval.models import (
    EMBED_MODEL,
    QUERY_PREFIX,
    RERANK_MODEL,
    FastEmbedEmbedder,
    FastEmbedReranker,
)
from incidentlens.retrieval.search import MODES, HybridRetriever
from incidentlens.retrieval.store import PostgresChunkStore, connect, ingest

QUERIES_FILE = ROOT / "eval" / "retrieval_queries.json"
RESULTS_DIR = ROOT / "eval" / "results"
SCRATCH_SCHEMA = "eval_no_header"
K = 10
VARIANTS = ("default", "no_prefix", "no_header")


class LabelError(ValueError):
    pass


# --- labels and metrics -------------------------------------------------------------


def resolve(label: str, chunks: list[Chunk]) -> str:
    """'doc_id#Heading prefix' -> chunk_id; must match exactly one chunk."""
    doc_id, _, prefix = label.partition("#")
    found = [c.chunk_id for c in chunks if c.doc_id == doc_id and c.heading.startswith(prefix)]
    if len(found) != 1:
        raise LabelError(f"label {label!r} matches {len(found)} chunks")
    return found[0]


def resolve_query(q: dict[str, Any], chunks: list[Chunk]) -> tuple[dict[str, int], set[str]]:
    grades = {resolve(lbl, chunks): g for lbl, g in q["relevant"].items()}
    negatives = {resolve(lbl, chunks) for lbl in q.get("hard_negatives", [])}
    if negatives & set(grades):
        raise LabelError(f"{q['id']}: a chunk is both relevant and a hard negative")
    return grades, negatives


def ndcg(ranked: list[str], grades: dict[str, int], k: int = K) -> float:
    dcg = sum(grades.get(c, 0) / math.log2(i + 2) for i, c in enumerate(ranked[:k]))
    ideal = sorted(grades.values(), reverse=True)[:k]
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


def query_metrics(
    ranked: list[str], grades: dict[str, int], negatives: set[str]
) -> dict[str, float]:
    primary = {c for c, g in grades.items() if g == 2}
    first = next((i for i, c in enumerate(ranked[:K], 1) if c in primary), None)
    return {
        "recall@5": len(primary & set(ranked[:5])) / len(primary),
        "ndcg@10": ndcg(ranked, grades),
        "mrr": 1.0 / first if first else 0.0,
        "hit@1": float(bool(ranked) and ranked[0] in primary),
        "hardneg@1": float(bool(ranked) and ranked[0] in negatives),
    }


def mean(rows: list[dict[str, float]]) -> dict[str, float]:
    return {m: round(statistics.fmean(r[m] for r in rows), 3) for m in rows[0]}


# --- running ------------------------------------------------------------------------


@dataclass
class Run:
    variant: str
    mode: str
    per_query: dict[str, dict[str, float]]
    ranked: dict[str, list[str]]
    latency_ms: list[float]


def build(variant: str, url: str, reranker: FastEmbedReranker) -> HybridRetriever:
    embedder = FastEmbedEmbedder(query_prefix="" if variant == "no_prefix" else QUERY_PREFIX)
    if variant != "no_header":
        return HybridRetriever(PostgresChunkStore(url), embedder, reranker)
    chunks = chunk_corpus(load_corpus(), with_header=False)
    with connect(url, SCRATCH_SCHEMA) as conn:
        r = ingest(conn, chunks, embedder)
    print(f"  no_header schema: embedded {r.embedded}, unchanged {r.unchanged}")
    return HybridRetriever(PostgresChunkStore(url, SCRATCH_SCHEMA), embedder, reranker)


def evaluate(retriever: HybridRetriever, variant: str, queries: list[dict[str, Any]]) -> list[Run]:
    chunks = retriever.chunks
    labels = {q["id"]: resolve_query(q, chunks) for q in queries}
    retriever.search("warm up", k=K)  # first call loads model sessions; not timed
    runs = []
    for mode in MODES:
        run = Run(variant, mode, {}, {}, [])
        for q in queries:
            t0 = time.perf_counter()
            hits = retriever.search(q["query"], k=K, mode=mode)
            run.latency_ms.append((time.perf_counter() - t0) * 1000)
            ranked = [h.chunk.chunk_id for h in hits]
            run.ranked[q["id"]] = ranked
            run.per_query[q["id"]] = query_metrics(ranked, *labels[q["id"]])
        runs.append(run)
        print(f"  {variant:9} {mode:14} {mean(list(run.per_query.values()))}")
    return runs


# --- reporting ----------------------------------------------------------------------


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def _git() -> str:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT).stdout

    sha = git("rev-parse", "--short", "HEAD").strip()
    return sha + ("-dirty" if git("status", "--porcelain").strip() else "")


def report(runs: list[Run], queries: list[dict[str, Any]], meta: dict[str, Any]) -> str:
    metrics = ["recall@5", "ndcg@10", "mrr", "hit@1", "hardneg@1"]
    by = {(r.variant, r.mode): r for r in runs}
    out = [
        "# Retrieval evaluation",
        "",
        f"{meta['queries']} labelled queries over {meta['chunks']} knowledge-base chunks. "
        f"Run {meta['date']}, git `{meta['git']}`, query set `{meta['query_set_sha']}`, "
        f"corpus `{meta['corpus_sha']}`.",
        f"Embedder `{EMBED_MODEL}`, reranker `{RERANK_MODEL}`. Generated by "
        "`uv run python -m eval.retrieval_eval`; do not edit by hand.",
        "",
        "## Search modes (default variant)",
        "",
        "| Mode | Recall@5 | nDCG@10 | MRR | Hit@1 | HardNeg@1 ↓ | p50 ms | p95 ms |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for mode in MODES:
        r = by[("default", mode)]
        m = mean(list(r.per_query.values()))
        lat = sorted(r.latency_ms)
        out.append(
            f"| {mode} | " + " | ".join(f"{m[x]:.3f}" for x in metrics)
            + f" | {statistics.median(lat):.0f} | {lat[int(0.95 * (len(lat) - 1))]:.0f} |"
        )  # fmt: skip
    cats = sorted({q["category"] for q in queries})
    out += [
        "",
        "## nDCG@10 by query category (default variant)",
        "",
        "| Mode | " + " | ".join(f"{c} ({sum(q['category'] == c for q in queries)})" for c in cats)
        + " |",
        "|---|" + "---|" * len(cats),
    ]  # fmt: skip
    for mode in MODES:
        r = by[("default", mode)]
        cells = [
            statistics.fmean(r.per_query[q["id"]]["ndcg@10"] for q in queries if q["category"] == c)
            for c in cats
        ]
        out.append(f"| {mode} | " + " | ".join(f"{v:.3f}" for v in cells) + " |")
    variants = sorted({r.variant for r in runs}, key=VARIANTS.index)
    if len(variants) > 1:
        out += [
            "",
            "## Ablations (nDCG@10 / Recall@5)",
            "",
            "| Mode | " + " | ".join(variants) + " |",
            "|---|" + "---|" * len(variants),
        ]
        for mode in MODES:
            pairs: list[str] = []
            for v in variants:
                m = mean(list(by[(v, mode)].per_query.values()))
                pairs.append(f"{m['ndcg@10']:.3f} / {m['recall@5']:.3f}")
            out.append(f"| {mode} | " + " | ".join(pairs) + " |")
        out += [
            "",
            "`no_prefix`: queries embedded without bge's instruction (BM25 is unaffected). "
            "`no_header`: chunks without the `[doc_type | service | fault]` context line.",
        ]
    best = by[("default", "hybrid_rerank")]
    misses = [q for q in queries if best.per_query[q["id"]]["recall@5"] == 0]
    out += [
        "",
        f"## Misses: hybrid_rerank found no grade-2 chunk in the top 5 ({len(misses)} queries)",
        "",
    ]
    for q in misses:
        top = ", ".join(f"`{c}`" for c in best.ranked[q["id"]][:3])
        out.append(f'- **{q["id"]}** ({q["category"]}) "{q["query"]}" → top 3: {top}')
    out += [
        "",
        "## Limitations",
        "",
        "- The queries and the knowledge base were written by the same author (Claude), so "
        "wording overlap may flatter keyword search. Many queries were deliberately "
        "paraphrased to reduce this.",
        "- 60 queries is small: a difference of about 0.03 between modes is within noise.",
        "- Labels are chunk-level judgements by one annotator.",
    ]
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variants", nargs="+", default=list(VARIANTS), choices=VARIANTS)
    args = parser.parse_args()

    raw = QUERIES_FILE.read_bytes()
    queries = json.loads(raw)["queries"]
    url = get_settings().database_url
    reranker = FastEmbedReranker()
    runs: list[Run] = []
    for variant in args.variants:
        retriever = build(variant, url, reranker)
        runs += evaluate(retriever, variant, queries)
    default_chunks = chunk_corpus(load_corpus())
    meta = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "git": _git(),
        "query_set_sha": _sha(raw),
        "corpus_sha": _sha("".join(sorted(c.content_hash for c in default_chunks)).encode()),
        "queries": len(queries),
        "chunks": len(default_chunks),
        "embedder": EMBED_MODEL,
        "reranker": RERANK_MODEL,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "retrieval.md").write_text(report(runs, queries, meta), encoding="utf-8")
    (RESULTS_DIR / "retrieval.json").write_text(
        json.dumps(
            {
                "meta": meta,
                "runs": [
                    {
                        "variant": r.variant,
                        "mode": r.mode,
                        "mean": mean(list(r.per_query.values())),
                        "per_query": r.per_query,
                        "ranked": r.ranked,
                        "latency_ms": [round(x, 1) for x in r.latency_ms],
                    }
                    for r in runs
                ],
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"wrote {RESULTS_DIR / 'retrieval.md'}")


if __name__ == "__main__":
    main()
