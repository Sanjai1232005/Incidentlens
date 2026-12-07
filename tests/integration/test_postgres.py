import psycopg
import pytest

from incidentlens.config import get_settings

pytestmark = pytest.mark.integration


def test_pgvector_extension_is_installed() -> None:
    with psycopg.connect(get_settings().database_url, connect_timeout=5) as conn:
        row = conn.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()
    assert row is not None, "pgvector extension missing; check db/init/001_extensions.sql"
