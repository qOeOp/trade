"""The release host's execution interface: a private Unix socket that forwards Paper and Live requests, for the
`trade-exec` SSH account's forced command (deploy/remote/exec-gateway; docs/plans/remote-execution-ssh-20261220.zh.md
§3). Who may connect is decided by the socket's file permissions (its directory belongs to the trade-exec-api group),
not by browser headers: no page reaches it. Only GET and POST under /api/live and /api/paper are forwarded, to the
committed release's Live control (`committed_live`, read for each request) and the Paper router; nothing is retried
and no answer is changed. It runs as its own long-lived service of the service image (`ide.py exec`,
deploy/remote/compose.yaml `exec`), apart from the Web (docs/plans/remote-execution-removal-20261220.zh.md E1).

A Live action is forwarded only to a Live control whose configuration says that it only executes
(TRADE_LIVE_EXECUTION_ONLY); a release writes it before the control starts and never changes it while the control
exists (deploy/live_host.py prepare). That control asks a first start for the host's passphrase and checks the
material the workstation sends. Any other Live control's only human step is the Web's sign-in, which this socket does
not have, so its actions answer EXEC_LIVE_READ_ONLY. A Live preparation's body carries that material and a Paper start's what the
workstation prepared for it: each may be up to MATERIAL_BODY, and at most LARGE of them are read at once.
"""

from __future__ import annotations

from contextlib import suppress

import http.client
from http.server import BaseHTTPRequestHandler
import os
import re
from pathlib import Path
import socketserver
import threading
from collections.abc import Callable
import json
from urllib.parse import urlsplit

from shared.exec_ssh import MATERIAL_BODY, RemoteRefusal
from shared.http import UnixConnection, encode, send_json

from . import live_proxy
from .live_proxy import failure

DISCARDED = 32 * 1024 * 1024  # the most of a too large body read before its 413: the gateway's request limit
# A Live preparation (live.dossier) and a Paper start (paper.remote_start), whose bodies carry the run's source.
PREPARED = ("/api/live/runs", "/api/paper/runs")
LARGE = threading.BoundedSemaphore(2)  # read at once: each holds up to MATERIAL_BODY here and upstream
PAPER = "/api/paper/"
EXECUTION = "live-execution-v1"  # deploy/live_configuration.py EXECUTION, which ide does not import
EXEC = {"length": ("EXEC_REQUEST", "One explicit, valid content length is required."),
        "size": ("EXEC_REQUEST", "The request is too large."),
        "incomplete": ("EXEC_REQUEST", "The request body is incomplete.")}
STREAM = re.compile(r"/api/paper/runs/[0-9]+/stream\Z")  # paper/serve.py STREAM's event stream


def _execution_only(live_socket: Path) -> bool:
    """Whether the Live control at `live_socket` only executes, by the configuration it runs with. The control is not
    asked: its listing waits for the account lock, and a stop is the control's to take, however busy it is (#6985)."""
    try:
        return json.loads((live_socket.parent.parent / "configuration.json").read_text())["format"] == EXECUTION
    except (OSError, ValueError, KeyError, TypeError):
        return False  # nothing is sent to a control whose mode is not known


def _drain(handler: BaseHTTPRequestHandler, length: int) -> None:
    """Read and drop up to `length` bytes (at most the gateway's limit) of a body an answer refused, so a client still
    writing it reads the answer instead of a broken pipe; one that sends none closes, or the read times out."""
    left = max(0, min(length, DISCARDED))
    with suppress(OSError):
        while left and (part := handler.rfile.read(min(left, 65536))):
            left -= len(part)


# The committed release (deploy/release_host.py route_config, its commit until the router goes, plan E2): the route
# names the Web of the release, whose revision's Live control owns the account (live/release.py admission_locked).
COMMITTED = re.compile(r"trade-release-web-([0-9a-f]{40}):8765\Z")


def committed_live(state: Path) -> Path | None:
    """The socket of the committed release's Live control under the release state `state`, None when no release is
    committed or its route is not one this service reads."""
    try:
        config = json.loads((state / "router" / "active.json").read_text())
        found = COMMITTED.fullmatch(config["apps"]["http"]["servers"]["ide"]["routes"][-1]["handle"][0]
                                    ["upstreams"][0]["dial"])
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
    return state / "live" / found[1] / "socket" / "control.sock" if found else None


