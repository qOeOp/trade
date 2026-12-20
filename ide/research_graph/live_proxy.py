"""The Live-only proxy boundary: trusted router TCP peer, browser CSRF, then a private UDS.

The router's Docker network/name are trusted deployment configuration. Browser headers
are not service identity; an untrusted backend peer cannot acquire this authority by
copying a page nonce. This module neither reads venue credentials nor retries a command.
"""

from __future__ import annotations

from shared.exec_ssh import MAX_ANSWER
import http.client
import ipaddress
import json
from pathlib import Path
import secrets
import socket
from typing import Any
from urllib.parse import urlsplit

from shared.http import UnixConnection, body_length


PREFIX = "/api/live"
MAX_BODY = 64 * 1024
MAX_RESPONSE = MAX_ANSWER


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


def admit(handler: Any, token: str, token_header: str, refuse) -> tuple[bool, bytes | None]:
    """The page's checks of an action: GET or POST only, a POST from this page (same-origin and the page token), one
    valid content length within MAX_BODY. (True, body) when admitted, (False, None) after `refuse(status, code,
    message, renew=...)` answered."""
    if handler.command not in {"GET", "POST"}:
        refuse(405, "LIVE_METHOD", "Live accepts only GET and POST.")
        return False, None
    if handler.command == "POST" and (
            handler.headers.get("Sec-Fetch-Site") != "same-origin"
            or not secrets.compare_digest(handler.headers.get(token_header, "").encode(), token.encode())):
        refuse(403, "FORBIDDEN", "Live actions must come from this page.",
               renew=handler.headers.get("Sec-Fetch-Site") == "same-origin")
        return False, None
    declared = (handler.headers.get("Content-Length") or "").strip()
    try:
        length = body_length(handler)
    except ValueError:
        refuse(400, "LIVE_REQUEST", "Live requires one explicit, valid content length.")
        return False, None
    if length > MAX_BODY:
        refuse(413, "LIVE_REQUEST", "The Live request is too large.")
        return False, None
    if handler.command == "POST" and not declared:
        refuse(411, "LIVE_REQUEST", "A Live action requires a content length.")
        return False, None
    body = handler.rfile.read(length) if length else None
    if body is not None and len(body) != length:
        refuse(400, "LIVE_REQUEST", "The Live request body is incomplete.")
        return False, None
    return True, body


def relay(upstream: http.client.HTTPConnection, method: str, path: str, body: bytes | None, host: str) -> tuple[int, dict]:
    """One request to `upstream` and its answer, a JSON object of at most MAX_RESPONSE bytes; Unconfirmed otherwise.
    Never retried; the connection is closed."""
    try:
        upstream.request(method, path, body=body, headers={"Host": host, "Content-Type": "application/json"})
        response = upstream.getresponse()
        data = response.read(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE:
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
    def refuse(status: int, code: str, message: str, *, renew: bool = False) -> None:
        handler.refuse(status, {"ok": False, "error": {"code": code, "message": message}}, renew)

    if path is None or router is None:
        refuse(503, "LIVE_NOT_CONFIGURED", "This IDE has no Live. Live runs from the release host's IDE.")
        return
    # Check before even issuing a nonce renewal. Host, Fetch and forwarded address headers
    # are intentionally irrelevant to this service-to-service boundary.
    if not router_peer(handler.client_address[0], router):
        refuse(403, "LIVE_ACCESS", "Live requests must pass through the configured login proxy.")
        return
    admitted, body = admit(handler, token, token_header, refuse)
    if not admitted:
        return
    try:
        status, value = relay(UnixConnection(path, 900), handler.command, handler.path, body, "live-control")
        if type(value.get("ok")) is not bool:
            raise Unconfirmed
    except Unconfirmed:
        # The request may already have been accepted. No exception text, request body,
        # response text or UDS path reaches the browser; it must query its request ID.
        refuse(502, "LIVE_RESPONSE_UNKNOWN", "Live did not return a confirmed response. Check the original request.")
        return
    handler.json(status, value)
