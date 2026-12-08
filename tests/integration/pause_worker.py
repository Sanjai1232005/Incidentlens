"""Phase 1 of the restart-and-resume test, run as its own process.

Starts an approval-workflow investigation with a Postgres checkpointer, runs it until it
pauses for a human decision, prints the status and exits. The parent test then resumes it
from a fresh process state. (Not collected by pytest: no test_ prefix.)

    python tests/integration/pause_worker.py <data_dir> <schema> <run_id> <cache_dir>
"""

import asyncio
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1])]  # repo root, so "tests.*" imports work

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver  # noqa: E402
from mcp import Client  # noqa: E402

from incidentlens.agents.multi_agent import MultiAgent  # noqa: E402
from incidentlens.api.db import conninfo_for_schema  # noqa: E402
from incidentlens.config import get_settings  # noqa: E402
from incidentlens.evidence.store import PostgresEvidenceStore  # noqa: E402
from incidentlens.llm.cache import DiskCache  # noqa: E402
from incidentlens.llm.client import LLMClient  # noqa: E402
from incidentlens.llm.ledger import MemoryLedger  # noqa: E402
from incidentlens.llm.pricing import Price  # noqa: E402
from incidentlens.llm.tracing import Tracer  # noqa: E402
from incidentlens.mcp_server.server import build_server  # noqa: E402
from incidentlens.retrieval.chunking import chunk_corpus  # noqa: E402
from incidentlens.retrieval.corpus import load_corpus  # noqa: E402
from incidentlens.retrieval.search import HybridRetriever  # noqa: E402
from tests.conftest import FakeEmbedder, FakeReranker, MemoryStore  # noqa: E402
from tests.unit.test_multi_agent import RoleTransport  # noqa: E402


async def main(data_dir: str, schema: str, run_id: str, cache_dir: str) -> None:
    url = get_settings().database_url
    emb = FakeEmbedder()
    kb = HybridRetriever(MemoryStore(chunk_corpus(load_corpus()), emb), emb, FakeReranker())
    client = LLMClient(
        RoleTransport(), MemoryLedger(), DiskCache(Path(cache_dir)), Tracer("http://x", "", ""),
        Price("fake/model", 1e-7, 5e-7), budget_usd=4.0,
    )  # fmt: skip
    store = PostgresEvidenceStore(url, schema)
    async with (
        AsyncPostgresSaver.from_conn_string(conninfo_for_schema(url, schema)) as cp,
        Client(build_server(Path(data_dir), lambda: kb)) as mcp,
    ):
        await cp.setup()
        r = await MultiAgent(client, mcp, store, approval=True, checkpointer=cp).run(
            "inc-0000beef", run_id
        )
    print(f"STATUS {store.get_run(r.run_id)['status']}")  # type: ignore[index]
    store.close()


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:5]), loop_factory=asyncio.SelectorEventLoop)
