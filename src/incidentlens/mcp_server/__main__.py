"""Run the IncidentLens MCP server.

    uv run python -m incidentlens.mcp_server                      # stdio (Claude Desktop)
    uv run python -m incidentlens.mcp_server --http               # http://127.0.0.1:8765/mcp
    uv run python -m incidentlens.mcp_server --http --port 9000

stdio needs no token: the client launches the server as its own child process.
HTTP always requires `Authorization: Bearer $MCP_TOKEN` and binds to localhost
unless --host says otherwise.
"""

import argparse
import sys
from pathlib import Path

import uvicorn
from starlette.types import ASGIApp

from incidentlens.config import get_settings
from incidentlens.data.paths import PROCESSED_DIR
from incidentlens.mcp_server.auth import BearerTokenMiddleware, TokenTooWeakError
from incidentlens.mcp_server.server import build_server


def http_app(token: str, data_dir: Path = PROCESSED_DIR) -> ASGIApp:
    return BearerTokenMiddleware(build_server(data_dir).streamable_http_app(), token)


def main() -> None:
    parser = argparse.ArgumentParser(prog="incidentlens.mcp_server")
    parser.add_argument("--http", action="store_true", help="streamable HTTP instead of stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    if not args.http:
        build_server().run("stdio")
        return
    try:
        app = http_app(get_settings().mcp_token)
    except TokenTooWeakError as e:
        sys.exit(str(e))
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
