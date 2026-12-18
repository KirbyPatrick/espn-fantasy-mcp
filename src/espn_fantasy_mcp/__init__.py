"""espn-fantasy-mcp: an MCP server that connects Claude to an ESPN fantasy football league."""

from __future__ import annotations

import argparse
import sys

__version__ = "0.1.0"


def _parse_args(argv: list[str]) -> argparse.Namespace:
    # argparse is Python's built-in command-line parser, like commander or yargs in Node.
    parser = argparse.ArgumentParser(
        prog="espn-fantasy-mcp",
        description="MCP server for an ESPN fantasy football league.",
    )
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_argument(
        "--transport",
        choices=("stdio", "http"),
        help="stdio for local clients like Claude Desktop (default), http for self-hosting. "
        "Falls back to MCP_TRANSPORT in .env.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Entry point for the espn-fantasy-mcp command."""
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    if args.version:
        print(f"espn-fantasy-mcp {__version__}")
        return

    from dotenv import load_dotenv

    from espn_fantasy_mcp.config import (
        ConfigError,
        load_http_settings,
        load_settings,
        resolve_transport,
    )
    from espn_fantasy_mcp.server import create_server
    from espn_fantasy_mcp.sources.espn import EspnSource

    load_dotenv()
    try:
        transport = resolve_transport(args.transport)
        # Check the HTTP settings before touching ESPN, so a weak token fails fast.
        http_settings = load_http_settings() if transport == "http" else None
        settings = load_settings()
    except ConfigError as err:
        sys.exit(f"espn-fantasy-mcp: {err}")

    if http_settings is None:
        create_server(EspnSource(settings)).run()
        return

    from espn_fantasy_mcp.http_app import run_http, transport_security

    mcp = create_server(EspnSource(settings), transport_security(http_settings))
    run_http(mcp, http_settings)
