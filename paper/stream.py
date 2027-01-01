"""One Paper run's events for the page: a stream of them, or a part at a time where nothing streams
(ide/research_graph/exec_remote.py). Mixed into the controller's request handler (paper.serve)."""

from __future__ import annotations

from array import array
import base64
from bisect import bisect_left
from collections.abc import Iterable
import gzip
from http.server import BaseHTTPRequestHandler
from itertools import chain
import json
from pathlib import Path
import time
from typing import Any

from crosscheck import run_journal
from ledger import db, paper as records
from paper import runs
from paper.journal import START, Cursor, Journal, NotThePage, bars_between, batch, readings, sealed_chunks, sent_chunks
from shared.errors import Refusal
from shared.failures import FAILURES, failure_records, read_failures

PART_BYTES = 4 * 1024 * 1024  # of a run's stream in one answer (Part), before compression: below shared.exec_ssh.MAX_ANSWER
EQUITY_POINTS = 100_000  # of an equity path in one part: a minute each
EQUITY_AGAIN = 60  # the last points of an equity path a part sends again: a late funding settlement can change them
STREAM_SECONDS = 1.0
# Sealed runs (a chain's earlier ones) whose readings a controller keeps: later streams parse only what they send
SEALED_KEPT = 8  # #4910
HEARTBEAT_SECONDS = 15.0

def equity_tail(sent: list | None, readings: dict) -> dict:
    """The `readings` event of a stream that already sent the equity path `sent` (None: nothing yet): the points
    from the first that differs (`equity_from`), since the path only grows by a minute at a time; a funding
    settlement journalled after its minute's snapshot can still change the last ones."""
    path, start = readings["equity"], 0
    for before, now in zip(sent or (), path, strict=False):
        if before != now:
            break
        start += 1
    return readings | {"equity": path[start:], "equity_from": start}


def _changed(live: dict) -> tuple:
    return len(live["equity"]), live["last_bar_ns"], live["fills"], live["orders_submitted"], live["exceptions"], live.get("input_start_ns")


class Full(Exception):
    """A part holds as much of a run's stream as one answer carries; the next one goes on from its last cursor."""


class Unnamed(Exception):
    """A part outgrew one answer before any cursor the next one could go on from."""


class Part:
    """A run's stream answered a part at a time, for a page that reads the run over SSH, where nothing streams
    (ide/research_graph/exec_remote.py): the events the stream would send from the page's cursors on, up to PART_BYTES."""

    def __init__(self, equity: int):
        self.equity, self.events, self.size, self.named, self.more = equity, list[list](), 0, False, False

    def add(self, kind: str, value, at: Cursor | None) -> None:
        data = json.dumps(value, default=str)
        self.events.append([kind, str(at) if at else None, data])
        self.size += len(data)
        if at and self.size >= PART_BYTES:
            self.more = True
            raise Full
        self.named = self.named or at is not None
        if self.size >= 3 * PART_BYTES and not self.named:
            raise Unnamed

    def answer(self) -> dict:
        data = gzip.compress(json.dumps(self.events).encode(), 6, mtime=0)
        return {"events": base64.b64encode(data).decode(), "more": self.more}


