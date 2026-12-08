"""The retrieval query set and its metrics (no models needed)."""

import json
from collections import Counter

import pytest

from eval.retrieval_eval import (
    QUERIES_FILE,
    LabelError,
    ndcg,
    query_metrics,
    resolve,
    resolve_query,
)
from incidentlens.retrieval.chunking import chunk_corpus
from incidentlens.retrieval.corpus import load_corpus

QUERIES = json.loads(QUERIES_FILE.read_text(encoding="utf-8"))["queries"]


def test_query_set_shape() -> None:
    assert len(QUERIES) == 60
    assert len({q["id"] for q in QUERIES}) == 60
    assert len({q["query"].lower() for q in QUERIES}) == 60
    assert min(Counter(q["category"] for q in QUERIES).values()) >= 6
    for q in QUERIES:
        assert 2 in q["relevant"].values(), q["id"]  # every query has a direct answer
        assert q["hard_negatives"], q["id"]


@pytest.mark.parametrize("with_header", [True, False])
def test_every_label_resolves_to_one_chunk(with_header: bool) -> None:
    chunks = chunk_corpus(load_corpus(), with_header)
    for q in QUERIES:
        resolve_query(q, chunks)  # raises LabelError on a bad or ambiguous label


def test_resolve_rejects_unknown_and_ambiguous() -> None:
    chunks = chunk_corpus(load_corpus())
    with pytest.raises(LabelError):
        resolve("runbooks/cpu#Nonexistent", chunks)
    with pytest.raises(LabelError):
        resolve("runbooks/cpu#", chunks)  # empty prefix matches every section


def test_metrics() -> None:
    grades = {"a": 2, "b": 1, "c": 2}
    m = query_metrics(["x", "a", "b", "y", "z", "c"], grades, {"x"})
    assert m["recall@5"] == 0.5  # a found, c at rank 6
    assert m["mrr"] == 0.5
    assert m["hit@1"] == 0.0 and m["hardneg@1"] == 1.0
    assert ndcg(["a", "c", "b"], grades) == pytest.approx(1.0)
    assert ndcg([], grades) == 0.0
    assert 0 < m["ndcg@10"] < 1
