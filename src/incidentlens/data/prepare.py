"""Download RCAEval RE2 Online Boutique cases and prepare them for replay.

    uv run python -m incidentlens.data.prepare                     # 10 dev cases
    uv run python -m incidentlens.data.prepare --splits dev train --limit 0   # all of them

Always writes splits and answers for all 90 cases (from the small case index);
telemetry is downloaded only for the cases selected. Test-split telemetry is
never downloaded by default, so it cannot be used while tuning.
"""

import argparse
import json

import pandas as pd
from huggingface_hub import hf_hub_download, snapshot_download

from incidentlens.data.loader import incident_id, process_case
from incidentlens.data.paths import ANSWERS_DIR, PROCESSED_DIR, RAW_DIR, SPLITS_FILE
from incidentlens.data.splits import make_splits

HF_REPO = "phamquiluan/RCAEval"
DATASET = "RE2-OB"


def load_index() -> pd.DataFrame:
    path = hf_hub_download(HF_REPO, "cases.parquet", repo_type="dataset", local_dir=RAW_DIR)
    index = pd.read_parquet(path)
    return index[index["dataset"] == DATASET].reset_index(drop=True)


def write_splits_and_answers(index: pd.DataFrame) -> dict[str, str]:
    splits = make_splits(index)

    by_split: dict[str, list[str]] = {"train": [], "dev": [], "test": []}
    for case, split in sorted(splits.items()):
        by_split[split].append(incident_id(case))
    SPLITS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SPLITS_FILE.write_text(json.dumps({"seed_dataset": DATASET, **by_split}, indent=2))

    answers = {
        incident_id(str(row.case)): {
            "case": str(row.case),
            "root_cause_service": str(row.root_cause_service),
            "fault": str(row.fault),
            "split": splits[str(row.case)],
        }
        for row in index.itertuples()
    }
    ANSWERS_DIR.mkdir(parents=True, exist_ok=True)
    (ANSWERS_DIR / "answers.json").write_text(json.dumps(answers, indent=2, sort_keys=True))
    return splits


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits", nargs="+", default=["dev"], choices=["train", "dev", "test"])
    parser.add_argument("--limit", type=int, default=10, help="max cases; 0 = no limit")
    args = parser.parse_args()

    index = load_index()
    splits = write_splits_and_answers(index)
    counts = pd.Series(list(splits.values())).value_counts().to_dict()
    print(f"{len(index)} {DATASET} cases; splits {counts}; answers hidden in {ANSWERS_DIR}")

    selected = sorted(c for c, s in splits.items() if s in args.splits)
    if args.limit:
        selected = selected[: args.limit]

    for case in selected:
        snapshot_download(
            HF_REPO, repo_type="dataset", allow_patterns=f"{case}/*", local_dir=RAW_DIR
        )
        m = process_case(case, RAW_DIR / case, PROCESSED_DIR, splits[case])
        print(f"  {m['incident_id']}  {m['split']:5}  rows={m['rows']}")
    print(f"prepared {len(selected)} incidents in {PROCESSED_DIR}")


if __name__ == "__main__":
    main()
