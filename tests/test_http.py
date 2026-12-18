"""HTTP mode: bearer auth, /health, allowed hosts, settings, and keeping the token out of logs.

Starlette's TestClient calls the ASGI app in memory, so no port is opened and nothing leaves the
machine. Using it as a context manager runs the app's startup, which the MCP session manager needs.
"""

from __future__ import annotations

import json
import logging

import pytest
from conftest import TEST_ESPN_S2, TEST_LEAGUE_ID, TEST_SEASON, TEST_SWID
from starlette.testclient import TestClient

import espn_fantasy_mcp
from espn_fantasy_mcp.auth import REDACTED, install_log_redaction
from espn_fantasy_mcp.config import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    ConfigError,
    HttpSettings,
    Settings,
    load_http_settings,
    resolve_transport,
)
from espn_fantasy_mcp.http_app import build_http_app, transport_security
from espn_fantasy_mcp.server import create_server
from espn_fantasy_mcp.sources.espn import EspnSource

TOKEN = "test-token-" + "x" * 40
LOCAL_URL = "http://127.0.0.1:8420"
LAN_URL = "http://10.0.0.5:8420"
MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "0"},
    },
}


def http_settings(allowed_hosts: tuple[str, ...] = ()) -> HttpSettings:
    return HttpSettings(host="0.0.0.0", port=8420, bearer_token=TOKEN, allowed_hosts=allowed_hosts)


@pytest.fixture
def make_client(league):
    """Build a TestClient for the full HTTP app with the given allowed hosts and base URL."""
    clients = []

    def build(allowed_hosts: tuple[str, ...] = (), base_url: str = LOCAL_URL) -> TestClient:
        settings = http_settings(allowed_hosts)
        source = EspnSource(
            Settings(TEST_LEAGUE_ID, TEST_SEASON, 1, TEST_ESPN_S2, TEST_SWID), league=league
        )
        app = build_http_app(create_server(source, transport_security(settings)), settings)
        client = TestClient(app, base_url=base_url)
        client.__enter__()
        clients.append(client)
        return client

    yield build
    for client in clients:
        client.__exit__(None, None, None)


def auth(token: str = TOKEN) -> dict:
    return {**MCP_HEADERS, "Authorization": f"Bearer {token}"}


def sse_json(response) -> dict:
    """The MCP endpoint answers as server-sent events; pull the JSON out of the data line."""
    data = [line[5:] for line in response.text.splitlines() if line.startswith("data:")]
    return json.loads(data[-1])


# Health check


def test_health_needs_no_token(make_client):
    response = make_client().get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": espn_fantasy_mcp.__version__}


def test_health_works_from_a_lan_host_without_allowed_hosts(make_client):
    assert make_client(base_url=LAN_URL).get("/health").status_code == 200


# Bearer auth


@pytest.mark.parametrize(
    "headers",
    [
        MCP_HEADERS,
        {**MCP_HEADERS, "Authorization": "Bearer wrong-token"},
        {**MCP_HEADERS, "Authorization": f"Basic {TOKEN}"},
        {**MCP_HEADERS, "Authorization": TOKEN},
        {**MCP_HEADERS, "Authorization": f"Bearer {TOKEN}x"},
        {**MCP_HEADERS, "Authorization": "Bearer "},
    ],
    ids=["missing", "wrong", "basic-scheme", "no-scheme", "longer", "empty"],
)
def test_mcp_rejects_bad_auth(make_client, headers):
    response = make_client().post("/mcp", json=INITIALIZE, headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"error": "unauthorized"}
    assert TOKEN not in response.text


def test_unknown_paths_also_need_the_token(make_client):
    assert make_client().get("/anything").status_code == 401


def test_bearer_scheme_is_case_insensitive(make_client):
    headers = {**MCP_HEADERS, "Authorization": f"bearer {TOKEN}"}
    response = make_client().post("/mcp", json=INITIALIZE, headers=headers)
    assert response.status_code == 200


def test_mcp_works_with_the_token(make_client):
    client = make_client()
    response = client.post("/mcp", json=INITIALIZE, headers=auth())
    assert response.status_code == 200
    assert sse_json(response)["result"]["serverInfo"]["name"] == "espn-fantasy"

    session = {"mcp-session-id": response.headers["mcp-session-id"]}
    client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        headers={**auth(), **session},
    )
    listed = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        headers={**auth(), **session},
    )
    names = {tool["name"] for tool in sse_json(listed)["result"]["tools"]}
    assert "get_my_roster" in names
    assert len(names) == 9


# Allowed hosts (DNS rebinding protection)


def test_lan_host_is_rejected_unless_allowed(make_client):
    # Protection stays on even though the server binds to 0.0.0.0 (as it will in Docker).
    response = make_client(base_url=LAN_URL).post("/mcp", json=INITIALIZE, headers=auth())
    assert response.status_code == 421


@pytest.mark.parametrize("allowed", ["10.0.0.5", "10.0.0.5:8420"])
def test_lan_host_works_when_allowed(make_client, allowed):
    client = make_client(allowed_hosts=(allowed,), base_url=LAN_URL)
    assert client.post("/mcp", json=INITIALIZE, headers=auth()).status_code == 200


