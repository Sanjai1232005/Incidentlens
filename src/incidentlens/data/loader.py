"""Turn one raw RCAEval case into normalized Parquet files with a common schema.

Every table has `ts` (UTC timestamp) and `service`. Raw case names such as
`re2ob_checkoutservice_cpu_1` reveal the answer, so incidents get an opaque ID
and the raw name is written only to the evaluator's answers file.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

SYSTEM = "online-boutique"

# Trace service names that differ from the names used by metrics and logs.
SERVICE_ALIASES = {"frontendservice": "frontend"}


def incident_id(case: str) -> str:
    """Stable, opaque ID for a raw case name."""
    return "inc-" + hashlib.sha256(case.encode()).hexdigest()[:8]


def canonical_service(name: str) -> str:
    return SERVICE_ALIASES.get(name, name)


def _to_ts(seconds: pd.Series) -> pd.Series:
    return pd.to_datetime(seconds.astype("int64"), unit="s", utc=True)


def normalize_metrics(wide: pd.DataFrame) -> pd.DataFrame:
    """Wide `time, <service>_<metric>...` -> long `ts, service, metric, value`."""
    long = wide.melt(id_vars="time", var_name="column", value_name="value")
    parts = long["column"].str.split("_", n=1, expand=True)
    out = pd.DataFrame(
        {
            "ts": _to_ts(long["time"]),
            "service": parts[0].map(canonical_service),
            "metric": parts[1],
            "value": long["value"].astype("float64"),
        }
    )
    return out.dropna(subset=["value"]).sort_values(["ts", "service", "metric"], ignore_index=True)


def normalize_logs(raw: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(
        {
            "ts": _to_ts(raw["timestamp"]),
            "service": raw["container_name"].astype("string").map(canonical_service),
            "message": raw["message"].astype("string"),
        }
    )
    return out.sort_values("ts", kind="stable", ignore_index=True)


def normalize_traces(raw: pd.DataFrame) -> pd.DataFrame:
    parent = raw["parentSpanID"].astype("string")
    parent = parent.where(parent != "", None)  # empty string -> null
    out = pd.DataFrame(
        {
            "ts": pd.to_datetime(raw["startTime"].astype("int64"), unit="us", utc=True),
            "trace_id": raw["traceID"].astype("string"),
            "span_id": raw["spanID"].astype("string"),
            "parent_span_id": parent,
            "service": raw["serviceName"].astype("string").map(canonical_service),
            "operation": raw["operationName"].astype("string"),
            "method": raw["methodName"].astype("string"),
            "duration_us": raw["duration"].astype("Int64"),
            "status_code": raw["statusCode"].astype("Int64"),
        }
    )
    return out.sort_values("ts", kind="stable", ignore_index=True)


def process_case(case: str, raw_case_dir: Path, out_root: Path, split: str) -> dict[str, Any]:
    """Normalize one case into `out_root/<incident_id>/` and return its manifest."""
    fault_ts = int((raw_case_dir / "inject_time.txt").read_text().strip())

    metrics = normalize_metrics(pd.read_parquet(raw_case_dir / "metrics.parquet"))
    logs = normalize_logs(pd.read_parquet(raw_case_dir / "logs.parquet"))
    traces = normalize_traces(pd.read_parquet(raw_case_dir / "traces.parquet"))

    iid = incident_id(case)
    out_dir = out_root / iid
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics.to_parquet(out_dir / "metrics.parquet", index=False)
    logs.to_parquet(out_dir / "logs.parquet", index=False)
    traces.to_parquet(out_dir / "traces.parquet", index=False)

    services = sorted(
        set(metrics["service"]) | set(logs["service"].dropna()) | set(traces["service"].dropna())
    )
    manifest: dict[str, Any] = {
        "incident_id": iid,
        "system": SYSTEM,
        "split": split,
        "time_start": metrics["ts"].min().isoformat(),
        "time_end": metrics["ts"].max().isoformat(),
        "fault_ts": pd.Timestamp(fault_ts, unit="s", tz="UTC").isoformat(),
        "services": services,
        "rows": {"metrics": len(metrics), "logs": len(logs), "traces": len(traces)},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest
