"""What the product's small HTTP services share: a server that is quiet about clients going away, one JSON reply, one
trust check and a client of a service on a Unix socket. Each service passes its own policy (the Host names it answers,
the Sec-Fetch-Site values it refuses). Standard library only: the IDE's research graph service imports it."""

from __future__ import annotations

from collections.abc import Collection
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import sys


class Server(ThreadingHTTPServer):
    """A service's HTTP server: a client that goes away mid-request (a closed page or reset connection) is not an error,
    so it prints no traceback."""

    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class UnixConnection(http.client.HTTPConnection):
    """HTTP to the service listening on the Unix socket `path`, named `live-control` in the Host header; a socket that
    does not connect is closed."""

    def __init__(self, path: Path, timeout: float):
        super().__init__("live-control", timeout=timeout)
        self.path = path

    def connect(self) -> None:
        connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            connection.settimeout(self.timeout)
            connection.connect(str(self.path))
        except BaseException:
            connection.close()
            raise
        self.sock = connection


def encode(value) -> bytes:
    return json.dumps(value, default=str, ensure_ascii=False).encode()


def send_json(handler: BaseHTTPRequestHandler, status: int, body: bytes, *, close: bool = False) -> None:
    """Answer with JSON `body` that no cache keeps; `close` ends the connection after it."""
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    if close:
        handler.send_header("Connection", "close")
        handler.close_connection = True
    handler.end_headers()
    handler.wfile.write(body)


def body_length(handler: BaseHTTPRequestHandler) -> int:
    """The request's Content-Length, 0 when it has none; ValueError unless it is one header of at most 18 plain ASCII
    digits (int() alone takes "-1", "+1" and "1_0", and a negative length reads to the end of the connection) and the
    request names no Transfer-Encoding: a chunked body or a second length would be left on a kept-alive connection
    and read as the next request (#4963)."""
    declared = handler.headers.get_all("Content-Length") or ["0"]
    if handler.headers.get_all("Transfer-Encoding") or len(declared) != 1:
        raise ValueError("a request body is framed by one Content-Length and no Transfer-Encoding")
    length = declared[0].strip() or "0"
    if not length.isascii() or not length.isdigit() or len(length) > 18:
        raise ValueError(f"content length {length!r} is not a whole number of bytes")
    size = int(length)
    if getattr(handler, "command", None) == "GET" and size:
        raise ValueError("GET takes no body")
    return size


def trusted(handler: BaseHTTPRequestHandler, hosts: Collection[str], refused_sites: Collection[str] = ()) -> bool:
    """Whether the request names one Host, one of `hosts`, and its browser did not send it from a refused site (no
    Sec-Fetch-Site it sends is one; a second header never hides the first)."""
    if not handler.headers:  # a request line without an HTTP version: http.server reads no headers and sets a plain {}
        return False
    named = handler.headers.get_all("Host") or []
    sites = handler.headers.get_all("Sec-Fetch-Site") or []
    return len(named) == 1 and named[0] in hosts and not any(site in refused_sites for site in sites)
