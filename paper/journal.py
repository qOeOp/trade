"""A running Paper run's journal as the paper daemon follows it (paper.serve): read as it grows, kept as small as
the readings a seal computes need, and those readings derived again only once it gains a line they read."""

from __future__ import annotations

from array import array
from collections.abc import Iterable, Iterator, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
import json
from pathlib import Path
import re

from engine.kline_events import KIND as KLINE_EVENTS, LATE_NS, sent_times
from crosscheck import run_journal
from paper.compare import Fell

# How much of a journal is parsed at once: a reader that keeps only part of each chunk (Journal) holds at most one
# chunk's lines, however long the run has journalled (#4445: a ~200-contract pool's journal parsed whole passed the
# controller's memory limit at every start).
CHUNK_BYTES = 4 * 2**20
BARS_AT_ONCE = 1000  # a contract's bar lines read by their offsets at a time
TAIL_BYTES = 2**18  # read back from a cursor for the line before it


def blocks(path: Path, offset: int, end: int | None = None) -> Iterator[tuple[int, bytes]]:
    """The complete journal lines after `offset` (to `end`, where a line ends), about CHUNK_BYTES of them at a time,
    unparsed: each block's new offset and its bytes. A line still being written is read next time."""
    try:
        stream = path.open("rb")
    except FileNotFoundError:
        if end:
            raise  # its lines to there were asked for
        return
    with stream:
        stream.seek(offset)

        def read(size: int) -> bytes:
            return stream.read(size if end is None else max(0, min(size, end - stream.tell())))
        for data in run_journal.line_blocks(read, CHUNK_BYTES, cut=False):  # a cut last line: read next time
            offset += len(data)
            yield offset, data


NOT_LISTED = ("bar", KLINE_EVENTS)  # kept as counts (a bar) or matched to their bar (engine.kline_events), not listed


@dataclass(frozen=True)
class Cursor:
    """A point after a whole line of a run's journal, which is only appended to: the page holds what is before it and is
    sent what follows. `offset` is its bytes in the running run's file, `count` the journal lines before it (a sealed
    capture has the same lines in other files), `wall_ns` when the last of them was written: what tells the page's
    journal from another."""
    offset: int = 0
    count: int = 0
    wall_ns: int = 0

    def __str__(self) -> str:
        return f"{self.offset}-{self.count}-{self.wall_ns}"

    @classmethod
    def read(cls, text: str) -> Cursor:
        """The cursor a page names; START for anything else (another release's page), which is sent the journal whole."""
        return cls(*map(int, text.split("-"))) if re.fullmatch(r"[0-9]{1,18}-[0-9]{1,18}-[0-9]{1,19}", text) else START

    def after(self, offset: int, count: int, data: bytes) -> Cursor:
        """The cursor once `data`, which holds `count` journal lines and ends at `offset`, is read as well."""
        return Cursor(offset, self.count + count, last_wall(data) or self.wall_ns)

    def stands(self, path: Path) -> bool:
        """Whether the running journal at `path` holds this cursor's line where it says."""
        with suppress(FileNotFoundError), path.open("rb") as stream:
            if 0 < self.offset <= stream.seek(0, 2):
                start = stream.seek(max(0, self.offset - TAIL_BYTES))
                return last_wall(stream.read(self.offset - start)) == self.wall_ns
        return False


START = Cursor()


def last_wall(data: bytes) -> int | None:
    """When the last readable journal line in `data` was written."""
    end = len(data)
    while end:
        start = data.rfind(b"\n", 0, end - 1) + 1
        if lines := run_journal.journal_lines(data[start:end])[0]:
            return lines[0]["wall_ns"]
        end = start
    return None


class NotThePage(Exception):
    """A sealed journal does not hold the page's cursors."""


def _bars(lines: Iterable[dict], instrument: str | None) -> list[dict]:
    return [line for line in lines if line["kind"] == "bar" and instrument in (None, line.get("instrument_id"))]


def bars_between(path: Path, since: Cursor, at: Cursor, instrument: str | None, offsets: Sequence[int]) -> Iterator[list[dict]]:
    """The bars of `instrument` between the cursors of the running journal at `path`, by the `offsets` of their lines
    (Journal.bars_at), not the rest of the journal they are spread across (#4662); None: every contract's, read through."""
    if instrument is None:
        for _, data in blocks(path, since.offset, at.offset):
            yield _bars(sent_lines(data, None)[0], None)
    elif offsets:
        with path.open("rb") as stream:
            def line(offset: int) -> bytes:
                stream.seek(offset)
                return stream.readline()
            for first in range(0, len(offsets), BARS_AT_ONCE):
                raw = b"".join(map(line, offsets[first:first + BARS_AT_ONCE]))
                yield _bars(run_journal.journal_lines(raw)[0], instrument)


