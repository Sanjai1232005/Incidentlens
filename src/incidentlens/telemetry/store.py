"""DuckDB access to one incident's telemetry, cut off at the incident clock's "now".

Every tool must read through `connect()`. The views `metrics`, `logs` and
`traces` already filter `ts <= now`, so no tool can see data from the future.
"""

import duckdb

from incidentlens.telemetry.incident import Incident

TABLES = ("metrics", "logs", "traces")


def _sql_str(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def connect(incident: Incident) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("SET TimeZone = 'UTC'")
    now = _sql_str(incident.now.isoformat())
    for table in TABLES:
        path = _sql_str((incident.dir / f"{table}.parquet").as_posix())
        con.execute(
            f"CREATE VIEW {table} AS "
            f"SELECT * FROM read_parquet({path}) WHERE ts <= TIMESTAMPTZ {now}"
        )
    return con
