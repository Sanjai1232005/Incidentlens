"""Chunking, RRF, filters, the four search modes and the knowledge tools (fakes only)."""

from collections.abc import Callable
from pathlib import Path

import pytest

from incidentlens.retrieval import tools
from incidentlens.retrieval.chunking import Chunk, chunk_corpus, chunk_document
from incidentlens.retrieval.corpus import Document, load_corpus, parse
from incidentlens.retrieval.search import MODES, HybridRetriever, Mode, rrf
from incidentlens.retrieval.store import Filters

Make = Callable[..., HybridRetriever]


def _doc(tmp_path: Path, name: str, meta: str, body: str) -> Document:
    p = tmp_path / "runbooks" / f"{name}.md"
    p.parent.mkdir(exist_ok=True)
    p.write_text(f"---\n{meta}\n---\n{body}", encoding="utf-8")
    return parse(p)


RUNBOOK = (
    "doc_type: runbook\nservice: all\nfault_type: loss\ntitle: Packet loss\n"
    "source: s\nsynthetic: true"
)


def _chunk(cid: str, text: str, **meta: str | None) -> Chunk:
    m: dict[str, str | None] = {
        "doc_type": "runbook", "service": "all", "fault_type": None, "source_incident": None
    }  # fmt: skip
    m.update(meta)
    return Chunk(
        chunk_id=cid, doc_id=cid.split("#")[0], title=cid, heading="h", text=text,
        doc_type=str(m["doc_type"]), service=str(m["service"]), fault_type=m["fault_type"],
        source_incident=m["source_incident"],
    )  # fmt: skip


CHUNKS = [
    _chunk("runbooks/loss#1", "packet loss: throughput halved, latency seconds", fault_type="loss"),
    _chunk("runbooks/delay#1", "network delay adds 200 ms to every edge", fault_type="delay"),
    _chunk("runbooks/cpu#1", "cpu saturation: cpu up, memory flat", fault_type="cpu"),
    _chunk("services/cartservice#0", "cartservice stores carts in redis", doc_type="service",
           service="cartservice"),
    _chunk("postmortems/loss-a#1", "loss summary: throughput halved on catalog edges",
           doc_type="postmortem", service="productcatalogservice", fault_type="loss",
           source_incident="inc-11111111"),
    _chunk("postmortems/loss-a#2", "loss lesson: throughput halved means packet loss",
           doc_type="postmortem", service="productcatalogservice", fault_type="loss",
           source_incident="inc-11111111"),
    _chunk("postmortems/delay-b#1", "delay summary: edges 200 ms slower",
           doc_type="postmortem", service="emailservice", fault_type="delay",
           source_incident="inc-22222222"),
]  # fmt: skip


# --- chunking ---------------------------------------------------------------------


def test_chunks_split_at_h2_with_overview_and_context_header(tmp_path: Path) -> None:
    body = "# Packet loss\n\nIntro text.\n\n## Signals\n\nA\n\n## Steps\n\nB\n"
    doc = _doc(tmp_path, "loss", RUNBOOK, body)
    chunks = chunk_document(doc)
    assert [c.heading for c in chunks] == ["Overview", "Signals", "Steps"]
    assert [c.chunk_id for c in chunks] == ["runbooks/loss#0", "runbooks/loss#1", "runbooks/loss#2"]
    assert chunks[1].text.startswith("[runbook | fault: loss] Packet loss - Signals\n\nA")
    assert "# Packet loss" not in chunks[0].text  # the H1 title is not repeated as body


def test_content_hash_tracks_text_and_metadata(tmp_path: Path) -> None:
    a = chunk_document(_doc(tmp_path, "x", RUNBOOK, "## S\n\nA\n"))[0]
    b = chunk_document(_doc(tmp_path, "x", RUNBOOK, "## S\n\nA changed\n"))[0]
    c = chunk_document(_doc(tmp_path, "x", RUNBOOK.replace("loss", "delay"), "## S\n\nA\n"))[0]
    assert len({a.content_hash, b.content_hash, c.content_hash}) == 3


def test_real_corpus_chunks_are_unique_and_bounded() -> None:
    chunks = chunk_corpus(load_corpus())
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert max(len(c.text.split()) for c in chunks) < 350  # well under bge's 512 tokens


