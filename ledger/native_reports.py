"""A run's native reports as the runner wrote them (`ledger.load_directory`, `ledger.load_files`) and their
native values: rows keep their native string values, read (never converted in place) by ledger.metrics. A native
value outside the supported scope is a named reason (`unreconciled`) that empties only the metric it belongs to.
"""

from __future__ import annotations

from array import array
import ast
import bisect
from collections import deque
from collections.abc import Callable, Generator, Iterable, Iterator
import contextlib
import csv
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import gzip
import io
import json
import os
from pathlib import Path
from typing import Any, BinaryIO

from engine.compare import TABLES
from engine.native_csv import dict_reader
from ledger import problems
from shared import clock, paths, pools
from shared.refusals import refuse


MONEY = Decimal("0.00000001")  # DECIMAL(24,8), the ledger's money scale; USDT's precision, to which Nautilus rounds
REPORT_FILES = {name: file for name, (file, _) in TABLES.items()}  # the sealed native reports
SUMMARY = "summary.json"
AUDIT_KEPT = ("passed", "native_economics")  # of the audit result, what a report reads (Reports.audit)


class Unreconciled(Exception):
    """A named reason (code and detail) why one metric cannot be given; `str()` is "CODE: detail"."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code


def unreconciled(code: str, detail: str) -> Unreconciled:
    return Unreconciled(code, detail)


# Native values


def utc_day(ns: int) -> str:
    """The UTC day (YYYY-MM-DD) of a time in nanoseconds."""
    return datetime.fromtimestamp(ns // 10**9, UTC).date().isoformat()


def iso_minute(ns: int | None) -> str | None:
    return None if ns is None else (clock.EPOCH + timedelta(microseconds=ns // 1000)).isoformat()[:16]


def _list(value: str) -> list:
    # Native reports write Python reprs (single quotes, None), not JSON.
    return ast.literal_eval(value) if value else []


def _usdt(value: str) -> Decimal:
    amount, _, currency = str(value).partition(" ")
    if currency != "USDT":
        raise unreconciled("NON_USDT_MONEY", f"money {value!r} is not USDT")
    return Decimal(amount)


def money(value: Decimal | None) -> str | None:
    return None if value is None else format(value.quantize(MONEY), "f")


# Reports

@dataclass
class Reports:
    """One run's native reports as the runner wrote them; rows keep their native string values."""

    summary: dict | None
    audit: dict | None
    orders: list[dict]
    fills: list[dict]
    positions: list[dict]
    account: list[dict] | AccountRows  # AccountRows from a file, or rows
    returns: list[tuple[int, float]]
    exposures: Iterable[dict] | None  # ExposureRows from a file, or rows
    order_events: list[dict] | OrderEvents | None  # OrderEvents from a file, or rows
    lifecycle_events: tuple[dict, ...] = ()
    present: frozenset = frozenset()
    fill_volumes: list[dict] = field(default_factory=list)


SHARED_VALUES = 1024  # the distinct values of one column held once for all its rows; a column with more shares none


