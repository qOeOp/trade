"""The page's way to a registered remote machine: /api/exec/remote/<machine>/live/* and
/api/exec/remote/<machine>/paper/* go, after the page's checks of a local Paper or Live action (Host, cross-site, and
for a POST same-origin and the page token), to that machine as the same request under /api, one request per SSH
connection (shared.exec_ssh); /api/exec/machines and /api/exec/machines/<machine> are the machines themselves
(machines.Fleet).

Remote Live's research is this computer's (docs/plans/remote-execution-ssh-20261220.zh.md §4): its candidate reads
(/api/exec/live/candidates/*, the replays at a wallet included) go to this computer's research-only Live control
(`admission`, deploy/compose.yaml `live`) and name no machine. A preparation sent to the host carries the material that control
reads for it (`dossier`), and a start the Paper run it reconciled (`paper`): this service adds both and refuses a page
that sends either itself, so no script reaches the host with research checks it wrote.

Each host lets one run hold its Binance account, and knows nothing of the others: before a start on the real account
of a run that does not hold it already, this service reads every other registered machine, and refuses while one of
them holds the real account; one it cannot read must be named by the user (`unread`) as not trading.
"""

from __future__ import annotations

import base64
from contextlib import suppress
import json
from pathlib import Path
import re
import threading
import time
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlsplit
import zlib

from shared.exec_ssh import MATERIAL_BODY, Remote, RemoteRefusal, names, send
from shared.http import UnixConnection

from . import live_proxy
from .machines import Fleet

LOCAL = "/api/exec"
PREFIX = LOCAL + "/remote/"
MACHINES = LOCAL + "/machines"
STARTING = threading.Lock()  # one start on the real account at a time: the next one's account_free sees what it took
ACCOUNT_TIMES = {"seconds": 45, "connect": 8}  # reading the other machines' accounts, which a start waits for
CANDIDATES = "/live/candidates/"
RUN_STREAM = re.compile(r"/paper/runs/([0-9]{1,18})/stream\Z")
PREPARED = "/paper/runs"  # what only this computer's paper service sends a machine
PART_SECONDS = 3  # between two parts of a run the page shows
PART_MAX = 64 * 1024 * 1024  # a part unpacked: paper/serve.py sends about 12 MiB at most
PART_TIMES = {"seconds": 120, "connect": 8}
RUN_VIEW = re.compile(r"/live/runs/([A-Za-z0-9][A-Za-z0-9_.-]{0,127})\Z")
START = re.compile(r"/live/runs/([A-Za-z0-9][A-Za-z0-9_.-]{0,127})/start\Z")
CANDIDATE = re.compile(r"([A-Za-z0-9][A-Za-z0-9_.-]{0,99})@([1-9][0-9]{0,8})\Z")  # live.configuration.CANDIDATE
LEVERAGE = re.compile(r"[1-9][0-9]{0,2}\Z")
# What only this service adds to a Live request for the host (the module's docstring).
ADDED = ("dossier", "paper")


def matches(path: str) -> bool:
    route = urlsplit(path).path
    return route.startswith((PREFIX, LOCAL + CANDIDATES, MACHINES + "/")) or route == MACHINES


def _local(admission: Path | None, method: str, path: str, body: bytes | None) -> tuple[int, dict]:
    """This computer's research-only Live control's answer to `path` under /api."""
    if admission is None:
        raise RemoteRefusal(503, "EXEC_ADMISSION_UNAVAILABLE", "This computer's Live control is not configured.")
    try:
        return live_proxy.relay(UnixConnection(admission, 900), method, "/api" + path, body, MATERIAL_BODY)
    except live_proxy.Unconfirmed:
        raise RemoteRefusal(503, "EXEC_ADMISSION_UNAVAILABLE", "This computer's Live control did not answer; "
                                                               "nothing was sent to the machine.") from None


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


# A run's host states before its first start: no slot and no order (live/runs.py REPEATABLE, and prepared).
UNTRADED = frozenset({"prepared", "preflight_complete", "preflight_failed"})


def _holding(remote: Remote) -> str | None:
    """The run that holds the real account on another machine, None when none does; RemoteRefusal when it cannot say."""
    status, value = send(remote, "GET", "/api/live", None, **ACCOUNT_TIMES)
    if status == 503 and (value.get("error") or {}).get("code") == "LIVE_NOT_CONFIGURED":
        return None
    listed = _data((status, value), "LIVE_RESPONSE_UNKNOWN", f"{remote.name} did not list its Live runs.").get("runs")
    if not isinstance(listed, list) or not all(isinstance(run, dict) for run in listed):
        raise RemoteRefusal(502, "LIVE_RESPONSE_UNKNOWN", f"{remote.name} did not list its Live runs.")
    # What is not known of a run counts against the start: its hold on the account, and which account it is. A run that
    # never traded holds none; its host knows no hold until the first start there makes the slot's journal.
    def may_hold(host: dict) -> bool:
        owned = host.get("account_owned")
        return owned is not False and (owned is not None or host.get("state") not in UNTRADED)
    return next((str(run.get("run_id")) for run in listed if may_hold(run.get("host") or {})
                 and (run.get("config") or {}).get("environment") != "demo"), None)


