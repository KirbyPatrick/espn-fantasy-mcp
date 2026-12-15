# Handoff notes

Working notes for picking up development in a new Claude Code session. Last updated 2026-12-15.

## Where things stand

1. Phase 1, step 2 (repo setup, CI, tooling) is done.
2. PR #1 added synthetic ESPN fixtures and an offline test harness. Phase 1, step 3 (the read-only tools) is next.

## Test harness

1. `tests/fixtures/build_espn.py` generates every fixture in `tests/fixtures/espn/`. Edit the builder, then run `uv run python tests/fixtures/build_espn.py`. Never hand-edit the JSON; a test fails if the two drift.
2. The fixture league is fictional: 4 teams, 34 players, season 2026, weeks 1 to 3 with week 3 in progress. Team 1 ("Team Alpha") is "my team", matching `ESPN_TEAM_ID=1` in `.env.example`.
3. Built-in cases: injured players (QUESTIONABLE, DOUBTFUL, OUT, INJURY_RESERVE), one player in an IR slot, pro teams 7 and 8 on bye in week 3, and 6 free agents with ownership percentages.
4. `tests/conftest.py` patches espn-api's HTTP calls to serve the fixtures. Any unrecognized request fails the test, so tests never reach ESPN.
5. Use the `league` pytest fixture to get a loaded espn-api `League`. Use `fake_espn` to inspect the requests that were made.

## Decisions pending

1. ESPN projections: the proposal is to capture them in the ESPN source layer (for later accuracy scoring against other sources) but keep them out of every tool's output. The fixtures include projections (`statSourceId` 1) so tests can prove tools drop them. Not yet confirmed.
2. Transport: the proposal is stdio for local Claude Desktop use, plus streamable HTTP with bearer auth and a `/health` route for the home server, chosen by a flag. Not yet confirmed.

## Proposed step 3 layout

1. `config.py`: load and validate `.env` into a frozen dataclass.
2. `sources/espn.py`: the only module that talks to ESPN. Returns plain dicts. Future stats sources sit beside it.
3. `tools.py`: the six read-only tools as plain, testable functions.
4. `server.py`: FastMCP app, tool registration, `/health`, and bearer auth middleware.
