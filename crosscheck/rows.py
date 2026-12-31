"""A run's rows as crosscheck.comparison keeps them while it compares a contract at a time (#4783): its bars and kline
events written out by contract as they are read (Contracts), each contract's bar publication delays (Sent), and what
the run's clock was ahead of Binance's (Clock)."""

from __future__ import annotations

from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator, Mapping
import pickle
import tempfile
import weakref
import zlib

from engine.config import symbol_of


def late_aggregates(rows: Iterable[Mapping], start: int, end: int) -> dict[str, list[tuple[int, str, int]]]:
    """Per contract, the klines longer than a minute its source received late (late_aggregate rows) or decided without
    (Paper's kline_missing), each once, whose bucket ends in (start, end]: [(bucket end, bar type, ns from the bucket's end to
    its last row: its receipt, or that it had not come)], by bucket end."""
    last: dict[tuple[int, str], int] = {}
    for row in rows:
        closed = row["missing_ns" if row["kind"] == "kline_missing" else "ts_event"] + 1_000_000  # stamped 1 ms before its close
        if start < closed <= end:
            key = closed, row["bar_type"]
            last[key] = max(last.get(key, 0), row["wall_ns"] - closed)
    found: dict[str, list[tuple[int, str, int]]] = {}
    for (closed, kind), late in sorted(last.items()):
        found.setdefault(symbol_of(kind), []).append((closed, kind, late))
    return found


class Contracts:
    """A run's rows of one kind (its bars or its kline events) by contract, in the order read, each kept with `keys`
    alone: written out in compressed pieces to a temporary file as they are read, so a comparison holds one contract's
    rows at a time, never a run's (#4783: a 209-contract pool received ~0.55 GB of them a day)."""

    FLUSH = 50_000  # rows held before they are written out

    def __init__(self, keys: tuple[str, ...]):
        self.keys = keys
        self._file = tempfile.TemporaryFile()  # noqa: SIM115 (closed with this object: removed when closed)
        weakref.finalize(self, self._file.close)
        self._pieces: dict[str, list[tuple[int, int]]] = {}  # each contract's (offset, size) in the file
        self._held: dict[str, list[dict]] = {}
        self._size = 0

    @classmethod
    def of(cls, rows: Iterable[Mapping], keys: tuple[str, ...]) -> Contracts:
        if isinstance(rows, Contracts):
            return rows
        found = cls(keys)
        for row in rows:
            found.append(row)
        return found

    def append(self, row: Mapping) -> None:
        symbol = symbol_of(row.get("instrument_id"))  # a row without one is grouped as received() reads it: "None"
        self._held.setdefault(symbol, []).append({key: row[key] for key in self.keys if key in row})
        self._pieces.setdefault(symbol, [])
        self._size += 1
        if self._size >= self.FLUSH:
            self._flush()

    def _flush(self) -> None:
        self._file.seek(0, 2)
        for symbol, rows in self._held.items():
            piece = zlib.compress(pickle.dumps(rows, pickle.HIGHEST_PROTOCOL), 1)
            self._pieces[symbol].append((self._file.tell(), len(piece)))
            self._file.write(piece)
        self._held, self._size = {}, 0

    def symbols(self) -> list[str]:
        return list(self._pieces)

    def of_contract(self, symbol: str) -> Iterator[dict]:
        """The contract's rows, in the order they were read."""
        self._flush()
        for offset, size in list(self._pieces.get(symbol, ())):
            self._file.seek(offset)
            yield from pickle.loads(zlib.decompress(self._file.read(size)))  # this object's own file

    def __iter__(self) -> Iterator[dict]:
        for symbol in self.symbols():
            yield from self.of_contract(symbol)


class Sent(Mapping[int, int]):
    """{close: ns from the close to Binance sending it} of a contract's live bars, by close, in two int64 arrays: it
    is kept for each bar of a run (16 bytes each, not a dict entry's ~100; #4783)."""

    def __init__(self, items: Iterable[tuple[int, int]]):
        self.closes, self.delays = array("q"), array("q")
        for close, delay in sorted(items):
            self.closes.append(close)
            self.delays.append(delay)

    def __getitem__(self, close: int) -> int:
        at = bisect_left(self.closes, close)
        if at == len(self.closes) or self.closes[at] != close:
            raise KeyError(close)
        return self.delays[at]

    def __iter__(self) -> Iterator[int]:
        return iter(self.closes)

    def __len__(self) -> int:
        return len(self.closes)


class Clock:
    """What the run's clock was ahead of Binance's, from its kline_events rows (#5460). The side connection reads E
    apart from the source's own, so a source whose bars alone come late does not move it: a row is written at the
    clock's lead, plus its transit, plus ROW_NS at most. The least of the rows within NEAR_NS of a bar, less ROW_NS, is
    taken as that lead; with a right clock it is 0. A delay of both connections (the run's proxy) in every such row
    reads as a lead too: a difference then goes unexplained, not hidden."""

    ROW_NS = 1_500_000_000  # the runs take the events read once a second
    NEAR_NS = 30 * 60 * 10**9

    def __init__(self) -> None:
        self._least: dict[int, int] = {}  # close -> the least wall_ns − E of its rows
        self._closes: list[int] = []

    def add(self, close: int, sent: int, wall_ns: object) -> None:
        if isinstance(wall_ns, int):
            self._least[close] = min(self._least.get(close, wall_ns - sent), wall_ns - sent)

    def lead(self, at: int) -> int:
        """Its lead in ns around the bar closing `at`."""
        if len(self._closes) != len(self._least):
            self._closes = sorted(self._least)
        near = self._closes[bisect_left(self._closes, at - self.NEAR_NS):bisect_right(self._closes, at + self.NEAR_NS)]
        return max(0, min((self._least[close] for close in near), default=0) - self.ROW_NS)
