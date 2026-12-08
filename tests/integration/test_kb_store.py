"""kb_chunks in Postgres: idempotent ingestion and filtered vector search.

Runs in a throwaway schema, so the real knowledge base table is never touched.
"""

import uuid
from collections.abc import Iterator
from dataclasses import replace

import psycopg
import pytest

from incidentlens.config import get_settings
from incidentlens.retrieval.chunking import Chunk, chunk_corpus
from incidentlens.retrieval.corpus import load_corpus
from incidentlens.retrieval.models import Embedder, Reranker
from incidentlens.retrieval.search import HybridRetriever
from incidentlens.retrieval.store import Filters, PostgresChunkStore, connect, ingest

pytestmark = pytest.mark.integration


@pytest.fixture
def schema() -> Iterator[str]:
    name = f"test_kb_{uuid.uuid4().hex[:8]}"
    yield name
    with psycopg.connect(get_settings().database_url, autocommit=True) as conn:
        conn.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')


@pytest.fixture
def chunks() -> list[Chunk]:
    return chunk_corpus(load_corpus())


def test_ingest_is_idempotent(schema: str, chunks: list[Chunk], fake_embedder: Embedder) -> None:
    url = get_settings().database_url
    with connect(url, schema) as conn:
        first = ingest(conn, chunks, fake_embedder)
        again = ingest(conn, chunks, fake_embedder)
        edited = [replace(chunks[0], text=chunks[0].text + " edited"), *chunks[1:-1]]
        third = ingest(conn, edited, fake_embedder)
        (count,) = conn.execute("SELECT count(*) FROM kb_chunks").fetchone() or (0,)
    assert (first.embedded, first.unchanged, first.deleted) == (len(chunks), 0, 0)
    assert (again.embedded, again.unchanged, again.deleted) == (0, len(chunks), 0)
    assert (third.embedded, third.deleted) == (1, 1)
    assert count == len(chunks) - 1


def test_model_change_reembeds_everything(
    schema: str, chunks: list[Chunk], fake_embedder: Embedder
) -> None:
    url = get_settings().database_url
    with connect(url, schema) as conn:
        ingest(conn, chunks[:5], fake_embedder)
        fake_embedder.model_name = "another-model"
        assert ingest(conn, chunks[:5], fake_embedder).embedded == 5


def test_dense_search_filters_and_round_trip(
    schema: str, chunks: list[Chunk], fake_embedder: Embedder, fake_reranker: Reranker
) -> None:
    url = get_settings().database_url
    with connect(url, schema) as conn:
        ingest(conn, chunks, fake_embedder)
    store = PostgresChunkStore(url, schema)
    try:
        assert store.all_chunks() == sorted(chunks, key=lambda c: c.chunk_id)
        q = fake_embedder.embed_query("socket count jumped")
        ids = store.dense_search(q, Filters(doc_type="runbook", fault_type="socket"), 10)
        assert ids and all(i.startswith("runbooks/socket#") for i in ids)
        svc = store.dense_search(q, Filters(service="emailservice"), 300)
        by_id = {c.chunk_id: c for c in chunks}
        assert {by_id[i].service for i in svc} <= {"emailservice", "all"}
        hits = HybridRetriever(store, fake_embedder, fake_reranker).search("socket", k=3)
        assert len(hits) == 3
    finally:
        store.close()
