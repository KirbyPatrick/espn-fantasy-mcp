"""HTTP mode: the streamable HTTP MCP app, wrapped in bearer auth, plus a public /health check.

Layers, outside in:
1. BearerAuthMiddleware: every request except /health needs the bearer token.
2. The MCP SDK's DNS rebinding protection: the Host header must be on the allowed list. This
   stops a malicious web page from using a browser on your network to reach the server.
3. FastMCP's streamable HTTP endpoint at /mcp.

FastMCP only turns on DNS rebinding protection by itself when bound to localhost. In Docker the
server binds to 0.0.0.0, where FastMCP would switch it off, so this module always passes an
explicit allowed list: localhost plus any names in MCP_ALLOWED_HOSTS.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from espn_fantasy_mcp import __version__
from espn_fantasy_mcp.auth import BearerAuthMiddleware, install_log_redaction
from espn_fantasy_mcp.config import HttpSettings

LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def _has_port(name: str) -> bool:
    # "[::1]:8420" and "host:8420" have a port; "[::1]" and "host" do not.
    return ":" in name.rsplit("]", 1)[-1]


def transport_security(settings: HttpSettings) -> TransportSecuritySettings:
    """Allowed Host and Origin values: localhost plus MCP_ALLOWED_HOSTS, on any port.

    A name without a port (like "homeserver") matches it on any port, and with no port at all,
    which is what a reverse proxy or tunnel on port 80 or 443 sends.
    """
    hosts: list[str] = []
    for name in (*LOCAL_HOSTS, *settings.allowed_hosts):
        hosts.extend([name] if _has_port(name) else [name, f"{name}:*"])
    origins = [f"{scheme}://{host}" for host in hosts for scheme in ("http", "https")]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=origins,
    )


def add_health_route(mcp: FastMCP) -> None:
    @mcp.custom_route("/health", methods=["GET"])
    async def health(request: Request) -> JSONResponse:
        """Liveness check for Uptime Kuma. Needs no token and never calls ESPN."""
        return JSONResponse({"status": "ok", "version": __version__})


def build_http_app(mcp: FastMCP, settings: HttpSettings) -> ASGIApp:
    """The full ASGI app that uvicorn serves: /mcp and /health behind bearer auth."""
    add_health_route(mcp)
    return BearerAuthMiddleware(mcp.streamable_http_app(), token=settings.bearer_token)


def run_http(mcp: FastMCP, settings: HttpSettings) -> None:
    """Serve the app with uvicorn until stopped."""
    import uvicorn

    config = uvicorn.Config(
        build_http_app(mcp, settings),
        host=settings.host,
        port=settings.port,
        log_level="info",
        # Uvicorn's access log prints the method, path, and status, never headers.
        access_log=True,
    )
    # uvicorn.Config sets up its log handlers, so the redaction filter goes on after it.
    install_log_redaction(settings.bearer_token)
    uvicorn.Server(config).run()
