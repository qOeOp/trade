"""Complete source aggTrades: bounded ZIP/CSV ingestion, exact codec at the trade scale (schema.TRADE_SCALE).

A quote-execution export infers best bid/ask from the stored rows (market.quotes.states); bar reads do not read them,
and a replay exports them as trade ticks only on request (market.writers.write_trades). market.tradeimport writes each
ended contract month as one data file from the days `month_rows` reads, accepting only the breaks a fill from the raw
trades archive mends (market.gapfill).
"""

from __future__ import annotations

import codecs
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import io
from pathlib import Path
import zipfile
import zlib

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from market import schema, sources
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


CODEC = "binance-aggtrades-int64-scale8-v1"
SCALE = 10 ** schema.TRADE_SCALE
MAX_INT = (1 << 63) - 1
MIN_VALUE = Decimal("0.00000001")
MAX_VALUE = Decimal("92233720368.54775807")
BLOCK_BYTES = 1 << 21  # CSV bytes `batches` parses at once (about 33,000 rows); larger blocks only hold more
INTEGER = r"^[0-9]{1,18}$"  # an ID or a time in ms, within signed int64; another spelling is refused
DECIMAL = r"^(?P<units>[0-9]{1,10})(?:\.(?P<fraction>[0-9]{1,8}))?$"  # exact at the scale, within signed int64
MAKERS = pa.array(["true", "false", "True", "False"])
BUYER_MAKER = pa.array(["true", "True"])
COLUMNS = ("agg_trade_id", "price", "quantity", "first_trade_id", "last_trade_id", "transact_time", "is_buyer_maker")


def scaled(text: str, label: str) -> int:
    """Prove representability without Decimal context rounding, float conversion or fallback."""
    try:
        value = Decimal(text)
        if not value.is_finite() or value <= 0:
            raise ValueError("not a positive finite decimal")
        # Reject extreme exponents before as_integer_ratio could allocate an enormous integer.
        if not MIN_VALUE <= value <= MAX_VALUE:
            raise refuse("SCALE_LOSS", f"{label}: {text!r} cannot be represented exactly by {CODEC}", missing=(label,))
        numerator, denominator = value.as_integer_ratio()
        integer, remainder = divmod(numerator * SCALE, denominator)
    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise refuse("SOURCE_SHAPE", f"{label}: invalid decimal {text!r}", missing=(label,)) from exc
    if remainder or not 0 < integer <= MAX_INT:
        raise refuse("SCALE_LOSS", f"{label}: {text!r} cannot be represented exactly by {CODEC}", missing=(label,))
    return integer


@dataclass
class State:
    last_id: int | None = None
    last_time: int | None = None
    last_trade: int | None = None  # the previous row's last raw trade id


def follows(last_id: int | None, last_time: int | None, last_trade: int | None, identity: int, moment: int,
            first: int) -> bool:
    """Whether an aggTrade (its id, transact time and first raw trade id) continues the sequence the previous row
    ended (its id, time and last raw trade id; None before any): the next id, or, since Binance's archive gives one
    id twice to two distinct trades (SOLUSDT 2025-07-16), a repeated id later in time whose raw trade ids follow the
    previous row's (user, 2026-10-31); a same-moment repeat does not (an identical row is dropped before, `_distinct`)."""
    return (last_id is None or identity == last_id + 1
            or (identity == last_id and last_time is not None and last_trade is not None and moment > last_time
                and first > last_trade))


def broken(ids: np.ndarray, times: np.ndarray, firsts: np.ndarray, lasts: np.ndarray) -> np.ndarray:
    """Of consecutive aggTrades (their ids, transact times, first and last raw trade ids), whether each after the first
    does not continue the one before it: `follows`, row by row."""
    steps = np.diff(ids)
    return (steps != 1) & ~((steps == 0) & (np.diff(times) > 0) & (firsts[1:] > lasts[:-1]))


def joined(before: tuple[int, int, int, int] | None, *columns: np.ndarray) -> list[np.ndarray]:
    """The columns `broken` takes, after the row `before` them when there is one."""
    return list(columns) if before is None else [np.concatenate(([value], column))
                                                 for value, column in zip(before, columns, strict=True)]


class Every:
    """The breaks a read accepts when it only looks for them (market.gapfill): all."""

    def __contains__(self, _) -> bool:
        return True


