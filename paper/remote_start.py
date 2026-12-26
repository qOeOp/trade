"""Starting a Paper run on a registered remote machine (docs/plans/remote-machines-20261226.zh.md §3).

This computer prepares the start as it prepares its own (paper.preparation.prepare: the candidate's source from the research
ledger, its contracts' membership and terms from the market, the recovery check), on the runtime image the machine
says it runs, and sends the result in one request; the machine declares the run and starts it on what it was sent
(paper.runs.start_prepared), reading no research ledger and no market. The runner reads its own warm-up from Binance.

The request carries the start's operation ID: the machine declares it once, whatever becomes of the answer, and a
start whose answer was lost is looked up by that ID and never sent again by itself."""

from __future__ import annotations

import base64
import binascii
from collections.abc import Callable
from datetime import date
import hashlib
import json
import re
from typing import Any
import uuid

from engine.config import SYMBOL
from ledger import db
from paper import preparation, runs
from runtime import image
from shared.exec_ssh import RemoteRefusal
from shared.errors import Refusal, WriteStatus
from shared.refusals import CATALOGUE, refuse

FORMAT = "paper-start-v1"  # what a machine's listing says it takes (`start`), and what the request says it is
MONTH = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])\Z")
RUNS = "/api/paper/runs"
Send = Callable[[str, str, dict | None], tuple[int, dict]]  # shared.exec_ssh.send to one machine
# A prepared start's fields and their JSON types (paper.preparation.prepare).
FIELDS: dict[str, Any] = {"candidate": str, "source_sha256": str, "entry_class": str, "symbols": list,
                          "not_trading": (dict, type(None)), "market_day": str, "membership": dict, "terms": dict,
                          "leverage": str, "scope": str}


def written(given: dict, image_ref: str, months: dict[str, bytes]) -> dict:
    """A prepared start as the request carries it."""
    return {"format": FORMAT, "image_ref": image_ref, "source": base64.b64encode(given["source"]).decode(),
            "months": {month: json.loads(data) for month, data in months.items()},
            **{name: given[name] for name in FIELDS}}


def month_bytes(value: Any, symbols: list[str]) -> dict[str, bytes]:
    """The month files of a request ({YYYY-MM: {market_day, members}}) for a run of `symbols`."""
    if not isinstance(value, dict) or not all(
            isinstance(month, str) and MONTH.fullmatch(month) and isinstance(found, dict)
            and set(found) == {"market_day", "members"} and isinstance(found["market_day"], str)
            and isinstance(found["members"], list) and set(found["members"]) <= set(symbols)
            for month, found in value.items()):
        raise refuse("USAGE_ERROR", "the month files are {YYYY-MM: {market_day, members}} of the run's contracts")
    return {month: json.dumps(found, sort_keys=True).encode() for month, found in value.items()}


def read(value: Any) -> tuple[dict, str, dict[str, bytes]]:
    """A request's prepared start (written), its runtime image and month files; USAGE_ERROR for anything else."""
    def malformed(why: str):
        return refuse("USAGE_ERROR", f"the prepared start is malformed: {why}")
    if not isinstance(value, dict) or value.get("format") != FORMAT:
        raise refuse("EXEC_MACHINE_VERSION", f"this machine takes a start prepared as {FORMAT}")
    if set(value) != {*FIELDS, "format", "image_ref", "source", "months"} or not isinstance(value["image_ref"], str) \
            or not all(isinstance(value[name], kind) for name, kind in FIELDS.items()):
        raise malformed("its fields")
    try:
        source = base64.b64decode(value["source"], validate=True)
        date.fromisoformat(value["market_day"])
    except (TypeError, ValueError, binascii.Error):
        raise malformed("its source or market day") from None
    if hashlib.sha256(source).hexdigest() != value["source_sha256"]:
        raise malformed("its source is not the one it names")
    symbols = value["symbols"]
    if not symbols or not all(isinstance(symbol, str) and SYMBOL.fullmatch(symbol) for symbol in symbols) \
            or len(set(symbols)) != len(symbols) or set(value["terms"]) != set(symbols):
        raise malformed("its contracts or their terms")
    if value["scope"] not in ("symbols", "pool", "last") or not isinstance(value["membership"].get("membership"), dict) \
            or not isinstance(value["membership"].get("universe_rule"), str) \
            or not all(isinstance(both, str) for pair in (value["not_trading"] or {}).items() for both in pair):
        raise malformed("its membership or how its contracts were chosen")
    return {**{name: value[name] for name in FIELDS}, "source": source}, value["image_ref"], \
        month_bytes(value["months"], symbols)


def receive(profile: db.LedgerProfile, value: Any, runtime: str | None, op_id: str) -> dict:
    """paper start --prepared, on the machine: declare and start what another computer prepared."""
    given, image_ref, months = read(value)
    return runs.start_prepared(profile, given, image_ref, runtime, op_id, months)


class Room:
    """runs.Room of another machine, from its listing; the machine asks its own again when it starts the run."""

    def __init__(self, name: str, listing: dict, candidate: str):
        self.name, self.listing, self.candidate = name, listing, candidate

    def source(self, source_sha256: str) -> None:
        if any(run.get("source_sha256") == source_sha256 and run.get("state") != "sealed" for run in self.listing["runs"]):
            raise refuse("PAPER_RUN_ACTIVE", f"{self.candidate} already has a run on {self.name} that is not sealed",
                         missing=(self.candidate,))

    def memory(self, need: int) -> None:
        free = (self.listing.get("memory") or {}).get("free")
        if type(free) is int and need > free:
            raise refuse("PAPER_MEMORY_FULL", f"this run needs {need} MiB; {self.name} has {free} MiB for a new run",
                         expected=f"at most {free} MiB for a new run on {self.name}")


