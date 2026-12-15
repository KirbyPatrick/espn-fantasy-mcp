"""espn-fantasy-mcp: an MCP server that connects Claude to an ESPN fantasy football league."""

from __future__ import annotations

import sys

__version__ = "0.1.0"


def main(argv: list[str] | None = None) -> None:
    """Entry point for the espn-fantasy-mcp command. Starts the server over stdio."""
    argv = sys.argv[1:] if argv is None else argv
    if "--version" in argv:
        print(f"espn-fantasy-mcp {__version__}")
        return

    from dotenv import load_dotenv

    from espn_fantasy_mcp.config import ConfigError, load_settings
    from espn_fantasy_mcp.server import create_server
    from espn_fantasy_mcp.sources.espn import EspnSource

    load_dotenv()
    try:
        settings = load_settings()
    except ConfigError as err:
        sys.exit(f"espn-fantasy-mcp: {err}")
    create_server(EspnSource(settings)).run()
