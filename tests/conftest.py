"""Shared test doubles for retrieval: no model download and no database needed."""

import hashlib
import re
from collections.abc import Callable, Sequence

import numpy as np
import pytest

from incidentlens.retrieval.chunking import Chunk
from incidentlens.retrieval.models import EMBED_DIM
from incidentlens.retrieval.search import HybridRetriever
from incidentlens.retrieval.store import Filters

_WORD = re.compile(r"[a-z0-9]+")


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


class FakeEmbedder:
    """Bag of hashed words: texts sharing words get similar (normalized) vectors."""

    model_name = "fake-hash-embedder"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(EMBED_DIM, dtype=np.float32)
        for w in _words(text):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % EMBED_DIM] += 1.0
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        return np.array([self._vec(t) for t in texts], dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self._vec(text)


class FakeReranker:
    """Scores a passage by how many distinct query words it contains."""

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        q = set(_words(query))
        return [float(len(q & set(_words(p)))) for p in passages]


class MemoryStore:
    """In-memory ChunkStore with exact cosine search, mirroring PostgresChunkStore."""

    def __init__(self, chunks: list[Chunk], embedder: FakeEmbedder) -> None:
        self._chunks = chunks
        self._vecs = embedder.embed_passages([c.text for c in chunks])

    def all_chunks(self) -> list[Chunk]:
        return sorted(self._chunks, key=lambda c: c.chunk_id)

    def dense_search(self, qvec: np.ndarray, filters: Filters, n: int) -> list[str]:
        if not self._chunks:
            return []
        sims = self._vecs @ qvec
        order = sorted(range(len(self._chunks)), key=lambda i: (-sims[i], self._chunks[i].chunk_id))
        return [self._chunks[i].chunk_id for i in order if filters.match(self._chunks[i])][:n]


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def fake_reranker() -> FakeReranker:
    return FakeReranker()


@pytest.fixture
def make_retriever(
    fake_embedder: FakeEmbedder, fake_reranker: FakeReranker
) -> Callable[..., HybridRetriever]:
    """Build a HybridRetriever over given chunks with the fakes (reranker optional)."""

    def make(chunks: list[Chunk], rerank: bool = True) -> HybridRetriever:
        store = MemoryStore(chunks, fake_embedder)
        return HybridRetriever(store, fake_embedder, fake_reranker if rerank else None)

    return make
