"""The ESPN data source: the only module that talks to ESPN.

It wraps the espn-api library and turns its objects into plain dicts. ESPN projections are kept
in a separate "projection" field on each player so their accuracy can be scored against other
sources later. Tools must never return that field (see tools.py).
"""

from __future__ import annotations

import difflib
import json
import re
from datetime import UTC, datetime

from espn_api.football import League

from espn_fantasy_mcp.config import Settings

POSITIONS = ("QB", "RB", "WR", "TE", "K", "D/ST")
BENCH_SLOTS = ("BE", "IR")

# Transaction types that can sit unprocessed. Lineup moves ("ROSTER") always execute at once.
PENDING_TYPES = ("WAIVER", "FREEAGENT")
# ESPN lineup slot labels (from espn-api) mapped to names a fantasy player would recognize.
SLOT_NAMES = {
    "OP": "SUPERFLEX (QB/RB/WR/TE)",
    "RB/WR/TE": "FLEX (RB/WR/TE)",
    "RB/WR": "FLEX (RB/WR)",
    "WR/TE": "FLEX (WR/TE)",
}
NON_STARTING_SLOTS = ("BE", "IR")
SCORING_STAT_RECEPTION = 53

# Which positions can fill each flex-style slot. Any other starting slot is a dedicated
# position slot whose label matches the player's position.
FLEX_ELIGIBILITY = {
    "RB/WR": ("RB", "WR"),
    "WR/TE": ("WR", "TE"),
    "RB/WR/TE": ("RB", "WR", "TE"),
    "OP": ("QB", "RB", "WR", "TE"),
}
UNAVAILABLE_STATUSES = ("OUT", "INJURY_RESERVE", "SUSPENSION")
AT_RISK_STATUSES = ("QUESTIONABLE", "DOUBTFUL")
DEPTH_NOTE = (
    "Available means not OUT, on injured reserve, suspended, on bye this week, in an IR slot, "
    "or a pending drop. QUESTIONABLE and DOUBTFUL players count as available but are listed "
    "under at_risk. Flex slots are filled with players left over after dedicated slots."
)
IR_NOTE = (
    "ESPN's league settings give only the number of IR slots, not which injury statuses "
    "qualify. Check the league's IR rules before planning an IR move."
)
PENDING_NOTE = (
    "Players in 'drops' are still on the ESPN roster until waivers process. Treat them as "
    "gone when giving advice. ESPN only shows your own pending claims, never other teams'."
)


def _round(value) -> float:
    return round(float(value or 0), 1)


MAX_NAME_MATCHES = 10
UPCOMING_WEEKS = 3


def _normalize_name(name: str) -> str:
    """Lowercase, drop punctuation, collapse spaces: "D.J. Moore Jr." -> "dj moore jr"."""
    return " ".join(re.sub(r"[^a-z0-9/ ]", "", name.lower()).split())


