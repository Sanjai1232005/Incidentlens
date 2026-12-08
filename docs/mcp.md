# Using the IncidentLens MCP server

The server exposes the deterministic telemetry tools over the [Model Context Protocol](https://modelcontextprotocol.io). The IncidentLens agents use it, and so can any MCP client.

| Tool | What it returns |
|---|---|
| `list_incidents` | Opaque IDs of the incidents available for replay |
| `get_incident_context` | Alert, services, the incident's "now", window and baseline. Call this first. |
| `scan_metric_anomalies` | Top metrics by robust z-score, with change times; services ranked |
| `summarize_logs` | New or increased Drain3 log templates; log volume per service |
| `analyze_traces` | Degraded caller→callee edges (latency, errors, network gap); self time |
| `get_service_graph` | Who calls whom, from traces |
| `query_telemetry_sql` | One sandboxed read-only SELECT, ≤50 rows, 5 s |
| `search_knowledge` | Runbooks, service docs and postmortems (hybrid search + rerank); filters: service, doc_type, fault_type |
| `find_similar_incidents` | Past (train) incidents whose postmortems match the symptoms, one per incident |

Every tool is read-only. Telemetry tools see data up to the incident's "now" only. The two knowledge tools need Postgres running and the knowledge base ingested (`uv run python -m incidentlens.retrieval.ingest`); their models load on first use (a few seconds). If the database is down, only those two tools fail. Results are compact JSON (also sent as structured content). The server cannot reach the ground-truth answers.

## Transports

**stdio** (Claude Desktop, Claude Code, local scripts): the client starts the server as a child process. No token is needed, since only the local user can start it.

```bash
uv run python -m incidentlens.mcp_server
```

**Streamable HTTP** (the agents, remote clients): every request needs `Authorization: Bearer $MCP_TOKEN`. The server refuses to start if the token is shorter than 32 characters, and binds to `127.0.0.1` unless `--host` is given.

```bash
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"   # put this in .env as MCP_TOKEN
uv run python -m incidentlens.mcp_server --http                         # http://127.0.0.1:8765/mcp
```

## MCP Inspector

Use `@latest`: older cached versions (0.15) cannot send headers to HTTP servers.

```bash
# Browser UI, stdio
npx @modelcontextprotocol/inspector@latest uv --directory C:/Users/<you>/Downloads/Sre run python -m incidentlens.mcp_server

# CLI, HTTP (server started with --http)
npx @modelcontextprotocol/inspector@latest --cli http://127.0.0.1:8765/mcp --transport http \
  --header "Authorization: Bearer $MCP_TOKEN" --method tools/list
```

## Claude Desktop

Add this to `%APPDATA%\Claude\claude_desktop_config.json` (Settings → Developer → Edit Config), then restart Claude Desktop:

```json
{
  "mcpServers": {
    "incidentlens": {
      "command": "uv",
      "args": ["--directory", "C:\\Users\\<you>\\Downloads\\Sre", "run", "python", "-m", "incidentlens.mcp_server"]
    }
  }
}
```

Then ask, for example: *"Use incidentlens: list the incidents, then investigate inc-011f3b9b and tell me the root-cause service and fault type, citing the tool results."* This runs on your Claude subscription, not the project's $5 OpenRouter budget.

## Claude Code

```bash
claude mcp add incidentlens -- uv --directory C:/Users/<you>/Downloads/Sre run python -m incidentlens.mcp_server
```
