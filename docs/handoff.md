# Handoff notes

Instructions for the next Claude Code session on this repo. Last updated 2026-12-15 (after PR #1 merged).

If you are Claude Code and were asked to read this file: follow it from top to bottom. Start with "Your first steps" and do not write code until the user approves your plan.

## Project context

1. espn-fantasy-mcp is a public GitHub portfolio project: an MCP server that gives Claude live, read-only access to any ESPN fantasy football league, with better data than the ESPN app. It may be featured on LinkedIn, so code and docs must be clean and hiring-manager ready.
2. The owner is an AI solutions architect, comfortable in JavaScript and newer to Python. Briefly explain new Python or MCP concepts as you go, comparing to JavaScript where it helps. Learning is part of the goal.
3. Phase 1, step 2 (uv, README, MIT license, .gitignore, .env.example, pytest, ruff, GitHub Actions CI) is done. Build on it; do not redo it.
4. PR #1 (merged to main) added synthetic ESPN fixtures, an offline test harness, and this file. Phase 1, step 3 is next.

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

## The task: Phase 1, step 3

Build these read-only MCP tools:

1. My roster
2. League standings
3. Weekly matchup and scores, including my opponent's roster
4. Free agents with ownership percentages
5. Player details and injury status
6. League settings

Requirements:

1. Show the user a plan and wait for their OK before building.
2. Test with pytest and the saved fixtures only. Keep lint, format check, and CI passing.
3. Update the README's tool list and setup steps, including Claude Desktop configuration.
4. Push to a new branch and open a pull request.
5. When done, give the user a short numbered list of exactly how to test with their real league: fill in `.env` themselves, run the server, and connect it to Claude Desktop locally.

## Proposed layout

1. `src/espn_fantasy_mcp/config.py`: load and validate `.env` into a frozen dataclass, with clear errors for missing values.
2. `src/espn_fantasy_mcp/sources/espn.py`: the only module that talks to ESPN. Wraps espn-api and returns plain dicts. Future stats sources sit beside it in `sources/`.
3. `src/espn_fantasy_mcp/tools.py`: the six tools as plain, testable functions.
4. `src/espn_fantasy_mcp/server.py`: FastMCP app, tool registration, `/health` (via `FastMCP.custom_route`), and bearer auth middleware.
5. `main()` in `__init__.py` becomes the real entry point (the `espn-fantasy-mcp` script in `pyproject.toml`). Update `tests/test_smoke.py` to match.

## Test harness

1. `tests/fixtures/build_espn.py` generates every fixture in `tests/fixtures/espn/`. Edit the builder, then run `uv run python tests/fixtures/build_espn.py`. Never hand-edit the JSON; a test fails if the two drift.
2. The fixture league is fictional: 4 teams, 34 players, season 2026, weeks 1 to 3 with week 3 in progress. Team 1 ("Team Alpha") is "my team", matching `ESPN_TEAM_ID=1` in `.env.example`. Its week 3 opponent is Team Delta.
3. Built-in cases: injured players (QUESTIONABLE, DOUBTFUL, OUT, INJURY_RESERVE), one player in an IR slot, pro teams 7 and 8 on bye in week 3, and 6 free agents with ownership percentages.
4. Fixtures include ESPN projections (`statSourceId` 1), as real responses do, so tests can prove tools drop them.
5. `tests/conftest.py` patches espn-api's HTTP calls to serve the fixtures. Any unrecognized request fails the test, so tests never reach ESPN. If a new tool makes a request the router does not know, extend `route()` and the builder.
6. Use the `league` pytest fixture to get a loaded espn-api `League`. Use `fake_espn` to inspect the requests that were made.

## Your first steps

1. Run `git checkout main && git pull`. PR #1 is already merged.
2. Run `uv sync && uv run pytest` and confirm all tests pass.
3. Read `README.md`, `pyproject.toml`, `src/`, `tests/`, and `.github/workflows/ci.yml`.
4. Apply the two decisions above; do not ask about them again.
5. Present a short, numbered plan for step 3 and wait for approval.
6. After step 3 merges, update this file for the next session, or delete it if the user prefers.
