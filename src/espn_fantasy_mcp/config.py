"""Load league settings from environment variables (usually a .env file).

A frozen dataclass is Python's version of an immutable plain object: once built, its fields
cannot be reassigned, so settings cannot drift while the server runs.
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


REQUIRED = ("ESPN_LEAGUE_ID", "ESPN_SEASON", "ESPN_TEAM_ID", "ESPN_S2", "ESPN_SWID")
INTEGER_KEYS = ("ESPN_LEAGUE_ID", "ESPN_SEASON", "ESPN_TEAM_ID")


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
