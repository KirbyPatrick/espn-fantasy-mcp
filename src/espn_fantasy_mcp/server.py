"""The MCP server: registers the tools with FastMCP and runs them.

FastMCP turns each decorated function into an MCP tool. Its docstring becomes the description
Claude reads to decide when to call it, and its type hints become the input schema.

The same server runs over stdio (how Claude Desktop launches local servers) or over streamable
HTTP for the home server. See http_app.py for the HTTP layers: bearer auth, /health, and the
allowed hosts list.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from espn_fantasy_mcp import tools
from espn_fantasy_mcp.sources.espn import EspnSource

INSTRUCTIONS = (
    "Read-only access to the user's ESPN fantasy football league. ESPN projections are "
    "deliberately left out: base advice on role, usage, real points, injuries, and matchups. "
    "Before any waiver, free agent, or lineup advice, call get_pending_transactions: players "
    "the user has already put up as drops still appear on the roster until waivers process."
)


def create_server(
    source: EspnSource, transport_security: TransportSecuritySettings | None = None
) -> FastMCP:
    mcp = FastMCP("espn-fantasy", instructions=INSTRUCTIONS, transport_security=transport_security)

    @mcp.tool()
    def get_my_roster() -> dict:
        """Get my fantasy team's current roster: each player's position, NFL team, lineup slot,
        injury status, this week's opponent (or BYE), season points, average points, and
        ownership. Starters come first, then bench and IR. pending_drop is true for players
        I have already put up as drops in a waiver claim that has not processed yet."""
        return tools.get_my_roster(source)

    @mcp.tool()
    def get_pending_transactions() -> dict:
        """Get my unprocessed waiver claims: each claim's bid, when it was filed, the players
        it adds, and the players it drops (name, position, NFL team, injury status). Check
        this before waiver or lineup advice, because dropped players stay on the ESPN roster
        until waivers process. Other teams' pending claims are private on ESPN."""
        return tools.get_pending_transactions(source)

    @mcp.tool()
    def get_league_settings() -> dict:
        """Get the league's rules: starting lineup slots (including FLEX and SUPERFLEX),
        bench size, roster size, IR slots, FAAB budget and minimum bid, pickup limits, waiver
        processing days, regular season length, playoff teams, trade deadline, keepers, and
        every scoring rule (points per reception, kicker scoring, and more). Check it before
        advice that depends on lineup or scoring rules."""
        return tools.get_league_settings(source)

    @mcp.tool()
    def get_roster_depth() -> dict:
        """Get my roster depth this week: for each position, how many starting slots it has,
        which players are available, which are at risk (QUESTIONABLE or DOUBTFUL), and which
        are unavailable and why (OUT, IR, suspended, bye, or a pending drop). Also shows how
        many FLEX and SUPERFLEX slots my leftover players can fill, and lists every shortfall.
        Use it to find lineup holes and which positions to target on waivers."""
        return tools.get_roster_depth(source)

    @mcp.tool()
    def get_league_standings() -> dict:
        """Get the league standings in playoff-seed order: each team's seed, record, points
        for and against, point differential, points-for rank, streak, division, waiver
        priority, whether it holds a playoff spot, and final rank once the season ends. Also
        gives regular season length, weeks left, playoff teams, and the seeding tiebreaker."""
        return tools.get_league_standings(source)

    @mcp.tool()
    def get_player_details(name: str) -> dict:
        """Look up any NFL player by name (case and punctuation do not matter; partial names
        work). Returns position, NFL team, injury status, which fantasy team owns them (if
        any), ownership across ESPN, season and average points, bye week, a week-by-week game
        log with opponent, fantasy points, and raw stats such as targets, receptions, carries,
        and yards, plus the next three weeks of opponents. If several players match, returns
        their names so you can ask again with the full name."""
        return tools.get_player_details(source, name=name)

    @mcp.tool()
    def get_faab_budget() -> dict:
        """Get FAAB (free agent acquisition budget) money: the league's total budget and
        minimum bid, how much I have spent and have left, what I would have left if all my
        pending bids win, and every team's remaining budget, most first. Use it before
        suggesting a waiver bid or judging how much rivals can outbid me."""
        return tools.get_faab_budget(source)

    @mcp.tool()
    def get_matchup(week: int | None = None) -> dict:
        """Get my fantasy matchup for a week (default: the current week): both teams' records
        and scores, and both full lineups with each player's points that week, injury status,
        and whether their game has been played. Use it to see my opponent's roster."""
        return tools.get_matchup(source, week=week)

    @mcp.tool()
    def get_free_agents(position: str | None = None, limit: int = 25) -> dict:
        """List available free agents, most owned first. Optional position filter: QB, RB, WR,
        TE, K, or D/ST. Each player includes NFL team, injury status, this week's opponent,
        season and average points, and percent owned and started across ESPN."""
        return tools.get_free_agents(source, position=position, limit=limit)

    return mcp