def test_allowed_hostname_works(make_client):
    client = make_client(allowed_hosts=("homeserver",), base_url="http://homeserver:8420")
    assert client.post("/mcp", json=INITIALIZE, headers=auth()).status_code == 200


def test_allowed_host_with_port_only_matches_that_port(make_client):
    client = make_client(allowed_hosts=("10.0.0.5:9999",), base_url=LAN_URL)
    assert client.post("/mcp", json=INITIALIZE, headers=auth()).status_code == 421


def test_foreign_origin_is_rejected(make_client):
    headers = {**auth(), "Origin": "http://evil.example"}
    response = make_client().post("/mcp", json=INITIALIZE, headers=headers)
    assert response.status_code == 403


def test_transport_security_lists_local_and_allowed_hosts():
    security = transport_security(http_settings(("homeserver", "10.0.0.5:8420")))
    assert security.enable_dns_rebinding_protection
    assert "127.0.0.1:*" in security.allowed_hosts
    assert "[::1]:*" in security.allowed_hosts
    assert {"homeserver", "homeserver:*", "10.0.0.5:8420"} <= set(security.allowed_hosts)
    assert "10.0.0.5:8420:*" not in security.allowed_hosts
    assert "http://homeserver:*" in security.allowed_origins


# Settings


def test_http_settings_defaults():
    settings = load_http_settings({"MCP_BEARER_TOKEN": TOKEN})
    assert settings.host == DEFAULT_HOST == "127.0.0.1"
    assert settings.port == DEFAULT_PORT == 8420
    assert settings.allowed_hosts == ()


def test_http_settings_from_env():
    settings = load_http_settings(
        {
            "MCP_BEARER_TOKEN": TOKEN,
            "MCP_HOST": "0.0.0.0",
            "MCP_PORT": "9000",
            "MCP_ALLOWED_HOSTS": " homeserver , 10.0.0.5,, ",
        }
    )
    assert (settings.host, settings.port) == ("0.0.0.0", 9000)
    assert settings.allowed_hosts == ("homeserver", "10.0.0.5")


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({}, "needs MCP_BEARER_TOKEN"),
        ({"MCP_BEARER_TOKEN": "change-me"}, "needs MCP_BEARER_TOKEN"),
        ({"MCP_BEARER_TOKEN": "short-but-secret"}, "at least 32 characters"),
        ({"MCP_BEARER_TOKEN": TOKEN, "MCP_PORT": "http"}, "whole number"),
        ({"MCP_BEARER_TOKEN": TOKEN, "MCP_PORT": "70000"}, "between 1 and 65535"),
    ],
)
def test_http_settings_errors(env, message):
    with pytest.raises(ConfigError, match=message) as caught:
        load_http_settings(env)
    assert "short-but-secret" not in str(caught.value)


@pytest.mark.parametrize(
    ("flag", "env", "expected"),
    [
        (None, {}, "stdio"),
        (None, {"MCP_TRANSPORT": "HTTP"}, "http"),
        ("stdio", {"MCP_TRANSPORT": "http"}, "stdio"),
        ("http", {}, "http"),
    ],
)
def test_resolve_transport(flag, env, expected):
    assert resolve_transport(flag, env) == expected


def test_resolve_transport_rejects_unknown():
    with pytest.raises(ConfigError, match="Transport must be"):
        resolve_transport(None, {"MCP_TRANSPORT": "sse"})


def test_main_refuses_http_without_token(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.delenv("MCP_BEARER_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="needs MCP_BEARER_TOKEN"):
        espn_fantasy_mcp.main(["--transport", "http"])


# Keeping the token out of logs


def test_rejected_requests_never_log_the_token(make_client, caplog):
    caplog.set_level(logging.DEBUG)
    client = make_client(base_url=LAN_URL)
    client.post("/mcp", json=INITIALIZE, headers=auth("wrong-" + TOKEN))
    client.post("/mcp", json=INITIALIZE, headers=auth())  # right token, rejected host
    assert caplog.records
    assert TOKEN not in caplog.text
    assert "authorization" not in caplog.text.lower()


def test_accepted_requests_never_log_the_token(make_client, caplog):
    caplog.set_level(logging.DEBUG)
    make_client().post("/mcp", json=INITIALIZE, headers=auth())
    assert caplog.records
    assert TOKEN not in caplog.text


def test_log_redaction_hides_the_token():
    stream_records = []

    class Collect(logging.Handler):
        def emit(self, record):
            stream_records.append(self.format(record))

    logger = logging.getLogger("espn_fantasy_mcp.test_redaction")
    handler = Collect()
    logger.addHandler(handler)
    try:
        install_log_redaction(TOKEN)
        logger.warning("header was Bearer %s", TOKEN)
        try:
            raise RuntimeError(f"failed with {TOKEN}")
        except RuntimeError:
            logger.exception("boom")
    finally:
        logger.removeHandler(handler)
    output = "\n".join(stream_records)
    assert TOKEN not in output
    assert output.count(REDACTED) >= 2