def batches(path: Path, symbol: str, day: str, state: State, block: int = BLOCK_BYTES, accepted=frozenset()):
    """A day's rows as agg_trade record batches, continuing `state` (updated once the whole day is read), a CSV block at
    a time: SOURCE_SHAPE for rows that are not the day's complete aggTrades in time order, or the refusal `_checked`
    gives a row, always the first faulty row's. A row spelled as the row before it in every field is dropped: Binance
    published whole days with each row twice (ETHUSDT and SOLUSDT 2022-09-11; user, 2026-12-15, #5434). Retains a block
    and the previous event."""
    label = f"{symbol} {day}"
    previous = state.last_id, state.last_time, state.last_trade
    count = read = 0
    before: list | None = None  # the previous row as spelled
    torn: list[pacsv.InvalidRow] = []  # the rows of other than seven columns, which Arrow leaves out of its blocks

    def leave_out(row: pacsv.InvalidRow) -> str:
        torn.append(row)
        return "skip"

    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != 1:
                raise ValueError(f"expected one CSV, found {names}")
            with archive.open(names[0]) as head:
                first = head.readline()
            if first.startswith(codecs.BOM_UTF8):  # Arrow drops it
                raise ValueError("a byte order mark")
            # Arrow reads a line without an end as an empty file when it is the only one.
            with archive.open(names[0]) if first.endswith(b"\n") else io.BytesIO(first + b"\n") as raw:
                reader = pacsv.open_csv(
                    raw, read_options=pacsv.ReadOptions(use_threads=False, block_size=block,
                                                     autogenerate_column_names=True),
                    parse_options=pacsv.ParseOptions(ignore_empty_lines=False, invalid_row_handler=leave_out),
                    convert_options=pacsv.ConvertOptions(column_types={f"f{i}": pa.string() for i in range(7)}))
                for index, batch in enumerate(reader):
                    if batch.num_columns != len(COLUMNS):
                        raise ValueError(f"expected seven columns, found {batch.num_columns}")
                    held, read = batch.num_rows, read + batch.num_rows
                    if torn:
                        batch = batch.slice(0, torn[0].number - 1 - (read - held))
                    if index == 0 and batch.num_rows and [column[0].as_py() for column in batch.columns] == list(
                            COLUMNS):
                        batch = batch.slice(1)
                    if batch.num_rows:
                        ended = [column[-1].as_py() for column in batch.columns]
                        batch, before = _distinct(batch, before), ended
                    if batch.num_rows:
                        batch = _checked(batch, symbol, day, previous, accepted)
                        previous = (batch["agg_trade_id"][-1].as_py(), batch["transact_time"][-1].as_py(),
                                    batch["last_trade_id"][-1].as_py())
                        count += batch.num_rows
                        yield batch
                    if torn and torn[0].number <= read + 1:
                        break
            if torn:
                raise ValueError(f"expected seven columns, found {torn[0].actual_columns}")
    except (pa.ArrowException, ValueError, zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise refuse("SOURCE_SHAPE", f"{label}: rows do not parse as complete aggTrades ({exc})",
                     missing=(label,)) from exc
    if not count:
        raise refuse("SOURCE_SHAPE", f"{label}: the archive holds no trades", missing=(label,))
    state.last_id, state.last_time, state.last_trade = previous


def _checked(batch: pa.RecordBatch, symbol: str, day: str, previous: tuple[int | None, int | None, int | None],
             accepted) -> pa.RecordBatch:
    """A block's rows as agg_trade's columns, after the row `previous` (its id, time and last raw trade id; None before
    any). Refuses the first faulty row, by the first of `faults` it has: SEQUENCE_GAP for a break of the id sequence
    whose (agg_trade_id before, agg_trade_id after) is not `accepted` (a filled break, market.gapfill), `scaled`'s own
    refusal for a price or quantity, ValueError for the rest."""
    label, low = f"{symbol} {day}", clock.day_ms(date.fromisoformat(day))
    identities, prices, quantities, firsts, lasts, moments, makers = batch.columns
    identity, first, last, moment = (_integers(column) for column in (identities, firsts, lasts, moments))
    price, quantity = _decimals(prices), _decimals(quantities)
    ids = np.append(-1 if previous[0] is None else previous[0], identity)
    gaps = np.append(not follows(*previous, identity[0], moment[0], first[0]), broken(identity, moment, first, last))
    for at in np.flatnonzero(gaps).tolist():
        gaps[at] = (int(ids[at]), int(ids[at + 1])) not in accepted
    faults = {
        "an ID or time is no integer below 10^18": np.minimum.reduce((identity, first, last, moment)) < 0,
        "invalid first/last trade ID or maker flag":
            (first > last) | ~pc.is_in(makers, value_set=MAKERS).to_numpy(zero_copy_only=False),
        "gap": gaps,
        "transact_time goes backwards": np.append(previous[1] is not None and moment[0] < previous[1], np.diff(moment) < 0),
        "transact_time is outside its UTC archive day": (moment < low) | (moment >= low + sources.DAY),
        "price": price < 1, "quantity": quantity < 1}
    faulty = np.logical_or.reduce(list(faults.values()))
    if np.any(faulty):
        at = int(np.argmax(faulty))
        fault = next(name for name, rows in faults.items() if rows[at])
        if fault == "gap":
            raise refuse("SEQUENCE_GAP", f"{label}: aggTrade ids are not contiguous (after agg_trade_id {ids[at]} "
                         f"comes {ids[at + 1]})", missing=(label,))
        if fault in COLUMNS:
            scaled(batch.column(COLUMNS.index(fault))[at].as_py(), f"{label} {fault}")
        raise ValueError(f"{fault} at agg_trade_id {identities[at].as_py()!r}")
    return pa.RecordBatch.from_arrays(
        [pa.repeat(pa.scalar(symbol, pa.string()), batch.num_rows), moment, identity, price, quantity, first, last,
         pc.is_in(makers, value_set=BUYER_MAKER)], schema=schema.AGG_TRADE.schema)


def _distinct(batch: pa.RecordBatch, before: list | None) -> pa.RecordBatch:
    """`batch` less each row equal in every column to the row before it (`before`: the row before the batch)."""
    same = np.ones(batch.num_rows, bool)
    for index, column in enumerate(batch.columns):
        same[0] &= before is not None and column[0].as_py() == before[index]
        same[1:] &= pc.equal(column.slice(1), column.slice(0, len(column) - 1)).to_numpy(zero_copy_only=False)
        if not same.any():
            return batch
    return batch.filter(pa.array(~same))


def _integers(column: pa.Array) -> np.ndarray:
    """Each value as int64, -1 for one not spelled as `INTEGER`."""
    return pc.cast(pc.if_else(pc.match_substring_regex(column, INTEGER), column, "-1"), pa.int64()).to_numpy()


def _decimals(column: pa.Array) -> np.ndarray:
    """`scaled` of each value, 0 for one it refuses: column by column where spelled as `DECIMAL`, through `scaled`
    itself one value at a time otherwise (Binance spells a quantity of 1e7 or more with an exponent, a few rows a
    day)."""
    parts = pc.extract_regex(column, DECIMAL)
    found = pc.cast(pc.binary_join_element_wise(parts.field("units"), pc.utf8_rpad(parts.field("fraction"),
                                                                                   schema.TRADE_SCALE, "0"), ""),
                    pa.int64())
    if parts.null_count:
        other = parts.is_null()
        found = pc.replace_with_mask(found, other, pa.array([_scaled(text) for text in
                                                             column.filter(other).to_pylist()], pa.int64()))
    return found.to_numpy()


def _scaled(text: str) -> int:
    try:
        return scaled(text, "")
    except Refusal:
        return 0


def eve_archive(cache: Path, symbol: str, start: int, earlier: bool) -> Path | None:
    """The archive of the day before the month, which carries the trade sequence into the month; None when it is not
    published, which it may be only when the market holds no earlier file of the contract (not `earlier`)."""
    day = clock.ms_day(start - sources.DAY).isoformat()
    return (sources.fetch_archive if earlier else sources.published)(cache, sources.aggtrades_key(symbol, day))


def eve(cache: Path, symbol: str, start: int, earlier: bool, state: State, accepted=frozenset()):
    """`batches` of the day before the month from its archive (`eve_archive`); None when it is not published."""
    path = eve_archive(cache, symbol, start, earlier)
    return None if path is None else batches(path, symbol, clock.ms_day(start - sources.DAY).isoformat(), state,
                                             accepted=accepted)


def month_rows(cache: Path, symbol: str, start: int, end: int, earlier: bool, fills: dict | None = None,
               untraded: frozenset[str] = frozenset()):
    """A contract month's daily archives as `batches` rows, each fetched into `cache` or read from it, after the eve
    (`eve`); without it the sequence starts on the first day. A day of `untraded` (tradeimport.untraded) may have none: Binance
    publishes no archive of it. `fills` ({day: gapfill.Fill}) names the breaks each day
    accepts."""
    fills = fills or {}

    def accepted(moment: int) -> frozenset:
        found = fills.get(clock.ms_day(moment).isoformat())
        return found.breaks if found is not None else frozenset()

    state = State()
    listed = clock.ms_day(start - sources.DAY).isoformat() not in untraded  # else its sequence starts within the month
    for _ in eve(cache, symbol, start, earlier and listed, state, accepted(start - sources.DAY)) or ():
        pass
    for moment in range(start, end, sources.DAY):
        day = clock.ms_day(moment).isoformat()
        path = (sources.published if day in untraded else sources.fetch_archive)(cache, sources.aggtrades_key(symbol, day))
        if path is not None:
            yield from batches(path, symbol, day, state, accepted=accepted(moment))
