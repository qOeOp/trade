"""The page's way to the remote execution host: /api/exec/remote/live/* and /api/exec/remote/paper/* go, after the
page's checks of a local Paper or Live action (Host, cross-site, and for a POST same-origin and the page token), to
the host as the same request under /api, one request per SSH connection (shared.exec_ssh).

Remote Live's research is this computer's (docs/plans/remote-execution-ssh-20261220.zh.md §4): its candidate reads
(/live/candidates/*, the replays at a wallet included) go to this computer's research-only Live control
(`admission`, deploy/compose.yaml `live`) instead. A preparation sent to the host carries the material that control
reads for it (`dossier`), and a start the Paper run it reconciled (`paper`): this service adds both and refuses a page
that sends either itself, so no script reaches the host with research checks it wrote.
"""

from __future__ import annotations

from contextlib import suppress
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote, urlsplit

from shared.exec_ssh import MATERIAL_BODY, Remote, RemoteRefusal, send
from shared.http import UnixConnection

from . import live_proxy

PREFIX = "/api/exec/remote"
CANDIDATES = "/live/candidates/"
START = re.compile(r"/live/runs/([A-Za-z0-9][A-Za-z0-9_.-]{0,127})/start\Z")
CANDIDATE = re.compile(r"([A-Za-z0-9][A-Za-z0-9_.-]{0,99})@([1-9][0-9]{0,8})\Z")  # live.configuration.CANDIDATE
LEVERAGE = re.compile(r"[1-9][0-9]{0,2}\Z")
# What only this service adds to a Live request for the host (the module's docstring).
ADDED = ("dossier", "paper")


def matches(path: str) -> bool:
    route = urlsplit(path).path
    return route == PREFIX + "/live" or route.startswith((PREFIX + "/live/", PREFIX + "/paper/"))


def _local(admission: Path | None, method: str, path: str, body: bytes | None) -> tuple[int, dict]:
    """This computer's research-only Live control's answer to `path` under /api."""
    if admission is None:
        raise RemoteRefusal(503, "EXEC_ADMISSION_UNAVAILABLE", "This computer's Live control is not configured.")
    try:
        return live_proxy.relay(UnixConnection(admission, 900), method, "/api" + path, body, MATERIAL_BODY)
    except live_proxy.Unconfirmed:
        raise RemoteRefusal(503, "EXEC_ADMISSION_UNAVAILABLE", "This computer's Live control did not answer; "
                                                               "nothing was sent to the remote host.") from None


def _data(answer: tuple[int, dict], code: str, message: str) -> dict:
    """The data of a control's `answer`, or its refusal (`code` and `message` where it named none)."""
    status, value = answer
    if status == 200 and value.get("ok") is True and isinstance(value.get("data"), dict):
        return value["data"]
    error = value["error"] if isinstance(value.get("error"), dict) else {}
    raise RemoteRefusal(status if status >= 400 else 502, str(error.get("code") or code),
                        str(error.get("message") or message))


def _read(admission: Path | None, path: str) -> dict:
    """A read of this computer's control that the host's request needs."""
    return _data(_local(admission, "GET", path, None), "EXEC_ADMISSION_UNAVAILABLE",
                 "This computer's Live control gave no answer.")


def _symbols(values: Any) -> str:
    if not isinstance(values, list) or not values or not all(isinstance(item, str) and item for item in values):
        raise RemoteRefusal(400, "LIVE_CONFIG", "Live needs the run's contracts.")
    return ",".join(quote(item, safe="") for item in values)


def _candidate(value: Any) -> tuple[str, str]:
    found = CANDIDATE.fullmatch(value) if isinstance(value, str) else None
    if found is None:
        raise RemoteRefusal(400, "LIVE_CONFIG", "Live needs the run's candidate.")
    return quote(found[1], safe=""), found[2]


