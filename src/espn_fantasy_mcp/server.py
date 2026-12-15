"""The MCP server: registers the tools with FastMCP and runs them.

FastMCP turns each decorated function into an MCP tool. Its docstring becomes the description
Claude reads to decide when to call it, and its type hints become the input schema.

For now the server runs over stdio, which is how Claude Desktop launches local servers. The
streamable HTTP mode for the home server (with bearer auth and /health) arrives in the next step.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from espn_fantasy_mcp import tools
from espn_fantasy_mcp.sources.espn import EspnSource

INSTRUCTIONS = (
    "Read-only access to the user's ESPN fantasy football league. ESPN projections are "
    "deliberately left out: base advice on role, usage, real points, injuries, and matchups."
)


def create_server(source: EspnSource) -> FastMCP:
    mcp = FastMCP("espn-fantasy", instructions=INSTRUCTIONS)

    @mcp.tool()
    def get_my_roster() -> dict:
        """Get my fantasy team's current roster: each player's position, NFL team, lineup slot,
        injury status, this week's opponent (or BYE), season points, average points, and
        ownership. Starters come first, then bench and IR."""
        return tools.get_my_roster(source)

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
