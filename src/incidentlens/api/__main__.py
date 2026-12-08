"""Run the API: uv run python -m incidentlens.api [--host 127.0.0.1] [--port 8000]

On Windows, psycopg's async driver (used by the checkpointer) needs the selector event
loop, so the server is started on one explicitly.
"""

import argparse
import asyncio

import uvicorn

from incidentlens.api.app import create_app


def main() -> None:
    p = argparse.ArgumentParser(prog="incidentlens.api")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()
    server = uvicorn.Server(uvicorn.Config(create_app(), host=args.host, port=args.port))
    asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)


if __name__ == "__main__":
    main()
