# espn-fantasy-mcp

[![CI](https://github.com/KirbyPatrick/espn-fantasy-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/KirbyPatrick/espn-fantasy-mcp/actions/workflows/ci.yml)

An [MCP](https://modelcontextprotocol.io) server that connects Claude to any ESPN fantasy football league, giving it richer, queryable league data than the ESPN app.

Built by an AI solutions architect as a hands-on project in MCP, RAG, and agent engineering.

## What is MCP?

The Model Context Protocol is an open standard that lets an AI assistant call external tools and read external data through one common interface. This project exposes an ESPN league as a set of MCP tools, so Claude can answer questions like "who should I start this week?" using live roster, matchup, and free agent data.

## Status

Early development. Nine read-only tools work today, over stdio (local use with Claude Desktop) or streamable HTTP with bearer auth, self-hosted with Docker Compose. See the roadmap below.

## Tools

| Tool | What it returns |
| --- | --- |
| `get_my_roster` | Your roster, starters first: position, NFL team, lineup slot, injury status, this week's opponent (or BYE), season and average points, ownership, and a flag on players already put up as drops in a pending waiver claim |
| `get_player_details` | Any player by name (partial names and typos handled): injury status, fantasy team, ownership, bye week, a weekly game log with raw stats like targets, receptions, carries, and yards, and the next three opponents |
| `get_league_standings` | Standings in playoff-seed order: record, points for and against, point differential, streak, division, waiver priority, and playoff position, plus weeks left and the seeding tiebreaker |
| `get_pending_transactions` | Your unprocessed waiver claims: bid, date filed, and the players each claim adds and drops |
| `get_league_settings` | League rules: starting lineup slots (FLEX and Superflex named plainly), bench, roster size, IR slots, FAAB and waiver rules, season format, trade deadline, keepers, and every scoring rule |
| `get_roster_depth` | For each position this week: starting slots, available players, at-risk players, and unavailable players with the reason (OUT, IR, suspended, bye, or pending drop), plus how many FLEX and Superflex slots can be filled and every shortfall |
| `get_faab_budget` | FAAB money: the league budget and minimum bid, what you have left (also if all your pending bids win), and every team's remaining budget |
| `get_matchup` | Your matchup for any week (default: current): both records and scores, and both full lineups with each player's points that week |
| `get_free_agents` | Available players, most owned first, with an optional position filter (QB, RB, WR, TE, K, D/ST) |

ESPN projections are deliberately left out of every tool. The server keeps them internally so their accuracy can be scored against other sources later, but Claude never sees them, so its advice rests on real points, usage, injuries, and matchups instead.

## Tech stack

1. Python 3.11+, managed with [uv](https://docs.astral.sh/uv/)
2. [FastMCP](https://github.com/modelcontextprotocol/python-sdk) from the official MCP Python SDK: stdio for local use, streamable HTTP for self-hosting
3. [espn-api](https://github.com/cwendt94/espn-api) for league data (public and private leagues)
4. pandas and numpy for analysis
5. pytest with saved ESPN responses as fixtures, so tests run offline
6. Docker Compose for self-hosting, with a hardened non-root container

## Quick start

```
git clone https://github.com/KirbyPatrick/espn-fantasy-mcp.git
cd espn-fantasy-mcp
uv sync
cp .env.example .env
```

Then edit `.env` with your league ID, season, team ID, and (for private leagues) the `espn_s2` and `SWID` cookies from your browser. Never paste these values anywhere else.

Check that it starts:

```
uv run espn-fantasy-mcp --version
```

## Connect to Claude Desktop

Add this to Claude Desktop's config file (Settings, Developer, Edit Config), replacing the path with where you cloned the repo, then restart Claude Desktop:

```json
{
  "mcpServers": {
    "espn-fantasy": {
      "command": "uv",
      "args": ["--directory", "/path/to/espn-fantasy-mcp", "run", "espn-fantasy-mcp"]
    }
  }
}
```

On Windows, write the path with double backslashes, like `C:\\Users\\you\\code\\espn-fantasy-mcp`. Then ask Claude something like "Show me my fantasy roster" or "Who's on my opponent's team this week?"

## HTTP mode (self-hosting)

Run the server over streamable HTTP so any MCP client on your network can reach it. Set these in `.env` first:

1. `MCP_BEARER_TOKEN`: required. At least 32 characters; the server refuses to start with the placeholder or a short token. Generate one with the command below.
2. `MCP_HOST`: address to listen on. Defaults to `127.0.0.1` (this machine only). Use `0.0.0.0` to listen on your network, as in Docker.
3. `MCP_PORT`: defaults to `8420`.
4. `MCP_ALLOWED_HOSTS`: comma-separated hostnames or IPs that clients use to reach the server, such as `homeserver,192.0.2.10`. Localhost is always allowed. A name without a port matches any port.

```
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Start it:

```
uv run espn-fantasy-mcp --transport http
```

Setting `MCP_TRANSPORT=http` in `.env` does the same. The MCP endpoint is `/mcp`, and `/health` answers without a token for uptime monitors. Quick check:

```
curl http://127.0.0.1:8420/health
```

How requests are protected, outside in:

1. Bearer auth: every request except `/health` needs `Authorization: Bearer <token>`, or it gets a 401. The token is compared in constant time and is never logged; a log filter redacts it as a backstop.
2. DNS rebinding protection: the `Host` header must be localhost or in `MCP_ALLOWED_HOSTS`, or the request gets a 421. The MCP SDK only turns this on by itself when bound to localhost, so this server always turns it on, including on `0.0.0.0`.
3. Browser requests from any other origin get a 403.

## Run with Docker

The repo includes a `Dockerfile` and a `compose.yaml` that run HTTP mode in its own Compose project on any Docker host.

1. Clone the repo on the host and create `.env` there as in Quick start (`chmod 600 .env` so only you can read it).
2. In that `.env`, set `MCP_BEARER_TOKEN` and set `MCP_ALLOWED_HOSTS` to the hostname and IP clients will use, such as `homeserver,192.0.2.10`. Compose sets the transport, host, and port itself.
3. Start it:

```
docker compose up -d --build
```

4. Check it from another machine:

```
curl http://homeserver:8420/health
```

To update later, run `git pull` and the same `docker compose up -d --build`. The container runs as a non-root user with a read-only filesystem and no Linux capabilities, `.env` is passed in at start and never copied into the image, and Docker marks the container unhealthy if `/health` stops answering. Point an uptime monitor such as Uptime Kuma at `/health`.

## Connect clients to a self-hosted server

Once the server runs on another machine (see Run with Docker), point your clients at it. Keep the token in each client's own config, never in the repo.

### Claude Code

Claude Code speaks streamable HTTP natively. User scope stores the entry in your home folder, not the project:

```
claude mcp add --transport http --scope user espn-fantasy http://homeserver:8420/mcp --header "Authorization: Bearer YOUR_TOKEN"
```

### Claude Desktop

Claude Desktop launches local servers over stdio, so this repo includes a small bridge: `--transport bridge` runs a local stdio server that relays every request to the HTTP server with the bearer token attached. It uses only the official MCP SDK and needs no ESPN settings, since the remote server has them. Replace the stdio entry from above with:

```json
{
  "mcpServers": {
    "espn-fantasy": {
      "command": "uv",
      "args": ["--directory", "/path/to/espn-fantasy-mcp", "run", "espn-fantasy-mcp", "--transport", "bridge"],
      "env": {
        "MCP_SERVER_URL": "http://homeserver:8420/mcp",
        "MCP_BEARER_TOKEN": "YOUR_TOKEN"
      }
    }
  }
}
```

Fully quit and reopen Claude Desktop afterward. If the bridge cannot connect, Claude Desktop's MCP log says why: 401 means the token is wrong, and 421 means the hostname is missing from the server's `MCP_ALLOWED_HOSTS`.

## Development

```
uv run ruff check .
uv run ruff format .
uv run pytest
```

## Roadmap

1. Core MCP server: read-only tools for roster, standings, matchups, free agents, player status, and league settings
2. Aggregate multiple trusted stats sources (game logs, usage, injuries, weather), weighting each by how accurate it proves over time
3. Smarter tools: SQLite history, RAG over league history and rules, FAAB bid suggestions, trade analyzer, win-odds simulation, defense strength, game-day weather
4. Automation: headless Claude agent posting a weekly newsletter and alerts to Discord
5. Offseason tools: keeper value calculator and draft prep

## Security

1. Secrets live only in `.env`, which is never committed.
2. In HTTP mode, every request except `/health` needs a bearer token, the token never appears in logs, and only allowed hostnames are accepted. See HTTP mode above.
3. Tests run against a fictional league and never call ESPN.

## License

[MIT](LICENSE)