def _csv(data: bytes) -> list[dict]:
    """A report's rows, decoded as they are read. A value a column repeats (a contract, a side, an empty cell) is one
    string for all its rows: most columns of the order, fill and position reports hold a handful of values."""
    rows, shared = [], dict[str | None, dict[str, str] | None]()
    for row in dict_reader(io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", newline="")):
        for name, value in row.items():
            values = shared.setdefault(name, {})
            if values is not None and type(value) is str:
                row[name] = values.setdefault(value, value)
                if len(values) > SHARED_VALUES:
                    shared[name] = None
        rows.append(row)
    return rows


class ExposureRows:
    """The exposure report's rows, streamed from its gzip bytes each time they are iterated: a long
    multi-contract one-minute table is never held as rows."""

    def __init__(self, data: bytes):
        self.data = data
        try:  # read and typed once at load, for every reader of one run
            self.table: ExposureTable | None = ExposureTable(self)
        except Exception:  # a row that does not type, which _typed_exposures names; read whole again, a file that
            self.table = None  # does not parse is unreadable, not a missing metric
            deque(self, maxlen=0)

    def __iter__(self):
        with gzip.GzipFile(fileobj=io.BytesIO(self.data)) as packed:
            yield from dict_reader(io.TextIOWrapper(packed, encoding="utf-8", newline=""))


class Listed:
    """Rows a read lists without holding them: `rows` iterated anew each time this is (each row through `each`), so
    a table of millions of rows is printed one row at a time (cli.common._print). It answers only what iterating
    them answers: its rows, whether there are any, their count and whether they equal a list."""

    def __init__(self, rows: Iterable, each: Callable[[Any], Any] | None = None):
        self._rows, self._each = rows, each

    def __iter__(self):
        return iter(self._rows) if self._each is None else map(self._each, self._rows)

    def __bool__(self) -> bool:
        return next(iter(self), self) is not self

    def __len__(self) -> int:
        return sum(1 for _ in self)

    def __eq__(self, other) -> bool:
        return list(self) == other

    __hash__ = None  # type: ignore[assignment]


class AccountRows:
    """The account report's rows, streamed from the file each time they are iterated and never held: a row lists the
    margin of every contract held, so the report of a run on hundreds of contracts is gigabytes. The columns the
    metrics read (KEPT) are kept beside, read once at load, and given as rows of their own (`kept`)."""

    KEPT = ("ts_event", "total", "locked")

    def __init__(self, source: Callable[[], BinaryIO]):
        self._source, self._length, self._columns = source, 0, dict[str, list]()
        self._stamp: tuple | None = None
        self._loaded = False
        with contextlib.closing(iter(self)) as rows:  # the file is closed here also when a row does not parse
            for row in rows:
                if not self._length:
                    self._columns = {name: [] for name in self.KEPT if name in row}
                for name, column in self._columns.items():
                    column.append(row[name])
                self._length += 1
        self._loaded = True

    def __iter__(self) -> Generator[dict]:
        """A read after the first gives the rows of the file the first one read, or refuses: a file that changed
        since (its device, inode, size, modification time or change time, which no writer sets back; a change of
        its mode, owner or links alone refuses too, and the command run again passes), or that no longer reads."""
        changed = refuse("REPORT_UNREADABLE", f"{REPORTS_DIR}/{REPORT_FILES['account']} changed after it was read; "
                                              f"its rows are listed from the file",
                         missing=(f"{REPORTS_DIR}/{REPORT_FILES['account']}",))
        try:
            with self._source() as file, io.TextIOWrapper(file, encoding="utf-8", newline="") as text:
                for at in ("before", "after"):
                    try:
                        found = os.fstat(file.fileno())
                        stamp = (found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns)
                    except OSError:  # held bytes: no file
                        stamp = None
                    self._stamp = self._stamp or stamp
                    if stamp != self._stamp:
                        raise changed
                    if at == "before":
                        yield from dict_reader(text)
        except (OSError, ValueError, csv.Error, EOFError) as exc:
            if not self._loaded:  # the first read's own error, which load_files names
                raise
            raise changed from exc

    def __len__(self) -> int:
        return self._length

    def kept(self) -> Iterator[dict]:
        """Each row's kept columns, in report order."""
        return (dict(zip(self._columns, values, strict=True)) for values in zip(*self._columns.values(), strict=True)
                ) if self._columns else ({} for _ in range(self._length))


class OrderEvents:
    """The order events, streamed from their gzip bytes each time they are iterated: as rows they are some fifty times
    the file, and a report reads the few of an expiry close or lists them all once."""

    def __init__(self, data: bytes):
        self.data = data
        self._length = sum(1 for _ in self)  # read whole once at load: a file that does not parse is unreadable

    def __iter__(self) -> Iterator[dict]:
        with gzip.GzipFile(fileobj=io.BytesIO(self.data)) as packed:  # line by line: the text is many times its gzip
            yield from (json.loads(line) for line in packed if line.strip())

    def __len__(self) -> int:
        return self._length


def _unreadable(name: str, exc: Exception):
    return refuse("REPORT_UNREADABLE", f"{name} is not a readable native report ({type(exc).__name__})",
                  missing=(name,))


def report_root(directory: Path) -> tuple[Path, Path]:
    """(replay working directory, report directory) of a working directory or a report directory."""
    directory = Path(directory)
    if (directory / "reports").is_dir():
        return directory, directory / "reports"
    return directory.parent, directory


REPORTS_DIR = "reports"
STREAMED = frozenset({f"{REPORTS_DIR}/{REPORT_FILES['account']}"})  # read as a stream (load_files), never held as bytes
WORKDIR_FILES = (f"{REPORTS_DIR}/{SUMMARY}", *(f"{REPORTS_DIR}/{name}" for name in REPORT_FILES.values()),
                 problems.AUDIT_RESULT)


# What one read of a directory's reports holds beyond a base, per byte of each file, every row parsed: the bytes while
# its rows are parsed and the rows, which are 2 for the position report, 7 for the other CSV files (with what the
# cycles built from them keep) and 2 for the audit result while it is parsed. The order events hold their gzip and the
# stream that reads it. The account report is read as a stream and keeps three columns: a KiB a row whatever the
# row's length (a row lists the margin of every contract held, 0.1 to 7 KiB), so its lines are counted (_lines). A
# read that lists rows (Listed) gives them out one at a time and holds none. The exposure report holds its gzip
# and half a KiB per bar of the trade window, since the exposure table and the equity path keep per bar, not per row;
# with a summary that states no window, the old six per byte. Reads of 178, 592, 707, 791, 1,681 and 3,427 MiB of
# real reports peaked at 0.91, 1.21, 1.39, 1.30, 1.35 and 2.16 GiB and their runs' ingests at 0.90, 1.23, 1.41, 1.34,
# 1.40 and 2.54 GiB (#6248, #6270); table reads of the 178, 791, 1,681 and 3,427 MiB ones that list every fill,
# account and order event row at 0.68, 1.06, 1.14 and 2.13 GiB (#6277).
READ_MEMORY, MEMORY_PER_BAR, EXPOSURES_MEMORY_PER_BYTE, AUDIT_MEMORY_PER_BYTE, CSV_MEMORY_PER_BYTE = 2**28, 2**9, 6, 3, 8
MEMORY_PER_BYTE = {REPORT_FILES["positions"]: 3, REPORT_FILES["order_events"]: 2, REPORT_FILES["exposures"]: 1}
ACCOUNT_MEMORY_PER_ROW = 2**10


def _lines(path: Path) -> int:
    """The lines of a regular file, counted over the whole of it. 0 for a file a read does not read (none, a link,
    no regular file)."""
    try:
        if not path.is_file() or path.is_symlink():
            return 0
        with paths.open_regular(path) as file:
            return sum(piece.count(b"\n") for piece in iter(lambda: file.read(2**20), b""))
    except OSError:
        return 0


def room(directory: Path, label: str = "the report read") -> contextlib.AbstractContextManager:
    """Room in this container's memory for one read of the reports of `directory` (a working directory or its
    reports/), held while the block runs (shared.pools.room): beside the service's other commands the read waits for
    theirs instead of meeting the limit, saying so as `label`. A directory with no file to read holds none."""
    root, base = report_root(directory)
    sizes = {path.name: path.stat().st_size for path in base.glob("*") if path.is_file()}
    if not sizes:
        return contextlib.nullcontext()
    sizes.pop(REPORT_FILES["account"], None)
    held = (READ_MEMORY + sum(MEMORY_PER_BYTE.get(name, CSV_MEMORY_PER_BYTE) * size for name, size in sizes.items())
            + ACCOUNT_MEMORY_PER_ROW * _lines(base / REPORT_FILES["account"]))
    with contextlib.suppress(OSError):
        held += AUDIT_MEMORY_PER_BYTE * (root / problems.AUDIT_RESULT).stat().st_size
    try:
        summary = json.loads((base / SUMMARY).read_bytes())
        window = clock.utc_ns(summary["period_end_utc"]) - clock.utc_ns(summary["period_start_utc"])
        held += MEMORY_PER_BAR * max(0, window // (int(summary["data_interval_minutes"]) * 60 * 10**9))
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
        held += (EXPOSURES_MEMORY_PER_BYTE - 1) * sizes.get(REPORT_FILES["exposures"], 0)
    return pools.room(held, 1, label)


def load_directory(directory: Path) -> Reports:
    """The native reports of a replay working directory (or its reports/), parsed but not converted.

    Only regular files count (a link is missing); the audit result is audit/audit.json beside
    reports/ and nothing else.
    """
    root, base = report_root(directory)
    return load_files(_Files({name: base / name.removeprefix(f"{REPORTS_DIR}/") if name.startswith(f"{REPORTS_DIR}/")
                              else root / name for name in WORKDIR_FILES}))


class _Files:
    """A directory's files by working-directory path, each read when it is asked for: only the one being parsed is
    held, not all of them for the whole load."""

    def __init__(self, found: dict[str, Path]):
        self.found = found

    def get(self, name: str) -> bytes | None:
        return paths.read_regular(self.found[name]) if name in self.found else None

    def open(self, name: str) -> Callable[[], BinaryIO] | None:
        """What opens the file to read it as a stream, any number of times; None when there is none."""
        path = self.found.get(name)
        return None if path is None or not path.is_file() or path.is_symlink() else lambda: paths.open_regular(path)


def load_files(files) -> Reports:
    """The native reports from their bytes by working-directory path (reports/<name>, audit/audit.json).

    A missing file is empty (None for the summary, audit, exposures and order events); `present`
    names the report files that exist. A file that exists but does not parse is REPORT_UNREADABLE.
    """
    present = set()

    def read(name: str) -> bytes | None:
        data = files.get(f"{REPORTS_DIR}/{name}")
        if data is not None:
            present.add(name)
        return data

    def parsed(name: str, parse, source=read):
        data = source(name)
        if data is None:
            return None
        try:
            return parse(data)
        except (UnicodeDecodeError, ValueError, KeyError, csv.Error, OSError, EOFError) as exc:
            raise _unreadable(name, exc) from exc

    def opener(name: str) -> Callable[[], BinaryIO] | None:
        if not hasattr(files, "open"):  # bytes by path
            data = read(name)
            return None if data is None else lambda: io.BytesIO(data)
        found = files.open(f"{REPORTS_DIR}/{name}")
        if found is not None:
            present.add(name)
        return found

    def streamed(name: str, parse):
        return parsed(name, parse, opener)

    def json_file(data: bytes | None, name: str):
        if data is None:
            return None
        try:
            value = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise _unreadable(name, exc) from exc
        return value if isinstance(value, dict) else None

    summary = json_file(read(SUMMARY), SUMMARY)
    audit = json_file(files.get(problems.AUDIT_RESULT), problems.AUDIT_RESULT)
    if audit is not None:  # the two a report reads: a failed audit lists a finding for each of a long run's orders
        audit = {name: audit[name] for name in AUDIT_KEPT if name in audit}
    rows = {name: parsed(REPORT_FILES[name], _csv) or [] for name in ("orders", "fills", "positions")}
    account_rows = streamed(REPORT_FILES["account"], AccountRows)
    returns = parsed(REPORT_FILES["returns_series"], lambda data: [(int(row["ts_event_ns"]), float(row["native_return"]))
                                                            for row in _csv(data)])
    exposure_rows = parsed(REPORT_FILES["exposures"], ExposureRows)
    events = parsed(REPORT_FILES["order_events"], OrderEvents)
    volumes = parsed(REPORT_FILES["fill_volumes"], _csv) or []
    return Reports(summary=summary, audit=audit, orders=rows["orders"], fills=rows["fills"],
                   positions=rows["positions"], account=account_rows or [], returns=returns or [],
                   exposures=exposure_rows, order_events=events, present=frozenset(present), fill_volumes=volumes)


# The typed exposure table

def _optional_realized(value) -> Decimal | None:
    try:
        found = value if isinstance(value, Decimal) else _usdt(value)
        return found if found.is_finite() else None
    except (ValueError, TypeError, ArithmeticError, AttributeError, Unreconciled):
        return None


ZERO = Decimal(0)


class ExposureTable:
    """The typed exposure rows aggregated per bar label in one pass (open rows, unrealized PnL, gross
    notional); asked labels' rows and the latest label's are read again in one pass and kept, as is the equity
    path last built from the table (equity_path). `labels` are the labels with a row, ascending; the aggregates
    are columns beside them, not a dict of lists: a three-year one-minute window has 1.6 million labels."""

    def __init__(self, source: Iterable[dict]):
        self._source, self.path, self.kept = source, None, dict[int | None, list[dict]]()  # path: (inputs, path)
        self.labels, self._rows = array("q"), array("q")
        self._unrealized: list[Decimal] = []
        self._gross: list[Decimal] = []
        for row in map(self._typed, source):
            label, at = row["ts_event_ns"], len(self.labels) - 1
            if at < 0 or self.labels[at] != label:  # rows come in label order; one that does not is put in its place
                at = bisect.bisect_left(self.labels, label)
                if at == len(self.labels) or self.labels[at] != label:
                    self.labels.insert(at, label)
                    self._rows.insert(at, 0)
                    self._unrealized.insert(at, ZERO)
                    self._gross.insert(at, ZERO)
            self._rows[at] += 1
            self._unrealized[at] += row["unrealized_pnl"]
            self._gross[at] += abs(row["notional_value"])

    def at(self, label: int) -> tuple[int, Decimal, Decimal]:
        """(open rows, unrealized PnL, gross notional) at a bar label; zeros at a label with no row."""
        at = bisect.bisect_left(self.labels, label)
        if at == len(self.labels) or self.labels[at] != label:
            return 0, ZERO, ZERO
        return self._rows[at], self._unrealized[at], self._gross[at]

    @staticmethod
    def _typed(row: dict) -> dict:
        value = (lambda item: item if isinstance(item, Decimal) else _usdt(item))
        return {"ts_event_ns": int(row["ts_event_ns"]), "position_id": row["position_id"],
                "notional_value": value(row["notional_value"]), "unrealized_pnl": value(row["unrealized_pnl"]),
                "realized_pnl": _optional_realized(row.get("realized_pnl"))}

    def rows_at(self, *labels: int | None) -> dict[int | None, list[dict]]:
        if not set(labels) <= self.kept.keys():  # every row was typed once building the table: only these are again
            self.kept = {label: [] for label in {*labels, self.labels[-1] if self.labels else 0}}
            for row in (row for row in self._source if int(row["ts_event_ns"]) in self.kept):
                self.kept[int(row["ts_event_ns"])].append(self._typed(row))
        return {label: self.kept[label] for label in labels}

    def __bool__(self) -> bool:
        return bool(self.labels)
