"""Load knowledge/ into Postgres: chunk, embed (only what changed), store.

uv run python -m incidentlens.retrieval.ingest
uv run python -m incidentlens.retrieval.ingest --query "throughput halved, CPU down"
"""

import argparse
import time

from incidentlens.config import get_settings
from incidentlens.retrieval.chunking import chunk_corpus
from incidentlens.retrieval.corpus import load_corpus
from incidentlens.retrieval.models import FastEmbedEmbedder, FastEmbedReranker
from incidentlens.retrieval.search import HybridRetriever
from incidentlens.retrieval.store import PostgresChunkStore, connect, ingest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", help="run one search after ingesting")
    args = parser.parse_args()

    url = get_settings().database_url
    docs = load_corpus()
    chunks = chunk_corpus(docs)
    embedder = FastEmbedEmbedder()
    t0 = time.perf_counter()
    with connect(url) as conn:
        r = ingest(conn, chunks, embedder)
    print(
        f"{len(docs)} docs, {len(chunks)} chunks: embedded {r.embedded}, unchanged "
        f"{r.unchanged}, deleted {r.deleted} ({time.perf_counter() - t0:.1f}s)"
    )
    if args.query:
        retriever = HybridRetriever(PostgresChunkStore(url), embedder, FastEmbedReranker())
        for h in retriever.search(args.query):
            print(f"  {h.score:7.3f}  {h.chunk.chunk_id}  ({h.chunk.heading})")


if __name__ == "__main__":
    main()
