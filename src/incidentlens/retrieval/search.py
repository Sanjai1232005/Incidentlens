"""Hybrid retrieval: BM25 + dense vectors, fused with RRF, then cross-encoder rerank.

    keyword (BM25, top 30) ─┐
                            ├─ Reciprocal Rank Fusion ─ top 20 ─ cross-encoder ─ top k
    dense (pgvector, top 30)┘

Modes, for the Day 9 comparison: "bm25", "dense", "hybrid" (RRF only) and
"hybrid_rerank" (the default). Metadata filters apply to both lists before fusion.
"""

from dataclasses import dataclass
from typing import Literal

import bm25s

from incidentlens.retrieval.chunking import Chunk
from incidentlens.retrieval.models import Embedder, Reranker
from incidentlens.retrieval.store import ChunkStore, Filters

Mode = Literal["bm25", "dense", "hybrid", "hybrid_rerank"]
MODES: tuple[Mode, ...] = ("bm25", "dense", "hybrid", "hybrid_rerank")
CANDIDATES = 30  # per method
RERANK_POOL = 20  # fused candidates the cross-encoder re-scores
RRF_K = 60  # the standard constant from Cormack et al. (2009)


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


def rrf(rankings: list[list[str]], k: int = RRF_K) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion: each list gives an item 1 / (k + rank). Ties by ID."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, cid in enumerate(ranking, 1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def _tokenize(texts: list[str]) -> list[list[str]]:
    tokens = bm25s.tokenize(texts, stopwords="en", show_progress=False, return_ids=False)
    return [list(t) for t in tokens]


class HybridRetriever:
    def __init__(self, store: ChunkStore, embedder: Embedder, reranker: Reranker | None) -> None:
        self._store = store
        self._embedder = embedder
        self._reranker = reranker
        self._chunks = store.all_chunks()
        self._by_id = {c.chunk_id: c for c in self._chunks}
        self._bm25 = bm25s.BM25()
        if self._chunks:
            self._bm25.index(_tokenize([c.text for c in self._chunks]), show_progress=False)

    @property
    def size(self) -> int:
        return len(self._chunks)

    @property
    def chunks(self) -> list[Chunk]:
        return list(self._chunks)

    def bm25(self, query: str, filters: Filters, n: int = CANDIDATES) -> list[str]:
        tokens = _tokenize([query])[0]
        if not self._chunks or not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        order = sorted(range(len(self._chunks)), key=lambda i: (-scores[i], i))
        return [
            self._chunks[i].chunk_id
            for i in order
            if scores[i] > 0 and filters.match(self._chunks[i])
        ][:n]

    def dense(self, query: str, filters: Filters, n: int = CANDIDATES) -> list[str]:
        return self._store.dense_search(self._embedder.embed_query(query), filters, n)

    def search(
        self,
        query: str,
        k: int = 5,
        filters: Filters | None = None,
        mode: Mode = "hybrid_rerank",
    ) -> list[Hit]:
        if not self._chunks:
            return []
        f = filters or Filters()
        if mode == "bm25":
            ranked = [(cid, 1.0 / r) for r, cid in enumerate(self.bm25(query, f), 1)]
        elif mode == "dense":
            ranked = [(cid, 1.0 / r) for r, cid in enumerate(self.dense(query, f), 1)]
        else:
            ranked = rrf([self.bm25(query, f), self.dense(query, f)])
        if mode == "hybrid_rerank" and self._reranker is not None and ranked:
            pool = [self._by_id[cid] for cid, _ in ranked[:RERANK_POOL]]
            scores = self._reranker.score(query, [c.text for c in pool])
            reranked = sorted(zip(pool, scores, strict=True), key=lambda p: (-p[1], p[0].chunk_id))
            return [Hit(c, s) for c, s in reranked[:k]]
        return [Hit(self._by_id[cid], s) for cid, s in ranked[:k]]
