"""Guards on the knowledge base: valid metadata and no dev/test leakage.

The KB may describe train incidents only. Any incident ID written anywhere in
knowledge/ must be a train ID, and raw case names (which contain the answer)
must never appear.
"""

import json
import re
from collections import Counter
from pathlib import Path

import pytest

from incidentlens.data.paths import SPLITS_FILE
from incidentlens.retrieval.corpus import KNOWLEDGE_DIR, CorpusError, load_corpus, parse

ALL_MD = sorted(KNOWLEDGE_DIR.rglob("*.md"))


def test_corpus_loads_and_has_every_section() -> None:
    docs = load_corpus()
    kinds = Counter(d.meta["doc_type"] for d in docs)
    assert kinds["service"] >= 10
    assert kinds["runbook"] == 6
    assert kinds["postmortem"] >= 12
    assert len({d.doc_id for d in docs}) == len(docs)


def test_one_runbook_per_fault_type() -> None:
    runbooks = [d for d in load_corpus() if d.meta["doc_type"] == "runbook"]
    assert sorted(d.meta["fault_type"] for d in runbooks) == sorted(
        ["cpu", "memory", "disk", "delay", "loss", "socket"]
    )


def test_only_train_incidents_are_mentioned() -> None:
    splits = json.loads(SPLITS_FILE.read_text())
    train, held_out = set(splits["train"]), set(splits["dev"]) | set(splits["test"])
    for path in ALL_MD:
        mentioned = set(re.findall(r"inc-[0-9a-f]{8}", path.read_text(encoding="utf-8")))
        assert not mentioned & held_out, f"{path.name} mentions a dev/test incident"
        assert mentioned <= train, f"{path.name} mentions an unknown incident"


def test_postmortem_source_is_train() -> None:
    train = set(json.loads(SPLITS_FILE.read_text())["train"])
    for d in load_corpus():
        if d.meta["doc_type"] == "postmortem":
            assert d.meta["source_incident"] in train, d.doc_id


def test_no_raw_case_names() -> None:
    for path in ALL_MD:
        assert "re2ob_" not in path.read_text(encoding="utf-8").lower(), path.name


@pytest.mark.parametrize(
    ("header", "error"),
    [
        ("doc_type: service\nservice: frontend\ntitle: t\nsource: s", "missing"),
        ("doc_type: blog\nservice: frontend\ntitle: t\nsource: s\nsynthetic: true", "doc_type"),
        ("doc_type: service\nservice: nginx\ntitle: t\nsource: s\nsynthetic: true", "service"),
        ("doc_type: runbook\nservice: all\ntitle: t\nsource: s\nsynthetic: true", "fault_type"),
    ],
)
def test_bad_front_matter_rejected(tmp_path: Path, header: str, error: str) -> None:
    p = tmp_path / "x.md"
    p.write_text(f"---\n{header}\n---\n# body\n")
    with pytest.raises(CorpusError, match=error):
        parse(p)
