"""The release host's execution interface: a private Unix socket that forwards Paper and Live requests, for the
`trade-exec` SSH account's forced command (deploy/remote/exec-gateway; docs/plans/remote-execution-ssh-20261220.zh.md
§3). Who may connect is decided by the socket's file permissions (its directory belongs to the trade-exec-api group),
not by browser headers: no page reaches it. Only GET and POST under /api/live and /api/paper are forwarded, to the
same Live control socket and Paper router the Web forwards to; nothing is retried and no answer is changed.

Live is read-only here until its start passphrase and local research admission ship (the plan's §8, PR D): today a
Live action's only human step on this host is the Web's sign-in, which this socket does not have.
"""

from __future__ import annotations

import http.client
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import socketserver
import threading
from urllib.parse import urlsplit

from shared.http import UnixConnection, body_length

from . import live_proxy

MAX_BODY = live_proxy.MAX_BODY
MAX_RESPONSE = live_proxy.MAX_RESPONSE
PAPER = "/api/paper/"


def _failure(code: str, message: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message}}


def handler(live_socket: Path | None, paper: str | None):
    target = urlsplit(paper) if paper else None

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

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
            if self.command not in ("GET", "POST"):
                self.answer(405, _failure("EXEC_METHOD", "Only GET and POST are served here."))
                return
            try:
                length = body_length(self)
            except ValueError:
                self.answer(400, _failure("EXEC_REQUEST", "One explicit, valid content length is required."))
                return
            if length > MAX_BODY:
                self.answer(413, _failure("EXEC_REQUEST", "The request is too large."))
                return
            body = self.rfile.read(length) if length else None
            if body is not None and len(body) != length:
                self.answer(400, _failure("EXEC_REQUEST", "The request body is incomplete."))
                return
            found = self.route()
            if found is None:
                return
            kind, upstream = found
            host = "live-control" if kind == "live" or target is None else target.netloc
            try:
                upstream.request(self.command, self.path, body=body,
                                 headers={"Host": host, "Content-Type": "application/json"})
                response = upstream.getresponse()
                data = response.read(MAX_RESPONSE + 1)
                if len(data) > MAX_RESPONSE:
                    raise ValueError("too large")
                value = json.loads(data)
                if not isinstance(value, dict):
                    raise ValueError("not an object")
            except (OSError, ValueError, http.client.HTTPException):
                code = "LIVE_RESPONSE_UNKNOWN" if kind == "live" else "PAPER_UNAVAILABLE"
                self.answer(502, _failure(code, "The service did not return a confirmed response. "
                                                "Check the original request."))
                return
            finally:
                upstream.close()
            self.answer(response.status, value)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_any

    return Handler


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        pass  # a gateway that went away mid-answer is not an error of this service


def bind(path: Path, live_socket: Path | None, paper: str | None) -> Server:
    """The listener at `path`, mode 0660 (group: its directory's, set-group-ID by install-exec.sh). A socket an
    earlier process left at `path` is replaced: one Web serves at a time (the release restarts it in place)."""
    if path.is_symlink() or path.exists() and not path.is_socket():
        raise RuntimeError(f"{path} is not a socket this service may replace")
    path.unlink(missing_ok=True)
    server = Server(str(path), handler(live_socket, paper))
    os.chmod(path, 0o660)
    return server


def serve_in_background(path: Path, live_socket: Path | None, paper: str | None) -> Server:
    server = bind(path, live_socket, paper)
    threading.Thread(target=server.serve_forever, name="exec-listener", daemon=True).start()
    return server
