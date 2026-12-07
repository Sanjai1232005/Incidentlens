"""Fixed-seed train/dev/test split, stratified by fault type.

RE2-OB has 15 cases per fault type. Each fault gets 5 test cases and 2 or 3 dev
cases (3 for half the faults), giving 45 train / 15 dev / 30 test overall.
"""

import random

import pandas as pd

SEED = 20261207
TEST_PER_FAULT = 5


def make_splits(index: pd.DataFrame, seed: int = SEED) -> dict[str, str]:
    """Map raw case name -> "train" | "dev" | "test"."""
    rng = random.Random(seed)
    result: dict[str, str] = {}
    for i, (_, group) in enumerate(sorted(index.groupby("fault"), key=lambda g: str(g[0]))):
        cases = sorted(group["case"].astype(str))
        rng.shuffle(cases)
        n_dev = 3 if i % 2 == 0 else 2
        for j, case in enumerate(cases):
            if j < TEST_PER_FAULT:
                result[case] = "test"
            elif j < TEST_PER_FAULT + n_dev:
                result[case] = "dev"
            else:
                result[case] = "train"
    return result
