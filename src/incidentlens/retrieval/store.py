"""Knowledge chunks and their vectors in Postgres (pgvector).

Ingestion is idempotent: a chunk is re-embedded only if its content hash or the
embedding model changed, and chunks whose source text was removed are deleted.
Dense search is an exact cosine scan: with a few hundred chunks it is fast and,
unlike an approximate index, never misses a neighbour.
"""

from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np
import psycopg
from pgvector.psycopg import register_vector

from incidentlens.retrieval.chunking import Chunk
from incidentlens.retrieval.models import EMBED_DIM, Embedder

SCHEMA = f"""
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS kb_chunks (
    chunk_id        text PRIMARY KEY,
    doc_id          text NOT NULL,
    doc_type        text NOT NULL,
    service         text NOT NULL,
    fault_type      text,
    source_incident text,
    title           text NOT NULL,
    heading         text NOT NULL,
    text            text NOT NULL,
    content_hash    text NOT NULL,
    embedding_model text NOT NULL,
    embedding       vector({EMBED_DIM}) NOT NULL,
    updated_at      timestamptz NOT NULL DEFAULT now()
);
"""

COLUMNS = "chunk_id, doc_id, doc_type, service, fault_type, source_incident, title, heading, text"


@dataclass(frozen=True)
class Filters:
    """`service` matches documents about that service and general ones (service 'all')."""

    service: str | None = None
    doc_type: str | None = None
    fault_type: str | None = None

    def match(self, c: Chunk) -> bool:
        return (
            (self.service is None or c.service in (self.service, "all"))
            and (self.doc_type is None or c.doc_type == self.doc_type)
            and (self.fault_type is None or c.fault_type == self.fault_type)
        )


class ChunkStore(Protocol):
    def all_chunks(self) -> list[Chunk]: ...
    def dense_search(self, qvec: np.ndarray, filters: Filters, n: int) -> list[str]: ...


@dataclass
class IngestReport:
    embedded: int
    unchanged: int
    deleted: int


def connect(url: str, schema: str | None = None) -> psycopg.Connection[Any]:
    """`schema` puts kb_chunks in its own Postgres schema (tests use a throwaway one)."""
    options = f"-c search_path={schema},public" if schema else ""
    conn = psycopg.connect(url, connect_timeout=5, autocommit=True, options=options)
    if schema:
        conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
    conn.execute(SCHEMA)
    register_vector(conn)
    return conn


def ingest(conn: psycopg.Connection[Any], chunks: list[Chunk], embedder: Embedder) -> IngestReport:
    existing = dict(
        conn.execute(
            "SELECT chunk_id, content_hash || '|' || embedding_model FROM kb_chunks"
        ).fetchall()
    )
    todo = [
        c for c in chunks if existing.get(c.chunk_id) != f"{c.content_hash}|{embedder.model_name}"
    ]
    vectors = (
        embedder.embed_passages([c.text for c in todo])
        if todo
        else np.empty((0, EMBED_DIM), dtype=np.float32)
    )
    with conn.transaction():
        for c, v in zip(todo, vectors, strict=True):
            conn.execute(
                f"""INSERT INTO kb_chunks ({COLUMNS}, content_hash, embedding_model, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (chunk_id) DO UPDATE SET
                  doc_id = EXCLUDED.doc_id, doc_type = EXCLUDED.doc_type,
                  service = EXCLUDED.service, fault_type = EXCLUDED.fault_type,
                  source_incident = EXCLUDED.source_incident, title = EXCLUDED.title,
                  heading = EXCLUDED.heading, text = EXCLUDED.text,
                  content_hash = EXCLUDED.content_hash,
                  embedding_model = EXCLUDED.embedding_model,
                  embedding = EXCLUDED.embedding, updated_at = now()""",
                (
                    c.chunk_id, c.doc_id, c.doc_type, c.service, c.fault_type,
                    c.source_incident, c.title, c.heading, c.text, c.content_hash,
                    embedder.model_name, np.asarray(v, dtype=np.float32),
                ),
            )  # fmt: skip
        stale = sorted(set(existing) - {c.chunk_id for c in chunks})
        if stale:
            conn.execute("DELETE FROM kb_chunks WHERE chunk_id = ANY(%s)", (stale,))
    return IngestReport(len(todo), len(chunks) - len(todo), len(stale))


class PostgresChunkStore:
    """Keeps one autocommit connection open, so searches don't pay for a new connection."""

    def __init__(self, url: str, schema: str | None = None) -> None:
        self._url = url
        self._schema = schema
        self._conn: psycopg.Connection[Any] | None = None

    def _connection(self) -> psycopg.Connection[Any]:
        if self._conn is None or self._conn.closed:
            self._conn = connect(self._url, self._schema)
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()

    def all_chunks(self) -> list[Chunk]:
        rows = (
            self._connection()
            .execute(f"SELECT {COLUMNS} FROM kb_chunks ORDER BY chunk_id")
            .fetchall()
        )
        return [Chunk(*r) for r in rows]

    def dense_search(self, qvec: np.ndarray, filters: Filters, n: int) -> list[str]:
        rows = (
            self._connection()
            .execute(
                """SELECT chunk_id FROM kb_chunks
            WHERE (%(service)s::text IS NULL OR service IN (%(service)s, 'all'))
              AND (%(doc_type)s::text IS NULL OR doc_type = %(doc_type)s)
              AND (%(fault_type)s::text IS NULL OR fault_type = %(fault_type)s)
            ORDER BY embedding <=> %(q)s, chunk_id
            LIMIT %(n)s""",
                {
                    "service": filters.service,
                    "doc_type": filters.doc_type,
                    "fault_type": filters.fault_type,
                    "q": np.asarray(qvec, dtype=np.float32),
                    "n": n,
                },
            )
            .fetchall()
        )
        return [r[0] for r in rows]
