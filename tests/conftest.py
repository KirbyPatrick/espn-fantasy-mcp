"""Shared pytest fixtures.

pytest loads conftest.py automatically. A function marked @pytest.fixture is injected into any
test that names it as a parameter, a bit like dependency injection in JS test frameworks.

The fake_espn fixture swaps out the HTTP layer inside espn-api so every ESPN request is answered
from the saved JSON in tests/fixtures/espn/. Any request it does not recognize fails the test,
so no test can reach the real ESPN API by accident.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from urllib.parse import urlparse

import pytest
from espn_api.football import League
from espn_api.requests import espn_requests

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "espn"

# Placeholder credentials. Tests never send them anywhere.
TEST_LEAGUE_ID = 123456
TEST_SEASON = 2026
TEST_ESPN_S2 = "test-espn-s2"
TEST_SWID = "{00000000-0000-0000-0000-000000000000}"


@cache
def load_fixture(name: str):
    return json.loads((FIXTURE_DIR / name).read_text())


class FakeResponse:
    """The small part of requests.Response that espn-api uses."""

    def __init__(self, payload, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return json.loads(json.dumps(self._payload))  # deep copy so tests cannot share state


def _filters(headers: dict | None) -> dict:
    raw = (headers or {}).get("x-fantasy-filter")
    return json.loads(raw) if raw else {}


def _free_agents(headers: dict | None) -> dict:
    """Mimic ESPN's free agent filter: status, position slot, ownership sort, and limit."""
    rules = _filters(headers).get("players", {})
    statuses = set(rules.get("filterStatus", {}).get("value", []))
    slots = set(rules.get("filterSlotIds", {}).get("value", []))
    players = [
        p
        for p in load_fixture("player_pool.json")["players"]
        if p["status"] in statuses and (not slots or slots & set(p["player"]["eligibleSlots"]))
    ]
    players.sort(key=lambda p: p["player"]["ownership"]["percentOwned"], reverse=True)
    return {"players": players[: rules.get("limit", 50)]}


def _player_cards(headers: dict | None) -> dict:
    wanted = set(_filters(headers).get("players", {}).get("filterIds", {}).get("value", []))
    players = load_fixture("player_pool.json")["players"]
    return {"players": [p for p in players if p["id"] in wanted]}


def _transactions(params: dict, headers: dict | None) -> dict:
    """Mimic ESPN's transaction type filter. Status filtering is left to the code under test."""
    wanted = set(_filters(headers).get("transactions", {}).get("filterType", {}).get("value", []))
    data = load_fixture(f"transactions_week_{params['scoringPeriodId']}.json")
    return {"transactions": [t for t in data["transactions"] if not wanted or t["type"] in wanted]}


def route(url: str, params: dict | None, headers: dict | None):
    """Map one espn-api request to its saved response."""
    params = params or {}
    view = params.get("view")
    views = view if isinstance(view, list) else [view]
    path = urlparse(url).path

    if path.endswith("/players") and "players_wl" in views:
        return load_fixture("pro_players.json")
    if "proTeamSchedules_wl" in views:
        return load_fixture("pro_schedule.json")
    if "/leagues/" not in path:
        return None
    if "mDraftDetail" in views:
        return load_fixture("draft.json")
    if "mPositionalRatings" in views:
        return load_fixture("positional_ratings.json")
    if "kona_player_info" in views:
        return _free_agents(headers)
    if "kona_playercard" in views:
        return _player_cards(headers)
    if "mTransactions2" in views:
        return _transactions(params, headers)
    if "mScoreboard" in views:
        return load_fixture(f"box_scores_week_{params['scoringPeriodId']}.json")
    if {"mTeam", "mRoster", "mMatchup", "mMatchupScore"} & set(views):
        return load_fixture("league.json")
    return None


@pytest.fixture
def fake_espn(monkeypatch):
    """Answer every espn-api HTTP call from saved fixtures. Records each call for assertions."""
    calls = []

    def fake_get(url, params=None, headers=None, cookies=None, **_kwargs):
        calls.append({"url": url, "params": params, "headers": headers})
        payload = route(url, params, headers)
        if payload is None:
            raise AssertionError(f"No ESPN fixture for {url} with params {params}")
        return FakeResponse(payload)

    # monkeypatch undoes this after each test, like jest.spyOn(...).mockImplementation().
    monkeypatch.setattr(espn_requests.requests, "get", fake_get)
    return calls


@pytest.fixture
def league(fake_espn) -> League:
    """A fully loaded espn-api League built from fixtures."""
    return League(league_id=TEST_LEAGUE_ID, year=TEST_SEASON, espn_s2=TEST_ESPN_S2, swid=TEST_SWID)
