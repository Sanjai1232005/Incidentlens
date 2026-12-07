"""Where benchmark data lives on disk.

data/raw/        downloaded RCAEval files (case names reveal answers; never read by tools)
data/processed/  one folder per incident ID, normalized Parquet + manifest.json
data/answers/    answers.json, read only by the evaluator
eval/splits.json incident IDs per split (no answers; committed)
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
ANSWERS_DIR = DATA_DIR / "answers"
SPLITS_FILE = ROOT / "eval" / "splits.json"