def account_free(root: Path | None, machine: str, unread: Any) -> None:
    """Refuse a start on the real account from `machine` while another registered machine holds it, or cannot say and
    is not among `unread`, those the user says are not trading."""
    if unread is not None and not (isinstance(unread, list) and all(isinstance(name, str) for name in unread)):
        raise RemoteRefusal(400, "EXEC_REQUEST", "The machines not read are a list of names.")
    others = [name for name in names(root) if name != machine]
    found: dict[str, str | None] = {}  # the machines that answered, each with the run that holds the account

    def ask(name: str) -> None:
        with suppress(RemoteRefusal):
            found[name] = _holding(Remote.load(root, name))
    asking = [threading.Thread(target=ask, args=(name,)) for name in others]
    for thread in asking:
        thread.start()
    for thread in asking:
        thread.join()
    for name in others:
        if run := found.get(name):
            raise RemoteRefusal(409, "EXEC_ACCOUNT_BUSY", f"{name} still holds the real account with Live run {run}. "
                                                          "Only one machine trades it at a time; nothing was started.")
    silent = [name for name in others if name not in found and name not in (unread or ())]
    if silent:
        raise RemoteRefusal(409, "EXEC_ACCOUNT_UNREAD", f"{', '.join(silent)} could not be asked whether it trades the "
                                                        "real account; nothing was started.")


def _needs_account(run: dict) -> bool:
    """Whether starting this run of a machine takes the real account: no restart of one that holds it, no demo."""
    return ((run.get("config") or {}).get("environment") != "demo"
            and (run.get("host") or {}).get("account_owned") is not True)


def started(admission: Path | None, run: dict, body: dict) -> dict:
    """A start's body with the Paper run this computer's control reconciled for the host's run (live.control.paper_view):
    a first start's only (live.control._paper_reconciled), refused here, before the passphrase reaches the host, when
    this computer has no reconciled one; a restart's is none."""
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


def _compared(answer: tuple[int, dict], admission: Path | None, name: str, run_id: str) -> tuple[int, dict]:
    """A machine's view of a run with this computer's daily comparison of it (live.remote), or the machine's own when that
    is of a later day: an execution-only host makes none, but has those of the time before it only executed."""
    status, value = answer
    if status == 200 and isinstance(value.get("data"), dict):
        own = value["data"].get("compare") or {}
        with suppress(RemoteRefusal):  # the run is shown without it
            here = _read(admission, f"/live/machines/{name}/runs/{quote(run_id, safe='')}/compare")["compare"]
            if here and here["day"] >= own.get("day", ""):
                value["data"]["compare"] = here
    return status, value


def _answer(command: str, name: str, path: str, data: bytes | None, root: Path | None,
            admission: Path | None) -> tuple[int, dict]:
    """The machine `name`'s answer to the page's request `path` under /api."""
    route = urlsplit(path).path
    if route.startswith(CANDIDATES):
        raise RemoteRefusal(404, "NOT_FOUND", "A candidate's research is this computer's: /api/exec/live/candidates.")
    body = None
    if command == "POST":
        with suppress(ValueError):
            body = json.loads(data or b"")
        if not isinstance(body, dict):
            raise RemoteRefusal(400, "EXEC_REQUEST", "An action's body is one JSON object.")
        if route.startswith("/live/") and any(name in body for name in ADDED):
            raise RemoteRefusal(400, "EXEC_REQUEST", "The research checks are this computer's to add, not the page's.")
        if route == PREPARED:
            raise RemoteRefusal(400, "EXEC_REQUEST", "This computer prepares a start on a machine (/api/paper/remote/"
                                                     "<machine>/runs).")
    remote = Remote.load(root, name)
    if body is None and (viewed := RUN_VIEW.fullmatch(route)):
        return _compared(send(remote, command, "/api" + path, None), admission, name, viewed[1])
    if body is not None and route == "/live/runs":
        body = prepared(admission, body)
    elif body is not None and (start := START.fullmatch(route)):
        unread = body.pop("unread", None)
        run = _data(send(remote, "GET", f"/api/live/runs/{start[1]}", None), "LIVE_RESPONSE_UNKNOWN",
                    f"{name} did not read this run.")
        body = started(admission, run, body)
        if _needs_account(run):
            if not STARTING.acquire(blocking=False):
                raise RemoteRefusal(409, "EXEC_ACCOUNT_BUSY", "Another start on the real account is under way; "
                                                              "nothing was started.")
            try:
                account_free(root, name, unread)
                return send(remote, command, "/api" + path, body)
            finally:
                STARTING.release()
    return send(remote, command, "/api" + path, body)


