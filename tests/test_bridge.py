"""Bridge mode: a stdio client talks to the bridge, which relays to the HTTP server.

Everything runs in memory. httpx's ASGITransport sends the bridge's HTTP requests straight into
the real HTTP app (bearer auth, allowed hosts, and all), and the SDK's in-memory client stands in
for Claude Desktop. No port is opened and nothing reaches ESPN.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest
from conftest import TEST_ESPN_S2, TEST_LEAGUE_ID, TEST_SEASON, TEST_SWID
from mcp.shared.memory import create_connected_server_and_client_session

import espn_fantasy_mcp
from espn_fantasy_mcp.bridge import _describe, build_proxy, connect
from espn_fantasy_mcp.config import (
    BridgeSettings,
    ConfigError,
    HttpSettings,
    Settings,
    load_bridge_settings,
)
from espn_fantasy_mcp.http_app import build_http_app, transport_security
from espn_fantasy_mcp.server import INSTRUCTIONS, create_server
from espn_fantasy_mcp.sources.espn import EspnSource

TOKEN = "bridge-test-token-" + "y" * 40
SERVER_URL = "http://127.0.0.1:8420/mcp"


@pytest.fixture
def remote(league):
    """An in-memory HTTP server. Yields a function that opens a bridge connection to it."""
    settings = HttpSettings(host="0.0.0.0", port=8420, bearer_token=TOKEN, allowed_hosts=())
    source = EspnSource(
        Settings(TEST_LEAGUE_ID, TEST_SEASON, 1, TEST_ESPN_S2, TEST_SWID), league=league
    )
    mcp = create_server(source, transport_security(settings))
    app = build_http_app(mcp, settings)

    @asynccontextmanager
    async def open_bridge(token: str = TOKEN, url: str = SERVER_URL):
        # The app's startup normally runs the session manager; ASGITransport skips startup.
        async with mcp.session_manager.run():
            client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app))
            async with connect(BridgeSettings(url, token), http_client=client) as connection:
                yield connection

    return open_bridge


def test_bridge_relays_tools_and_instructions(remote):
    async def run():
        async with remote() as (session, init):
            assert init.instructions == INSTRUCTIONS
            proxy = build_proxy(session, init)
            async with create_connected_server_and_client_session(proxy) as desktop:
                desktop_init = await desktop.initialize()
                tools = (await desktop.list_tools()).tools
                result = await desktop.call_tool("get_league_settings", {})
                return desktop_init, tools, result

    desktop_init, tools, result = asyncio.run(run())
    assert desktop_init.serverInfo.name == "espn-fantasy"
    assert desktop_init.instructions == INSTRUCTIONS
    assert len(tools) == 9
    assert "get_player_details" in {tool.name for tool in tools}
    assert not result.isError
    settings = json.loads(result.content[0].text)
    assert "starting_slots" in settings["lineup"]


def test_bridge_relays_tool_errors(remote):
    async def run():
        async with remote() as (session, init):
            async with create_connected_server_and_client_session(
                build_proxy(session, init)
            ) as desktop:
                await desktop.initialize()
                return await desktop.call_tool("get_player_details", {"name": "  "})

    result = asyncio.run(run())
    assert result.isError


@pytest.mark.parametrize(
    ("token", "url", "status"),
    [
        ("wrong-" + TOKEN, SERVER_URL, 401),
        (TOKEN, "http://10.0.0.5:8420/mcp", 421),
    ],
    ids=["wrong-token", "host-not-allowed"],
)
def test_bridge_fails_clearly(remote, token, url, status):
    async def run():
        async with remote(token=token, url=url):
            pass

    with pytest.raises(BaseException) as caught:
        asyncio.run(run())
    reason = _describe(caught.value)
    assert str(status) in reason
    assert TOKEN not in reason


def test_bridge_settings():
    settings = load_bridge_settings({"MCP_SERVER_URL": SERVER_URL, "MCP_BEARER_TOKEN": TOKEN})
    assert settings == BridgeSettings(SERVER_URL, TOKEN)


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"MCP_BEARER_TOKEN": TOKEN}, "needs MCP_SERVER_URL"),
        ({"MCP_SERVER_URL": "homeserver:8420", "MCP_BEARER_TOKEN": TOKEN}, "needs MCP_SERVER_URL"),
        ({"MCP_SERVER_URL": SERVER_URL}, "Bridge mode needs MCP_BEARER_TOKEN"),
        ({"MCP_SERVER_URL": SERVER_URL, "MCP_BEARER_TOKEN": "short"}, "at least 32"),
    ],
)
def test_bridge_settings_errors(env, message):
    with pytest.raises(ConfigError, match=message):
        load_bridge_settings(env)


def test_main_bridge_needs_no_espn_settings(monkeypatch):
    # With no URL set, the bridge fails on its own settings, not on missing ESPN settings.
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    for key in ("MCP_SERVER_URL", "ESPN_LEAGUE_ID", "ESPN_S2", "ESPN_SWID"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(SystemExit, match="needs MCP_SERVER_URL"):
        espn_fantasy_mcp.main(["--transport", "bridge"])
