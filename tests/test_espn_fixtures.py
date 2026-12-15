"""Prove the saved ESPN fixtures parse through espn-api and cover each planned read-only tool."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from conftest import FIXTURE_DIR, load_fixture

BUILDER = Path(__file__).parent / "fixtures" / "build_espn.py"
MY_TEAM_ID = 1


def load_builder():
    spec = importlib.util.spec_from_file_location("build_espn", BUILDER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_fixtures_match_builder():
    builder = load_builder()
    expected = builder.build_all()
    committed = {p.name for p in FIXTURE_DIR.glob("*.json")}
    assert committed == set(expected), "Regenerate: uv run python tests/fixtures/build_espn.py"
    for name, data in expected.items():
        assert (FIXTURE_DIR / name).read_text() == builder.render(data), f"{name} is stale"


def test_fixtures_hold_no_secrets_or_real_identifiers():
    """Guard the public repo: only placeholder GUIDs, no cookies, no IP addresses."""
    guid = re.compile(r"\{[0-9A-Fa-f-]{36}\}")
    ipv4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
    for path in FIXTURE_DIR.glob("*.json"):
        text = path.read_text()
        for match in guid.findall(text):
            assert match.startswith("{00000000-0000-0000-0000-"), f"{path.name}: {match}"
        assert not ipv4.search(text), f"{path.name} contains an IP address"
        assert "espn_s2" not in text.lower(), f"{path.name} mentions espn_s2"


def test_league_loads_without_network(league, fake_espn):
    assert league.league_id == 123456
    assert league.current_week == 3
    assert len(league.teams) == 4
    assert all("lm-api-reads.fantasy.espn.com" in call["url"] for call in fake_espn)


def test_my_roster(league):
    team = league.get_team_data(MY_TEAM_ID)
    assert team.team_name == "Team Alpha"
    assert len(team.roster) == 7
    slots = {p.lineupSlot for p in team.roster}
    assert {"QB", "RB", "WR", "TE", "D/ST", "BE", "RB/WR/TE"} <= slots
    defense = next(p for p in team.roster if p.position == "D/ST")
    assert defense.playerId < 0


def test_standings(league):
    standings = league.standings()
    assert [t.standing for t in standings] == [1, 2, 3, 4]
    for team in standings:
        assert team.wins + team.losses + team.ties == 2
    assert sum(t.wins for t in standings) == sum(t.losses for t in standings)
    assert {t.division_name for t in standings} == {"East", "West"}


def test_weekly_matchup_with_opponent_roster(league):
    box_scores = league.box_scores(week=3)
    mine = next(b for b in box_scores if MY_TEAM_ID in (b.home_team.team_id, b.away_team.team_id))
    opponent = mine.away_team if mine.home_team.team_id == MY_TEAM_ID else mine.home_team
    assert opponent.team_name == "Team Delta"
    assert len(mine.home_lineup) == 7
    assert len(mine.away_lineup) == 7
    assert mine.home_score > 0


def test_completed_week_scores(league):
    matchups = league.scoreboard(week=1)
    assert len(matchups) == 2
    assert all(m.home_score > 0 and m.away_score > 0 for m in matchups)


def test_bye_week_players_are_flagged(league):
    box_scores = league.box_scores(week=3)
    players = [p for b in box_scores for p in b.home_lineup + b.away_lineup]
    on_bye = {p.name for p in players if p.on_bye_week}
    assert "Hollis Brightwater" in on_bye
    assert "Avery Quillfeather" not in on_bye


def test_free_agents_sorted_by_ownership(league):
    free_agents = league.free_agents(size=10)
    owned = [p.percent_owned for p in free_agents]
    assert len(free_agents) == 6
    assert owned == sorted(owned, reverse=True)
    assert all(0 <= pct <= 100 for pct in owned)


def test_free_agents_position_filter(league):
    receivers = league.free_agents(position="WR")
    assert receivers
    assert all(p.position == "WR" for p in receivers)


def test_player_details_and_injury_status(league):
    player = league.player_info(name="Finn Ashcombe")
    assert player.injuryStatus == "OUT"
    assert player.injured is True
    assert player.onTeamId == MY_TEAM_ID
    assert player.total_points > 0


def test_league_settings(league):
    settings = league.settings
    assert settings.name == "Sample League"
    assert settings.team_count == 4
    assert settings.faab is True
    assert settings.acquisition_budget == 100
    assert settings.position_slot_counts["QB"] == 1
    assert any(item["abbr"] != "Unknown" for item in settings.scoring_format)


def test_fixtures_include_espn_projections_like_real_responses():
    """Real ESPN data carries projections (statSourceId 1). Tools should be able to drop them."""
    stats = load_fixture("league.json")["teams"][0]["roster"]["entries"][0]
    sources = {s["statSourceId"] for s in stats["playerPoolEntry"]["player"]["stats"]}
    assert sources == {0, 1}
