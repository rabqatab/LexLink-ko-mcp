"""
HTTP Server Entry Point for Kakao PlayMCP and similar platforms.

This module provides HTTP/SSE transport for the LexLink MCP server,
enabling deployment on platforms that require an HTTP endpoint.

Transport Options:
    - Streamable HTTP (/mcp): Recommended for PlayMCP and modern clients
    - SSE (/sse): Legacy transport, may not work with some platforms

Authentication:
    Clients authenticate with ``Authorization: Bearer <token>``; tokens come
    from LEXLINK_AUTH_TOKENS="name:token,...". The server fails closed at
    startup without tokens unless LEXLINK_ALLOW_NO_AUTH=true (PlayMCP no-auth
    registration only). The tool `oc` argument is ignored in HTTP mode.

    The server uses its own OC from the environment variable (OC=...).
    law.go.kr validates OC + requesting IP as a pair, so the server's OC
    must have the server's public IP registered at open.law.go.kr.

Hardening (pure ASGI, order Auth > Logging > RateLimit > SessionBinding > app):
    - Host/Origin validation via LEXLINK_ALLOWED_HOSTS / LEXLINK_ALLOWED_ORIGINS
    - Per-token concurrency and per-minute limits (single process only)
    - MCP sessions bound to the creating token (LEXLINK_MAX_SESSIONS)
    - Privacy-preserving JSONL logging with retention (see raw_logger.py)
    Run a single uvicorn worker. See docs/OPERATIONS.md for all variables.

Usage:
    # Run with Streamable HTTP transport (recommended for PlayMCP)
    OC=your_oc LEXLINK_AUTH_TOKENS=name:token TRANSPORT=http uv run serve

    # Or as an ASGI factory (single worker)
    uvicorn --factory --no-proxy-headers lexlink.http_server:create_app

    # Run with SSE transport (legacy)
    OC=your_oc uv run serve

Endpoints:
    - HTTP (Streamable): http://your-host:8000/mcp  <- Use this for PlayMCP
    - SSE (Legacy): http://your-host:8000/sse

PlayMCP Registration:
    - 인증 방식: 인증 없음 (requires LEXLINK_ALLOW_NO_AUTH=true)
    - MCP Endpoint: http://your-domain/mcp (domain required, not raw IP)
    - Use sslip.io for IP-to-domain: http://1-2-3-4.sslip.io/mcp

Note:
    Kakao PlayMCP requires:
    1. Domain name (not raw IP address)
    2. Streamable HTTP transport (TRANSPORT=http)
    3. Port 80/443 (use Nginx as reverse proxy)
"""

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.routing import Mount

from .http_security import (
    BearerAuthMiddleware,
    RateLimitMiddleware,
    SessionBindingMiddleware,
    build_transport_security,
    load_auth_tokens,
)
from .params import set_ignore_oc_override
from .raw_logger import LoggingMiddleware, flush_all
from .server import create_server

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

MCP_PATH = "/mcp"
# mcp 2.x rejects larger request bodies with 413 (mcp 1.26 had no limit). The default
# matches mcp-gateway's GATEWAY_MAX_REQUEST_BYTES (8 MiB) so nothing the gateway forwards is
# refused here; tool-call bodies are a few KB.
DEFAULT_MAX_REQUEST_BODY_BYTES = 8 * 1024 * 1024


def max_request_body_bytes() -> int:
    """LEXLINK_MAX_REQUEST_BODY_BYTES (default 8 MiB, must be > 0)."""
    raw = os.getenv("LEXLINK_MAX_REQUEST_BODY_BYTES", "").strip()
    if not raw:
        return DEFAULT_MAX_REQUEST_BODY_BYTES
    try:
        value = int(raw)
    except ValueError:
        raise RuntimeError(f"LEXLINK_MAX_REQUEST_BODY_BYTES must be an integer, got {raw!r}") from None
    if value <= 0:
        raise RuntimeError("LEXLINK_MAX_REQUEST_BODY_BYTES must be > 0")
    return value


