"""The Live evidence pack: the market data a run received (engine.realtime.MarketRows, the rows Paper journals) and the
native record of what it did, as a replay seals it, for comparing the run with a replay of its source
(docs/plans/live-evidence-pack-20261110.zh.md). It stays in the run's private directory, never the ledger.

Recording never changes the run: a failed write is journaled once per part and the run goes on.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time
from collections.abc import Callable

from engine.realtime import MarketRows

EVIDENCE = "evidence"
MARKET = "market.jsonl"


class Evidence:
    """Appends market rows to ``evidence/market.jsonl``; writes the native reports when the node stops."""

    def __init__(self, output: Path, report_failure: Callable[[str, str], object]):
        self.root = output / EVIDENCE
        self._report_failure = report_failure
        self.failed: set[str] = set()
        self._lock = threading.Lock()
        self._waiting: list[str] = []  # rows not written yet
        self._close = 0  # the latest bar's
        self._rows = MarketRows(self._append)

    def _fail(self, part: str, exc: BaseException) -> None:
        if part not in self.failed:
            self.failed.add(part)
            self._report_failure(part, type(exc).__name__)

    def _append(self, kind: str, **fields) -> None:
        line = json.dumps({"wall_ns": time.time_ns(), "kind": kind, **fields}, sort_keys=True, default=str)
        with self._lock:
            self._waiting.append(line + "\n")
        if kind == "bar" and fields["ts_event"] != self._close:
            self._close = max(self._close, fields["ts_event"])
            self.flush()

    def flush(self) -> None:
        """Append the rows since the last call in one write: once a second (engine.live_lifecycle), before each line of
        the run's own journal, so that nothing a bar caused is on the disk without it, and at the end. Row by row they
        held the node's thread, and so the orders, on a slow disk (#6874). A close's first bar does not wait (_append): it
        ends the window a killed run is compared in (live.compare.window), and one minute less would take a difference of
        the minute before for the window's end. Nor does a bar of an earlier close: lost, it would be one that never came."""
        try:
            with self._lock:
                rows, self._waiting = self._waiting, []
                if rows:
                    self.root.mkdir(mode=0o700, exist_ok=True)
                    with (self.root / MARKET).open("ab+") as stream:
                        # A killed process may have left a row cut short: the next one is not joined to it.
                        if stream.seek(0, os.SEEK_END) and (stream.seek(-1, os.SEEK_END), stream.read(1))[1] != b"\n":
                            stream.write(b"\n")
                        stream.write("".join(rows).encode())
        except OSError as exc:
            self._fail("market", exc)

    def market(self, name: str, *args) -> None:
        """One call of engine.realtime.MarketRows (`name`: bar, warmup, fed, unsubscribed,
        kline_events): its rows, in the format Paper journals them, go to ``market.jsonl``."""
        try:
            getattr(self._rows, name)(*args)
        except Exception as exc:
            self._fail("market", exc)

    def reports(self, cache, venue) -> None:
        """Every order, fill, position and account state in the native cache as a replay writes them, into
        ``reports-<observed_ns>/``. A reconciliation resumes the run's cache, so its reports hold the whole run; the
        account states only the last day once the node ran an hour (the native purge, engine.live_node)."""
        try:
            from engine.realtime import write_cache_reports
            name = f"reports-{time.time_ns()}"
            partial = self.root / f".{name}.partial"
            partial.mkdir(mode=0o700, parents=True)
            write_cache_reports(partial, cache, venue)
            os.replace(partial, self.root / name)
        except Exception as exc:
            self._fail("reports", exc)
