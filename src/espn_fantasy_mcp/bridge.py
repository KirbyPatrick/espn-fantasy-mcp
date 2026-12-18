"""Bridge mode: a local stdio MCP server that relays everything to the HTTP server.

Why this exists: Claude Desktop only launches local servers over stdio, but the real server runs
over HTTP on a home server. The bridge sits in the middle. Claude Desktop talks to it over stdio,
and it forwards each request to the HTTP server with the bearer token attached.

It is built only on the official MCP SDK, so no third-party code ever handles the token. It has
no ESPN settings and no tools of its own: the tool list, descriptions, and server instructions
all come from the remote server, so they never drift.

In JavaScript terms, the "async with" blocks below are like try/finally that open and always
close a connection, and anyio is the library the SDK uses to run async code.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from typing import Any

import anyio
import httpx
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.shared._httpx_utils import create_mcp_http_client

from espn_fantasy_mcp.auth import REDACTED, install_log_redaction
from espn_fantasy_mcp.config import BridgeSettings


def build_proxy(remote: ClientSession, init: types.InitializeResult) -> Server:
    """A stdio-ready MCP server that passes the remote server's tools straight through."""
    proxy: Server = Server(
        name=init.serverInfo.name,
        version=init.serverInfo.version,
        instructions=init.instructions,
    )

    @proxy.list_tools()
    async def list_tools() -> list[types.Tool]:
        tools: list[types.Tool] = []
        cursor: str | None = None
        while True:
            page = await remote.list_tools(cursor=cursor)
            tools.extend(page.tools)
            cursor = page.nextCursor
            if not cursor:
                return tools

    # The remote server validates arguments itself, so the proxy does not check them twice.
    @proxy.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict[str, Any]) -> types.CallToolResult:
        return await remote.call_tool(name, arguments)

    return proxy


@asynccontextmanager
async def connect(settings: BridgeSettings, http_client: httpx.AsyncClient | None = None):
    """Open an MCP session to the HTTP server. Yields (session, InitializeResult).

    Tests pass their own http_client to reach an in-memory server instead of the network.
    """
    headers = {"Authorization": f"Bearer {settings.bearer_token}"}
    if http_client is None:
        http_client = create_mcp_http_client(headers=headers)
    else:
        http_client.headers.update(headers)
    async with http_client:
        async with streamable_http_client(settings.server_url, http_client=http_client) as (
            read,
            write,
            _,
        ):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                yield session, init


async def serve(settings: BridgeSettings) -> None:
    async with connect(settings) as (remote, init):
        proxy = build_proxy(remote, init)
        async with stdio_server() as (read, write):
            await proxy.run(read, write, proxy.create_initialization_options())


def run_bridge(settings: BridgeSettings) -> None:
    """Run the bridge until Claude Desktop closes it. Errors go to stderr, never the token."""
    install_log_redaction(settings.bearer_token)
    try:
        anyio.run(serve, settings)
    except Exception as err:  # noqa: BLE001  (report any startup failure plainly, then exit)
        reason = _describe(err).replace(settings.bearer_token, REDACTED)
        sys.exit(f"espn-fantasy-mcp bridge: cannot reach {settings.server_url}: {reason}")


def _describe(err: BaseException) -> str:
    """A short reason for a failure, unwrapping the exception groups anyio raises."""
    while isinstance(err, BaseExceptionGroup) and err.exceptions:
        err = err.exceptions[0]
    if isinstance(err, httpx.HTTPStatusError):
        status = err.response.status_code
        if status == 401:
            return "401 unauthorized (check MCP_BEARER_TOKEN)"
        if status == 421:
            return "421 host not allowed (add it to MCP_ALLOWED_HOSTS on the server)"
        return f"HTTP {status}"
    return f"{type(err).__name__}: {err}"
