"""An incident being replayed, and its clock.

"now" = fault injection time + 5 minutes. Tools see data up to "now" only.
The incident window is the last 5 minutes before now; the baseline is the
10 minutes before that.
"""

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from incidentlens.data.paths import PROCESSED_DIR

NOW_AFTER_FAULT = timedelta(minutes=5)
WINDOW = timedelta(minutes=5)
BASELINE = timedelta(minutes=10)

_ID_RE = re.compile(r"^inc-[0-9a-f]{8}$")


class UnknownIncidentError(ValueError):
    pass


@dataclass(frozen=True)
class Incident:
    incident_id: str
    dir: Path
    manifest: dict[str, Any]
    fault_ts: datetime
    now: datetime

    @classmethod
    def load(cls, incident_id: str, root: Path = PROCESSED_DIR) -> "Incident":
        # Strict format check: the ID will arrive from LLM tool calls and must never
        # be able to point outside the processed-data folder.
        if not _ID_RE.match(incident_id):
            raise UnknownIncidentError(f"invalid incident id: {incident_id!r}")
        d = root / incident_id
        manifest_path = d / "manifest.json"
        if not manifest_path.is_file():
            raise UnknownIncidentError(f"unknown incident: {incident_id}")
        manifest = json.loads(manifest_path.read_text())
        fault_ts = datetime.fromisoformat(manifest["fault_ts"])
        return cls(incident_id, d, manifest, fault_ts, fault_ts + NOW_AFTER_FAULT)

    @property
    def window(self) -> tuple[datetime, datetime]:
        return self.now - WINDOW, self.now

    @property
    def baseline(self) -> tuple[datetime, datetime]:
        start, _ = self.window
        return start - BASELINE, start
