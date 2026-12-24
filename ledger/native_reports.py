"""A run's native reports as the runner wrote them (`ledger.load_directory`, `ledger.load_files`) and their
native values: rows keep their native string values, read (never converted in place) by ledger.metrics. A native
value outside the supported scope is a named reason (`unreconciled`) that empties only the metric it belongs to.
"""

from __future__ import annotations

import ast
from collections import deque
from collections.abc import Iterable
import contextlib
import csv
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import gzip
import io
import json
from pathlib import Path

from engine.compare import TABLES
from engine.native_csv import dict_reader
from ledger import problems
from shared import clock, paths, pools
from shared.refusals import refuse


MONEY = Decimal("0.00000001")  # DECIMAL(24,8), the ledger's money scale; USDT's precision, to which Nautilus rounds
REPORT_FILES = {name: file for name, (file, _) in TABLES.items()}  # the sealed native reports
SUMMARY = "summary.json"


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
    account: list[dict]
    returns: list[tuple[int, float]]
    exposures: Iterable[dict] | None  # ExposureRows from a file, or rows
    order_events: list[dict] | None
    lifecycle_events: tuple[dict, ...] = ()
    present: frozenset = frozenset()
    fill_volumes: list[dict] = field(default_factory=list)


def _csv(data: bytes) -> list[dict]:
    return list(dict_reader(io.StringIO(data.decode("utf-8"), newline="")))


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
WORKDIR_FILES = (f"{REPORTS_DIR}/{SUMMARY}", *(f"{REPORTS_DIR}/{name}" for name in REPORT_FILES.values()),
                 problems.AUDIT_RESULT)


# What reading a directory's reports holds, every row parsed: 0.24, 1.44 and 2.44 GiB for 62, 241 and 717 MB of
# reports (#6182); a sealed run's ingest, which holds every file's bytes too, 2.77 GiB for 792 MB (#6216).
READ_MEMORY, READ_MEMORY_PER_BYTE = 2**28, 6


def room(directory: Path, label: str = "the report read") -> contextlib.AbstractContextManager:
    """Room in this container's memory for one read of the reports of `directory` (a working directory or its
    reports/), held while the block runs (shared.pools.room): beside the service's other commands the read waits for
    theirs instead of meeting the limit, saying so as `label`. A directory with no file to read holds none."""
    base = Path(directory) / REPORTS_DIR if (Path(directory) / REPORTS_DIR).is_dir() else Path(directory)
    size = sum(path.stat().st_size for path in base.glob("*") if path.is_file())
    return pools.room(READ_MEMORY + READ_MEMORY_PER_BYTE * size, 1, label) if size else contextlib.nullcontext()


def load_directory(directory: Path) -> Reports:
    """The native reports of a replay working directory (or its reports/), parsed but not converted.

    Only regular files count (a link is missing); the audit result is audit/audit.json beside
    reports/ and nothing else.
    """
    root, base = report_root(directory)
    files = {}
    for name in WORKDIR_FILES:
        path = base / name.removeprefix(f"{REPORTS_DIR}/") if name.startswith(f"{REPORTS_DIR}/") else root / name
        data = paths.read_regular(path)
        if data is not None:
            files[name] = data
    return load_files(files)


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

    def parsed(name: str, parse):
        data = read(name)
        if data is None:
            return None
        try:
            return parse(data)
        except (UnicodeDecodeError, ValueError, KeyError, csv.Error, OSError, EOFError) as exc:
            raise _unreadable(name, exc) from exc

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
    rows = {name: parsed(REPORT_FILES[name], _csv) or [] for name in ("orders", "fills", "positions")}
    account_rows = parsed(REPORT_FILES["account"], _csv)
    returns = parsed(REPORT_FILES["returns_series"], lambda data: [(int(row["ts_event_ns"]), float(row["native_return"]))
                                                            for row in _csv(data)])
    exposure_rows = parsed(REPORT_FILES["exposures"], ExposureRows)
    events = parsed(REPORT_FILES["order_events"], lambda data: [json.loads(line) for line in
                                                                 gzip.decompress(data).splitlines() if line.strip()])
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


class ExposureTable:
    """The typed exposure rows aggregated per bar label in one pass (open rows, unrealized PnL, gross
    notional); asked labels' rows and the latest label's are read again in one pass and kept, as is the equity
    path last built from the table (equity_path)."""

    def __init__(self, source: Iterable[dict]):
        self._source, self.path, self.kept = source, None, dict[int | None, list[dict]]()  # path: (inputs, path)
        self.by_label: dict[int, list] = {}
        for row in map(self._typed, source):
            found = self.by_label.setdefault(row["ts_event_ns"], [0, Decimal(0), Decimal(0)])
            found[0] += 1
            found[1] += row["unrealized_pnl"]
            found[2] += abs(row["notional_value"])

    @staticmethod
    def _typed(row: dict) -> dict:
        value = (lambda item: item if isinstance(item, Decimal) else _usdt(item))
        return {"ts_event_ns": int(row["ts_event_ns"]), "position_id": row["position_id"],
                "notional_value": value(row["notional_value"]), "unrealized_pnl": value(row["unrealized_pnl"]),
                "realized_pnl": _optional_realized(row.get("realized_pnl"))}

    def rows_at(self, *labels: int | None) -> dict[int | None, list[dict]]:
        if not set(labels) <= self.kept.keys():  # every row was typed once building the table: only these are again
            self.kept = {label: [] for label in {*labels, max(self.by_label, default=0)}}
            for row in (row for row in self._source if int(row["ts_event_ns"]) in self.kept):
                self.kept[int(row["ts_event_ns"])].append(self._typed(row))
        return {label: self.kept[label] for label in labels}

    def __bool__(self) -> bool:
        return bool(self.by_label)
