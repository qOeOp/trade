"""Fill an exchange-level break in a day's aggTrades from Binance's raw trades archive of that day (`day_fill`).

Binance's aggTrades archives break their aggregate id sequence on a few days (SEQUENCE_GAP) and no new download mends
them; its daily trades archive holds the trades inside. A break's range is set by the data: from the break, the
neighbouring aggregates whose trade-id chain is broken (first_trade_id not the previous last_trade_id plus one) on
either side, between the last trade id of the intact aggregate before that run and the first of the intact one after
it. The fill rows are the raw trades in that range no aggregate covers and, on such a day, those between any other two
neighbouring aggregates whose trade ids leave room no earlier aggregate covers: Binance also omits trades without
breaking the aggregate ids (BTCUSDT 2021-02-24; user, 2026-12-15, #5434). No aggregate is ever made up (Binance
aggregates by taker order, which the raw trades do not carry). A fill is accepted only when both checks pass:

- coverage: the longest run of consecutive trade ids the raw archive lacks inside the breaks' ranges is no longer than
  the longest run it lacks elsewhere that day (a day lacking none elsewhere accepts none inside);
- quote identity: quotes derived (market.quotes.derive, one increment for both) from the aggregates with the fill rows
  in their trade-id place, less the single-trade aggregates whose trade the raw archive lacks, equal, bid and ask
  change by change, the quotes derived from the raw trades alone over the whole day; timestamps are counted, not
  compared.

A break against the day before, or a run of chain-broken aggregates reaching the day's first or last aggregate, is not
filled: the day before's or after's aggregates and trades would be needed. Every refusal is SEQUENCE_GAP (a checksum
the raw archive fails keeps its own CHECKSUM_MISMATCH), naming the check. The day is streamed a CSV block at a time:
only the fill rows and the chain-broken runs are held (a day's 8M raw trades once exceeded the import's memory).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
import zipfile
import zlib

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from market import aggtrades, quotes, schema, sources
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


RAW_HEADER = ["id", "price", "qty", "quote_qty", "time", "is_buyer_maker"]
NEWEST = Decimal(1)  # where `increment` starts: the identity check needs one increment for both sides, any serves


@dataclass(frozen=True)
class Fill:
    """One day's accepted fill: the (agg_trade_id before, agg_trade_id after) of each break it fills, its rows
    (quotes.FILL_COLUMNS arrays in trade-id order) and what the checks read."""
    breaks: frozenset
    rows: dict
    readings: dict


@dataclass
class _Run:
    """Consecutive chain-broken edges between aggregates: the aggregates (id, first, last trade id) from the one before
    the first edge to the one after the last, the breaks among them (before, after, last trade id before, first
    after), and the trade ids no aggregate so far covers before an edge's next one (last covered, first after)."""
    start: int
    last: int
    rows: list = field(default_factory=list)
    breaks: list = field(default_factory=list)
    room: list = field(default_factory=list)


def refused(label: str, why: str) -> Refusal:
    return refuse("SEQUENCE_GAP", f"{label}: aggTrade ids are not contiguous and the raw trades do not fill the break "
                  f"({why})", missing=(label,))


def day_fill(cache: Path, symbol: str, day: str) -> Fill:
    """The fill of `day`'s aggTrades breaks from its raw trades archive (fetched into `cache`, its .CHECKSUM checked),
    or SEQUENCE_GAP naming what failed. The aggregates are read first, so a break no raw trade could fill refuses
    before the raw archive is fetched."""
    label = f"{symbol} {day}"
    path = sources.fetch_archive(cache, sources.aggtrades_key(symbol, day))
    scan = _Scan(label)

    def scanned():
        for batch in aggtrades.batches(path, symbol, day, aggtrades.State(), accepted=aggtrades.Every()):
            scan.add(batch)
            yield batch.select(["price"])

    tick = quotes.increment(scanned(), NEWEST)
    runs = scan.finish()
    breaks = [item for run in runs for item in run.breaks]
    if not breaks:
        raise refused(label, "no break lies within the day: one at its start, against the day before, is not filled")
    for before, after, last, first in breaks:
        if first - last < 2:
            raise refused(label, f"no trade id lies between agg_trade_id {before} and {after}")
    try:
        raw = sources.fetch_archive(cache, sources.trades_key(symbol, day))
    except Refusal as exc:
        if exc.code != "ARCHIVE_NOT_PUBLISHED":
            raise
        raise refused(label, "its raw trades archive is not published") from exc
    rows, inside, elsewhere, omitted = _collect(raw, runs, scan.omitted, clock.day_ms(date.fromisoformat(day)), label)
    for before, after, last, first in breaks:
        at = int(np.searchsorted(rows["trade_id"], last, "right"))
        if at == len(rows["trade_id"]) or rows["trade_id"][at] >= first:
            raise refused(label, f"no raw trade lies between agg_trade_id {before} and {after}")
    if inside > elsewhere:
        raise refused(label, f"coverage check: the raw archive lacks {inside} consecutive trade ids inside the fill, "
                      f"at most {elsewhere} elsewhere that day")
    accepted = frozenset((before, after) for before, after, _, _ in breaks)
    readings = {"breaks": [[before, after] for before, after, _, _ in breaks], "fill_rows": len(rows["trade_id"]),
                "omitted_rows": omitted,
                "absent_run_inside": inside, "absent_run_elsewhere": elsewhere,
                **_identity(path, raw, symbol, day, accepted, rows, tick, label)}
    return Fill(accepted, rows, readings)