def relayed(code: str, message: str, write_status: WriteStatus = "not_written", operation_id: str | None = None) -> Refusal:
    """What a machine, or the way to it, refused, as this computer's refusal: its code may be no command's of ours."""
    return Refusal(code, message, (), write_status, operation_id, None, CATALOGUE.get(code, ()))


def _answer(name: str, found: tuple[int, dict], operation: str | None = None) -> dict:
    """A machine's answer, or its refusal as this computer's."""
    status, value = found
    if status == 200:
        return value
    error: dict = value["error"] if isinstance(value.get("error"), dict) else value
    code = str(error.get("code") or "EXEC_RESPONSE_UNKNOWN")
    said = error.get("write_status")
    # What the exec interface or the network says after the request left this computer says nothing of the run.
    unknown = operation is not None and said is None and code in ("EXEC_RESPONSE_UNKNOWN", "PAPER_UNAVAILABLE", "PAPER_FAILED")
    raise relayed(code, f"{name}: {error.get('message') or f'it answered {status}'}",
                  "unknown" if unknown or said == "unknown" else "written" if said == "written" else "not_written",
                  operation)


def _sent(send: Send, name: str, method: str, path: str, body: dict | None, operation: str | None = None) -> dict:
    try:
        return _answer(name, send(method, path, body), operation)
    except RemoteRefusal as exc:
        unknown = operation is not None and exc.code == "EXEC_RESPONSE_UNKNOWN"
        raise relayed(exc.code, exc.message, "unknown" if unknown else "not_written", operation) from None


def listing(send: Send, name: str) -> dict:
    """A machine's Paper listing, which must say it takes a start prepared as this version prepares one."""
    found = _sent(send, name, "GET", RUNS, None)
    takes = found.get("start")
    if not isinstance(found.get("runs"), list) or not isinstance(takes, dict) or takes.get("format") != FORMAT \
            or not isinstance(takes.get("runtime"), str):
        raise refuse("EXEC_MACHINE_VERSION", f"Paper on {name} ({(takes or {}).get('version') or 'an earlier version'}) "
                                             "does not take a start from this version: release the same version on both")
    if image.repository(takes["runtime"]) != image.REPOSITORY:  # it runs here for the recovery check
        raise refuse("RUNTIME_MISMATCH", f"{name} says it runs {takes['runtime'][:200]!r}, which is not {image.REPOSITORY}",
                     missing=("runtime",))
    return found


def start(send: Send, name: str, market: dict, at: str | None, candidate: str, symbols: list[str] | None,
          op_id: str | None, *, research: db.LedgerProfile, research_at: str | None, leverage: str, pool: bool) -> dict:
    """paper start --remote: prepare the start here and send it to the machine `name` once."""
    leverage = preparation.leverage_given(leverage)
    operation = op_id or f"paper-web:{uuid.uuid4()}"
    listed = listing(send, name)
    # A start sent before is the machine's to answer, whatever changed here since.
    known = _sent(send, name, "GET", f"/api/paper/starts?op_id={operation}", None)
    if known.get("starting"):
        raise relayed("PAPER_RUN_ACTIVE", f"this start is under way on {name}; look it up there by its operation ID",
                      "unknown", operation)
    if (prior := known.get("run")) is not None:
        if prior.get("candidate") != candidate:
            raise refuse("OP_ID_CONFLICT", f"this start operation already names {prior.get('candidate')} on {name}")
        return {**prior, "machine": name, "write_status": "replayed"}
    identity, given = preparation.prepare(market, at, candidate, symbols, listed["start"]["runtime"],
                                   Room(name, listed, candidate), research=research, research_at=research_at,
                                   leverage=leverage, pool=pool)
    body = {"op_id": operation, "prepared": written(given, identity["image_ref"], runs.later_months(market, given["symbols"]))}
    return {**_sent(send, name, "POST", RUNS, body, operation), "machine": name}


def months(send: Send, name: str, market: dict) -> dict:
    """paper months --remote: give each running run this computer's market prepared there the month files it lacks."""
    from market import universe
    sent = {}
    for run in listing(send, name)["runs"]:
        if run.get("state") != "running" or not isinstance(run.get("months"), list):
            continue
        found = universe.month_files(market, run["symbols"], str(run["created_at"])[:7])
        if missing := {month: json.loads(data) for month, data in found.items() if month not in run["months"]}:
            sent[run["paper_id"]] = _sent(send, name, "POST", f"{RUNS}/{run['paper_id']}/months", {"months": missing})["written"]
    return {"machine": name, "written": sent}


def take_months(profile: db.LedgerProfile, paper_id: int, value: Any) -> dict:
    """paper months --prepared, on the machine: the month files another computer read, for a run it prepared."""
    from ledger import paper as records
    with db.connect(profile, "reader") as conn:
        row = records.read_paper_run(conn, paper_id)
        sealed = records.seal_of(conn, paper_id) is not None
    directory = runs.run_dir(profile, paper_id)
    if sealed or runs.prepared_months(directory) is None:
        raise refuse("USAGE_ERROR", f"paper run {paper_id} takes no month files from another computer")
    return {"paper_id": paper_id, "written": runs.put_months(directory, month_bytes(value, list(row["symbols"])))}
