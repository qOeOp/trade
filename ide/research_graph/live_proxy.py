"""What an action crosses on its way to Live, Paper or setup: the page's checks (admit), the body's limits (read_body), and
one request to the service with its answer (relay). Nothing here reads venue credentials or retries a command."""

from __future__ import annotations

import http.client
import json
import secrets
from typing import Any
from urllib.parse import urlsplit

from shared.exec_ssh import MAX_ANSWER
from shared.http import body_length


PREFIX = "/api/live"
MAX_BODY = 64 * 1024


def failure(code: str, message: str) -> dict:
    """A refusal as Live's answers carry one (live.control.error)."""
    return {"ok": False, "error": {"code": code, "message": message}}


def matches(path: str) -> bool:
    route = urlsplit(path).path
    return route == PREFIX or route.startswith(PREFIX + "/")


class Unconfirmed(Exception):
    """No whole JSON object came back: the request may still have been accepted."""


class Refused(Exception):
    """A request the page's checks refuse: its status, which check (a key of LIVE: method, origin, length, size,
    unframed, incomplete), what of the request it names, and whether a same-origin page is sent the current token."""

    def __init__(self, status: int, reason: str, detail: str = "", renew: bool = False):
        super().__init__(reason)
        self.status, self.reason, self.detail, self.renew = status, reason, detail, renew

    def words(self, table: dict[str, tuple[str, str]]) -> tuple[str, str]:
        """The refusal's code and message by `table`, the message given the detail at `{}`."""
        code, message = table[self.reason]
        return code, message.format(self.detail)


LIVE = {"method": ("LIVE_METHOD", "Live accepts only GET and POST."),
        "origin": ("FORBIDDEN", "Live actions must come from this page."),
        "length": ("LIVE_REQUEST", "Live requires one explicit, valid content length."),
        "size": ("LIVE_REQUEST", "The Live request is too large."),
        "unframed": ("LIVE_REQUEST", "A Live action requires a content length."),
        "incomplete": ("LIVE_REQUEST", "The Live request body is incomplete.")}


def read_body(handler: Any, limit: int = MAX_BODY) -> bytes | None:
    """The request's body, None when it has none: one valid content length (shared.http.body_length) of at most
    `limit` bytes, all of them sent; Refused otherwise (length, size, incomplete)."""
    try:
        length = body_length(handler)
    except ValueError as exc:
        raise Refused(400, "length", str(exc)) from None
    if length > limit:
        raise Refused(413, "size", str(length))
    body = handler.rfile.read(length) if length else None
    if body is not None and len(body) != length:
        raise Refused(400, "incomplete")
    return body


def admit(handler: Any, token: str, token_header: str) -> bytes | None:
    """The page's checks of an action, the one admission of every forwarded action (Live, remote execution, Paper,
    setup): GET or POST only, a POST from this page (same-origin and the page token), read_body, and a POST that
    names its content length. The body, or Refused."""
    if handler.command not in {"GET", "POST"}:
        raise Refused(405, "method")
    if handler.command == "POST" and (
            handler.headers.get("Sec-Fetch-Site") != "same-origin"
            or not secrets.compare_digest(handler.headers.get(token_header, "").encode(), token.encode())):
        raise Refused(403, "origin", renew=handler.headers.get("Sec-Fetch-Site") == "same-origin")
    body = read_body(handler)
    if handler.command == "POST" and not (handler.headers.get("Content-Length") or "").strip():
        raise Refused(411, "unframed")
    return body


def relay(upstream: http.client.HTTPConnection, method: str, path: str, body: bytes | None,
          limit: int = MAX_ANSWER) -> tuple[int, dict]:
    """One request to `upstream` and its answer, a JSON object of at most `limit` bytes; Unconfirmed otherwise.
    Never retried; the connection is closed."""
    try:
        upstream.request(method, path, body=body, headers={"Content-Type": "application/json"})
        response = upstream.getresponse()
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError
        value = json.loads(data)
        if not isinstance(value, dict):
            raise ValueError
        return response.status, value
    except (OSError, ValueError, http.client.HTTPException):
        raise Unconfirmed from None
    finally:
        upstream.close()
