"""Guardrails for the Docker files: secrets and private notes must never reach the image."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).parent.parent


def ignored(name: str) -> set[str]:
    lines = (ROOT / name).read_text().splitlines()
    return {line.strip() for line in lines if line.strip() and not line.startswith("#")}


def test_dockerignore_keeps_secrets_and_notes_out():
    assert {".env", ".env.*", "CLAUDE.md", ".claude/", ".git/"} <= ignored(".dockerignore")


def test_compose_reads_secrets_from_env_file_only():
    compose = (ROOT / "compose.yaml").read_text()
    assert "env_file: .env" in compose
    for secret in ("MCP_BEARER_TOKEN:", "ESPN_S2:", "ESPN_SWID:", "MCP_ALLOWED_HOSTS:"):
        assert secret not in compose


def test_image_runs_as_non_root_over_http():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "USER app" in dockerfile
    assert 'CMD ["espn-fantasy-mcp", "--transport", "http"]' in dockerfile
    assert "HEALTHCHECK" in dockerfile
