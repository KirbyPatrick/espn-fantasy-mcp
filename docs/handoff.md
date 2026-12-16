# Handoff notes

Instructions for the next Claude Code session on this repo. Last updated 2026-12-16 (after the get_player_details pull request).

If you are Claude Code and were asked to read this file: follow it from top to bottom. Start with "Your first steps" and do not write code until the user approves your plan.

## Project context

1. espn-fantasy-mcp is a public GitHub portfolio project: an MCP server that gives Claude live, read-only access to any ESPN fantasy football league, with better data than the ESPN app. It may be featured on LinkedIn, so code and docs must be clean and hiring-manager ready.
2. The owner is an AI solutions architect, comfortable in JavaScript and newer to Python. Briefly explain new Python or MCP concepts as you go, comparing to JavaScript where it helps. Learning is part of the goal.
3. Phase 1, step 2 (uv, README, MIT license, .gitignore, .env.example, pytest, ruff, GitHub Actions CI) is done. Build on it; do not redo it.
4. PR #1 (merged) added synthetic ESPN fixtures, an offline test harness, and this file.
5. The core tools pull request (branch `feat/core-tools`) built half of Phase 1, step 3: `config.py`, `sources/espn.py`, `tools.py`, `server.py` (stdio only), and three tools: `get_my_roster`, `get_matchup`, `get_free_agents`. 33 tests pass. If that pull request is not merged yet, ask the user to merge it first.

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

## Done so far in Phase 1, step 3

