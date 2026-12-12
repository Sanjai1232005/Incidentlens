"""Write the results the public site shows, as a static file ($0).

    uv run python -m eval.export_results      -> web/public/results.json

Same data as the API's GET /results: meta and summary of the latest complete run per
configuration and split. Never the per-incident rows, which contain the answers.
"""

import json
from pathlib import Path

from incidentlens.api.app import RESULTS_DIR, latest_results
from incidentlens.data.paths import ROOT

OUT = ROOT / "web" / "public" / "results.json"


def export(results_dir: Path = RESULTS_DIR, out: Path = OUT) -> int:
    results = latest_results(results_dir)
    text = json.dumps(results, ensure_ascii=False, indent=1)
    out.write_text(text + "\n", encoding="utf-8", newline="\n")
    return len(results)


if __name__ == "__main__":
    print(f"{export()} results -> {OUT}")
