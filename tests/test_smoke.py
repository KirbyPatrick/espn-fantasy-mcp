"""Smoke tests: prove the package installs and imports. Real tool tests use saved ESPN fixtures."""

import pytest

import espn_fantasy_mcp


def test_package_has_version():
    assert espn_fantasy_mcp.__version__


def test_main_prints_version(capsys):
    espn_fantasy_mcp.main(["--version"])
    assert "espn-fantasy-mcp" in capsys.readouterr().out


def test_main_exits_cleanly_without_settings(monkeypatch, tmp_path):
    # load_dotenv searches upward from the package, so it would find a developer's real .env.
    # Replace it with a no-op so this test behaves the same locally as it does in CI.
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.chdir(tmp_path)
    for key in ("ESPN_LEAGUE_ID", "ESPN_SEASON", "ESPN_TEAM_ID", "ESPN_S2", "ESPN_SWID"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(SystemExit, match="Missing settings"):
        espn_fantasy_mcp.main([])
