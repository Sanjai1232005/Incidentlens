"""Static bearer-token check for the HTTP transport.

The MCP SDK's built-in auth expects a full OAuth authorization server. This
project needs one shared secret (MCP_TOKEN), so a small ASGI wrapper checks
`Authorization: Bearer <token>` with a constant-time compare before any request
reaches the MCP app. Lifespan events pass straight through.
"""

import hmac
import json

from starlette.types import ASGIApp, Receive, Scope, Send

MIN_TOKEN_CHARS = 32


class TokenTooWeakError(ValueError):
    pass


def check_token_strength(token: str) -> None:
    if len(token) < MIN_TOKEN_CHARS:
        raise TokenTooWeakError(
            f"MCP_TOKEN must be at least {MIN_TOKEN_CHARS} characters. Generate one with:\n"
            '  uv run python -c "import secrets; print(secrets.token_urlsafe(32))"'
        )


class BearerTokenMiddleware:
    def __init__(self, app: ASGIApp, token: str) -> None:
        check_token_strength(token)
        self.app = app
        self._expected = f"Bearer {token}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        got = dict(scope.get("headers", [])).get(b"authorization", b"")
        if hmac.compare_digest(got, self._expected):
            await self.app(scope, receive, send)
            return
        body = json.dumps({"error": "unauthorized"}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"www-authenticate", b'Bearer realm="incidentlens"'),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
