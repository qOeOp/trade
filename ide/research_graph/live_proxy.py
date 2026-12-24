"""The Live-only proxy boundary: trusted router TCP peer, browser CSRF, then a private UDS.

The router's Docker network/name are trusted deployment configuration. Browser headers
are not service identity; an untrusted backend peer cannot acquire this authority by
copying a page nonce. This module neither reads venue credentials nor retries a command.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
from pathlib import Path
import secrets
import socket
from typing import Any
from urllib.parse import urlsplit

from shared.exec_ssh import MAX_ANSWER
from shared.http import UnixConnection, body_length


PREFIX = "/api/live"
MAX_BODY = 64 * 1024


def failure(code: str, message: str) -> dict:
    """A refusal as Live's answers carry one (live.control.error)."""
    return {"ok": False, "error": {"code": code, "message": message}}


def matches(path: str) -> bool:
    route = urlsplit(path).path
    return route == PREFIX or route.startswith(PREFIX + "/")


def _address(value: str):
    address = ipaddress.ip_address(value)
    return address.ipv4_mapped or address if isinstance(address, ipaddress.IPv6Address) else address


def router_peer(peer: str, router: str) -> bool:
    """Resolve on every call; a stale or failed lookup cannot keep an old peer authorized."""
    try:
        addresses = {_address(str(result[4][0])) for result in
                     socket.getaddrinfo(router, None, type=socket.SOCK_STREAM)}
        return bool(addresses) and _address(peer) in addresses
    except (OSError, ValueError):
        return False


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


def forward(handler: Any, path: Path | None, router: str | None, token: str, token_header: str) -> None:
    if path is None or router is None:
        handler.refuse(503, failure("LIVE_NOT_CONFIGURED", "This IDE has no Live. Live runs from the release host's IDE."))
        return
    # Check before even issuing a nonce renewal. Host, Fetch and forwarded address headers
    # are intentionally irrelevant to this service-to-service boundary.
    if not router_peer(handler.client_address[0], router):
        handler.refuse(403, failure("LIVE_ACCESS", "Live requests must pass through the configured login proxy."))
        return
    try:
        body = admit(handler, token, token_header)
    except Refused as refused:
        handler.refuse(refused.status, failure(*refused.words(LIVE)), refused.renew)
        return
    try:
        status, value = relay(UnixConnection(path, 900), handler.command, handler.path, body)
        if type(value.get("ok")) is not bool:
            raise Unconfirmed
    except Unconfirmed:
        # The request may already have been accepted. No exception text, request body,
        # response text or UDS path reaches the browser; it must query its request ID.
        handler.refuse(502, failure("LIVE_RESPONSE_UNKNOWN",
                                    "Live did not return a confirmed response. Check the original request."))
        return
    handler.json(status, value)
