"""The MCP tools, run against the fictional fixture league."""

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
        tools.get_pending_transactions(source),
        tools.get_faab_budget(source),
        tools.get_league_settings(source),
        tools.get_roster_depth(source),
        tools.get_league_standings(source),
        tools.get_player_details(source, "Brody Kestrelmore"),
    ]
    for output in outputs:
        assert "projection" not in json.dumps(output).lower()


def test_source_keeps_projections_for_later_scoring(source):
    raw = source.roster()
    assert all("projection" in p for p in raw["players"])


def test_server_registers_every_tool(source):
    server = create_server(source)
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert names == {
        "get_my_roster",
        "get_matchup",
        "get_free_agents",
        "get_pending_transactions",
        "get_faab_budget",
        "get_league_settings",
        "get_roster_depth",
        "get_league_standings",
        "get_player_details",
    }


def test_pending_transactions_shows_my_unprocessed_claim(source):
    """Only my PENDING claim comes back: not executed, canceled, or other teams' claims."""
    result = tools.get_pending_transactions(source)
    assert result["team_id"] == 1
    assert len(result["claims"]) == 1, "the claim listed in weeks 2 and 3 must appear once"
    claim = result["claims"][0]
    assert claim["type"] == "WAIVER"
    assert claim["bid"] == 12
    assert claim["filed"].startswith("2026-09-17")
    assert [p["name"] for p in claim["adds"]] == ["Yael Stormcrest"]
    assert [p["name"] for p in claim["drops"]] == ["Finn Ashcombe"]
    assert "drops" in result["note"]


def test_pending_transactions_skip_already_processed_claims(source):
    """ESPN leaves a processed claim marked PENDING; its EXECUTED twin proves it is done."""
    claims = tools.get_pending_transactions(source)["claims"]
    added = {p["name"] for claim in claims for p in claim["adds"]}
    assert "Zane Mossgrove" not in added


def test_pending_claim_players_carry_details(source):
    claim = tools.get_pending_transactions(source)["claims"][0]
    dropped = claim["drops"][0]
    assert dropped["position"] == "RB"
    assert dropped["nfl_team"]
    assert dropped["injury_status"] == "OUT"


def test_pending_transactions_reads_this_week_and_last(source, fake_espn):
    tools.get_pending_transactions(source)
    periods = {
        call["params"]["scoringPeriodId"]
        for call in fake_espn
        if call["params"] and call["params"].get("view") == "mTransactions2"
    }
    assert periods == {2, 3}


def test_roster_flags_pending_drops(source):
    players = {p["name"]: p for p in tools.get_my_roster(source)["players"]}
    assert players["Finn Ashcombe"]["pending_drop"] is True
    assert not any(p["pending_drop"] for name, p in players.items() if name != "Finn Ashcombe")


def test_faab_budget_for_me(source):
    """Fixture: $100 budget, Team Alpha spent $4, and has a pending $12 bid."""
    result = tools.get_faab_budget(source)
    assert result["uses_faab"] is True
    assert result["budget"] == 100
    me = result["me"]
    assert me["name"] == "Team Alpha"
    assert (me["spent"], me["remaining"]) == (4, 96)
    assert me["pending_bids"] == 12, "only my one unprocessed claim counts"
    assert me["remaining_if_pending_bids_win"] == 84


def test_faab_budget_lists_every_team_most_first(source):
    teams = tools.get_faab_budget(source)["teams"]
    assert [t["remaining"] for t in teams] == [96, 92, 88, 84]
    assert [t["is_me"] for t in teams] == [True, False, False, False]


def test_faab_budget_when_league_has_no_faab(source, monkeypatch):
    monkeypatch.setattr(source.league.settings, "faab", False)
    assert tools.get_faab_budget(source)["uses_faab"] is False


def test_league_settings_lineup_uses_friendly_slot_names(source):
    lineup = tools.get_league_settings(source)["lineup"]
    slots = {slot["slot"]: slot["count"] for slot in lineup["starting_slots"]}
    assert slots == {
        "QB": 1,
        "RB": 1,
        "WR": 1,
        "TE": 1,
        "SUPERFLEX (QB/RB/WR/TE)": 1,
        "D/ST": 1,
        "FLEX (RB/WR/TE)": 1,
    }
    assert (lineup["starters"], lineup["bench"], lineup["roster_size"]) == (7, 1, 8)


def test_league_settings_ir_and_acquisitions(source):
    result = tools.get_league_settings(source)
    assert result["ir"]["slots"] == 1
    assert "IR" in result["ir"]["note"]
    acquisitions = result["acquisitions"]
    assert acquisitions["uses_faab"] is True
    assert (acquisitions["faab_budget"], acquisitions["minimum_bid"]) == (100, 0)
    assert acquisitions["season_pickup_limit"] is None, "ESPN's -1 means no limit"
    assert acquisitions["waiver_process_days"] == ["WEDNESDAY"]


def test_league_settings_season(source):
    season = tools.get_league_settings(source)["season"]
    assert season["regular_season_weeks"] == 14
    assert season["playoff_teams"] == 2
    assert season["trade_deadline"].startswith("2026-11-22")
    assert season["keepers_per_team"] == 0


def test_league_settings_scoring(source):
    scoring = tools.get_league_settings(source)["scoring"]
    assert scoring["type"] == "H2H_POINTS"
    assert scoring["points_per_reception"] == 1.0
    rules = {rule["abbr"]: rule["points"] for rule in scoring["rules"]}
    assert rules["FGY"] == 0.1, "kicker distance scoring must come through"
    assert rules["REC"] == 1.0


def depth_by_position(result: dict) -> dict:
    return {row["position"]: row for row in result["positions"]}


