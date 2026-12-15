"""Settings load from environment variables and fail with clear messages."""

import pytest

from espn_fantasy_mcp.config import ConfigError, load_settings

GOOD = {
    "ESPN_LEAGUE_ID": "123456",
    "ESPN_SEASON": "2026",
    "ESPN_TEAM_ID": "1",
    "ESPN_S2": "test-espn-s2",
    "ESPN_SWID": "{00000000-0000-0000-0000-000000000000}",
}


def test_loads_valid_settings():
    settings = load_settings(GOOD)
    assert settings.league_id == 123456
    assert settings.team_id == 1


def test_names_every_missing_key():
    with pytest.raises(ConfigError, match="ESPN_S2, ESPN_SWID"):
        load_settings({k: v for k, v in GOOD.items() if k not in ("ESPN_S2", "ESPN_SWID")})


def test_rejects_non_numeric_ids():
    with pytest.raises(ConfigError, match="ESPN_TEAM_ID"):
        load_settings({**GOOD, "ESPN_TEAM_ID": "one"})
