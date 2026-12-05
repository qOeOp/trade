"""A running Paper run's journal as the paper daemon follows it (paper.serve): read as it grows, kept as small as
the readings a seal computes need, and those readings derived again only once it gains a line they read."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from engine.kline_events import LATE_NS
from ledger import run_journal
from paper.compare import Fell

# How much of a journal is parsed at once: a reader that keeps only part of each chunk (Journal) holds at most one
# chunk's lines, however long the run has journalled (#4445: a ~200-contract pool's journal parsed whole passed the
# controller's memory limit at every start).
CHUNK_BYTES = 4 * 2**20


def read_chunks(path: Path, offset: int) -> Iterator[tuple[int, list[dict], int]]:
    """The complete journal lines appended after `offset`, about CHUNK_BYTES of them at a time: each chunk's new
    offset, its lines and its unreadable count. A line still being written is read next time."""
    try:
        stream = path.open("rb")
    except FileNotFoundError:
        return
    with stream:
        stream.seek(offset)
        carried = b""
        while data := stream.read(CHUNK_BYTES):
            data = carried + data
            end = data.rfind(b"\n") + 1
            carried = data[end:]
            if end:
                offset += end
                lines, unreadable = run_journal.journal_lines(data[:end])
                yield offset, lines, unreadable


def read_lines(path: Path, offset: int) -> tuple[int, list[dict], int]:
    """The complete journal lines appended after `offset`, all at once: the new offset, the lines, the unreadable
    count. A line still being written is read next time."""
    chunks = list(read_chunks(path, offset))
    return (chunks[-1][0] if chunks else offset, [line for _, lines, _ in chunks for line in lines],
            sum(unreadable for _, _, unreadable in chunks))


UNREAD = "metrics"  # a journal line kind no reading derives from: Journal does not keep it
# How far behind the newest close a bar or kline event still waits for the other: Binance sends a close's kline once,
# as it closes, and the runner journals bars as they arrive, so a pair this far apart never completes.
UNMATCHED_NS = 3600 * 10**9


@dataclass
class Journal:
    """A run's journal read so far: its lines except bars (kept as a count, and a contract's last bar before each of
    its position events: what places a funding settlement among them, run_journal.held_at), kline events (matched to
    their bar: the late bars, engine.kline_events) and metrics (UNREAD); and what was derived from those lines
    (derived())."""
    offset: int = 0
    lines: list[dict] = field(default_factory=list)
    bars: int = 0
    last_bar_ns: int | None = None
    unreadable: int = 0
    late_bars: int = 0
    closes: dict[str, tuple[int, int]] = field(default_factory=dict)  # contract -> (distinct closes, the latest)
    last_wall_ns: int | None = None  # of the journal's last line, bars included: the stop a seal would take
    # (contract, close) of a bar or kline event still waiting for the other: the bar's ts_init, the event's event_ns
    receipts: dict[tuple[str, int], int] = field(default_factory=dict)
    sent: dict[tuple[str, int], int] = field(default_factory=dict)
    newest_close: int = 0
    # contract -> its last bar since its last position event, kept in `lines` only once another one follows
    last_bars: dict[str, dict] = field(default_factory=dict)
    # the held resumes (paper.compare.Fell), read from every line, bars included
    fell: Fell = field(default_factory=Fell)
    # name -> what derived() computed from `lines` when it held `derived_from` of them
    known: dict[str, object] = field(default_factory=dict)
    derived_from: int = 0

    def read(self, path: Path) -> None:
        for offset, lines, unreadable in read_chunks(path, self.offset):
            self.offset = offset
            self.unreadable += unreadable
            self.add(lines)

    def add(self, lines: list[dict]) -> None:
        """Take in journal lines read after those already taken: the one way a running and a sealed run's lines
        are read."""
        for line in lines:
            self.last_wall_ns = line.get("wall_ns", self.last_wall_ns)
            held = len(self.fell.held)
            self.fell.see(line)
            if len(self.fell.held) != held:  # a bar adds no line: what was derived is computed again
                self.derived_from = -1
            if line["kind"] == "bar":
                self.bars += 1
                self.last_bar_ns = max(self.last_bar_ns or 0, line.get("ts_event") or 0)
                count, latest = self.closes.get(str(line.get("instrument_id")), (0, 0))
                if (line.get("ts_event") or 0) > latest:  # a contract's bars arrive in order: a repeat is no new close
                    self.closes[str(line.get("instrument_id"))] = (count + 1, line["ts_event"])
                if isinstance(line.get("ts_init"), int):
                    self._bar((str(line.get("instrument_id")), line.get("ts_event") or 0), line["ts_init"])
                self.last_bars[str(line.get("instrument_id"))] = line
            elif line["kind"] == "position":
                if (bar := self.last_bars.pop(str(line.get("instrument_id")), None)) is not None:
                    self.lines.append(bar)
                self.lines.append(line)
            elif line["kind"] == "kline_event":
                if isinstance(line.get("event_ns"), int):
                    self._sent((str(line.get("instrument_id")), line.get("ts_event") or 0), line["event_ns"])
            elif line["kind"] != UNREAD:
                self.lines.append(line)
        self._forget(self.receipts)
        self._forget(self.sent)

    def derived(self, name: str, compute):
        """compute(lines), computed again only once lines were added since."""
        if self.derived_from != len(self.lines):
            self.known, self.derived_from = {}, len(self.lines)
        if name not in self.known:
            self.known[name] = compute(self.lines)
        return self.known[name]

    def _bar(self, key: tuple[str, int], receipt: int) -> None:
        self.newest_close = max(self.newest_close, key[1])
        if key in self.sent:
            self.late_bars += receipt - self.sent.pop(key) > LATE_NS
        else:
            self.receipts[key] = receipt

    def _sent(self, key: tuple[str, int], sent: int) -> None:
        self.newest_close = max(self.newest_close, key[1])
        if key in self.receipts:
            self.late_bars += self.receipts.pop(key) - sent > LATE_NS
        else:
            self.sent.setdefault(key, sent)  # the first event of a close stands

    def _forget(self, waiting: dict[tuple[str, int], int]) -> None:
        """Drop the entries UNMATCHED_NS behind the newest close, oldest inserted first."""
        while waiting and (key := next(iter(waiting)))[1] < self.newest_close - UNMATCHED_NS:
            del waiting[key]


def readings(row: dict, journal: Journal) -> dict:
    """The readings a seal would compute from the journal so far, with the equity path behind them."""
    return journal.derived("readings", lambda lines: _readings(row, lines, journal.unreadable)) | {
        "bars": journal.bars, "last_bar_ns": journal.last_bar_ns, "late_bars": journal.late_bars,
        "missing_bars": missing_bars(journal)}


def missing_bars(journal: Journal) -> int:
    """run_journal.missing_bars from the bars kept as counts (the lines hold few of them), to the journal's last line:
    a bar is journalled after its close, so at most a contract's latest close is not yet due."""
    contracts, due, last = run_journal.due_bars(journal.lines, journal.last_wall_ns)
    taken = {iid: min(due, count - (latest > last)) for iid, (count, latest) in journal.closes.items()}
    return sum(due - taken.get(iid, 0) for iid in contracts)


def _readings(row: dict, lines: list[dict], unreadable: int) -> dict:
    path, funding = run_journal.equity_path(lines)
    found = run_journal.readings(row, lines, unreadable, None, None, None, path_and_funding=(path, funding))
    return {key: found[key] for key in ("total_return", "max_drawdown", "final_equity_usdt", "funding_usdt",
                                        "fills", "orders_submitted", "positions_closed",
                                        "protection_gaps", "started_ns")} | {
        "input_start_ns": next((line.get("until_ns") for line in lines if line["kind"] == "waiting"), None),
        "starting_balance_usdt": found["starting_balance_usdt"],
        "equity": [[minute, float(equity)] for minute, equity in path]}
