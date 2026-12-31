"""The Paper runner's journal and the state its run shares across its modules: the recovery session
(engine.paper_session), the Binance kline side connection, the market rows and the stop request. engine.paper sets
JOURNAL, SESSION and KLINES when a run starts; the source (engine.paper_source) and the recorder
(engine.paper_recorder) read them here."""

from __future__ import annotations

import functools
import json
import os
import threading
import time
from pathlib import Path
from typing import cast

from engine.kline_events import KlineEvents
from engine.paper_session import Session
from engine.realtime import MarketRows
from engine.config import MINUTE_NS, atomic


class Journal:
    """events.jsonl (appended) and state.json (replaced whole).

    A line is written as it comes, but a market row waits for the next line, the recorder's timer (once a second), the
    recovery point or the end, and goes in one write with the others: a pool's 513 bars were 513 writes on the node's
    thread, seconds on a slow shared folder (Docker Desktop), and each later bar and its orders waited for them (#6874).
    The order of the lines is that of the calls, so nothing a bar caused is on the disk without it, and the timer writes
    before it sends an entry. A killed runner loses the market rows since the last of these writes. The first row of a
    wall-clock minute does not wait: the last line's minute ends the window a killed run is compared in, and one minute
    less would take a difference of the minute before for the window's end. Nor does a bar over a minute late: lost, it
    would be one that never came.

    The first write the disk refuses (a full disk: Errno 28) latches `failure` and stops the run
    (``on_failure``, finding 20261114-43): a journal with a gap is not a record, so nothing is written after it, and
    nothing raises into a callback, so the source still receives the event the write belonged to."""

    def __init__(self, output: Path, on_failure=None):
        output.mkdir(parents=True, exist_ok=True)
        self.output = output
        self._stream = (output / "events.jsonl").open("a", encoding="utf-8", buffering=1)
        self._lock = threading.Lock()
        self._rows: list[str] = []  # not written yet
        self._minute = 0  # of the last row
        self._on_failure = on_failure
        self.failure: str | None = None

    def fail(self, exc: OSError) -> None:
        """Another file's refused write: the rows that wait came before it."""
        self.flush()
        self._fail(exc)

    def _fail(self, exc: OSError) -> None:
        """Latch the first failed write; the runner log (stdout) is the record a full disk leaves."""
        if self.failure is None:
            self.failure = f"{type(exc).__name__}: {exc}"
            print(f"Paper journal write failed, the run stops: {self.failure}", flush=True)
            if self._on_failure is not None:
                self._on_failure()

    def market(self, kind: str, **fields) -> None:
        now = time.time_ns()
        line = json.dumps({"wall_ns": now, "kind": kind, **fields}, default=str, sort_keys=True)
        with self._lock:
            self._rows.append(line + "\n")
            before, self._minute = self._minute, now // MINUTE_NS
            if self._minute != before or kind == "bar" and fields["ts_event"] // MINUTE_NS < self._minute - 1:
                self._flush()

    def write(self, kind: str, **fields) -> None:
        self.market(kind, **fields)
        self.flush()

    def flush(self) -> None:
        with self._lock:
            self._flush()

    def _flush(self) -> None:
        rows, self._rows = self._rows, []
        if not rows or self.failure is not None:
            return
        try:
            self._stream.write("".join(rows))
        except OSError as exc:
            self._fail(exc)

    def state(self, value: dict) -> None:
        if self.failure is not None:
            return
        try:
            atomic(self.output / "state.json", json.dumps(value, default=str, sort_keys=True).encode())
        except OSError as exc:
            self.fail(exc)

    def close(self) -> None:
        self.flush()
        try:
            self._stream.close()
        except OSError as exc:  # its buffer held a line the disk refused
            self.fail(exc)

    def sync(self) -> None:
        with self._lock:
            self._flush()
            if self.failure is not None:
                raise OSError(f"the journal failed: {self.failure}")
            try:
                self._stream.flush()
                os.fsync(self._stream.fileno())
            except OSError as exc:
                self._fail(exc)
                raise


JOURNAL: Journal | None = None
SESSION: Session = cast(Session, None)  # the run's recovery binding, set by engine.paper before its node is built
KLINES: KlineEvents | None = None


def record_kline_events() -> None:
    """Journal the side connection's state changes and the closed klines' event times read since the last call
    (engine.kline_events), on the node's thread."""
    if KLINES is not None:
        MARKET.kline_events(KLINES)


def disk(action) -> None:
    """One of the run's own disk operations: a refusal by the disk is the journal's failure (the run stops and still
    reaches its summary and its dispose), not an exception out of a callback, the watcher or the end."""
    try:
        action()
    except OSError as exc:
        if JOURNAL is None:
            raise
        JOURNAL.fail(exc)


def mutation(callback):
    """Guard the entire runner callback, including cadence and deferred admission."""
    @functools.wraps(callback)
    def call(*args, **kwargs):
        with SESSION.callback():
            return callback(*args, **kwargs)
    return call


def pausing() -> bool:
    """Whether the stop leaves the working orders as they are: the pause (SIGTERM, SIGINT) of a recovery-capable
    source, or of any other source that held a position when the stop was requested (`Session.holding`: it is then
    held, engine.paper_session), or any stop but STOP and the duration of a recovery that did not start its sources (a
    refused one), whose working orders are the restored ones: cancelling them would record cancels the interrupted
    market never made (docs/plans/paper-recovery-open-orders-20261117.zh.md). Such a recovery publishes no checkpoint
    (it is not ready) and its stop reason is not a pause, so the daemon seals it."""
    if not STOP_REASON:
        return False
    if SESSION.saved and not SESSION.ready and STOP_REASON[0] not in ("STOP_FILE", "DURATION"):
        return True
    return (SESSION.supported or SESSION.holding) and STOP_REASON[0] in ("SIGTERM", "SIGINT")


def journal(kind: str, **fields) -> None:
    if JOURNAL is not None:
        JOURNAL.write(kind, **fields)


def market(kind: str, **fields) -> None:
    if JOURNAL is not None:
        JOURNAL.market(kind, **fields)


def flush() -> None:
    if JOURNAL is not None:
        JOURNAL.flush()


MARKET = MarketRows(market)  # the market rows `paper compare` reads, in Live's evidence format (engine.realtime)


STOP = threading.Event()
STOP_REASON: list[str] = []


def request_stop(reason: str) -> None:
    if not STOP.is_set():
        STOP_REASON.append(reason)
        STOP.set()
