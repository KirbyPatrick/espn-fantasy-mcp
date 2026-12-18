"""Load settings from environment variables (usually a .env file).

A frozen dataclass is Python's version of an immutable plain object: once built, its fields
cannot be reassigned, so settings cannot drift while the server runs.

There are three groups. League settings are needed to serve the tools (stdio and http). HTTP
settings are only needed when the server runs over HTTP, so stdio users never set a bearer token.
Bridge settings are only needed by the local bridge, which has no ESPN settings at all.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


class ConfigError(ValueError):
    """Raised when a required setting is missing or malformed."""


@dataclass(frozen=True)
class Settings:
    league_id: int
    season: int
    team_id: int
    espn_s2: str
    swid: str


@dataclass(frozen=True)
class HttpSettings:
    host: str
    port: int
    bearer_token: str
    allowed_hosts: tuple[str, ...]


@dataclass(frozen=True)
class BridgeSettings:
    server_url: str
    bearer_token: str


REQUIRED = ("ESPN_LEAGUE_ID", "ESPN_SEASON", "ESPN_TEAM_ID", "ESPN_S2", "ESPN_SWID")
INTEGER_KEYS = ("ESPN_LEAGUE_ID", "ESPN_SEASON", "ESPN_TEAM_ID")

TRANSPORTS = ("stdio", "http", "bridge")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8420
MIN_TOKEN_LENGTH = 32
PLACEHOLDER_TOKEN = "change-me"
TOKEN_HINT = 'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(32))"'


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build Settings from env (defaults to os.environ). Errors name every missing key at once."""
    env = os.environ if env is None else env
    missing = [key for key in REQUIRED if not env.get(key, "").strip()]
    if missing:
        raise ConfigError(
            "Missing settings: "
            + ", ".join(missing)
            + ". Copy .env.example to .env and fill it in."
        )
    numbers = {}
    for key in INTEGER_KEYS:
        try:
            numbers[key] = int(env[key])
        except ValueError:
            raise ConfigError(f"{key} must be a whole number, got {env[key]!r}") from None
    return Settings(
        league_id=numbers["ESPN_LEAGUE_ID"],
        season=numbers["ESPN_SEASON"],
        team_id=numbers["ESPN_TEAM_ID"],
        espn_s2=env["ESPN_S2"].strip(),
        swid=env["ESPN_SWID"].strip(),
    )


def resolve_transport(flag: str | None, env: Mapping[str, str] | None = None) -> str:
    """Pick the transport: the --transport flag wins, then MCP_TRANSPORT, then stdio."""
    env = os.environ if env is None else env
    choice = (flag or env.get("MCP_TRANSPORT", "") or "stdio").strip().lower()
    if choice not in TRANSPORTS:
        raise ConfigError(f"Transport must be one of {', '.join(TRANSPORTS)}, got {choice!r}")
    return choice


def _bearer_token(env: Mapping[str, str], mode: str) -> str:
    """MCP_BEARER_TOKEN, checked for strength. Errors say what is wrong, never the token."""
    token = env.get("MCP_BEARER_TOKEN", "").strip()
    if not token or token == PLACEHOLDER_TOKEN:
        raise ConfigError(f"{mode} needs MCP_BEARER_TOKEN set. {TOKEN_HINT}")
    if len(token) < MIN_TOKEN_LENGTH:
        raise ConfigError(
            f"MCP_BEARER_TOKEN must be at least {MIN_TOKEN_LENGTH} characters. {TOKEN_HINT}"
        )
    return token


def load_bridge_settings(env: Mapping[str, str] | None = None) -> BridgeSettings:
    """Build BridgeSettings from env: the HTTP server's /mcp URL and its bearer token."""
    env = os.environ if env is None else env
    url = env.get("MCP_SERVER_URL", "").strip()
    if not url.startswith(("http://", "https://")):
        raise ConfigError(
            "Bridge mode needs MCP_SERVER_URL set to the server's MCP endpoint, "
            "like http://homeserver:8420/mcp"
        )
    return BridgeSettings(server_url=url, bearer_token=_bearer_token(env, "Bridge mode"))


def load_http_settings(env: Mapping[str, str] | None = None) -> HttpSettings:
    """Build HttpSettings from env. Refuses to start HTTP mode without a strong bearer token.

    Error messages never include the token itself, only what is wrong with it.
    """
    env = os.environ if env is None else env
    token = _bearer_token(env, "HTTP mode")

    raw_port = env.get("MCP_PORT", "").strip() or str(DEFAULT_PORT)
    try:
        port = int(raw_port)
    except ValueError:
        raise ConfigError(f"MCP_PORT must be a whole number, got {raw_port!r}") from None
    if not 1 <= port <= 65535:
        raise ConfigError(f"MCP_PORT must be between 1 and 65535, got {port}")

    allowed = tuple(
        name.strip() for name in env.get("MCP_ALLOWED_HOSTS", "").split(",") if name.strip()
    )
    return HttpSettings(
        host=env.get("MCP_HOST", "").strip() or DEFAULT_HOST,
        port=port,
        bearer_token=token,
        allowed_hosts=allowed,
    )
