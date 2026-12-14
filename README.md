# espn-fantasy-mcp

[![CI](https://github.com/KirbyPatrick/espn-fantasy-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/KirbyPatrick/espn-fantasy-mcp/actions/workflows/ci.yml)

An [MCP](https://modelcontextprotocol.io) server that connects Claude to any ESPN fantasy football league, giving it richer, queryable league data than the ESPN app.

Built by an AI solutions architect as a hands-on project in MCP, RAG, and agent engineering.

## What is MCP?

The Model Context Protocol is an open standard that lets an AI assistant call external tools and read external data through one common interface. This project exposes an ESPN league as a set of MCP tools, so Claude can answer questions like "who should I start this week?" using live roster, matchup, and free agent data.

## Status

Early development. See the roadmap below.

## Tech stack

1. Python 3.11+, managed with [uv](https://docs.astral.sh/uv/)
2. [FastMCP](https://github.com/modelcontextprotocol/python-sdk) from the official MCP Python SDK, over streamable HTTP
3. [espn-api](https://github.com/cwendt94/espn-api) for league data (public and private leagues)
4. pandas and numpy for analysis
5. pytest with saved ESPN responses as fixtures, so tests run offline
6. Docker Compose for self-hosting

## Quick start

```
git clone https://github.com/KirbyPatrick/espn-fantasy-mcp.git
cd espn-fantasy-mcp
uv sync
cp .env.example .env
```

Then edit `.env` with your league ID, season, team ID, and (for private leagues) the `espn_s2` and `SWID` cookies from your browser.

## Development

```
uv run ruff check .
uv run ruff format .
uv run pytest
```

## Roadmap

1. Core MCP server: read-only tools for roster, standings, matchups, free agents, player status, and league settings
2. Pair with a community stats MCP for game logs and usage data
3. Smarter tools: SQLite history, RAG over league history and rules, FAAB bid suggestions, trade analyzer, win-odds simulation, defense strength, game-day weather
4. Automation: headless Claude agent posting a weekly newsletter and alerts to Discord
5. Offseason tools: keeper value calculator and draft prep

## Security

1. Secrets live only in `.env`, which is never committed.
2. The MCP server requires a bearer token on every request.

## License

[MIT](LICENSE)
