"""The knowledge-base corpus: markdown files with a small front-matter header.

    ---
    doc_type: runbook
    service: all
    fault_type: cpu
    title: ...
    ---
    # Heading
    ...

Front matter is flat `key: value` lines, so no YAML library is needed. Day 8
ingestion splits each document by heading and stores these fields as metadata.
"""

from dataclasses import dataclass, field
from pathlib import Path

from incidentlens.data.paths import ROOT

KNOWLEDGE_DIR = ROOT / "knowledge"
SECTIONS = ("services", "runbooks", "postmortems")
DOC_TYPES = {"architecture", "service", "runbook", "postmortem"}
FAULT_TYPES = {"cpu", "memory", "disk", "delay", "loss", "socket"}
SERVICES = {
    "adservice",
    "cartservice",
    "checkoutservice",
    "currencyservice",
    "emailservice",
    "frontend",
    "paymentservice",
    "productcatalogservice",
    "recommendationservice",
    "redis",
    "shippingservice",
}
REQUIRED = ("doc_type", "service", "title", "source", "synthetic")


class CorpusError(ValueError):
    pass


@dataclass(frozen=True)
class Document:
    path: Path
    meta: dict[str, str]
    body: str
    doc_id: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "doc_id", f"{self.path.parent.name}/{self.path.stem}")


def parse(path: Path) -> Document:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise CorpusError(f"{path.name}: missing front matter")
    try:
        header, body = text[4:].split("\n---\n", 1)
    except ValueError:
        raise CorpusError(f"{path.name}: unterminated front matter") from None
    meta: dict[str, str] = {}
    for line in header.splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            raise CorpusError(f"{path.name}: bad front-matter line {line!r}")
        meta[key.strip()] = value.strip()
    validate(path.name, meta)
    return Document(path, meta, body.strip())


def validate(name: str, meta: dict[str, str]) -> None:
    missing = [k for k in REQUIRED if not meta.get(k)]
    if missing:
        raise CorpusError(f"{name}: missing {missing}")
    if meta["doc_type"] not in DOC_TYPES:
        raise CorpusError(f"{name}: unknown doc_type {meta['doc_type']!r}")
    if meta["service"] != "all" and meta["service"] not in SERVICES:
        raise CorpusError(f"{name}: unknown service {meta['service']!r}")
    fault = meta.get("fault_type")
    if meta["doc_type"] in {"runbook", "postmortem"} and fault not in FAULT_TYPES:
        raise CorpusError(f"{name}: runbooks and postmortems need a valid fault_type")
    if meta["doc_type"] == "postmortem" and not meta.get("source_incident"):
        raise CorpusError(f"{name}: postmortem needs source_incident")


def load_corpus(root: Path = KNOWLEDGE_DIR) -> list[Document]:
    return [parse(p) for section in SECTIONS for p in sorted((root / section).glob("*.md"))]
