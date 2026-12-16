"""The MCP tools as plain functions, so they are easy to test without a running server.

Each tool calls the ESPN source and then removes every projection field before returning.
ESPN projections are stored for later accuracy scoring, but Claude never sees them, so it
cannot anchor on them when giving lineup advice.
"""

from __future__ import annotations

from typing import Any

from espn_fantasy_mcp.sources.espn import POSITIONS, EspnSource

MAX_FREE_AGENTS = 100


def strip_projections(value: Any) -> Any:
    """Return a copy of value with every "projection" key removed, at any depth."""
    if isinstance(value, dict):
        return {k: strip_projections(v) for k, v in value.items() if k != "projection"}
    if isinstance(value, list):
        return [strip_projections(v) for v in value]
    return value


def get_my_roster(source: EspnSource) -> dict:
    """My team's roster: starters first, then bench and IR."""
    return strip_projections(source.roster())


def get_matchup(source: EspnSource, week: int | None = None) -> dict:
    """My matchup for a week (default: current week), with scores and both lineups."""
    if week is not None and week < 1:
        raise ValueError("week must be 1 or higher")
    return strip_projections(source.matchup(week=week))


def get_pending_transactions(source: EspnSource) -> dict:
    """My unprocessed waiver claims: bid, players to add, and players to drop."""
    return strip_projections(source.pending_transactions())


def get_league_settings(source: EspnSource) -> dict:
    """League rules: lineup slots, roster size, IR, FAAB and waivers, season, and scoring."""
    return strip_projections(source.league_settings())


def get_roster_depth(source: EspnSource) -> dict:
    """Available players per position this week against the starting slots to fill."""
    return strip_projections(source.roster_depth())


def get_league_standings(source: EspnSource) -> dict:
    """Every team's seed, record, points, streak, and playoff position."""
    return strip_projections(source.standings())


def get_player_details(source: EspnSource, name: str) -> dict:
    """One player's status, ownership, fantasy team, weekly game log, and upcoming games."""
    if not name or not name.strip():
        raise ValueError("name is required")
    return strip_projections(source.player_details(name.strip()))


def get_faab_budget(source: EspnSource) -> dict:
    """FAAB left for me (also after pending bids) and for every team in the league."""
    return strip_projections(source.faab_budget())


def get_free_agents(source: EspnSource, position: str | None = None, limit: int = 25) -> dict:
    """Available players, most owned first, optionally filtered by position."""
    if position is not None:
        position = position.strip().upper()
        if position in ("DST", "DEF"):
            position = "D/ST"
        if position not in POSITIONS:
            raise ValueError(f"position must be one of {', '.join(POSITIONS)}")
    if not 1 <= limit <= MAX_FREE_AGENTS:
        raise ValueError(f"limit must be between 1 and {MAX_FREE_AGENTS}")
    return strip_projections(source.free_agents(position=position, limit=limit))
