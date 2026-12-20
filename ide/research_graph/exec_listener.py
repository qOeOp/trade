"""The release host's execution interface: a private Unix socket that forwards Paper and Live requests, for the
`trade-exec` SSH account's forced command (deploy/remote/exec-gateway; docs/plans/remote-execution-ssh-20261220.zh.md
§3). Who may connect is decided by the socket's file permissions (its directory belongs to the trade-exec-api group),
not by browser headers: no page reaches it. Only GET and POST under /api/live and /api/paper are forwarded, to the
same Live control socket and Paper router the Web forwards to; nothing is retried and no answer is changed.

Live is read-only here until its start passphrase and local research admission ship (the plan's §8, PR D): today a
Live action's only human step on this host is the Web's sign-in, which this socket does not have.
"""

from __future__ import annotations

from contextlib import suppress

import http.client
from http.server import BaseHTTPRequestHandler
import json
import os
import re
from pathlib import Path
import socket
import socketserver
import threading
import time
from urllib.parse import urlsplit

from shared.http import UnixConnection, body_length

from . import live_proxy

MAX_BODY = live_proxy.MAX_BODY
DISCARDED = 32 * 1024 * 1024  # the most of a too large body read before its 413: the gateway's request limit
PAPER = "/api/paper/"
STREAM = re.compile(r"/api/paper/runs/[0-9]+/stream\Z")  # paper/serve.py STREAM's event stream


def _failure(code: str, message: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message}}


def handler(live_socket: Path | None, paper: str | None):
    target = urlsplit(paper) if paper else None

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60  # each read of the request: the gateway sends it whole at once (its stdin is read in 60 s)

        def log_message(self, *args) -> None:  # a Unix peer has no address; requests are the services' to log
            pass

        def address_string(self) -> str:
            return "exec"

        def answer(self, status: int, value: dict) -> None:
            data = json.dumps(value, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            self.wfile.write(data)

        def route(self) -> tuple[str, http.client.HTTPConnection] | None:
            if live_proxy.matches(self.path):
                if self.command != "GET":
                    self.answer(403, _failure("EXEC_LIVE_READ_ONLY", "Live actions are not taken over SSH yet; "
                                                                     "use the host's Live page."))
                    return None
                if live_socket is None:
                    self.answer(503, _failure("LIVE_NOT_CONFIGURED", "This host has no Live control."))
                    return None
                return "live", UnixConnection(live_socket, 900)
            if self.path.startswith(PAPER):
                if target is None:
                    self.answer(503, _failure("PAPER_UNAVAILABLE", "This host has no Paper controller."))
                    return None
                return "paper", http.client.HTTPConnection(target.hostname or "127.0.0.1", target.port, timeout=900)
            self.answer(404, _failure("NOT_FOUND", "Only /api/live and /api/paper are served here."))
            return None

        def handle_any(self) -> None:
            # The body is read before any refusal but its size's: an answer that leaves it unread closes the
            # socket on a client still writing it, which then sees a broken pipe instead of the answer.
            try:
                length = body_length(self)
            except ValueError:
                self.answer(400, _failure("EXEC_REQUEST", "One explicit, valid content length is required."))
                return
            if length > MAX_BODY:
                self.answer(413, _failure("EXEC_REQUEST", "The request is too large."))
                # then read and dropped (to the gateway's limit), so a client still writing it reads the answer
                # instead of a broken pipe; one that sends none closes, or the read times out
                left = min(length, DISCARDED)
                with suppress(OSError):
                    while left and (part := self.rfile.read(min(left, 65536))):
                        left -= len(part)
                return
            body = self.rfile.read(length) if length else None
            if body is not None and len(body) != length:
                self.answer(400, _failure("EXEC_REQUEST", "The request body is incomplete."))
                return
            if self.command not in ("GET", "POST"):
                self.answer(405, _failure("EXEC_METHOD", "Only GET and POST are served here."))
                return
            if STREAM.fullmatch(urlsplit(self.path).path):
                # A stream does not end, and one request is one SSH connection: the page polls instead.
                self.answer(404, _failure("EXEC_NO_STREAM", "Streams are not sent over SSH; poll the run."))
                return
            found = self.route()
            if found is None:
                return
            kind, upstream = found
            host = "live-control" if kind == "live" or target is None else target.netloc
            try:
                status, value = live_proxy.relay(upstream, self.command, self.path, body, host)
            except live_proxy.Unconfirmed:
                code = "LIVE_RESPONSE_UNKNOWN" if kind == "live" else "PAPER_UNAVAILABLE"
                self.answer(502, _failure(code, "The service did not return a confirmed response. "
                                                "Check the original request."))
                return
            self.answer(status, value)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = handle_any

    return Handler


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        pass  # a gateway that went away mid-answer is not an error of this service


def bind(path: Path, live_socket: Path | None, paper: str | None) -> Server:
    """The listener at `path`, mode 0660 (group: its directory's, set-group-ID by install-exec.sh), replacing a socket
    nothing answers on any more."""
    if path.is_symlink() or path.exists() and not path.is_socket():
        raise RuntimeError(f"{path} is not a socket this service may replace")
    path.unlink(missing_ok=True)
    server = Server(str(path), handler(live_socket, paper))
    os.chmod(path, 0o660)
    return server


def answering(path: Path) -> bool:
    """Whether another process serves `path` now."""
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        probe.settimeout(2)
        probe.connect(str(path))
        return True
    except OSError:
        return False
    finally:
        probe.close()


TAKEOVER_SECONDS = 2.0


def serve_in_background(path: Path, live_socket: Path | None, paper: str | None,
                        seconds: float = TAKEOVER_SECONDS) -> Server | None:
    """Serve `path` once no other Web does. A release's candidate Web runs beside the routed one while it warms
    (deploy/release_host.py), so it takes the socket only after the routed one stopped, within `seconds`; a
    candidate that fails and is stopped leaves the routed Web serving. Returns the server when bound now (for
    tests), else None while waiting."""
    if not answering(path):
        server = bind(path, live_socket, paper)
        threading.Thread(target=server.serve_forever, name="exec-listener", daemon=True).start()
        return server

    def wait() -> None:
        while answering(path):
            time.sleep(seconds)
        bind(path, live_socket, paper).serve_forever()

    threading.Thread(target=wait, name="exec-listener", daemon=True).start()
    return None