def prepared(admission: Path | None, body: dict) -> dict:
    """A preparation's body with the run's material this computer's control reads (live.control.material)."""
    strategy_id, revision = _candidate(body.get("candidate"))
    config = body.get("config")
    leverage = config.get("leverage") if isinstance(config, dict) else None
    if not isinstance(leverage, str) or not LEVERAGE.fullmatch(leverage):
        raise RemoteRefusal(400, "LIVE_CONFIG", "Live needs the run's leverage.")
    symbols = _symbols(body.get("symbols"))
    return {**body, "dossier": _read(admission, f"{CANDIDATES}{strategy_id}/{revision}/material/{leverage}/{symbols}")}


def started(admission: Path | None, remote: Remote, run_id: str, body: dict) -> dict:
    """A start's body with the Paper run this computer's control reconciled for the host's run (live.control.paper_view):
    a first start's only (live.control._paper_reconciled), refused here, before the passphrase reaches the host, when
    this computer has no reconciled one; a restart's is none."""
    run = _data(send(remote, "GET", f"/api/live/runs/{run_id}", None), "LIVE_RESPONSE_UNKNOWN",
                "The remote host did not read this run.")
    paper = None
    if not (isinstance(run.get("host"), dict) and run["host"].get("started") is True):  # a first start
        candidate: dict = run["candidate"] if isinstance(run.get("candidate"), dict) else {}
        source: dict = run["source"] if isinstance(run.get("source"), dict) else {}
        strategy_id, revision = _candidate(f"{candidate.get('strategy_id')}@{candidate.get('revision')}")
        found = _read(admission, f"{CANDIDATES}{strategy_id}/{revision}/paper/{_symbols(run.get('symbols'))}")
        if (found.get("state") != "reconciled" or type(found.get("paper_id")) is not int
                or found.get("source_sha256") != source.get("source_sha256")
                or not isinstance(found.get("replay_code"), dict)):
            raise RemoteRefusal(400, "LIVE_PAPER_UNRECONCILED",
                                "This computer has no sealed Paper run of this source on these contracts that reconciles "
                                "with its replay" + (" yet: it is still checking." if found.get("state") == "checking" else "."))
        paper = {"paper_id": found["paper_id"], "state": "reconciled", "source_sha256": found["source_sha256"],
                 "symbols": run["symbols"], "replay_code": found["replay_code"]}
    return {**body, "passphrase": body.get("passphrase"), "paper": paper}


def _answer(command: str, path: str, data: bytes | None, directory: Path | None,
            admission: Path | None) -> tuple[int, dict]:
    """The remote's answer to the page's request `path` under /api, a candidate read's from this computer's control."""
    route = urlsplit(path).path
    if route.startswith(CANDIDATES):  # this computer's research, a replay at a wallet included
        return _local(admission, command, path, data)
    body = None
    if command == "POST":
        with suppress(ValueError):
            body = json.loads(data or b"")
        if not isinstance(body, dict):
            raise RemoteRefusal(400, "EXEC_REQUEST", "An action's body is one JSON object.")
        if route.startswith("/live/") and any(name in body for name in ADDED):
            raise RemoteRefusal(400, "EXEC_REQUEST", "The research checks are this computer's to add, not the page's.")
    remote = Remote.load(directory)
    if body is not None and route == "/live/runs":
        body = prepared(admission, body)
    elif body is not None and (start := START.fullmatch(route)):
        body = started(admission, remote, start[1], body)
    return send(remote, command, "/api" + path, body)


def forward(handler: Any, directory: Path | None, token: str, token_header: str,
            admission: Path | None = None) -> None:
    """The page's request under PREFIX, with the page's checks of an action (live_proxy.admit, in Live's words), sent
    to the remote as the same request under /api; a candidate read to this computer's control (`admission`)."""
    try:
        data = live_proxy.admit(handler, token, token_header)
        status, value = _answer(handler.command, handler.path[len(PREFIX):], data, directory, admission)
    except live_proxy.Refused as refused:
        handler.refuse(refused.status, live_proxy.failure(*refused.words(live_proxy.LIVE)), refused.renew)
    except RemoteRefusal as refused:
        handler.refuse(refused.status, live_proxy.failure(refused.code, refused.message))
    else:
        handler.json(status, value)
