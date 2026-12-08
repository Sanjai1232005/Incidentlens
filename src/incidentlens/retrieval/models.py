"""Embedding and reranking models, both small and CPU-only (ONNX via fastembed).

- Embedder: BAAI/bge-small-en-v1.5, 384-dim vectors, normalized.
- Reranker: ms-marco-MiniLM-L-6-v2 cross-encoder; scores (query, passage) pairs.

Models download once (~150 MB total) into .cache/fastembed. Tests use the fakes
in tests/ through the same Protocols, so they need no download.
"""

from collections.abc import Sequence
from typing import Protocol

import numpy as np

from incidentlens.data.paths import ROOT

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
EMBED_DIM = 384
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
CACHE_DIR = ROOT / ".cache" / "fastembed"
# bge's recommended instruction for short queries against longer passages.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    model_name: str

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray: ...
    def embed_query(self, text: str) -> np.ndarray: ...


class Reranker(Protocol):
    def score(self, query: str, passages: Sequence[str]) -> list[float]: ...


class FastEmbedEmbedder:
    model_name = EMBED_MODEL

    def __init__(self, query_prefix: str = QUERY_PREFIX) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(EMBED_MODEL, cache_dir=str(CACHE_DIR))
        self._prefix = query_prefix

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        return np.array(list(self._model.embed(list(texts))), dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return np.array(next(iter(self._model.embed([self._prefix + text]))), dtype=np.float32)


class FastEmbedReranker:
    def __init__(self) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model = TextCrossEncoder(RERANK_MODEL, cache_dir=str(CACHE_DIR))

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, list(passages))]