# --- fusion and filters -----------------------------------------------------------


def test_rrf_rewards_agreement() -> None:
    fused = dict(rrf([["a", "b", "c"], ["b", "c", "a"]]))
    assert fused["b"] > fused["a"] > fused["c"]
    assert rrf([["x"], ["y"]])[0][0] == "x"  # tie broken by ID: deterministic


def test_filters() -> None:
    pm = CHUNKS[4]
    assert Filters(service="productcatalogservice").match(pm)
    assert Filters(service="productcatalogservice").match(CHUNKS[0])  # general docs too
    assert not Filters(service="emailservice").match(pm)
    assert not Filters(doc_type="runbook").match(pm)
    assert Filters(fault_type="loss", doc_type="postmortem").match(pm)


# --- search -------------------------------------------------------------------------


@pytest.mark.parametrize("mode", MODES)
def test_every_mode_finds_the_obvious_match(make_retriever: Make, mode: Mode) -> None:
    hits = make_retriever(CHUNKS).search("cartservice redis carts", k=3, mode=mode)
    assert hits[0].chunk.chunk_id == "services/cartservice#0"


@pytest.mark.parametrize("mode", MODES)
def test_filters_apply_in_every_mode(make_retriever: Make, mode: Mode) -> None:
    hits = make_retriever(CHUNKS).search(
        "throughput halved", k=5, mode=mode, filters=Filters(doc_type="postmortem")
    )
    assert hits and all(h.chunk.doc_type == "postmortem" for h in hits)


def test_rerank_reorders_fused_candidates(make_retriever: Make) -> None:
    q = "packet loss throughput halved latency seconds"
    hits = make_retriever(CHUNKS).search(q, k=1)
    assert hits[0].chunk.chunk_id == "runbooks/loss#1"  # contains all five query words


def test_reranker_missing_falls_back_to_rrf(make_retriever: Make) -> None:
    r = make_retriever(CHUNKS, rerank=False)
    assert [h.chunk.chunk_id for h in r.search("delay 200 ms")] == [
        h.chunk.chunk_id for h in r.search("delay 200 ms", mode="hybrid")
    ]


def test_query_of_only_stopwords_is_safe(make_retriever: Make) -> None:
    assert make_retriever(CHUNKS).bm25("the and of", Filters()) == []


def test_empty_store(make_retriever: Make) -> None:
    r = make_retriever([])
    assert r.size == 0 and r.search("anything") == []


# --- knowledge tools ----------------------------------------------------------------


def test_search_knowledge_output(make_retriever: Make) -> None:
    r = make_retriever(CHUNKS)
    out = tools.search_knowledge(r, "throughput halved", fault_type="loss", k=2)
    assert out["filters"] == {"fault_type": "loss"}
    assert len(out["results"]) == 2
    assert all(r["fault_type"] == "loss" for r in out["results"])
    assert "not evidence" in out["note"]


def test_long_text_is_cut(make_retriever: Make) -> None:
    long = _chunk("runbooks/long#1", "header\n\n" + "word " * 1000)
    out = tools.search_knowledge(make_retriever([long]), "word", k=1)
    text = out["results"][0]["text"]
    assert len(text) <= tools.MAX_CHARS + 4 and text.endswith("...")
    assert not text.startswith("header")  # the context header is stripped


def test_find_similar_incidents_one_entry_per_incident(make_retriever: Make) -> None:
    out = tools.find_similar_incidents(make_retriever(CHUNKS), "throughput halved loss", k=3)
    incs = out["incidents"]
    assert [i["past_incident"] for i in incs] == ["inc-11111111", "inc-22222222"]
    assert incs[0]["fault_type"] == "loss"
    assert incs[0]["root_cause_service"] == "productcatalogservice"


def test_lazy_retriever_builds_once(make_retriever: Make) -> None:
    calls = []

    def factory() -> HybridRetriever:
        calls.append(1)
        return make_retriever(CHUNKS)

    lazy = tools.LazyRetriever(factory)
    assert calls == []
    assert lazy.get() is lazy.get()
    assert calls == [1]