def handler(live: Callable[[], Path | None], paper: str | None):
    target = urlsplit(paper) if paper else None

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60  # each read of the request: the gateway sends it whole at once (its stdin is read in 60 s)

        def log_message(self, *args) -> None:  # a Unix peer has no address; requests are the services' to log
            pass

        def address_string(self) -> str:
            return "exec"

        def answer(self, status: int, value: dict) -> None:
            send_json(self, status, encode(value), close=True)

        def service(self) -> tuple[http.client.HTTPConnection, str]:
            """The service the request goes to, and the code of an answer it does not give whole."""
            if live_proxy.matches(self.path):
                live_socket = live()
                if live_socket is None:
                    raise RemoteRefusal(503, "LIVE_NOT_CONFIGURED", "This host has no committed Live control.")
                if self.command != "GET" and not _execution_only(live_socket):
                    raise RemoteRefusal(403, "EXEC_LIVE_READ_ONLY", "This host's Live control is not known to ask "
                                                                    "for the start passphrase, so it takes no action "
                                                                    "over SSH.")
                return UnixConnection(live_socket, 900), "LIVE_RESPONSE_UNKNOWN"
            if self.path.startswith(PAPER):
                if target is None:
                    raise RemoteRefusal(503, "PAPER_UNAVAILABLE", "This host has no Paper controller.")
                return (http.client.HTTPConnection(target.hostname or "127.0.0.1", target.port, timeout=900),
                        "PAPER_UNAVAILABLE")
            raise RemoteRefusal(404, "NOT_FOUND", "Only /api/live and /api/paper are served here.")

        def handle_any(self) -> None:
            # The body is read before any refusal but its size's: an answer that leaves it unread closes the
            # socket on a client still writing it, which then sees a broken pipe instead of the answer.
            large = self.command == "POST" and urlsplit(self.path).path in PREPARED
            if large and not LARGE.acquire(blocking=False):
                self.answer(503, failure("EXEC_BUSY", "Other runs are being sent; send this one again with the "
                                                      "same request ID."))
                with suppress(ValueError):
                    _drain(self, int(self.headers.get("Content-Length") or 0))
                return
            try:
                self.handle_read(large)
            finally:
                if large:
                    LARGE.release()

        def handle_read(self, large: bool) -> None:
            try:
                body = live_proxy.read_body(self, MATERIAL_BODY if large else live_proxy.MAX_BODY)
                if self.command not in ("GET", "POST"):
                    raise RemoteRefusal(405, "EXEC_METHOD", "Only GET and POST are served here.")
                if STREAM.fullmatch(urlsplit(self.path).path):
                    # A stream does not end, and one request is one SSH connection: exec_remote reads parts instead.
                    raise RemoteRefusal(404, "EXEC_NO_STREAM", "Streams are not sent over SSH; read the run in parts.")
                upstream, unknown = self.service()
                try:
                    self.answer(*live_proxy.relay(upstream, self.command, self.path, body))
                except live_proxy.Unconfirmed:
                    raise RemoteRefusal(502, unknown, "The service did not return a confirmed response. "
                                                      "Check the original request.") from None
            except live_proxy.Refused as refused:
                self.answer(refused.status, failure(*refused.words(EXEC)))
                if refused.status == 413:
                    _drain(self, int(refused.detail))
            except RemoteRefusal as refused:
                self.answer(refused.status, failure(refused.code, refused.message))

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = handle_any

    return Handler


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        pass  # a gateway that went away mid-answer is not an error of this service


def bind(path: Path, live: Callable[[], Path | None], paper: str | None) -> Server:
    """The listener at `path`, mode 0660 (group: its directory's, set-group-ID by install-exec.sh), replacing a socket
    a stopped one left."""
    if path.is_symlink() or path.exists() and not path.is_socket():
        raise RuntimeError(f"{path} is not a socket this service may replace")
    path.unlink(missing_ok=True)
    server = Server(str(path), handler(live, paper))
    os.chmod(path, 0o660)
    return server


def serve(path: Path, state: Path, paper: str | None) -> None:
    """Serve `path` until stopped: the release host's one execution interface (deploy/remote/compose.yaml `exec`)."""
    with bind(path, lambda: committed_live(state), paper) as server:
        server.serve_forever()
