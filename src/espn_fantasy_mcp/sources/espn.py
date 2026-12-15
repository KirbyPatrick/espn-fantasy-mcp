"""The ESPN data source: the only module that talks to ESPN.

It wraps the espn-api library and turns its objects into plain dicts. ESPN projections are kept
in a separate "projection" field on each player so their accuracy can be scored against other
sources later. Tools must never return that field (see tools.py).
"""

from __future__ import annotations

from espn_api.football import League

from espn_fantasy_mcp.config import Settings

POSITIONS = ("QB", "RB", "WR", "TE", "K", "D/ST")
BENCH_SLOTS = ("BE", "IR")


def _round(value) -> float:
    return round(float(value or 0), 1)


class EspnSource:
    """Read-only access to one ESPN fantasy football league."""

    def __init__(self, settings: Settings, league: League | None = None):
        self.settings = settings
        self._league = league  # tests pass a fixture-backed League; real runs load lazily

    @property
    def league(self) -> League:
        if self._league is None:
            self._league = League(
                league_id=self.settings.league_id,
                year=self.settings.season,
                espn_s2=self.settings.espn_s2,
                swid=self.settings.swid,
            )
        return self._league

    @property
    def current_week(self) -> int:
        return self.league.current_week

    def _team(self, team_id: int):
        team = self.league.get_team_data(team_id)
        if team is None:
            raise ValueError(f"No team with id {team_id} in this league")
        return team

    def team_summary(self, team) -> dict:
        return {
            "team_id": team.team_id,
            "name": team.team_name,
            "record": f"{team.wins}-{team.losses}-{team.ties}",
            "standing": team.standing,
        }

    def player(self, p, week: int) -> dict:
        """One player as a plain dict. Works for roster, box score, and free agent players."""
        if hasattr(p, "on_bye_week"):
            on_bye = bool(p.on_bye_week)
            opponent = getattr(p, "pro_opponent", None)
        else:
            game = (getattr(p, "schedule", None) or {}).get(str(week))
            on_bye = game is None
            opponent = game["team"] if game else None
        record = {
            "player_id": p.playerId,
            "name": p.name,
            "position": p.position,
            "nfl_team": p.proTeam,
            "injury_status": p.injuryStatus or "ACTIVE",
            "opponent": "BYE" if on_bye else opponent,
            "season_points": _round(p.total_points),
            "avg_points": _round(p.avg_points),
            "percent_owned": _round(p.percent_owned),
            "percent_started": _round(p.percent_started),
            "projection": {
                "season_points": _round(p.projected_total_points),
                "avg_points": _round(p.projected_avg_points),
            },
        }
        if hasattr(p, "points"):
            record["week_points"] = _round(p.points)
            record["game_played"] = getattr(p, "game_played", 0) == 100
            record["projection"]["week_points"] = _round(getattr(p, "projected_points", 0))
        return record

    def roster(self, team_id: int | None = None) -> dict:
        team = self._team(team_id or self.settings.team_id)
        week = self.current_week
        players = []
        for p in team.roster:
            row = self.player(p, week)
            row["lineup_slot"] = p.lineupSlot
            players.append(row)
        players.sort(key=lambda r: r["lineup_slot"] in BENCH_SLOTS)  # starters first
        return {"week": week, "team": self.team_summary(team), "players": players}

    def matchup(self, week: int | None = None, team_id: int | None = None) -> dict:
        week = week or self.current_week
        team_id = team_id or self.settings.team_id
        for box in self.league.box_scores(week=week):
            sides = {
                box.home_team.team_id if box.home_team else None: (
                    box.home_team,
                    box.home_score,
                    box.home_lineup,
                ),
                box.away_team.team_id if box.away_team else None: (
                    box.away_team,
                    box.away_score,
                    box.away_lineup,
                ),
            }
            if team_id not in sides:
                continue
            mine = sides.pop(team_id)
            theirs = next(iter(sides.values()))
            return {
                "week": week,
                "is_playoff": bool(getattr(box, "is_playoff", False)),
                "me": self._side(*mine, week),
                "opponent": self._side(*theirs, week) if theirs[0] else None,
            }
        return {"week": week, "me": None, "opponent": None}

    def _side(self, team, score, lineup, week: int) -> dict:
        players = []
        for p in lineup:
            row = self.player(p, week)
            row["lineup_slot"] = p.slot_position
            players.append(row)
        players.sort(key=lambda r: r["lineup_slot"] in BENCH_SLOTS)
        return {**self.team_summary(team), "score": _round(score), "lineup": players}

    def free_agents(self, position: str | None = None, limit: int = 25) -> dict:
        week = self.current_week
        found = self.league.free_agents(size=limit, position=position)
        players = sorted(
            (self.player(p, week) for p in found),
            key=lambda r: r["percent_owned"],
            reverse=True,
        )
        return {"week": week, "position": position or "ALL", "players": players}
