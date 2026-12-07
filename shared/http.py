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
    """The request's Content-Length, 0 when it has none; ValueError unless it is at most 18 plain ASCII digits (int()
    alone takes "-1", "+1" and "1_0", and a negative length reads to the end of the connection)."""
    declared = (handler.headers.get("Content-Length") or "").strip() or "0"
    if not declared.isascii() or not declared.isdigit() or len(declared) > 18:
        raise ValueError(f"content length {declared!r} is not a whole number of bytes")
    return int(declared)


def trusted(handler: BaseHTTPRequestHandler, hosts: Collection[str], refused_sites: Collection[str] = ()) -> bool:
    """Whether the request names one of `hosts` and its browser did not send it from a refused site."""
    return handler.headers.get("Host") in hosts and handler.headers.get("Sec-Fetch-Site") not in refused_sites
