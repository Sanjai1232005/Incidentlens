"""The public site's results file must never contain the answers."""

import json
from pathlib import Path

from eval.export_results import export


def test_export_has_summaries_but_no_answers(tmp_path: Path) -> None:
    meta = {"config": "C1", "split": "test", "git_sha": "abc"}
    rows = [{"incident_id": "inc-1", "true_service": "cartservice", "true_fault": "cpu"}]
    record = {"meta": meta, "summary": {"ac@1": 0.5}, "rows": rows}
    (tmp_path / "C1_test_20260101T000000.json").write_text(json.dumps(record))
    out = tmp_path / "results.json"
    assert export(tmp_path, out) == 1
    text = out.read_text(encoding="utf-8")
    assert json.loads(text)[0]["summary"] == {"ac@1": 0.5}
    assert "true_" not in text and "cartservice" not in text
