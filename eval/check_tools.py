"""Check deterministic tools against hidden answers (evaluator only).

    uv run python -m eval.check_tools                 # dev split
    uv run python -m eval.check_tools --split train

Refuses the test split: test answers are only for the final, frozen evaluation.
"""

import argparse
import json
import time

from incidentlens.data.paths import ANSWERS_DIR, PROCESSED_DIR
from incidentlens.telemetry.alert import build_alert
from incidentlens.telemetry.incident import Incident
from incidentlens.telemetry.metrics import scan_metric_anomalies


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="dev", choices=["train", "dev"])
    args = parser.parse_args()

    answers = json.loads((ANSWERS_DIR / "answers.json").read_text())
    ids = sorted(
        p.name
        for p in PROCESSED_DIR.iterdir()
        if p.is_dir() and answers.get(p.name, {}).get("split") == args.split
    )

    hits = {1: 0, 3: 0}
    for iid in ids:
        truth = answers[iid]
        t0 = time.perf_counter()
        result = scan_metric_anomalies(Incident.load(iid))
        ms = (time.perf_counter() - t0) * 1000
        ranked = [s["service"] for s in result["services_ranked"]]
        rank = (
            ranked.index(truth["root_cause_service"]) + 1
            if truth["root_cause_service"] in ranked
            else None
        )
        for k in hits:
            hits[k] += rank is not None and rank <= k
        top = result["anomalies"][0]
        tokens = len(json.dumps(result)) // 4
        alert = build_alert(Incident.load(iid))
        print(
            f"{iid}  {truth['root_cause_service']:22} {truth['fault']:6} rank={rank!s:4} "
            f"top={top['service']}/{top['metric']} ({top['score']})  ~{tokens} tok  {ms:.0f} ms"
        )
        print(f"    alert[{alert['kind']}]: {alert['text']}")

    n = len(ids)
    print(f"\n{args.split}: {n} incidents  top-1 {hits[1]}/{n}  top-3 {hits[3]}/{n}")


if __name__ == "__main__":
    main()
