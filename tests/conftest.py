"""Shared test fixtures: retrieval doubles (no models, no database) and a synthetic incident."""

import hashlib
import json
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from incidentlens.retrieval.chunking import Chunk
from incidentlens.retrieval.models import EMBED_DIM
from incidentlens.retrieval.search import HybridRetriever
from incidentlens.retrieval.store import Filters

SYNTH_IID = "inc-0000beef"
SYNTH_FAULT = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)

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


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """A synthetic incident: paymentservice CPU jumps 10x at the fault (12:00), now = 12:05;
    rows after now exist on disk (logs say FUTURE) and must never be returned."""
    rng = np.random.default_rng(0)
    f = SYNTH_FAULT
    ts = pd.date_range(f - timedelta(minutes=15), f + timedelta(minutes=10), freq="1s")
    after = ts >= pd.Timestamp(SYNTH_FAULT)
    metrics = pd.concat(
        [
            pd.DataFrame(
                {"ts": ts, "service": "paymentservice", "metric": "cpu",
                 "value": np.where(after, 1.0, 0.1) + rng.normal(0, 0.01, len(ts))}
            ),
            pd.DataFrame(
                {"ts": ts, "service": "cartservice", "metric": "cpu",
                 "value": 0.2 + rng.normal(0, 0.01, len(ts))}
            ),
        ]
    )  # fmt: skip
    logs = pd.DataFrame(
        {
            "ts": ts,
            "service": "cartservice",
            "message": ["FUTURE row" if t > f + timedelta(minutes=5) else "ok" for t in ts],
        }
    )
    traces = pd.DataFrame(
        {"ts": ts, "trace_id": [f"t{i}" for i in range(len(ts))],
         "span_id": [f"s{i}" for i in range(len(ts))], "parent_span_id": None,
         "service": "frontend", "duration_us": 1000, "status_code": 0}
    )  # fmt: skip
    d = tmp_path / SYNTH_IID
    d.mkdir()
    metrics.to_parquet(d / "metrics.parquet", index=False)
    logs.to_parquet(d / "logs.parquet", index=False)
    traces.to_parquet(d / "traces.parquet", index=False)
    manifest = {
        "incident_id": SYNTH_IID,
        "system": "online-boutique",
        "split": "dev",
        "time_end": (SYNTH_FAULT + timedelta(minutes=10)).isoformat(),
        "fault_ts": SYNTH_FAULT.isoformat(),
        "services": ["cartservice", "frontend", "paymentservice"],
    }
    (d / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "not-an-incident").mkdir()
    return tmp_path
