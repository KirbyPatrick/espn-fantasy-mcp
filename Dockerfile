# Container image for running the MCP server over streamable HTTP.
#
# Secrets are never baked in: .dockerignore keeps .env out of the build, and compose.yaml passes
# it in only when the container starts.

FROM python:3.11-slim

# uv, pinned to the version this project is developed with, copied from its official image.
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv

# PYTHONDONTWRITEBYTECODE: the container filesystem is read-only, so skip writing .pyc files.
# PYTHONUNBUFFERED: send logs straight to docker logs instead of holding them in a buffer.
# UV_COMPILE_BYTECODE: precompile once at build time instead, so startup stays fast.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Install dependencies first, in their own layer, so code changes do not reinstall them.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# Then the project itself.
COPY README.md LICENSE ./
COPY src ./src
RUN uv sync --frozen --no-dev

# Run as an unprivileged user, never root.
RUN useradd --system --no-create-home --uid 10001 app
USER app

ENV PATH="/app/.venv/bin:$PATH" \
    MCP_TRANSPORT=http \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8420

EXPOSE 8420

# /health needs no token and never calls ESPN. Python's standard library does the request, so
# the image needs no curl.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8420/health', timeout=4)"]

CMD ["espn-fantasy-mcp", "--transport", "http"]
