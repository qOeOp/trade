"""A running Paper run's journal as the paper daemon follows it (paper.serve): read as it grows, kept as small as
the readings a seal computes need, and those readings derived again only once it gains a line they read."""

from __future__ import annotations

from array import array
from collections.abc import Iterable, Iterator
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


def blocks(path: Path, offset: int) -> Iterator[tuple[int, bytes]]:
    """The complete journal lines appended after `offset`, about CHUNK_BYTES of them at a time, unparsed: each block's
    new offset and its bytes. A line still being written is read next time."""
    try:
        stream = path.open("rb")
    except FileNotFoundError:
        return
    with stream:
        stream.seek(offset)
        for data in run_journal.line_blocks(stream.read, CHUNK_BYTES, cut=False):  # a cut last line: read next time
            offset += len(data)
            yield offset, data


NOT_LISTED = ("bar", KLINE_EVENTS)  # kept as counts (a bar) or matched to their bar (engine.kline_events), not listed
PRECISION = 1 << 10  # ns: what a page's timestamp may be off by (a double holds one to 256 ns), with room


@dataclass(frozen=True)
class Resume:
    """What the page already holds of a run's journal: its first `lines` lines but bars, the last of them
    written at `last` (wall ns), and the bars (with no contract, every contract's closes) up to `bars`
    (ns); both times only to a double's precision, as the page reads JSON numbers."""
    lines: int
    last: int
    bars: int


class NotThePage(Exception):
    """A resumed stream's page holds another journal than this one (it holds more lines, or its last was written at
    another time)."""


def resumed(chunks: Iterable[list[dict]], resume: Resume, listed: int = 0) -> Iterator[list[dict]]:
    """Each of `chunks` less what `resume` says the page holds: the lines but bars after its first `resume.lines`, and
    the bars after `resume.bars`, in journal order, one list per chunk (an empty one included). `chunks` are the
    journal from a point before which `listed` lines but bars and no bar after `resume.bars` were written (its start,
    or a mark of Journal: resume_point()). NotThePage, at any point of it, when the page's journal is not this one:
    holds() checks that ahead where a mark lets it (a running run's journal)."""
    for chunk in chunks:
        kept: list[dict] = []
        for line in chunk:
            if line["kind"] == "bar":
                if int(line.get("ts_event") or 0) > resume.bars + PRECISION:
                    kept.append(line)
            elif listed >= resume.lines:
                kept.append(line)
            elif line["kind"] not in NOT_LISTED:
                listed += 1
                if listed == resume.lines and abs(int(line.get("wall_ns") or 0) - resume.last) > PRECISION:
                    raise NotThePage
        yield kept
    if listed < resume.lines:
        raise NotThePage


def holds(lines: Iterable[dict], resume: Resume, listed: int = 0) -> bool:
    """Whether the page's journal is this one: its line `resume.lines` but bars is here, written at `resume.last`.
    `lines` are the journal from a point before which `listed` lines but bars were written; it is read only up to
    that line, so a check from a point just before it reads a chunk or so, however long the journal (#4659)."""
    if not resume.lines:
        return True
    for line in lines:
        if line["kind"] not in NOT_LISTED:
            listed += 1
            if listed == resume.lines:
                return abs(int(line.get("wall_ns") or 0) - resume.last) <= PRECISION
    return False


def resume_point(path: Path, marks: list[tuple[int, int, int, int]], resume: Resume,
                 bars_at: Iterable[int] | None = None) -> tuple[int, int, int, list[int]] | None:
    """Where a resumed stream of the running journal at `path` starts reading, by its Journal's `marks`, as (offset,
    lines, listed lines, bar offsets before it to read first); None when the page's journal is not this one. That is
    checked first, from the last mark before the page's last line (holds()), so the stream sends its first batch in
    parts from the start (#4659). The bars start at the last mark with no bar after the page's bars before it; a stream
    of one contract (`bars_at`, its Journal.bars_at) reads those before the page's last mark by their offsets and the
    rest from there (#4662), else it reads from that mark."""
    lines = next(((offset, count, listed) for offset, count, listed, _ in reversed(marks) if listed < resume.lines),
                 (0, 0, 0))
    # "" names no contract: every bar and kline event is dropped unparsed
    if not holds((line for _, chunk, _ in sent_chunks(path, lines[0], "") for line in chunk), resume, lines[2]):
        return None
    bars = next(((offset, count, listed) for offset, count, listed, newest in reversed(marks)
                 if listed < resume.lines and newest <= resume.bars + PRECISION), (0, 0, 0))
    if bars_at is None:
        return (*bars, [])
    return (*lines, [offset for offset in bars_at if bars[0] <= offset < lines[0]])


def bars_from(path: Path, offsets: Iterable[int], instrument: str | None, rest: Iterable[list[dict]]) -> Iterator[list[dict]]:
    """The bar lines of `instrument` at `offsets` (Journal.bars_at) in the journal at `path`, about a CHUNK_BYTES span
    of the journal at a time, then `rest`: a contract's bars without the rest of the journal they are spread across (#4662).
    With no offsets the journal is not opened: a resumed stream may start before the run wrote it."""
    offsets = list(offsets)
    if not offsets:
        yield from rest
        return
    with path.open("rb") as stream:
        kept: list[dict] = []
        since = None
        for offset in offsets:
            if since is not None and offset - since >= CHUNK_BYTES:
                yield kept
                kept, since = [], None
            since = offset if since is None else since
            stream.seek(offset)
            kept += (line for line in run_journal.journal_lines(stream.readline())[0]
                     if line["kind"] == "bar" and line.get("instrument_id") == instrument)
    if kept:
        yield kept
    yield from rest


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


def sent_chunks(path: Path, offset: int, instrument: str | None) -> Iterator[tuple[int, list[dict], int]]:
    """blocks() as sent_lines() parses them: each chunk's new offset, its lines (in journal order) and how many journal
    lines it read, those dropped included."""
    for reached, data in blocks(path, offset):
        yield reached, *sent_lines(data, instrument)


def sealed_lines(block: bytes, instrument: str | None, journal: Journal | None) -> list[dict]:
    """A sealed capture's block (run_journal.sealed_blocks) as its stream reads it: parsed whole and added to `journal`
    when the stream derives the run's readings, else only what it sends (sent_lines)."""
    if journal is None:
        return sent_lines(block, instrument)[0]
    lines = run_journal.journal_lines(block)[0]
    journal.add(lines)
    return lines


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
    count: int = 0  # the lines read
    listed: int = 0  # of them, the lines but NOT_LISTED
    # About every CHUNK_BYTES: (offset, count, listed, the newest bar's ts_event) there: where a resumed stream starts
    # reading rather than at the journal's start (paper.serve, Daemon.resume_point; #4194)
    marks: list[tuple[int, int, int, int]] = field(default_factory=list)
    # contract -> the offsets of its bar lines: a stream of the contract reads its bars by them (bars_from, #4662), 8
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
            self.count += len(lines)
            self.listed += sum(line["kind"] not in NOT_LISTED for line in lines)
            self.add(lines)
            if offset - (self.marks[-1][0] if self.marks else 0) >= CHUNK_BYTES:
                self.marks.append((offset, self.count, self.listed, self.last_bar_ns or 0))

    def points(self, instrument: str | None) -> tuple[list[tuple[int, int, int, int]], tuple[int, ...] | None]:
        """Copies of the marks and, for a stream of one contract, its bars' offsets: where its resume reads (resume_point)."""
        return list(self.marks), tuple(self.bars_at.get(instrument, ())) if instrument else None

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