def create_app(transport: str = "http", *, clock=time.monotonic):
    """
    Build the ASGI app: Auth > Logging > RateLimit > SessionBinding > mcp app.

    Owns the single create_server() call and the session manager lifespan.
    Raises RuntimeError at startup if authentication is not configured
    (see http_security.load_auth_tokens). Also usable as a uvicorn factory:
    ``uvicorn --factory lexlink.http_server:create_app`` (single worker only:
    rate limits and log writer are in-process).

    Note: the factory serves plain HTTP only (no TLS); put a reverse proxy in
    front. The ``TRANSPORT``/``HOST``/``PORT`` env vars are ignored by the
    factory (it always serves Streamable HTTP; use uvicorn flags for the
    rest). Run uvicorn with ``--no-proxy-headers`` so that
    LEXLINK_TRUSTED_PROXIES is the only X-Forwarded-For authority.

    Side effect: the HTTP-mode "ignore the tool-argument oc" switch
    (``params.set_ignore_oc_override(True)``) is per-process, not per-app:
    after create_app() every tool call in this process uses the server's OC,
    including other servers or stdio sessions embedded in the same process.

    Args:
        transport: "http" (Streamable HTTP, /mcp) or "sse" (legacy, /sse)
        clock: monotonic clock for idle-session expiry (tests inject a fake)

    Idle sessions (LEXLINK_SESSION_IDLE_TTL_SEC, default 3600, 0 disables) are
    ended by an internal DELETE sent straight to the inner mcp app (no
    middleware, no auth). This is the only idle timer: the SDK's own
    ``session_idle_timeout`` is disabled. 2026-07-28 (sessionless) requests
    bypass session binding entirely (see http_security.is_modern_request).
    """
    tokens = load_auth_tokens()  # fail closed before anything else
    # mcp logs session ids (INFO/WARNING) and, in 2.x, caller-supplied resource URIs and
    # tool error text at INFO ("Resource %r failed", "Tool %r failed"); keep them out of the
    # logs. Unexpected tool/resource crashes are still logged (ERROR, OC-masked).
    for name, level in (
        ("mcp.server.streamable_http_manager", logging.WARNING),
        ("mcp.server.streamable_http", logging.WARNING),
        ("mcp.server.sse", logging.ERROR),
        ("mcp.server.mcpserver.server", logging.WARNING),
        ("mcp.server.mcpserver.resolve", logging.WARNING),
    ):
        logging.getLogger(name).setLevel(level)
    set_ignore_oc_override(True)  # HTTP callers must not choose the OC

    if transport == "sse":
        logger.warning(
            "TRANSPORT=sse: results travel on the GET /sse stream, so per-request "
            "log status/error_code and the concurrency limit cannot observe tool "
            "results (POST /messages returns 202 immediately). Prefer TRANSPORT=http. "
            "See docs/OPERATIONS.md."
        )
    security = build_transport_security()
    mcp = create_server()
    # sync on purpose: uvicorn --factory calls create_app inside its running loop
    tool_schemas = {
        t.name: set((t.parameters or {}).get("properties", {}))
        for t in mcp._tool_manager.list_tools()
    }
    mcp_path = MCP_PATH
    if transport == "sse":
        inner = mcp.sse_app(transport_security=security,
                            max_request_body_size=max_request_body_bytes())
    else:
        # One endpoint for both protocol eras (mcp routes on MCP-Protocol-Version):
        # 2025-11-25 initialize + Mcp-Session-Id, and 2026-07-28 sessionless requests.
        # Sessions stay governed by SessionBindingMiddleware (LEXLINK_MAX_SESSIONS,
        # LEXLINK_SESSION_IDLE_TTL_SEC): the SDK's own idle timer and session cap are off,
        # so there is exactly one idle timer and one cap.
        inner = mcp.streamable_http_app(
            streamable_http_path=mcp_path,
            transport_security=security,
            max_request_body_size=max_request_body_bytes(),
            session_idle_timeout=None,
            max_sessions=None,
            stateless_http=False,
        )

    async def _terminate(session_id: str, host: bytes):
        """Internal ASGI DELETE for ``session_id`` straight to the inner app.

        Needs only the Host header (transport security) and the session id;
        DELETE has no Accept/Content-Type requirement, and without an
        MCP-Protocol-Version header mcp takes the 2025-era session path and
        the version defaults to a supported one. Returns the status code; the
        response is fully consumed. mcp 2.x forgets the session itself once
        the DELETE terminated it.
        """
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "DELETE", "scheme": "http", "path": mcp_path,
            "raw_path": mcp_path.encode(), "root_path": "", "query_string": b"",
            "headers": [(b"host", host), (b"mcp-session-id", session_id.encode("latin-1"))],
            "client": ("127.0.0.1", 0), "server": ("127.0.0.1", 0), "state": {},
        }
        sent = False
        result: list = []

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await asyncio.sleep(3600)  # no disconnect needed; cancelled by wait_for
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                result.append(message["status"])

        await asyncio.wait_for(inner(scope, receive, send), timeout=10)
        return result[0] if result else None

    binding = SessionBindingMiddleware(
        None, clock=clock,
        terminate=_terminate if transport != "sse" else None,
        modern_bypass=transport != "sse",
    )

    @asynccontextmanager
    async def lifespan(app):
        sweeper = None
        try:
            if transport == "sse":
                yield
            else:
                async with mcp.session_manager.run():
                    if binding.sweeper_enabled:
                        sweeper = asyncio.create_task(binding.run_sweeper())
                        binding.sweep_task = sweeper
                    try:
                        yield
                    finally:
                        if sweeper is not None:
                            sweeper.cancel()
                            await asyncio.gather(sweeper, return_exceptions=True)
        finally:
            flush_all()

    starlette_app = Starlette(routes=[Mount("/", app=inner)], lifespan=lifespan)
    binding.app = starlette_app
    app = binding
    app = RateLimitMiddleware(app)
    app = LoggingMiddleware(app, tool_schemas=tool_schemas)
    outer = BearerAuthMiddleware(app, tokens)
    outer.session_binding = binding  # introspection for tests/ops
    outer.mcp_server = mcp
    return outer


