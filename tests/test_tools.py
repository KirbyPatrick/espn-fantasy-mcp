"""The three core tools, run against the fictional fixture league."""

from __future__ import annotations

import asyncio
import json

import pytest
from conftest import TEST_ESPN_S2, TEST_LEAGUE_ID, TEST_SEASON, TEST_SWID

from espn_fantasy_mcp import tools
from espn_fantasy_mcp.config import Settings
from espn_fantasy_mcp.server import create_server
from espn_fantasy_mcp.sources.espn import EspnSource


@pytest.fixture
def source(league) -> EspnSource:
    settings = Settings(TEST_LEAGUE_ID, TEST_SEASON, 1, TEST_ESPN_S2, TEST_SWID)
    return EspnSource(settings, league=league)


def test_my_roster(source):
    result = tools.get_my_roster(source)
    assert result["team"]["name"] == "Team Alpha"
    assert result["week"] == 3
    players = result["players"]
    assert len(players) == 7
    slots = [p["lineup_slot"] for p in players]
    first_bench = next(i for i, s in enumerate(slots) if s in ("BE", "IR"))
    assert all(s in ("BE", "IR") for s in slots[first_bench:]), "starters must come first"
    assert {"name", "position", "nfl_team", "injury_status", "opponent"} <= set(players[0])


def test_roster_flags_injuries(source):
    players = {p["name"]: p for p in tools.get_my_roster(source)["players"]}
    assert players["Finn Ashcombe"]["injury_status"] == "OUT"


def test_matchup_includes_opponent_roster(source):
    result = tools.get_matchup(source)
    assert result["week"] == 3
    assert result["me"]["name"] == "Team Alpha"
    assert result["opponent"]["name"] == "Team Delta"
    assert len(result["me"]["lineup"]) == 7
    assert len(result["opponent"]["lineup"]) == 7
    assert result["me"]["score"] > 0


def test_matchup_marks_bye_weeks(source):
    """Team Bravo (id 2) has players on bye in week 3; the source flags them as BYE."""
    result = tools.strip_projections(source.matchup(week=3, team_id=2))
    byes = {p["name"] for p in result["me"]["lineup"] if p["opponent"] == "BYE"}
    assert byes == {"Hollis Brightwater", "Indy Larkspur"}


def test_roster_marks_bye_weeks(source):
    """Roster players use the NFL schedule, so the same players show as BYE."""
    players = source.roster(team_id=2)["players"]
    assert {p["name"] for p in players if p["opponent"] == "BYE"} == {
        "Hollis Brightwater",
        "Indy Larkspur",
    }


def test_past_week_matchup(source):
    result = tools.get_matchup(source, week=1)
    assert result["week"] == 1
    assert result["me"]["score"] > 0 and result["opponent"]["score"] > 0


def test_free_agents_sorted_by_ownership(source):
    players = tools.get_free_agents(source)["players"]
    owned = [p["percent_owned"] for p in players]
    assert len(players) == 6
    assert owned == sorted(owned, reverse=True)


def test_free_agents_position_filter(source):
    result = tools.get_free_agents(source, position="wr")
    assert result["position"] == "WR"
    assert result["players"] and all(p["position"] == "WR" for p in result["players"])


@pytest.mark.parametrize(
    "kwargs", [{"position": "LB"}, {"limit": 0}, {"limit": 101}], ids=["position", "low", "high"]
)
def test_free_agents_rejects_bad_input(source, kwargs):
    with pytest.raises(ValueError):
        tools.get_free_agents(source, **kwargs)


def test_no_tool_ever_returns_projections(source):
    """ESPN projections stay in the source layer. Claude must never see them."""
    outputs = [
        tools.get_my_roster(source),
        tools.get_matchup(source),
        tools.get_matchup(source, week=1),
        tools.get_free_agents(source),
    ]
    for output in outputs:
        assert "projection" not in json.dumps(output).lower()


def test_source_keeps_projections_for_later_scoring(source):
    raw = source.roster()
    assert all("projection" in p for p in raw["players"])


def test_server_registers_three_tools(source):
    server = create_server(source)
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert names == {"get_my_roster", "get_matchup", "get_free_agents"}