def _wanted(line: dict, instrument: str | None) -> bool:
    return line["kind"] == "bar" and line.get("instrument_id") == instrument or line["kind"] not in NOT_LISTED


def batch(lines: Iterable[dict], instrument: str | None) -> tuple[list[dict], dict[str, list[list]]]:
    """In one pass over `lines`: those a stream of `instrument` sends (every line but other contracts' bars) and, for a
    stream of no contract, every contract's bar closes by symbol, [bar time (ns), close] pairs in journal order."""
    kept: list[dict] = []
    closes: dict[str, list[list]] = {}
    for line in lines:
        if _wanted(line, instrument):
            kept.append(line)
        if instrument is None and line["kind"] == "bar" and line.get("instrument_id") and line.get("close") is not None:
            closes.setdefault(str(line["instrument_id"]).split("-")[0], []).append([line.get("ts_event") or 0, float(line["close"])])
    return kept, closes


# A stream's journal lines are tested on their bytes before any is parsed (sent_chunks): of a ~200-contract pool's
# journal almost every line is a bar, most of which a stream never sends. engine.paper writes a line as
# json.dumps (default separators): in a line with one "{" (no nested object), `"kind": "bar"` is its own kind, and a
# quote inside a string is escaped, so no string holds that text.
KLINE_KIND, BAR_KIND = b'"kind": "%s"' % KLINE_EVENTS.encode(), b'"kind": "bar"'
WALL_NS = re.compile(rb'"wall_ns": \d+[,}]')
BAR_CLOSE = re.compile(rb'"close": "([^"\\]+)"')
BAR_TIME = re.compile(rb'"ts_event": (\d+)[,}]')
BAR_CONTRACT = re.compile(rb'"instrument_id": "([^"\\]+)"')


def sent_chunks(path: Path, at: Cursor, instrument: str | None) -> Iterator[tuple[Cursor, list[dict]]]:
    """blocks() after the cursor `at` as sent_lines() parses them: the cursor reached and the lines, in journal order."""
    for reached, data in blocks(path, at.offset):
        lines, count = sent_lines(data, instrument)
        at = at.after(reached, count, data)
        yield at, lines


def sealed_chunks(blocks: Iterable[bytes], since: Cursor, at: Cursor, instrument: str | None,
                  journal: Journal | None) -> Iterator[tuple[Cursor | None, list[dict]]]:
    """A sealed capture's `blocks` (run_journal.sealed_blocks) as its stream sends them: the bars of `instrument` between
    the page's cursors, with no cursor, then the lines after `at`, with the cursor reached. A block is parsed whole and
    added to `journal` when the stream derives the run's readings, else only as far as it is sent (sent_lines).
    NotThePage, before any line after `at`, when the line at either cursor was written at another time."""
    reached = START
    for data in blocks:
        if journal is None:
            lines, count = sent_lines(data, instrument)
        else:
            lines = run_journal.journal_lines(data)[0]
            count = len(lines)
            journal.add(lines)
        before, reached = reached.count, reached.after(0, count, data)
        inside = [cursor for cursor in (since, at) if before < cursor.count <= reached.count]
        if inside:  # which lines are before a cursor is counted in all of them
            lines = run_journal.journal_lines(data)[0]
            # one damaged line, which sent_lines counts unparsed, can leave fewer
            if any(cursor.count - before > len(lines) or lines[cursor.count - before - 1]["wall_ns"] != cursor.wall_ns
                   for cursor in inside):
                raise NotThePage
        held, listed = max(0, since.count - before), max(0, at.count - before)
        if listed:
            yield None, _bars(lines[held:listed], instrument)
        if reached.count >= at.count:
            yield reached, lines[listed:]
    if reached.count < at.count:
        raise NotThePage


def sent_lines(data: bytes, instrument: str | None) -> tuple[list[dict], int]:
    """A block of whole journal lines parsed, less what batch() of `instrument` drops anyway, dropped before it is parsed
    (#4609): kline events and other contracts' bars, and for no contract each bar as the contract, time and close batch()
    takes of it. Its lines (in journal order) and how many journal lines it read, those dropped included."""
    wanted = None if instrument is None else b'"instrument_id": ' + json.dumps(instrument).encode()
    lines: list[dict] = []
    count = 0
    for raw in data.splitlines():
        kline = KLINE_KIND in raw
        if (kline or BAR_KIND in raw) and raw.count(b"{") == 1 and raw.startswith(b"{") \
                and raw.rstrip().endswith(b"}") and WALL_NS.search(raw):
            if kline or wanted is not None and wanted not in raw:
                count += 1
                continue
            if wanted is None and (close := BAR_CLOSE.search(raw)) and (at := BAR_TIME.search(raw)) \
                    and (contract := BAR_CONTRACT.search(raw)):
                count += 1
                lines.append({"kind": "bar", "instrument_id": contract[1].decode(), "ts_event": int(at[1]),
                              "close": close[1].decode()})
                continue
        parsed, _ = run_journal.journal_lines(raw)
        count += len(parsed)
        lines += parsed
    return lines, count