def run_sse_server(host: str = "0.0.0.0", port: int = 8000):
    """
    Run the MCP server with SSE transport.

    This creates endpoints at:
    - /sse - SSE endpoint for MCP protocol

    Args:
        host: Host to bind to (default: 0.0.0.0 for all interfaces)
        port: Port to listen on (default: 8000)
    """
    import uvicorn

    logger.info(f"Starting LexLink MCP server (SSE) on {host}:{port}")
    logger.info(f"Endpoint: http://{host}:{port}/sse")

    uvicorn.run(create_app("sse"), host=host, port=port, proxy_headers=False)


def run_http_server(host: str = "0.0.0.0", port: int = 8000):
    """
    Run the MCP server with Streamable HTTP transport.

    This creates endpoints at:
    - /mcp - Streamable HTTP endpoint for MCP protocol

    Args:
        host: Host to bind to (default: 0.0.0.0 for all interfaces)
        port: Port to listen on (default: 8000)
    """
    import uvicorn

    logger.info(f"Starting LexLink MCP server (HTTP) on {host}:{port}")
    logger.info(f"Endpoint: http://{host}:{port}/mcp")

    uvicorn.run(create_app("http"), host=host, port=port, proxy_headers=False)


def main():
    """
    Main entry point for the HTTP/SSE server.

    Environment variables:
        PORT: Port to listen on (default: 8000)
        HOST: Host to bind to (default: 0.0.0.0)
        TRANSPORT: Transport type - "sse" or "http" (default: sse)
        OC: Server's OC for law.go.kr API (must have server IP registered)
        LEXLINK_AUTH_TOKENS / LEXLINK_ALLOW_NO_AUTH: required, see docs/OPERATIONS.md
    """
    port = int(os.getenv("PORT", "8000"))
    host = os.getenv("HOST", "0.0.0.0")
    transport = os.getenv("TRANSPORT", "sse")  # "sse" or "http"

    if transport == "http":
        run_http_server(host=host, port=port)
    else:
        run_sse_server(host=host, port=port)


if __name__ == "__main__":
    main()