def test_roster_depth_treats_pending_drop_as_gone(source):
    """Finn Ashcombe is OUT and in my pending claim; the pending drop is the reason shown."""
    rb = depth_by_position(tools.get_roster_depth(source))["RB"]
    assert rb["available_count"] == 1
    assert rb["unavailable"] == [{"player": "Finn Ashcombe (RB, DAL)", "reason": "pending drop"}]
    assert rb["at_risk"] == [{"player": "Brody Kestrelmore (RB, BUF)", "status": "QUESTIONABLE"}]


def test_roster_depth_fills_flex_then_superflex(source):
    """My spare WR fills FLEX first (fewer eligible positions), leaving SUPERFLEX empty."""
    result = tools.get_roster_depth(source)
    flex = {row["slot"]: row for row in result["flex"]}
    assert flex["FLEX (RB/WR/TE)"]["filled_by"] == {"WR": 1}
    assert flex["SUPERFLEX (QB/RB/WR/TE)"]["fillable"] == 0
    assert result["shortfalls"] == ["SUPERFLEX (QB/RB/WR/TE): 0 of 1 slots can be filled"]


def test_roster_depth_flags_byes_and_ir(source):
    """Team Bravo: its WR is on bye and its other WR is in an IR slot."""
    result = tools.strip_projections(source.roster_depth(team_id=2))
    wr = depth_by_position(result)["WR"]
    assert wr["available_count"] == 0
    assert {u["reason"] for u in wr["unavailable"]} == {"BYE", "IR slot"}
    assert "WR: 0 available for 1 starting slots" in result["shortfalls"]
    assert depth_by_position(result)["TE"]["at_risk"][0]["status"] == "DOUBTFUL"


def test_standings_in_seed_order_with_playoff_line(source):
    teams = tools.get_league_standings(source)["teams"]
    assert [t["name"] for t in teams] == ["Team Delta", "Team Alpha", "Team Bravo", "Team Charlie"]
    assert [t["seed"] for t in teams] == [1, 2, 3, 4]
    assert [t["in_playoff_position"] for t in teams] == [True, True, False, False]
    assert [t["is_me"] for t in teams] == [False, True, False, False]


def test_standings_team_details(source):
    me = next(t for t in tools.get_league_standings(source)["teams"] if t["is_me"])
    assert me["record"] == "2-0-0"
    assert me["points_for_rank"] == 2
    assert me["point_differential"] == round(me["points_for"] - me["points_against"], 1)
    assert me["streak"] == "W2"
    assert me["division"] == "East"
    assert me["final_rank"] is None, "ESPN sets final rank only after the playoffs"


def test_standings_season_context(source):
    season = tools.get_league_standings(source)["season"]
    assert season["regular_season_complete"] is False
    assert season["weeks_left_including_this_one"] == 12
    assert season["playoff_teams"] == 2
    assert season["seeding_tiebreaker"] == "TOTAL_POINTS_SCORED"


def test_standings_keep_espn_playoff_odds_out_of_the_tool(source):
    """ESPN's playoff odds are a projection: stored in the source, never returned."""
    assert all("projection" in t for t in source.standings()["teams"])
    assert "projection" not in json.dumps(tools.get_league_standings(source))


def test_player_details_core_fields(source):
    result = tools.get_player_details(source, "Brody Kestrelmore")
    assert result["found"] is True
    player = result["player"]
    assert (player["position"], player["nfl_team"]) == ("RB", "BUF")
    assert player["injury_status"] == "QUESTIONABLE"
    assert player["fantasy_team"] == {"team_id": 1, "name": "Team Alpha", "is_me": True}
    assert "OP" in player["eligible_slots"] and "BE" not in player["eligible_slots"]


def test_player_details_game_log_has_volume_stats(source):
    log = tools.get_player_details(source, "Brody Kestrelmore")["game_log"]
    assert [g["week"] for g in log] == [1, 2, 3]
    assert [g["opponent"] for g in log] == ["ATL", "CHI", "CIN"]
    assert all(g["stats"]["rushingYards"] > 0 for g in log)


@pytest.mark.parametrize("query", ["brody kestrelmore", "BRODY KESTRELMORE.", "Kestrel"])
def test_player_details_matching_ignores_case_punctuation_and_partials(source, query):
    assert tools.get_player_details(source, query)["player"]["name"] == "Brody Kestrelmore"


def test_player_details_lists_matches_when_ambiguous(source):
    result = tools.get_player_details(source, "ow")
    assert result["found"] is False
    assert "Dax Hollowmere" in result["matches"] and len(result["matches"]) > 1


def test_player_details_suggests_close_names_for_typos(source):
    result = tools.get_player_details(source, "Brodie Kestrelmore")
    assert result["found"] is False
    assert result["did_you_mean"] == ["Brody Kestrelmore"]


def test_player_details_bye_week_and_upcoming(source):
    """Hollis Brightwater's NFL team is on bye in week 3; the schedule ends at week 4."""
    result = tools.get_player_details(source, "Hollis Brightwater")
    assert result["player"]["bye_week"] == 3
    assert result["game_log"][-1] == {"week": 3, "opponent": "BYE", "points": 0.0, "stats": {}}
    assert [(g["week"], g["opponent"]) for g in result["upcoming"]] == [(4, "DET")]
    assert result["upcoming"][0]["kickoff"][-6] in "+-", "kickoff carries a time zone offset"


def test_player_details_free_agent_has_no_fantasy_team(source):
    assert tools.get_player_details(source, "Yael Stormcrest")["player"]["fantasy_team"] is None


def test_player_details_requires_a_name(source):
    with pytest.raises(ValueError):
        tools.get_player_details(source, "  ")