UNREAD = "metrics"  # a journal line kind no reading derives from: Journal does not keep it
# How far behind the newest close a bar or kline event still waits for the other: Binance sends a close's kline once,
# as it closes, and the runner journals bars as they arrive, so a pair this far apart never completes.
UNMATCHED_NS = 3600 * 10**9


@dataclass
class Journal:
    """A run's journal read so far: its lines except bars (kept as a count, and a contract's last bar before each of
    its position events: what places a funding settlement among them, run_journal.Positions), kline events (matched to
    their bar: the late bars, engine.kline_events) and metrics (UNREAD); and what was derived from those lines
    (derived())."""
    offset: int = 0
    lines: list[dict] = field(default_factory=list)
    bars: int = 0
    last_bar_ns: int | None = None
    unreadable: int = 0
    metrics: bool = False  # whether it journalled a metrics row or unsubscription: it streams metrics (paper.parity)
    late_bars: int = 0
    closes: dict[str, tuple[int, int]] = field(default_factory=dict)  # contract -> (distinct closes, the latest)
    last_wall_ns: int | None = None  # of the journal's last line, bars included: the stop a seal would take
    # bars the Recorder took (a bar line's wall_ns; the strategy decides on it then or later) more than LATE_NS after
    # the client received them (ts_init): decided on late though they came on time. Derived, not in the seal (#4214).
    handled_late_bars: int = 0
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
    # contract -> the offsets of its bar lines: a stream of the contract reads its bars by them (bars_between, #4662), 8
    # bytes a bar (6 MB for a 209-contract pool's 775k bars, where the bars' lines are 300 MB of the journal)
    bars_at: dict[str, array] = field(default_factory=dict)

    def read(self, path: Path) -> None:
        for offset, data in blocks(path, self.offset):
            at = data.find(BAR_KIND)
            while at >= 0:  # a bar line's start and its contract, found without splitting the block's lines
                start, end = data.rfind(b"\n", 0, at) + 1, data.find(b"\n", at)
                if contract := BAR_CONTRACT.search(data, start, end):
                    self.bars_at.setdefault(contract[1].decode(), array("q")).append(self.offset + start)
                at = data.find(BAR_KIND, end)
            lines, unreadable = run_journal.journal_lines(data)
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
                    self.handled_late_bars += isinstance(wall := line.get("wall_ns"), int) and wall - line["ts_init"] > LATE_NS
                self.last_bars[str(line.get("instrument_id"))] = line
            elif line["kind"] == "position":
                if (bar := self.last_bars.pop(str(line.get("instrument_id")), None)) is not None:
                    self.lines.append(bar)
                self.lines.append(line)
            elif line["kind"] == KLINE_EVENTS:
                for iid, close, sent in sent_times(line):
                    self._sent((iid, close), sent)
            elif line["kind"] == UNREAD:
                self.metrics = True
            else:
                self.metrics |= line["kind"] == "metrics_unsubscribed"  # as crosscheck's run record counts it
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
        "bars": journal.bars, "last_bar_ns": journal.last_bar_ns, "late_bars": journal.late_bars, "metrics": journal.metrics,
        "handled_late_bars": journal.handled_late_bars, "missing_bars": missing_bars(journal)}


def missing_bars(journal: Journal) -> int:
    """run_journal.missing_bars from the bars kept as counts (the lines hold few of them), to the journal's last line:
    a bar is journalled after its close, so at most a contract's latest close is not yet due."""
    contracts, due, last = run_journal.due_bars(journal.lines, journal.last_wall_ns)
    taken = {iid: min(due, count - (latest > last)) for iid, (count, latest) in journal.closes.items()}
    return sum(due - taken.get(iid, 0) for iid in contracts)


def _readings(row: dict, lines: list[dict], unreadable: int) -> dict:
    read = run_journal.Reading.of(lines)  # one pass over the lines, for both (#4786)
    path, funding = run_journal.equity_path(read)
    found = run_journal.readings(row, read, unreadable, None, None, None, path_and_funding=(path, funding),
                                 bars_counted=True)
    return {key: found[key] for key in ("total_return", "max_drawdown", "final_equity_usdt", "funding_usdt",
                                        "fills", "orders_submitted", "positions_closed",
                                        "protection_gaps", "started_ns")} | {
        "input_start_ns": next((line.get("until_ns") for line in lines if line["kind"] == "waiting"), None),
        "starting_balance_usdt": found["starting_balance_usdt"],
        "equity": [[minute, float(equity)] for minute, equity in path]}