class Stream(BaseHTTPRequestHandler):
    controller: Any  # paper.serve.Daemon
    part: Part | None = None  # in place of a stream (part_of)

    def send_event(self, kind: str, value, at: Cursor | None = None) -> None:
        if self.part is not None:
            self.part.add(kind, value, at)
            return
        named = f"id: {at}\n" if at else ""
        self.wfile.write(f"{named}event: {kind}\ndata: {json.dumps(value, default=str)}\n\n".encode())
        self.wfile.flush()

    def send_batch(self, at: Cursor | None, kept: list[dict], found: dict[str, list[list]]) -> None:
        """`lines` and, for the Account view, `closes`; the last of them names the cursor reached, once both are sent."""
        self.send_event("lines", kept, None if found else at)
        if found:
            self.send_event("closes", found, at)

    def send_parts(self, at: Cursor, chunks: Iterable[tuple[Cursor | None, list[dict]]], instrument: str | None) -> Cursor:
        """What the page lacks, a STREAM_SECONDS' read of `chunks` at a time (#4609), a read ending at the first part
        written after the page has gone (#4659), then `loaded`; the cursor reached, `at` with nothing after it. A part
        that ends before `at` names none: the page keeps it only once the rest is there."""
        kept, found, since = list[dict](), dict[str, list[list]](), time.monotonic()
        reached: Cursor | None = None
        for reached, chunk in chunks:
            more, closes = batch(chunk, instrument)
            kept += more
            for symbol, pairs in closes.items():
                found.setdefault(symbol, []).extend(pairs)
            if self.part is not None or time.monotonic() - since >= STREAM_SECONDS:
                self.send_batch(reached, kept, found)
                kept, found, since = [], {}, time.monotonic()
        self.send_batch(reached or at, kept, found)
        self.send_event("loaded", {})
        return reached or at

    def first(self, path: Path, paper_id: int, instrument: str | None, since: Cursor, at: Cursor) -> Cursor:
        """Send a running run's first batch: from the page's cursors when they are of this journal, else whole."""
        if at.stands(path):
            self.send_event("resumed", True)
        else:
            if at != START and not path.exists():
                raise FileNotFoundError(path)  # sealed and removed meanwhile: the page asks again
            since = at = START
        offsets = array("q")
        if instrument and since != at:
            with self.controller.reading:  # one reader at a time moves the journals' offsets
                journal = self.controller.journal(paper_id)
                if journal.offset < at.offset:
                    raise FileNotFoundError(path)  # sealed and removed meanwhile: the page asks again
                found = journal.bars_at.get(instrument, offsets)
                offsets = found[bisect_left(found, since.offset):bisect_left(found, at.offset)]
        earlier = ((None, bars) for bars in bars_between(path, since, at, instrument, offsets))
        return self.send_parts(at, chain(earlier, sent_chunks(path, at, instrument)), instrument)

    def sealed(self, row: dict, instrument: str | None, files: dict[str, bytes], seal: dict, since: Cursor,
               at: Cursor) -> None:
        """A sealed run's stream from its capture, decompressed and parsed a block at a time, never whole (#4614): what
        the page lacks (whole when its cursors are of another journal, which only reading up to them tells), its failures
        and readings, then the end."""
        key = (row["paper_id"], seal.get("stopped_ns"))
        known = self.controller.sealed_readings.get(key)
        for bars_from, start in ((since, at), (START, START)):
            journal = Journal()
            if start != START:
                self.send_event("resumed", True)
            try:
                self.send_parts(start, sealed_chunks(run_journal.sealed_blocks(files), bars_from, start, instrument,
                                                     None if known else journal), instrument)
                break
            except NotThePage:
                self.send_event("resumed", False)
        failures = failure_records(files.get(FAILURES))
        self.send_event("failures", failures)
        if not known:  # a few runs' readings are kept (#4910); a run sealed before #5332 has its E in rows no reader takes
            known = readings(row, journal, seal.get("stopped_ns")) | {
                "exceptions": sum(item["count"] for item in failures),
                "late_bars": seal.get("late_bars", journal.reading.closes.late)}
            self.controller.sealed_readings = dict([*list(self.controller.sealed_readings.items())[-(SEALED_KEPT - 1):], (key, known)])
        self.send_readings(None, known)
        if self.part is not None and self.part.more:
            raise Full  # the rest of the equity path comes before the end
        self.send_event("end", seal)

    def part_of(self, paper_id: int, instrument: str | None, since: Cursor, at: Cursor, equity: int) -> dict:
        """What stream() would send now from these cursors on, up to one answer (Part), its readings with the equity
        path's points from the `equity` the page holds; `more` when the rest does not wait for the run."""
        found = self.recorded(paper_id)
        self.part = Part(equity)
        try:
            try:
                self.events(*found, instrument, since, at)
            except Unnamed:  # the bars the page lacks before its cursor pass an answer: the run whole, in parts
                self.part = Part(0)
                self.send_event("resumed", False)
                self.events(*found, instrument, START, START)
        except Full:
            pass
        except FileNotFoundError:  # sealed and removed meanwhile: the page asks again
            self.part = Part(equity)
        answer, self.part = self.part.answer(), None
        return answer

    def stream(self, paper_id: int, instrument: str | None, since: Cursor, at: Cursor) -> None:
        """Server-sent events: `resumed` (when the journal is the one of the page's cursors: the stream sends the bars
        after `since` and the other lines after `at`; without it, or said to be false, the whole journal follows and
        the page drops what it holds), `lines` (that, in parts, then what is appended: every line but the bars of
        other contracts), `closes` (for a stream of no contract, the Account view's: every contract's bar closes
        (batch())), `loaded` (once the first `lines` and `closes`, in one part or several, are sent), `state`
        (state.json as it is replaced), `failures` (the strategy's runtime failure records as the runner rewrites
        them, or the sealed capture's), `readings` (readings(), as they change, with the equity path's new points
        only: equity_tail()) and `end` (the seal) once the run is sealed. An event's id is the cursor reached: the
        page names it in the URL of its next stream (a Last-Event-ID, which a proxy may drop, is not read)."""
        found = self.recorded(paper_id)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.events(*found, instrument, since, at)
        except OSError:
            pass  # the page went away
        except Refusal:
            # The ledger refused a read once the stream had begun: the stream ends rather than carry a
            # second response, and the page's reconnect hears why (its 409, above).
            pass
        finally:
            self.close_connection = True

    def recorded(self, paper_id: int) -> tuple[dict, dict | None, dict[str, bytes]]:
        """The run's declaration, its seal and, of a sealed one, the files a stream reads."""
        with db.connect(self.controller.profile, "reader") as conn:
            row = records.read_paper_run(conn, paper_id)
            sealed = records.seal_of(conn, paper_id)
        return row, sealed, self.controller.files(paper_id, "events/", FAILURES) if sealed else {}

    def send_readings(self, sent: list | None, current: dict) -> None:
        if self.part is not None:  # the page says how many points it holds, and the last of them are sent again
            start = max(0, min(self.part.equity, len(current["equity"])) - EQUITY_AGAIN)
            path = current["equity"][start:start + EQUITY_POINTS]
            self.part.more = start + len(path) < len(current["equity"])
            self.send_event("readings", current | {"equity": path, "equity_from": start})
        else:
            self.send_event("readings", equity_tail(sent, current))

    def events(self, row: dict, sealed: dict | None, files: dict[str, bytes], instrument: str | None,
               since: Cursor, at: Cursor) -> None:
        """What stream() describes, until the run is sealed; for a part (part_of), what there is now."""
        paper_id = row["paper_id"]
        if sealed is not None:
            self.sealed(row, instrument, files, sealed, since, at)
            return
        directory = runs.run_dir(self.controller.profile, row["paper_id"]) / "out"
        at = self.first(directory / "events.jsonl", paper_id, instrument, since, at)
        state_seen, failures_seen, beat, shown = 0.0, 0.0, time.monotonic(), None
        path = None  # the equity path the stream sent: each readings event carries only what follows it
        while True:
            lines: list[dict] = []
            for reached, chunk in sent_chunks(directory / "events.jsonl", at, instrument):
                at, lines = reached, lines + chunk
            kept, found = batch(lines, instrument)
            if kept or found:
                self.send_batch(at, kept, found)
                beat = time.monotonic()
            try:
                modified = (directory / "state.json").stat().st_mtime
                if modified != state_seen:
                    state_seen = modified
                    self.send_event("state", json.loads((directory / "state.json").read_text()))
            except (FileNotFoundError, ValueError):
                pass
            try:
                modified = (directory / FAILURES).stat().st_mtime
                if modified != failures_seen:
                    failures_seen = modified
                    self.send_event("failures", read_failures(directory / FAILURES))
            except FileNotFoundError:
                pass
            if self.part is None and time.monotonic() - beat > HEARTBEAT_SECONDS:  # a part is JSON: it has no line to keep open
                self.wfile.write(b": heartbeat\n\n")
                self.wfile.flush()
                beat = time.monotonic()
            listed = next((run for run in self.controller.runs()["runs"] if run["paper_id"] == paper_id), None)
            if listed is not None and listed["state"] == "sealed":
                # The run's directory may be gone before its last lines were read: they, its failures
                # and readings come from the capture, then the end.
                self.sealed(row, instrument, self.controller.files(paper_id, "events/", FAILURES), listed["seal"], at, at)
                return
            current = (listed or {}).get("readings")
            if current is not None and _changed(current) != shown:  # a new minute, bar or fill
                shown = _changed(current)
                self.send_readings(path, current)
                path = current["equity"]
            if self.part is not None:
                return
            time.sleep(STREAM_SECONDS)