def fill_batch(symbol: str, fill: Fill) -> pa.RecordBatch:
    """A day's fill rows as agg_trade_fill's columns."""
    rows = fill.rows
    return pa.RecordBatch.from_arrays(
        [pa.repeat(pa.scalar(symbol, pa.string()), len(rows["trade_id"])),
         *(pa.array(rows[name], schema.AGG_TRADE_FILL.schema.field(name).type) for name in quotes.FILL_COLUMNS)],
        schema=schema.AGG_TRADE_FILL.schema)


class _Scan:
    """One day's aggregates read batch by batch: the runs of chain-broken edges holding a break (`found`) and, at the
    other chain-broken edges, the trade ids (last covered, first after) that leave room between (`omitted`)."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.before: tuple[int, int, int, int] | None = None  # the previous aggregate: id, time, first, last
        self.reach = -1  # the highest trade id an aggregate so far covers
        self.edge = 0  # the global index of the next edge (edge e leads into aggregate e + 1)
        self.run: _Run | None = None
        self.found: list[_Run] = []
        self.omitted: list[tuple[int, int]] = []

    def add(self, batch: pa.RecordBatch) -> None:
        if not batch.num_rows:
            return
        columns = [batch.column(name).to_numpy() for name in
                   ("agg_trade_id", "transact_time", "first_trade_id", "last_trade_id")]
        if self.before is not None:
            columns = [np.concatenate(([value], column)) for value, column in zip(self.before, columns, strict=True)]
        ids, times, firsts, lasts = columns
        reach = np.maximum(np.maximum.accumulate(lasts), self.reach)
        steps, moves = np.diff(ids), np.diff(times)
        broken = (steps != 1) & ~((steps == 0) & (moves > 0) & (firsts[1:] > lasts[:-1]))
        chained = firsts[1:] != lasts[:-1] + 1
        for index in np.flatnonzero(broken | chained).tolist():
            edge = self.edge + index
            if self.run is None or edge != self.run.last + 1:
                self._close()
                self.run = _Run(edge, edge, [(int(ids[index]), int(firsts[index]), int(lasts[index]))])
            self.run.last = edge
            self.run.rows.append((int(ids[index + 1]), int(firsts[index + 1]), int(lasts[index + 1])))
            if firsts[index + 1] > reach[index] + 1:
                self.run.room.append((int(reach[index]), int(firsts[index + 1])))
            if broken[index]:
                self.run.breaks.append((int(ids[index]), int(ids[index + 1]), int(lasts[index]),
                                        int(firsts[index + 1])))
        self.edge += len(ids) - 1
        self.reach = int(reach[-1])
        self.before = (int(ids[-1]), int(times[-1]), int(firsts[-1]), int(lasts[-1]))

    def _close(self) -> None:
        run, self.run = self.run, None
        if run is None:
            return
        if not run.breaks:
            self.omitted += run.room
            return
        if run.start == 0:
            raise refused(self.label, "its chain-broken aggregates reach the day's first aggregate")
        self.found.append(run)

    def finish(self) -> list[_Run]:
        if self.run is not None and self.run.breaks and self.run.last == self.edge - 1:
            raise refused(self.label, "its chain-broken aggregates reach the day's last aggregate")
        self._close()
        return self.found


def _ranges(runs: list[_Run]) -> list[tuple[int, int, list[tuple[int, int]]]]:
    """Each run's fill range: (low, high) exclusive trade ids, and the trade ids of its aggregates inside."""
    return [(run.rows[0][2], run.rows[-1][1], [(first, last) for _, first, last in run.rows[1:-1]]) for run in runs]