def _events(answer: dict) -> tuple[list[list], int | None]:
    """A part's events and the equity points its readings reach (None without readings); an error for anything else."""
    inflated = zlib.decompressobj(wbits=31)  # gzip
    data = inflated.decompress(base64.b64decode(answer["events"]), PART_MAX)
    if not inflated.eof:
        raise ValueError("a part is cut short or too large")
    found, equity = json.loads(data), None
    for kind, cursor, value in found:
        if not (isinstance(kind, str) and isinstance(cursor, (str, type(None))) and isinstance(value, str)):
            raise ValueError
        if kind == "readings":
            read = json.loads(value)
            equity = int(read["equity_from"]) + len(read["equity"])
    return found, equity


def stream(handler: Any, remote: Remote, paper_id: str, query: dict[str, str]) -> None:
    """A run's event stream (paper/serve.py) for the page, read from the machine a part at a time. It ends when the
    machine does not answer, and the page opens it again from what it holds, as it does any stream that is cut."""
    at, bars_at, equity = query.get("at", ""), query.get("bars_at", ""), 0
    sent: dict[str, str] = {}  # the last state, failures and readings the page was sent
    begun = loaded = False
    while True:
        held, reached = (at, equity), None
        asked = {"at": at, "bars_at": bars_at, "equity": equity, **({"symbol": query["symbol"]} if "symbol" in query else {})}
        try:
            status, value = send(remote, "GET", f"/api/paper/runs/{paper_id}/part?{urlencode(asked)}", None, **PART_TIMES)
            if status != 200 and not begun:
                handler.json(status, value)
                return
            events, reached = _events(value) if status == 200 else ([], None)
        except RemoteRefusal as exc:
            if not begun:
                raise
            status, events = exc.status, []
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError, zlib.error):
            if not begun:
                raise RemoteRefusal(502, "EXEC_RESPONSE_UNKNOWN",
                                    f"{remote.name} did not send this run as this version reads it.") from None
            status, events = 502, []
        try:
            if not begun:
                begun = True
                handler.send_response(200)
                handler.send_header("Content-Type", "text/event-stream")
                handler.send_header("Cache-Control", "no-store")
                handler.send_header("Connection", "close")
                handler.end_headers()
                handler.close_connection = True
            if status != 200:
                return
            fresh = any(kind in ("lines", "closes") and data not in ("[]", "{}") for kind, _, data in events)
            for kind, cursor, data in events:
                if kind in ("resumed", "lines", "closes", "loaded") and loaded and not fresh:
                    continue  # nothing new in the journal
                if kind in ("state", "failures", "readings"):
                    if sent.get(kind) == data:
                        continue
                    sent[kind] = data
                if kind == "readings":
                    equity = reached if reached is not None else equity
                if cursor:
                    at = bars_at = cursor
                loaded = loaded or kind == "loaded"
                handler.wfile.write((f"id: {cursor}\n" if cursor else "").encode() + f"event: {kind}\ndata: {data}\n\n".encode())
                if kind == "end":
                    return
            handler.wfile.write(b": read\n\n")
            handler.wfile.flush()
        except OSError:
            return  # the page went away
        if not value.get("more") or (at, equity) == held:  # nothing more, or a machine that says so and sends nothing
            time.sleep(PART_SECONDS)


def forward(handler: Any, fleet: Fleet, token: str, token_header: str, admission: Path | None = None) -> None:
    """The page's request under PREFIX, with the page's checks of an action (live_proxy.admit, in Live's words), sent
    to the machine it names as the same request under /api; a candidate read goes to this computer's control
    (`admission`), and a read of MACHINES is answered from `fleet`."""
    try:
        data = live_proxy.admit(handler, token, token_header)
        route = urlsplit(handler.path).path
        if route.startswith(LOCAL + CANDIDATES):  # this computer's research, a replay at a wallet included
            status, value = _local(admission, handler.command, handler.path[len(LOCAL):], data)
        elif route.startswith(PREFIX):
            name, _, path = handler.path[len(PREFIX):].partition("/")
            if path.partition("/")[0] not in ("live", "paper"):
                raise RemoteRefusal(404, "NOT_FOUND", "A machine's request is /api/exec/remote/<machine>/live or /paper.")
            if handler.command == "GET" and (run := RUN_STREAM.fullmatch(urlsplit("/" + path).path)):
                query = {key: values[0] for key, values in parse_qs(urlsplit(path).query).items()}
                stream(handler, Remote.load(fleet.root, name), run[1], query)
                return
            status, value = _answer(handler.command, name, "/" + path, data, fleet.root, admission)
        elif handler.command != "GET":
            raise RemoteRefusal(405, "EXEC_METHOD", "Machines are registered and removed through /api/paper/machines.")
        else:
            status, value = 200, fleet.listing() if route == MACHINES else fleet.machine(route[len(MACHINES) + 1:])
    except live_proxy.Refused as refused:
        handler.refuse(refused.status, live_proxy.failure(*refused.words(live_proxy.LIVE)), refused.renew)
    except RemoteRefusal as refused:
        handler.refuse(refused.status, live_proxy.failure(refused.code, refused.message))
    else:
        handler.json(status, value)
