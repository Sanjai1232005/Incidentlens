"""Split knowledge documents into chunks at their `##` headings.

Each chunk keeps its document's metadata and starts with "<title> - <heading>", so
both search methods see what the chunk is about even when the body alone is vague.
"""

import hashlib
import re
from dataclasses import dataclass

from incidentlens.retrieval.corpus import Document

_H2 = re.compile(r"^## +(.+)$", re.MULTILINE)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    doc_type: str
    service: str
    fault_type: str | None
    source_incident: str | None
    title: str
    heading: str
    text: str

    @property
    def content_hash(self) -> str:
        """Changes whenever the text or any metadata changes, so ingestion re-embeds it."""
        parts = [
            self.doc_id,
            self.doc_type,
            self.service,
            self.fault_type or "",
            self.source_incident or "",
            self.text,
        ]
        return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def _sections(body: str) -> list[tuple[str, str]]:
    """[(heading, text)], with the text before the first `##` under 'Overview'."""
    marks = list(_H2.finditer(body))
    intro = body[: marks[0].start()] if marks else body
    intro = re.sub(r"^# .*$", "", intro, count=1, flags=re.MULTILINE).strip()
    out = [("Overview", intro)] if intro else []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        text = body[m.end() : end].strip()
        if text:
            out.append((m.group(1).strip(), text))
    return out


def context_header(meta: dict[str, str]) -> str:
    """One line placed before every chunk, so even a small section (a timeline, a
    remediation list) says which kind of document, service and fault it belongs to."""
    parts = [meta["doc_type"]]
    if meta["service"] != "all":
        parts.append(f"service: {meta['service']}")
    if meta.get("fault_type"):
        parts.append(f"fault: {meta['fault_type']}")
    return f"[{' | '.join(parts)}] {meta['title']}"


def chunk_document(doc: Document, with_header: bool = True) -> list[Chunk]:
    """`with_header=False` exists only for the Day 9 ablation (title + heading only)."""
    m = doc.meta
    header = context_header(m) if with_header else m["title"]
    return [
        Chunk(
            chunk_id=f"{doc.doc_id}#{i}",
            doc_id=doc.doc_id,
            doc_type=m["doc_type"],
            service=m["service"],
            fault_type=m.get("fault_type"),
            source_incident=m.get("source_incident"),
            title=m["title"],
            heading=heading,
            text=f"{header} - {heading}\n\n{text}",
        )
        for i, (heading, text) in enumerate(_sections(doc.body))
    ]


def chunk_corpus(docs: list[Document], with_header: bool = True) -> list[Chunk]:
    return [c for d in docs for c in chunk_document(d, with_header)]
