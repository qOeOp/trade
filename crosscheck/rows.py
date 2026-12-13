"""A run's rows as crosscheck.comparison keeps them while it compares a contract at a time (#4783): its bars and kline
events written out by contract as they are read (Contracts), and each contract's bar publication delays (Sent)."""

from __future__ import annotations

from array import array
from bisect import bisect_left
from collections.abc import Iterable, Iterator, Mapping
import pickle
import tempfile
import weakref
import zlib

from engine.config import symbol_of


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
