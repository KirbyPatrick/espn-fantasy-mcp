# Handoff notes

Instructions for the next Claude Code session on this repo. Last updated 2026-12-18 (Phase 1, step 5 merged: clients use the home server).

If you are Claude Code and were asked to read this file: follow it from top to bottom. Start with "Your first steps" and do not write code until the user approves your plan.

## Project context

1. espn-fantasy-mcp is a public GitHub portfolio project: an MCP server that gives Claude live, read-only access to any ESPN fantasy football league, with better data than the ESPN app. It may be featured on LinkedIn, so code and docs must be clean and hiring-manager ready.
2. The owner is an AI solutions architect, comfortable in JavaScript and newer to Python. Briefly explain new Python or MCP concepts as you go, comparing to JavaScript where it helps. Learning is part of the goal.
3. Phase 1, step 2 (uv, README, MIT license, .gitignore, .env.example, pytest, ruff, GitHub Actions CI) is done. Build on it; do not redo it.
4. Phase 1, step 3 is complete: nine read-only tools are merged to main (PRs #1 to #8), 62 tests pass, and the server runs over stdio in Claude Desktop on the user's PC against their real league.
5. Phase 1, step 4, part 1 is done: streamable HTTP mode with bearer auth, allowed hosts, and `/health` (see below). Part 2 (Docker) is done too; see below.

## Rules

1. Privacy: this repo is public. Never commit secrets, cookies, real league data, real fantasy team or league names, IPs, or usernames. Scrub any sample data used in tests. Keep `.env.example` to placeholders only.
2. Never ask the user to paste cookies or tokens into chat. They fill in `.env` themselves.
3. Style: short answers, numbered lists, never bullet points. Never use em dashes anywhere, including code, comments, docs, and commit messages.
4. Ask the user before any design decision you are unsure about.
5. Keep `uv run ruff check .`, `uv run ruff format --check .`, and `uv run pytest` passing. CI runs all three.

## Decisions already made

1. Stack: Python 3.11+ with uv, FastMCP from the official MCP Python SDK (`mcp` package), the espn-api library, pandas and numpy.
2. It must work for any ESPN league. League ID, season, team ID, `espn_s2`, and `SWID` all come from `.env`. Hardcode nothing league-specific.
3. Hosting: it will later run as a streamable HTTP MCP server in its own Docker Compose project on a home server, with bearer token auth on every request and a `/health` endpoint. Design for that now.
4. Later phases, not to build now but to keep the design open to: aggregating multiple trusted stats sources with each source's weight adjusted over time by accuracy; SQLite history and RAG; FAAB bid suggestions, a trade analyzer, a win-odds simulation, defense and weather matchups; a scheduled agent posting a weekly newsletter and alerts to Discord.
5. The owner does not trust ESPN projections. Build nothing that leans on them.

## Decisions made on 2026-12-15 (no need to ask again)

1. ESPN projections: store them in the ESPN source layer (so their accuracy can be scored against other sources later), but never return them from any tool. Reason: if a tool returns a projection, Claude will anchor on it when answering lineup questions.
2. Transport: support both, chosen by a setting (command-line flag or env var): stdio for local Claude Desktop testing, and streamable HTTP with bearer auth and `/health` for the home server.

## Built in Phase 1, step 3 (all merged)

1. `config.py`: loads `.env` into a frozen `Settings` dataclass; `ConfigError` names every missing key.
2. `sources/espn.py`: `EspnSource` wraps espn-api and returns plain dicts. Each player dict carries a `projection` sub-dict (kept for future accuracy scoring). Bye weeks come from the NFL schedule on roster players and from `on_bye_week` on box score players.
3. `tools.py`: tools are plain functions taking the source. `strip_projections()` removes every `projection` key at any depth before anything is returned. A test proves no tool output contains the word "projection".
4. `server.py`: `create_server(source)` registers the tools with FastMCP and runs over stdio. `main()` in `__init__.py` loads `.env`, validates settings, and starts it; `--version` prints the version.
5. README: tool table and Claude Desktop setup (stdio, via `uv --directory <repo> run espn-fantasy-mcp`).
6. `get_pending_transactions`: my unprocessed waiver claims with bid, date filed, and the players each adds and drops. `get_my_roster` now marks `pending_drop` on players in those claims, and the server instructions tell Claude to check pending claims before waiver or lineup advice. Verified against a real league. 38 tests pass.
7. ESPN quirks the source layer handles (see `EspnSource._pending`): ESPN only shows the owner's own pending claims; an unprocessed claim can be listed under two scoring periods, so the source reads this week and last and dedupes by id; and a processed claim stays marked PENDING, with a separate EXECUTED, CANCELED, or FAILED record whose `relatedTransactionId` points back to it, so any claim with such a record is skipped.
8. `get_faab_budget`: league budget and minimum bid, my spent and remaining, what is left if all my pending bids win, and every team's remaining budget (most first). Returns `uses_faab: false` for leagues without FAAB. Verified against a real league. 41 tests pass.
9. `get_league_settings`: starting slots with friendly names (`OP` is Superflex, `RB/WR/TE` is FLEX), bench, roster size, IR slots (ESPN gives no IR eligibility rules, and the tool says so), FAAB and waiver rules (ESPN's pickup limit of -1 becomes `null`, meaning none), season format, trade deadline, keepers, points per reception, and every nonzero scoring rule. Verified against a real league. 45 tests pass.
10. `get_roster_depth`: per position, starting slots and the available, at-risk (QUESTIONABLE, DOUBTFUL), and unavailable players (pending drop, IR slot, OUT, INJURY_RESERVE, SUSPENSION, or bye, in that order of precedence), as Name (POS, TEAM). Flex slots are filled greedily from leftovers, most restrictive first; Superflex prefers a QB. Every unfillable slot is listed under `shortfalls`. Verified against a real league. 48 tests pass.
11. `get_league_standings`: teams in playoff-seed order (final rank once ESPN sets it) with record, points for and against, differential, points-for rank, streak, division, waiver priority, and playoff position, plus season context. ESPN's simulated playoff odds are a projection, kept under `projection` and stripped. Verified against a real league. 52 tests pass.
12. `get_player_details(name)`: name lookup ignores case and punctuation, accepts partial names, returns all matches when ambiguous (espn-api's own name map keeps only one player per name, so the source builds its own), and suggests close names for typos. Returns injury status, fantasy team, ownership, bye week, a weekly game log with raw stats (targets, receptions, carries, yards) and the next three opponents with kickoff times including a time zone offset. Projections are stripped. Known ESPN quirk: unscheduled late-season games carry placeholder kickoff times, so do not trust kickoff times for weeks the NFL has not finalized (matters for future weather alerts). Verified against a real league. 62 tests pass.

## Built in Phase 1, step 4, part 1 (HTTP mode)

1. Transport is picked by `--transport stdio|http`, then `MCP_TRANSPORT`, then stdio. `config.resolve_transport` and `config.load_http_settings` hold the rules; HTTP settings are checked before ESPN is touched, so a bad token fails fast.
2. HTTP settings: `MCP_BEARER_TOKEN` (required, at least 32 characters, not the `change-me` placeholder), `MCP_HOST` (default `127.0.0.1`), `MCP_PORT` (default 8420; the port the server listens on inside Docker can stay 8420), `MCP_ALLOWED_HOSTS` (comma-separated).
3. `auth.py`: `BearerAuthMiddleware` wraps the whole ASGI app. Every path except `/health` needs `Authorization: Bearer <token>`, compared with `secrets.compare_digest`. A 401 returns `{"error": "unauthorized"}` and never echoes input. Nothing in it logs. `install_log_redaction` adds a filter to every log handler (after uvicorn sets up logging) that replaces the token with `[REDACTED]` as a backstop.
4. `http_app.py`: builds the app (auth, then the SDK's DNS rebinding check, then `/mcp`), adds `/health` (`{"status": "ok", "version": ...}`, never calls ESPN), and runs uvicorn.
5. DNS rebinding finding: FastMCP enables Host header checks only when bound to localhost and disables them on `0.0.0.0` (see `FastMCP.__init__` in the SDK). So `transport_security()` always passes an explicit list: localhost plus `MCP_ALLOWED_HOSTS`, each on any port unless a port is given. Requests by LAN IP or hostname get a 421 unless listed, and foreign browser origins get a 403. In Docker, set `MCP_ALLOWED_HOSTS` to the home server's hostname and LAN IP.
6. Verified live on localhost: `/health` 200, no token 401, token 200, and the log contains neither the token nor the Authorization header (uvicorn's access log prints only method, path, and status). 96 tests pass.

## Built in Phase 1, step 4, part 2 (Docker)

1. `Dockerfile`: `python:3.11-slim` plus uv pinned to the project's version, dependencies installed from `uv.lock` with `--frozen --no-dev` in their own layer, a non-root user (uid 10001), and a `HEALTHCHECK` that calls `/health` with Python's standard library (no curl in the image).
2. `.dockerignore` keeps `.env`, `CLAUDE.md`, `.git`, tests, and docs out of the build context. `tests/test_docker.py` guards this.
3. `compose.yaml`: its own project and network, `env_file: .env`, and `environment:` overrides for transport, host (`0.0.0.0`), and port (8420) so a desktop `.env` set up for stdio still runs over HTTP. Hardened with `read_only`, a `/tmp` tmpfs, `no-new-privileges`, and `cap_drop: ALL`. No volume yet; SQLite arrives in Phase 3.
4. CI has a second job that builds the image. It does not start the container, because startup loads the league from ESPN and CI has no cookies.
5. Deployed on the home server in its own folder next to the other Compose projects, with the server's `.env` copied from the desktop over scp, `chmod 600`, and a server-only bearer token and `MCP_ALLOWED_HOSTS` added there (never in the repo). Update with `git pull` then `docker compose up -d --build`.
6. Verified on the home server: container healthy and non-root, `/health` 200 by IP and hostname, 401 without a token, `initialize` 200 by IP and hostname with the token, 421 for an unlisted Host header, all 9 tools listed, a real `get_league_settings` call returned data, and the logs contain neither the token nor the Authorization header. 99 tests pass.

## Built in Phase 1, step 5 (clients use the home server)

1. `bridge.py` and `--transport bridge`: Claude Desktop only launches stdio servers, so the bridge is a local stdio server that relays to the HTTP server with the bearer token. It is built only on the official MCP SDK (chosen over `mcp-remote`, which needs Node 20+, and over third-party Python proxies, so no outside code handles the token). Tools, descriptions, and server instructions all come from the remote server. Settings: `MCP_SERVER_URL` and `MCP_BEARER_TOKEN`, from the client's environment; it needs no ESPN settings. Startup failures go to stderr with a plain reason (401: token, 421: allowed hosts) and the token redacted.
2. `tests/test_bridge.py` runs a client, the bridge, and the real HTTP app all in memory (httpx `ASGITransport`), including the 401 and 421 failures. 109 tests pass.
3. On the owner's desktop: Claude Desktop's `espn-fantasy` entry now runs the bridge (the config backup is kept beside it), and Claude Code has a user-scope HTTP entry. Each keeps the token in its own config outside the repo. An Uptime Kuma monitor on `/health` is set up and green. Verified: a live bridge session listed 9 tools and returned standings from the home server, `claude mcp list` shows it connected, and the token appears nowhere in the repo folder or git history.
4. Note: the Claude Desktop entry runs the bridge from the local repo checkout, so that checkout must be on a branch that has `bridge.py` (main, once merged).

## Phase 2 data sources (decided 2026-12-18)

The server combines ESPN with these sources. Each lives in its own module under `src/espn_fantasy_mcp/sources/`, returns plain dicts, and gets offline fixtures and tests like the ESPN source. Keys go in `.env` only.

1. nflverse via `nflreadpy` (free, no key): player stats, snap counts, Next Gen Stats, rosters, depth charts. The core role and volume data. Build this first.
2. Sleeper API (free, no key, read-only): trending adds and drops, injury status, depth chart order. Powers ownership-spike, depth-chart, and handcuff alerts.
3. The Odds API (free tier, 500 credits a month, key in `.env`): spreads and totals, turned into implied team totals for start/sit. Watch the credit cost per call (markets times regions).
4. Open-Meteo (free, no key): game-day weather.
5. FantasyPros API (Premium, $8.99 a month billed annually, personal use): expert consensus rankings, projections, news, injuries. Build against the free tier (sample data, non-production) first; the user pays only once the integration works.

Rules for Phase 2:
1. Match players across sources by stable IDs (nflverse publishes a player ID crosswalk), never by name alone.
2. Projections and rankings from any source are stored for accuracy scoring. Whether Claude sees expert consensus (FantasyPros) is a decision to confirm with the user; ESPN projections stay hidden.
3. Plan for per-source accuracy weights, scored weekly against actual points, stored in SQLite later.
4. Skipped on purpose: the community StatHead MCP (overlaps these sources and is third-party code) and ESPN's public NFL endpoints (redundant with Sleeper plus the ESPN league connection).

## What's next

1. Phase 1, step 5 wrap-up: test with real questions in Claude Desktop and Claude Code.
2. Bridge follow-up: reconnect automatically when the server restarts. Today the bridge opens one session at startup, so after a `docker compose up -d --build` on the home server, Claude Desktop must be fully quit and reopened. Retry with backoff and open a fresh session when a call fails because the server's session is gone.
3. Bridge follow-up: replace the import of `create_mcp_http_client` from `mcp.shared._httpx_utils`. The leading underscore marks it private to the SDK, so it can change without notice. Build the `httpx.AsyncClient` in the bridge instead, with the same timeouts (30 seconds, 300 for reads).
4. Then Phase 2: add the data sources listed in "Phase 2 data sources", nflverse first, each weighted over time by accuracy.
5. After a server change, Claude Desktop must be fully quit and reopened to load it.

Requirements for every step:

1. Show the user a plan and wait for their OK before building.
2. Test with pytest and the saved fixtures only. Keep lint, format check, and CI passing.
3. Keep the README's tool list and setup steps current.
4. Push to a new branch and open a pull request, and update this file in the same pull request.

## Why the waiver tools exist

In a live session Claude gave bad waiver advice because it could not see league rules, the FAAB budget, or unprocessed claims and drops (the roster still listed players already dropped). `get_league_settings`, `get_faab_budget`, `get_pending_transactions`, and `get_roster_depth` fixed that. Before any waiver, lineup, or FAAB advice, check pending claims, budget, and roster depth.

## Test harness

1. `tests/fixtures/build_espn.py` generates every fixture in `tests/fixtures/espn/`. Edit the builder, then run `uv run python tests/fixtures/build_espn.py`. Never hand-edit the JSON; a test fails if the two drift.
2. The fixture league is fictional: 4 teams, 34 players, season 2026, weeks 1 to 3 with week 3 in progress. Team 1 ("Team Alpha") is "my team", matching `ESPN_TEAM_ID=1` in `.env.example`. Its week 3 opponent is Team Delta.
3. Built-in cases: injured players (QUESTIONABLE, DOUBTFUL, OUT, INJURY_RESERVE), one player in an IR slot, pro teams 7 and 8 on bye in week 3, 6 free agents with ownership percentages, ESPN playoff odds on each team (a projection tools must strip), a Superflex slot, kicker distance scoring (0.1 per field goal yard), and transactions in weeks 2 and 3: my pending claim (listed in both weeks), a processed claim still marked PENDING with its EXECUTED twin, a canceled claim, an executed pickup, a lineup move, and another team's pending claim.
4. Fixtures include ESPN projections (`statSourceId` 1), as real responses do, so tests can prove tools drop them.
5. `tests/conftest.py` patches espn-api's HTTP calls to serve the fixtures. Any unrecognized request fails the test, so tests never reach ESPN. If a new tool makes a request the router does not know, extend `route()` and the builder.
6. Use the `league` pytest fixture to get a loaded espn-api `League`. Use `fake_espn` to inspect the requests that were made.

## Your first steps

1. Run `git checkout main && git pull`.
2. Run `uv sync && uv run pytest` and confirm all tests pass.
3. Read `README.md`, `src/`, and `tests/test_tools.py` to see the established pattern.
4. Present a short, numbered plan for the next item in "What's next" and wait for approval.
5. Before you finish, update this file for the next session, or delete it if the user prefers.
