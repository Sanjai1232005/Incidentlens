"""The real ONNX models (downloads ~150 MB once). Skipped in CI: pytest -m "not models"."""

import numpy as np
import pytest

from incidentlens.retrieval.models import EMBED_DIM, FastEmbedEmbedder, FastEmbedReranker

pytestmark = pytest.mark.models


def test_embedder_shape_and_similarity() -> None:
    e = FastEmbedEmbedder()
    docs = e.embed_passages(["packet loss halves throughput", "the cart is stored in redis"])
    q = e.embed_query("dropped packets reduce throughput")
    assert docs.shape == (2, EMBED_DIM)
    assert np.allclose(np.linalg.norm(docs, axis=1), 1.0, atol=1e-3)
    assert float(docs[0] @ q) > float(docs[1] @ q)


def test_reranker_prefers_relevant_passage() -> None:
    scores = FastEmbedReranker().score(
        "how to tell network delay from packet loss",
        ["Delay adds a fixed time; loss adds seconds and cuts throughput.", "Redis stores carts."],
    )
    assert scores[0] > scores[1]
