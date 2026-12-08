"""Disk cache of LLM responses, keyed by a hash of the exact request.

The same request (model, messages, tools, parameters) returns the stored response
for $0. This makes reruns and CI smoke tests free and repeatable. A changed prompt,
tool output or model gives a new key, so stale answers are never reused.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from incidentlens.data.paths import ROOT

CACHE_DIR = ROOT / ".cache" / "llm"


def request_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


class DiskCache:
    def __init__(self, root: Path = CACHE_DIR) -> None:
        self.root = root

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> dict[str, Any] | None:
        p = self._path(key)
        if not p.is_file():
            return None
        data: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
        return data

    def put(self, key: str, response: dict[str, Any]) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)  # atomic: a crash never leaves a half-written entry
