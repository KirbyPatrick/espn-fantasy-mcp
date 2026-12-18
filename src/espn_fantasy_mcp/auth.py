"""Bearer token auth for HTTP mode, and a log filter that keeps the token out of logs.

BearerAuthMiddleware is ASGI middleware. ASGI is Python's standard interface between web servers
and apps, and middleware here works like Express middleware: it sees every request first and can
answer it directly (a 401) instead of passing it on.
"""

from __future__ import annotations

import logging
import secrets

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

PUBLIC_PATHS = frozenset({"/health"})
REDACTED = "[REDACTED]"


class BearerAuthMiddleware:
    """Reject any HTTP request without "Authorization: Bearer <token>", except PUBLIC_PATHS.

    The token is compared with secrets.compare_digest, which takes the same time whether the
    first character or the last one is wrong, so response timing reveals nothing about it.
    Nothing here logs, and a 401 never echoes back what the client sent.
    """

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self._expected = token.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Lifespan events (startup and shutdown) are not requests; let them through.
        if scope["type"] != "http" or scope["path"] in PUBLIC_PATHS:
            await self.app(scope, receive, send)
            return
        if self._authorized(scope):
            await self.app(scope, receive, send)
            return
        response = JSONResponse(
            {"error": "unauthorized"},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )
        await response(scope, receive, send)

    def _authorized(self, scope: Scope) -> bool:
        # ASGI headers are a list of (name, value) byte pairs with lowercase names.
        values = [value for name, value in scope["headers"] if name == b"authorization"]
        if len(values) != 1:
            return False
        scheme, _, presented = values[0].partition(b" ")
        if scheme.lower() != b"bearer":
            return False
        return secrets.compare_digest(presented.strip(), self._expected)


class RedactSecretFilter(logging.Filter):
    """Replace a secret with [REDACTED] in any log record that would contain it."""

    def __init__(self, secret: str) -> None:
        super().__init__()
        self._secret = secret

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if self._secret in message:
            record.msg = message.replace(self._secret, REDACTED)
            record.args = None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text and self._secret in record.exc_text:
            record.exc_text = record.exc_text.replace(self._secret, REDACTED)
        return True


def install_log_redaction(secret: str) -> RedactSecretFilter:
    """Attach the redaction filter to every log handler that exists now.

    Call it after uvicorn sets up logging. Filters on handlers (not loggers) are used because a
    record from any logger, including libraries, passes through the handler that writes it.
    """
    redactor = RedactSecretFilter(secret)
    loggers = [logging.getLogger()] + [
        logger
        for logger in logging.Logger.manager.loggerDict.values()
        if isinstance(logger, logging.Logger)
    ]
    for logger in loggers:
        for handler in logger.handlers:
            if redactor not in handler.filters:
                handler.addFilter(redactor)
    return redactor