def _iso(epoch_ms) -> str | None:
    """ESPN timestamps are milliseconds since 1970 (like JavaScript's Date.now())."""
    if not epoch_ms:
        return None
    return datetime.fromtimestamp(epoch_ms / 1000, UTC).isoformat(timespec="minutes")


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
        team_id = team_id or self.settings.team_id
        team = self._team(team_id)
        week = self.current_week
        # Pending claims are only visible for my own team, so skip the lookup for others.
        pending_drops = set()
        if team_id == self.settings.team_id:
            pending_drops = {
                item["playerId"]
                for tx in self._pending(team_id)
                for item in tx.get("items") or []
                if item.get("type") == "DROP"
            }
        players = []
        for p in team.roster:
            row = self.player(p, week)
            row["lineup_slot"] = p.lineupSlot
            row["pending_drop"] = p.playerId in pending_drops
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

    def _transactions(self, scoring_period: int) -> list[dict]:
        """Raw ESPN transactions (the mTransactions2 view) for one scoring period."""
        filters = {"transactions": {"filterType": {"value": list(PENDING_TYPES)}}}
        data = self.league.espn_request.league_get(
            params={"view": "mTransactions2", "scoringPeriodId": scoring_period},
            headers={"x-fantasy-filter": json.dumps(filters)},
        )
        return data.get("transactions") or []

    def _pending(self, team_id: int) -> list[dict]:
        """A team's unprocessed claims, oldest first.

        Two ESPN quirks shape this:
        1. A claim filed last week that has not processed yet can be listed under both weeks,
           so this reads the current and previous scoring period and keeps one copy of each.
        2. When a claim processes, ESPN leaves the original marked PENDING and adds a separate
           EXECUTED, CANCELED, or FAILED record whose relatedTransactionId points back to it.
           Any claim with such a record is already resolved, so it is skipped.
        """
        period = self.league.scoringPeriodId
        transactions = [
            tx
            for scoring_period in (period, period - 1)
            if scoring_period >= 1
            for tx in self._transactions(scoring_period)
        ]
        resolved = {
            tx["relatedTransactionId"] for tx in transactions if tx.get("relatedTransactionId")
        }
        found: dict[str, dict] = {}
        for tx in transactions:
            if (
                tx.get("status") == "PENDING"
                and tx.get("teamId") == team_id
                and tx["id"] not in resolved
            ):
                found.setdefault(tx["id"], tx)
        return sorted(found.values(), key=lambda tx: tx.get("proposedDate") or 0)

    def _player_briefs(self, player_ids: set[int]) -> dict[int, dict]:
        """Name, position, NFL team, and injury status for any players, in one request."""
        if not player_ids:
            return {}
        found = self.league.player_info(playerId=sorted(player_ids)) or []
        if not isinstance(found, list):  # espn-api returns a bare Player when there is one
            found = [found]
        return {
            p.playerId: {
                "player_id": p.playerId,
                "name": p.name,
                "position": p.position,
                "nfl_team": p.proTeam,
                "injury_status": p.injuryStatus or "ACTIVE",
            }
            for p in found
        }

    def pending_transactions(self, team_id: int | None = None) -> dict:
        team_id = team_id or self.settings.team_id
        pending = self._pending(team_id)
        ids = {item["playerId"] for tx in pending for item in tx.get("items") or []}
        briefs = self._player_briefs(ids)

        def brief(player_id: int) -> dict:
            return briefs.get(player_id, {"player_id": player_id, "name": "Unknown"})

        claims = []
        for tx in pending:
            items = tx.get("items") or []
            claims.append(
                {
                    "transaction_id": tx["id"],
                    "type": tx.get("type"),
                    "bid": tx.get("bidAmount") or 0,
                    "filed": _iso(tx.get("proposedDate")),
                    "adds": [brief(i["playerId"]) for i in items if i.get("type") == "ADD"],
                    "drops": [brief(i["playerId"]) for i in items if i.get("type") == "DROP"],
                }
            )
        return {
            "week": self.current_week,
            "team_id": team_id,
            "claims": claims,
            "note": PENDING_NOTE,
        }

    def league_settings(self) -> dict:
        """Lineup slots, roster limits, IR, FAAB and waiver rules, season format, and scoring."""
        s = self.league.settings
        counts = {label: n for label, n in s.position_slot_counts.items() if n}
        starters = [
            {"slot": SLOT_NAMES.get(label, label), "count": n}
            for label, n in counts.items()
            if label not in NON_STARTING_SLOTS
        ]
        bench = counts.get("BE", 0)
        scoring = [
            {"stat": item["label"], "abbr": item["abbr"], "points": item["points"]}
            for item in s.scoring_format
            if item.get("points")
        ]
        reception = next(
            (i["points"] for i in s.scoring_format if i.get("id") == SCORING_STAT_RECEPTION), 0
        )
        limit = s.acquisition_limit
        return {
            "team_count": s.team_count,
            "lineup": {
                "starting_slots": starters,
                "starters": sum(slot["count"] for slot in starters),
                "bench": bench,
                "roster_size": sum(slot["count"] for slot in starters) + bench,
            },
            "ir": {"slots": counts.get("IR", 0), "note": IR_NOTE},
            "acquisitions": {
                "uses_faab": s.faab,
                "faab_budget": s.acquisition_budget if s.faab else None,
                "minimum_bid": s.minimum_bid if s.faab else None,
                "season_pickup_limit": None if limit is None or limit < 0 else limit,
                "waiver_process_days": s.waiver_process_days,
                "waiver_process_hour": s.waiver_process_hour,
            },
            "season": {
                "regular_season_weeks": s.reg_season_count,
                "playoff_teams": s.playoff_team_count,
                "weeks_per_playoff_round": s.playoff_matchup_period_length,
                "trade_deadline": _iso(s.trade_deadline),
                "trade_veto_votes_required": s.veto_votes_required,
                "keepers_per_team": s.keeper_count,
            },
            "scoring": {
                "type": s.scoring_type,
                "points_per_reception": reception,
                "rules": scoring,
            },
        }

    def roster_depth(self, team_id: int | None = None) -> dict:
        """Available players per position against the starting slots they need to fill."""
        roster = self.roster(team_id)
        counts = {
            label: n
            for label, n in self.league.settings.position_slot_counts.items()
            if n and label not in NON_STARTING_SLOTS
        }
        dedicated = {label: n for label, n in counts.items() if label not in FLEX_ELIGIBILITY}
        flex = {label: n for label, n in counts.items() if label in FLEX_ELIGIBILITY}

        by_position: dict[str, dict] = {}
        for p in roster["players"]:
            entry = by_position.setdefault(
                p["position"], {"available": [], "at_risk": [], "unavailable": []}
            )
            label = f"{p['name']} ({p['position']}, {p['nfl_team']})"
            status = p["injury_status"]
            if p["pending_drop"]:
                reason = "pending drop"
            elif p["lineup_slot"] == "IR":
                reason = "IR slot"
            elif status in UNAVAILABLE_STATUSES:
                reason = status
            elif p["opponent"] == "BYE":
                reason = "BYE"
            else:
                reason = None
            if reason:
                entry["unavailable"].append({"player": label, "reason": reason})
                continue
            entry["available"].append(label)
            if status in AT_RISK_STATUSES:
                entry["at_risk"].append({"player": label, "status": status})

        shortfalls = []
        positions = []
        leftover: dict[str, int] = {}
        for position in sorted(set(dedicated) | set(by_position)):
            entry = by_position.get(position, {"available": [], "at_risk": [], "unavailable": []})
            slots = dedicated.get(position, 0)
            available = len(entry["available"])
            leftover[position] = max(available - slots, 0)
            if available < slots:
                shortfalls.append(f"{position}: {available} available for {slots} starting slots")
            positions.append(
                {
                    "position": position,
                    "starting_slots": slots,
                    "available_count": available,
                    **entry,
                }
            )

        # Fill the most restrictive flex slots first. Superflex prefers a QB when one is left,
        # since that is the point of the slot in most leagues.
        flex_rows = []
        for label in sorted(flex, key=lambda name: len(FLEX_ELIGIBILITY[name])):
            eligible = FLEX_ELIGIBILITY[label]
            filled_by: dict[str, int] = {}
            for _ in range(flex[label]):
                options = [pos for pos in eligible if leftover.get(pos, 0) > 0]
                if not options:
                    break
                pick = (
                    "QB"
                    if label == "OP" and "QB" in options
                    else max(options, key=lambda pos: leftover[pos])
                )
                leftover[pick] -= 1
                filled_by[pick] = filled_by.get(pick, 0) + 1
            name = SLOT_NAMES.get(label, label)
            fillable = sum(filled_by.values())
            if fillable < flex[label]:
                shortfalls.append(f"{name}: {fillable} of {flex[label]} slots can be filled")
            flex_rows.append(
                {"slot": name, "slots": flex[label], "fillable": fillable, "filled_by": filled_by}
            )

        return {
            "week": roster["week"],
            "team": roster["team"],
            "positions": positions,
            "flex": flex_rows,
            "shortfalls": shortfalls,
            "note": DEPTH_NOTE,
        }

    def standings(self) -> dict:
        """Every team in playoff-seed order (final rank once ESPN sets it), with season context."""
        s = self.league.settings
        week = self.current_week
        teams = self.league.standings()
        by_points = sorted(teams, key=lambda t: t.points_for, reverse=True)
        points_rank = {t.team_id: rank for rank, t in enumerate(by_points, start=1)}
        rows = []
        for t in teams:
            streak = f"{t.streak_type[:1]}{t.streak_length}" if t.streak_length else None
            rows.append(
                {
                    "seed": t.standing,
                    "final_rank": t.final_standing or None,
                    "team_id": t.team_id,
                    "name": t.team_name,
                    "is_me": t.team_id == self.settings.team_id,
                    "record": f"{t.wins}-{t.losses}-{t.ties}",
                    "points_for": _round(t.points_for),
                    "points_against": _round(t.points_against),
                    "point_differential": _round(t.points_for - t.points_against),
                    "points_for_rank": points_rank[t.team_id],
                    "streak": streak,
                    "division": t.division_name or None,
                    "waiver_priority": t.waiver_rank or None,
                    "in_playoff_position": 0 < t.standing <= s.playoff_team_count,
                    # ESPN's simulated playoff odds are a projection: kept, never returned.
                    "projection": {"playoff_odds_percent": _round(t.playoff_pct)},
                }
            )
        return {
            "week": week,
            "season": {
                "regular_season_weeks": s.reg_season_count,
                "regular_season_complete": week > s.reg_season_count,
                "weeks_left_including_this_one": max(s.reg_season_count - week + 1, 0),
                "playoff_teams": s.playoff_team_count,
                "seeding_tiebreaker": s.playoff_seed_tie_rule,
            },
            "teams": rows,
        }

    def find_players(self, query: str) -> list[tuple[int, str]]:
        """Players whose name matches the query: exact first, then partial. Ignores case and
        punctuation. espn-api's own name map keeps only one player per name, so this builds
        its own from the id-to-name entries."""
        players = [
            (pid, name) for pid, name in self.league.player_map.items() if isinstance(pid, int)
        ]
        wanted = _normalize_name(query)
        exact = [p for p in players if _normalize_name(p[1]) == wanted]
        if exact:
            return exact
        return [p for p in players if wanted and wanted in _normalize_name(p[1])]

    def player_details(self, query: str) -> dict:
        """One player's status, ownership, fantasy team, game log, and upcoming schedule."""
        matches = self.find_players(query)
        if not matches:
            names = {
                _normalize_name(n): n
                for pid, n in self.league.player_map.items()
                if isinstance(pid, int)
            }
            close = difflib.get_close_matches(_normalize_name(query), list(names), n=5, cutoff=0.7)
            return {
                "found": False,
                "query": query,
                "did_you_mean": [names[c] for c in close],
            }
        if len(matches) > 1:
            return {
                "found": False,
                "query": query,
                "matches": sorted(name for _pid, name in matches)[:MAX_NAME_MATCHES],
                "note": "Several players match. Ask again with one of these full names.",
            }

        p = self.league.player_info(playerId=matches[0][0])
        if isinstance(p, list):  # espn-api returns a list when ESPN sends back more than one
            p = p[0]
        week = self.current_week
        owner = self.league.get_team_data(p.onTeamId) if p.onTeamId else None

        def opponent(w: int) -> str:
            game = p.schedule.get(str(w))
            return game["team"] if game else "BYE"

        game_log = []
        for w in range(1, week + 1):
            stats = p.stats.get(w, {})
            if "points" not in stats and opponent(w) != "BYE":
                continue  # no actual stats yet (game not played, or player not active)
            game_log.append(
                {
                    "week": w,
                    "opponent": opponent(w),
                    "points": _round(stats.get("points")),
                    # Raw stats (targets, receptions, carries, yards, and more): role and volume.
                    "stats": {k: v for k, v in (stats.get("breakdown") or {}).items() if v},
                    "projection": {"points": _round(stats.get("projected_points"))},
                }
            )

        # A week inside the NFL schedule with no game is a bye. Weeks past the last scheduled
        # game are unknown (or the season is over), so they are left out.
        last_scheduled = max((int(k) for k in p.schedule), default=0)
        bye = next((w for w in range(1, last_scheduled + 1) if str(w) not in p.schedule), None)
        upcoming = []
        for w in range(week + 1, min(week + UPCOMING_WEEKS, last_scheduled) + 1):
            game = p.schedule.get(str(w))
            upcoming.append(
                {
                    "week": w,
                    "opponent": game["team"] if game else "BYE",
                    # espn-api gives local time with no zone; astimezone() adds the offset.
                    "kickoff": game["date"].astimezone().isoformat(timespec="minutes")
                    if game
                    else None,
                }
            )

        return {
            "found": True,
            "week": week,
            "player": {
                "player_id": p.playerId,
                "name": p.name,
                "position": p.position,
                "nfl_team": p.proTeam,
                "injury_status": p.injuryStatus or "ACTIVE",
                "eligible_slots": [s for s in p.eligibleSlots if s not in ("BE", "IR", "")],
                "fantasy_team": (
                    {
                        "team_id": owner.team_id,
                        "name": owner.team_name,
                        "is_me": owner.team_id == self.settings.team_id,
                    }
                    if owner
                    else None
                ),
                "percent_owned": _round(p.percent_owned),
                "percent_started": _round(p.percent_started),
                "season_points": _round(p.total_points),
                "avg_points": _round(p.avg_points),
                "bye_week": bye,
                "projection": {
                    "season_points": _round(p.projected_total_points),
                    "avg_points": _round(p.projected_avg_points),
                },
            },
            "game_log": game_log,
            "upcoming": upcoming,
        }

    def faab_budget(self, team_id: int | None = None) -> dict:
        """Remaining FAAB (free agent acquisition budget) for my team and every rival."""
        team_id = team_id or self.settings.team_id
        settings = self.league.settings
        if not settings.faab:
            return {"uses_faab": False, "note": "This league does not use a FAAB budget."}
        budget = settings.acquisition_budget
        teams = sorted(
            (
                {
                    "team_id": t.team_id,
                    "name": t.team_name,
                    "spent": t.acquisition_budget_spent,
                    "remaining": budget - t.acquisition_budget_spent,
                    "is_me": t.team_id == team_id,
                }
                for t in self.league.teams
            ),
            key=lambda row: row["remaining"],
            reverse=True,
        )
        me = next(row for row in teams if row["is_me"])
        # ESPN only subtracts a bid once waivers process, so show what is left if every
        # pending bid wins. Only my own pending bids are visible.
        pending_bids = sum(tx.get("bidAmount") or 0 for tx in self._pending(team_id))
        return {
            "uses_faab": True,
            "budget": budget,
            "minimum_bid": settings.minimum_bid,
            "me": {
                **me,
                "pending_bids": pending_bids,
                "remaining_if_pending_bids_win": me["remaining"] - pending_bids,
            },
            "teams": teams,
        }
