"""The page's way to the remote execution host: /api/exec/remote/live/* and /api/exec/remote/paper/* go, after the
page's checks of a local Paper or Live action (Host, cross-site, and for a POST same-origin and the page token), to
the host as the same request under /api, one request per SSH connection (shared.exec_ssh).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from shared.exec_ssh import Remote, RemoteRefusal, send

from . import live_proxy

PREFIX = "/api/exec/remote"


def matches(path: str) -> bool:
    route = urlsplit(path).path
    return route == PREFIX + "/live" or route.startswith((PREFIX + "/live/", PREFIX + "/paper/"))


def forward(handler: Any, directory: Path | None, token: str, token_header: str) -> None:
    """The page's request under PREFIX, with the page's checks of an action (live_proxy.admit, in Live's words), sent
    to the remote as the same request under /api."""
    def refuse(status: int, code: str, message: str, *, renew: bool = False) -> None:
        handler.refuse(status, {"ok": False, "error": {"code": code, "message": message}}, renew)

    try:
        data = live_proxy.admit(handler, token, token_header)
    except live_proxy.Refused as refused:
        refuse(refused.status, *refused.words(live_proxy.LIVE), renew=refused.renew)
        return
    body = None
    if handler.command == "POST":
        try:
            body = json.loads(data or b"")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            refuse(400, "EXEC_REQUEST", "An action's body is one JSON object.")
            return
    elif data:
        refuse(400, "EXEC_REQUEST", "A read has no body.")
        return
    try:
        if directory is None:
            raise RemoteRefusal(503, "EXEC_REMOTE_UNCONFIGURED", "No remote execution host is registered.")
        status, value = send(Remote.load(directory), handler.command, "/api" + handler.path[len(PREFIX):], body)
    except RemoteRefusal as failure:
        refuse(failure.status, failure.code, failure.message)
        return
    handler.json(status, value)
