"""Knowledge tools exposed over MCP: search_knowledge and find_similar_incidents.

Output stays compact: at most 8 chunks, each cut to MAX_CHARS, without the context
header (its fields are returned separately).
"""

import threading
from collections.abc import Callable
from typing import Any, Literal

from incidentlens.retrieval.search import Hit, HybridRetriever
from incidentlens.retrieval.store import Filters

MAX_CHARS = 700
NOTE = (
    "Curated reference material and postmortems of past (training) incidents. Use it to "
    "interpret evidence; it is not evidence about the current incident."
)
DocType = Literal["architecture", "service", "runbook", "postmortem"]
FaultType = Literal["cpu", "memory", "disk", "delay", "loss", "socket"]
Service = Literal[
    "adservice", "cartservice", "checkoutservice", "currencyservice", "emailservice",
    "frontend", "paymentservice", "productcatalogservice", "recommendationservice", "redis",
    "shippingservice",
]  # fmt: skip


def _body(hit: Hit) -> str:
    body = hit.chunk.text.split("\n\n", 1)[-1]
    return body if len(body) <= MAX_CHARS else body[:MAX_CHARS].rsplit(" ", 1)[0] + " ..."


def search_knowledge(
    retriever: HybridRetriever,
    query: str,
    service: str | None = None,
    doc_type: str | None = None,
    fault_type: str | None = None,
    k: int = 5,
) -> dict[str, Any]:
    filters = Filters(service=service, doc_type=doc_type, fault_type=fault_type)
    hits = retriever.search(query, k=k, filters=filters)
    return {
        "tool": "search_knowledge",
        "query": query,
        "filters": {k_: v for k_, v in vars(filters).items() if v is not None},
        "note": NOTE,
        "results": [
            {
                "chunk_id": h.chunk.chunk_id,
                "doc_type": h.chunk.doc_type,
                "service": h.chunk.service,
                "fault_type": h.chunk.fault_type,
                "title": h.chunk.title,
                "section": h.chunk.heading,
                "score": round(h.score, 3),
                "text": _body(h),
            }
            for h in hits
        ],
    }


def find_similar_incidents(retriever: HybridRetriever, symptoms: str, k: int = 3) -> dict[str, Any]:
    """Past (train) incidents whose postmortems best match the symptoms, one entry per
    incident, with the section that matched best."""
    hits = retriever.search(symptoms, k=k * 6, filters=Filters(doc_type="postmortem"))
    best: dict[str, Hit] = {}
    for h in hits:  # already best-first
        best.setdefault(h.chunk.doc_id, h)
    return {
        "tool": "find_similar_incidents",
        "symptoms": symptoms,
        "note": NOTE,
        "incidents": [
            {
                "postmortem": h.chunk.doc_id,
                "past_incident": h.chunk.source_incident,
                "root_cause_service": h.chunk.service,
                "fault_type": h.chunk.fault_type,
                "title": h.chunk.title,
                "matched_section": h.chunk.heading,
                "score": round(h.score, 3),
                "text": _body(h),
            }
            for h in list(best.values())[:k]
        ],
    }


class LazyRetriever:
    """Builds the retriever (models + database) on first use, once, thread-safely.
    The MCP server starts instantly and telemetry tools work even without Postgres."""

    def __init__(self, factory: Callable[[], HybridRetriever]) -> None:
        self._factory = factory
        self._retriever: HybridRetriever | None = None
        self._lock = threading.Lock()

    def get(self) -> HybridRetriever:
        with self._lock:
            if self._retriever is None:
                self._retriever = self._factory()
            return self._retriever


def default_retriever() -> HybridRetriever:
    from incidentlens.config import get_settings
    from incidentlens.retrieval.models import FastEmbedEmbedder, FastEmbedReranker
    from incidentlens.retrieval.store import PostgresChunkStore

    store = PostgresChunkStore(get_settings().database_url)
    return HybridRetriever(store, FastEmbedEmbedder(), FastEmbedReranker())
