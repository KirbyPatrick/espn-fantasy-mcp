"""Smoke tests: prove the package installs and imports. Real tool tests use saved ESPN fixtures."""

import espn_fantasy_mcp


def test_package_has_version():
    assert espn_fantasy_mcp.__version__


def test_main_runs(capsys):
    espn_fantasy_mcp.main()
    assert "espn-fantasy-mcp" in capsys.readouterr().out