def _raw(path: Path, label: str, full: bool = True):
    """The raw trades archive's rows a CSV block at a time: {id, time, price, quantity, maker} arrays (`full`) or the
    ids alone; SEQUENCE_GAP when it does not parse or its ids do not ascend."""
    previous = None
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != 1:
                raise ValueError(f"expected one CSV, found {names}")
            with archive.open(names[0]) as stream:
                reader = pacsv.open_csv(
                    stream, read_options=pacsv.ReadOptions(use_threads=False, block_size=aggtrades.BLOCK_BYTES,
                                                           autogenerate_column_names=True),
                    convert_options=pacsv.ConvertOptions(
                        column_types={f"f{i}": pa.string() for i in range(len(RAW_HEADER))},
                        include_columns=None if full else ["f0"]))
                for index, batch in enumerate(reader):
                    if index == 0 and batch.num_rows and batch.column(0)[0].as_py() == "id":
                        batch = batch.slice(1)
                    if not batch.num_rows:
                        continue
                    if batch.num_columns != (len(RAW_HEADER) if full else 1) or any(
                            column.null_count for column in batch.columns):
                        raise ValueError("a row is not id, price, qty, quote_qty, time, is_buyer_maker")
                    ids = aggtrades._integers(batch.column(0))
                    if np.any(ids < 0):
                        raise ValueError("a trade id is no integer")
                    if np.any(np.diff(ids) <= 0) or (previous is not None and ids[0] <= previous):
                        raise refused(label, "the raw trade ids do not ascend")
                    previous = int(ids[-1])
                    if not full:
                        yield ids
                        continue
                    makers = batch.column(5)
                    if not pc.all(pc.is_in(makers, value_set=aggtrades.MAKERS)).as_py():
                        raise ValueError("a maker flag is not true or false")
                    times = aggtrades._integers(batch.column(4))
                    price, quantity = (aggtrades._decimals(batch.column(index)) for index in (1, 2))
                    if np.any((times < 0) | (price < 1) | (quantity < 1)):
                        raise ValueError("a time, price or quantity is not one")
                    yield {"trade_id": ids, "transact_time": times, "price": price, "quantity": quantity,
                           "is_buyer_maker": pc.is_in(makers, value_set=aggtrades.BUYER_MAKER).to_numpy(
                               zero_copy_only=False)}
    except (pa.ArrowException, ValueError, OSError, zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise refused(label, f"its raw trades archive does not parse ({exc or type(exc).__name__})") from exc


def _collect(path: Path, runs: list[_Run], omitted: list[tuple[int, int]], low: int,
             label: str) -> tuple[dict, int, int, int]:
    """The fill rows (quotes.FILL_COLUMNS arrays in trade-id order), the longest runs of trade ids the raw archive
    lacks inside the breaks' ranges and elsewhere in the day, and how many fill rows lie at the `omitted` edges."""
    ranges = _ranges(runs)
    lowers, uppers = np.array([(-1, 0), *omitted], np.int64).T  # (-1, 0) holds no trade id
    extra = 0
    parts: dict[str, list[np.ndarray]] = {name: [] for name in quotes.FILL_COLUMNS}
    inside = elsewhere = 0
    previous: int | None = None
    for block in _raw(path, label):
        ids = block["trade_id"]
        wanted = np.zeros(len(ids), bool)
        for lower, upper, covered in ranges:
            mask = (ids > lower) & (ids < upper)
            for first, last in covered:
                mask &= ~((ids >= first) & (ids <= last))
            wanted |= mask
        between = ids < uppers[np.searchsorted(lowers, ids, "left") - 1]
        extra += int(np.count_nonzero(between))
        wanted |= between
        for name in quotes.FILL_COLUMNS:
            parts[name].append(block[name][wanted])
        joined = ids if previous is None else np.concatenate(([previous], ids))
        previous = int(ids[-1])
        holes = np.flatnonzero(np.diff(joined) > 1)
        if not len(holes):
            continue
        after, before = joined[holes] + 1, joined[holes + 1] - 1  # each hole's absent ids [after, before]
        meets = np.zeros(len(holes), bool)
        for lower, upper, _ in ranges:
            meets |= (after < upper) & (before > lower)
        if np.any(~meets):
            elsewhere = max(elsewhere, int((before - after + 1)[~meets].max()))
        for start, end in zip(after[meets].tolist(), before[meets].tolist(), strict=True):
            inner, outer = _split(start, end, ranges)
            inside, elsewhere = max(inside, inner), max(elsewhere, outer)
    rows = {name: np.concatenate(parts[name]) if parts[name] else np.empty(0, np.int64) for name in quotes.FILL_COLUMNS}
    times = rows["transact_time"]
    if np.any(np.diff(times) < 0):
        raise refused(label, "the fill rows' times go backwards in trade-id order")
    if len(times) and (times[0] < low or times[-1] >= low + sources.DAY):
        raise refused(label, "a fill row's time lies outside the day")
    return rows, inside, elsewhere, extra


def _split(start: int, end: int, ranges) -> tuple[int, int]:
    """The longest runs of the absent ids [start, end] inside the fill ranges (less the trade ids of their aggregates)
    and outside every range."""
    inner = outer = 0
    pieces = [(start, end)]  # what lies outside the ranges so far
    for lower, upper, covered in ranges:
        rest = []
        for low, high in pieces:
            if high <= lower or low >= upper:
                rest.append((low, high))
                continue
            if low <= lower:
                rest.append((low, lower))
            if high >= upper:
                rest.append((upper, high))
            at = max(low, lower + 1)
            for first, last in sorted(covered) + [(upper, upper)]:
                stop = min(high, first - 1)
                if stop >= at:
                    inner = max(inner, stop - at + 1)
                at = max(at, last + 1)
        pieces = rest
    for low, high in pieces:
        outer = max(outer, high - low + 1)
    return inner, outer


class _Present:
    """Whether trade ids (ascending across calls) are in the raw archive: a sorted merge with its id stream."""

    def __init__(self, blocks) -> None:
        self.blocks, self.held, self.done = iter(blocks), np.empty(0, np.int64), False

    def absent(self, ids: np.ndarray) -> np.ndarray:
        if not len(ids):
            return np.zeros(0, bool)
        while not self.done and (not len(self.held) or self.held[-1] < ids[-1]):
            try:
                self.held = np.concatenate((self.held, next(self.blocks)))
            except StopIteration:
                self.done = True
        at = np.minimum(np.searchsorted(self.held, ids), max(len(self.held) - 1, 0))
        found = (self.held[at] == ids) if len(self.held) else np.zeros(len(ids), bool)
        self.held = self.held[np.searchsorted(self.held, ids[-1]):]
        return ~found


def _identity(path: Path, raw: Path, symbol: str, day: str, accepted: frozenset, rows: dict, tick: Decimal,
              label: str) -> dict:
    """The quote identity check: the merged and the raw derivations consumed in lockstep. Its readings: quote changes,
    timestamp differences and the single-trade aggregates left out."""
    present = _Present(_raw(raw, label, full=False))
    excluded = 0

    def merged():
        nonlocal excluded
        day_rows = (batch.select(quotes.TRADE_COLUMNS) for batch in
                    aggtrades.batches(path, symbol, day, aggtrades.State(), accepted=accepted))
        for batch in quotes.merged(day_rows, rows, label):
            fill = batch.column("fill").to_numpy(zero_copy_only=False)
            firsts, lasts = batch.column("first_trade_id").to_numpy(), batch.column("last_trade_id").to_numpy()
            single = np.flatnonzero(~fill & (firsts == lasts))
            off = single[present.absent(firsts[single])]
            excluded += len(off)
            if len(off):
                keep = np.ones(batch.num_rows, bool)
                keep[off] = False
                batch = batch.filter(pa.array(keep))
            yield batch

    def raw_rows():
        for block in _raw(raw, label):
            ids = pa.array(block["trade_id"], schema.INT)
            yield pa.RecordBatch.from_arrays(
                [pa.array(block["transact_time"], schema.INT), ids, pa.array(block["price"], schema.INT), ids, ids,
                 pa.array(block["is_buyer_maker"])], names=quotes.TRADE_COLUMNS)

    sides = [quotes.derive(merged(), tick, quotes.State(), label, raw=True),
             quotes.derive(raw_rows(), tick, quotes.State(), label, raw=True)]
    held = [np.empty((0, 3), np.int64), np.empty((0, 3), np.int64)]
    done = [False, False]
    changes = moved = 0
    try:
        while True:
            for side in (0, 1):
                while not done[side] and not len(held[side]):
                    try:
                        found = next(sides[side])
                    except StopIteration:
                        done[side] = True
                        break
                    held[side] = np.column_stack([found[name].to_numpy() for name in ("ts", "bid", "ask")])
            count = min(len(held[0]), len(held[1]))
            if not count:
                if len(held[0]) or len(held[1]):
                    raise refused(label, f"quote identity check: after {changes} equal quote changes one side has "
                                  "more")
                break
            left, right = held[0][:count], held[1][:count]
            differ = np.flatnonzero(np.any(left[:, 1:] != right[:, 1:], axis=1))
            if len(differ):
                at = int(differ[0])
                raise refused(label, f"quote identity check: quote change {changes + at} differs (merged bid/ask "
                              f"{left[at, 1]}/{left[at, 2]} at {left[at, 0]}, raw {right[at, 1]}/{right[at, 2]} at "
                              f"{right[at, 0]})")
            moved += int(np.count_nonzero(left[:, 0] != right[:, 0]))
            changes += count
            held = [held[0][count:], held[1][count:]]
    except Refusal as exc:
        if exc.code == "SEQUENCE_GAP" and "do not fill the break" in exc.message:
            raise
        raise refused(label, f"quote identity check: {exc.message}") from exc
    return {"quote_changes": changes, "timestamp_differences": moved, "excluded_single_aggregates": excluded}