1. `config.py`: loads `.env` into a frozen `Settings` dataclass; `ConfigError` names every missing key.
2. `sources/espn.py`: `EspnSource` wraps espn-api and returns plain dicts. Each player dict carries a `projection` sub-dict (kept for future accuracy scoring). Bye weeks come from the NFL schedule on roster players and from `on_bye_week` on box score players.
3. `tools.py`: tools are plain functions taking the source. `strip_projections()` removes every `projection` key at any depth before anything is returned. A test proves no tool output contains the word "projection".
4. `server.py`: `create_server(source)` registers the tools with FastMCP and runs over stdio. `main()` in `__init__.py` loads `.env`, validates settings, and starts it; `--version` prints the version.
5. README: tool table and Claude Desktop setup (stdio, via `uv --directory <repo> run espn-fantasy-mcp`).
6. `get_pending_transactions` (merged): my unprocessed waiver claims with bid, date filed, and the players each adds and drops. `get_my_roster` now marks `pending_drop` on players in those claims, and the server instructions tell Claude to check pending claims before waiver or lineup advice. Verified against a real league. 38 tests pass.
7. ESPN quirks the source layer handles (see `EspnSource._pending`): ESPN only shows the owner's own pending claims; an unprocessed claim can be listed under two scoring periods, so the source reads this week and last and dedupes by id; and a processed claim stays marked PENDING, with a separate EXECUTED, CANCELED, or FAILED record whose `relatedTransactionId` points back to it, so any claim with such a record is skipped.
8. `get_faab_budget` (merged): league budget and minimum bid, my spent and remaining, what is left if all my pending bids win, and every team's remaining budget (most first). Returns `uses_faab: false` for leagues without FAAB. Verified against a real league. 41 tests pass.
9. `get_league_settings` (merged): starting slots with friendly names (`OP` is Superflex, `RB/WR/TE` is FLEX), bench, roster size, IR slots (ESPN gives no IR eligibility rules, and the tool says so), FAAB and waiver rules (ESPN's pickup limit of -1 becomes `null`, meaning none), season format, trade deadline, keepers, points per reception, and every nonzero scoring rule. Verified against a real league. 45 tests pass.
10. `get_roster_depth` (merged): per position, starting slots and the available, at-risk (QUESTIONABLE, DOUBTFUL), and unavailable players (pending drop, IR slot, OUT, INJURY_RESERVE, SUSPENSION, or bye, in that order of precedence), as Name (POS, TEAM). Flex slots are filled greedily from leftovers, most restrictive first; Superflex prefers a QB. Every unfillable slot is listed under `shortfalls`. Verified against a real league. 48 tests pass.
11. `get_league_standings` (merged): teams in playoff-seed order (final rank once ESPN sets it) with record, points for and against, differential, points-for rank, streak, division, waiver priority, and playoff position, plus season context. ESPN's simulated playoff odds are a projection, kept under `projection` and stripped. Verified against a real league. 52 tests pass.
12. `get_player_details(name)` (branch `feat/player-details`): name lookup ignores case and punctuation, accepts partial names, returns all matches when ambiguous (espn-api's own name map keeps only one player per name, so the source builds its own), and suggests close names for typos. Returns injury status, fantasy team, ownership, bye week, a weekly game log with raw stats (targets, receptions, carries, yards) and the next three opponents with kickoff times including a time zone offset. Projections are stripped. Known ESPN quirk: unscheduled late-season games carry placeholder kickoff times, so do not trust kickoff times for weeks the NFL has not finalized (matters for future weather alerts). Verified against a real league. 62 tests pass.

## What's next

1. The four planned waiver tools are done (see "Planned tools").
2. League standings and player details are done, which completes the Phase 1, step 3 read-only tool list.
3. Then Phase 1, step 4: the streamable HTTP mode, chosen by a setting, with bearer auth on every request (`MCP_BEARER_TOKEN` in `.env`) and a `/health` endpoint, plus a Docker Compose project for the home server. Never ship HTTP mode without the bearer check.
4. The finished tools are connected to Claude Desktop on the user's PC over stdio and work with their real league. After a server change, Claude Desktop must be fully quit and reopened to load it.

Requirements for every step:

1. Show the user a plan and wait for their OK before building.
2. Test with pytest and the saved fixtures only. Keep lint, format check, and CI passing.
3. Keep the README's tool list and setup steps current.
4. Push to a new branch and open a pull request, and update this file in the same pull request.

## Planned tools (added Dec 15, 2026)
1. get_league_settings: roster slots, IR rules, FAAB rules (done)
2. get_faab_budget: remaining FAAB budget (done)
3. get_pending_transactions: unprocessed claims and drops (done)
4. get_roster_depth: players per position vs starters needed (done)

Why: in a live session Claude gave bad waiver advice because it could not see league rules, the FAAB budget, or unprocessed claims and drops (the roster still listed players already dropped).

Notes from the plan approved on 2026-12-16:
1. `get_faab_budget`: `settings.acquisition_budget` minus `team.acquisition_budget_spent` gives the remaining budget (matches the ESPN site). Also show what is left after pending bids, since ESPN does not subtract them until waivers process, and list every team's remaining budget.
2. `get_league_settings`: give slots friendly names (`OP` is Superflex, `RB/WR/TE` is FLEX). ESPN gives only the IR slot count, not which injury statuses qualify; say so.
3. `get_roster_depth`: count healthy players per position against starting slots, including FLEX and Superflex eligibility, and treat players with `pending_drop` as gone.

## Test harness

1. `tests/fixtures/build_espn.py` generates every fixture in `tests/fixtures/espn/`. Edit the builder, then run `uv run python tests/fixtures/build_espn.py`. Never hand-edit the JSON; a test fails if the two drift.
2. The fixture league is fictional: 4 teams, 34 players, season 2026, weeks 1 to 3 with week 3 in progress. Team 1 ("Team Alpha") is "my team", matching `ESPN_TEAM_ID=1` in `.env.example`. Its week 3 opponent is Team Delta.
3. Built-in cases: injured players (QUESTIONABLE, DOUBTFUL, OUT, INJURY_RESERVE), one player in an IR slot, pro teams 7 and 8 on bye in week 3, 6 free agents with ownership percentages, ESPN playoff odds on each team (a projection tools must strip), a Superflex slot, kicker distance scoring (0.1 per field goal yard), and transactions in weeks 2 and 3: my pending claim (listed in both weeks), a processed claim still marked PENDING with its EXECUTED twin, a canceled claim, an executed pickup, a lineup move, and another team's pending claim.
4. Fixtures include ESPN projections (`statSourceId` 1), as real responses do, so tests can prove tools drop them.
5. `tests/conftest.py` patches espn-api's HTTP calls to serve the fixtures. Any unrecognized request fails the test, so tests never reach ESPN. If a new tool makes a request the router does not know, extend `route()` and the builder.
6. Use the `league` pytest fixture to get a loaded espn-api `League`. Use `fake_espn` to inspect the requests that were made.

## Your first steps

1. Run `git checkout main && git pull`. If the core tools pull request is not merged yet, ask the user to merge it first.
2. Run `uv sync && uv run pytest` and confirm all tests pass.
3. Read `README.md`, `src/`, and `tests/test_tools.py` to see the established pattern.
4. Present a short, numbered plan for the next item in "What's next" and wait for approval.
5. Before you finish, update this file for the next session, or delete it if the user prefers.
