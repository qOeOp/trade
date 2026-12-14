"""Best bid and ask inferred from Binance aggTrades (market.quotes), at use: the market stores none.

The rule `RULE`: a trade whose buyer is the maker was a sell hitting the best bid, so its price is the
best bid at that moment; a trade whose buyer is the taker lifted the best ask. Each side is carried
forward until that side trades again. When the carried side has gone stale and crosses the fresh one,
the stale side is pushed one price increment off the fresh side (counted, never silent); the increment is the
day's own (`increment`), since a contract's increment changes over its history and its terms are observed only
at import. Every state change is kept: thinning to per-second extremes was measured to move a liquidation to the
second's adverse extreme up to a second late.

Nothing here is a strategy or an exchange rule: it is the declared derivation an export applies to the stored
complete aggTrades (market.aggtrades) whenever it writes quotes (`states`), with the checks that refuse a day the
derivation cannot trust (an aggTrade id sequence gap, a time reversal, an increment outside the stored scale).
A day whose aggTrade ids break where Binance's aggTrades archive lacks trades reads the raw trades stored for it
(agg_trade_fill, market.gapfill) in their trade-id place among the aggregates (`merged`): a break is accepted only
where fill rows lie between its two aggregates, and a fill row only inside a break. Prices are integers at the trade
scale (files.TRADE_SCALE), as agg_trade stores them.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass
from decimal import Decimal
import math
from collections.abc import Iterable, Iterator

import numpy as np
import pyarrow as pa

from market import aggtrades, files
from market.sources import DAY
from shared import clock
from shared.refusals import refuse


RULE = "binance-aggtrades-bbo-v3"
CHUNK = 1 << 16  # trades turned into Python ints at a time
TRADE_COLUMNS = ["transact_time", "agg_trade_id", "price", "first_trade_id", "last_trade_id", "is_buyer_maker"]
FILL_COLUMNS = ["transact_time", "trade_id", "price", "quantity", "is_buyer_maker"]  # what `merged` reads of a fill
PRICE_COLUMNS = ["transact_time", "price"]  # what `increment` reads (the time selects the day)
STRAY = 0.1  # the share of a day's trades `increment` lets lie off the day's increment


def increment(day: Iterable[pa.RecordBatch], newest: Decimal) -> Decimal:
    """The price increment one day of trades (agg_trade rows with a price column) was traded at: of `newest`, the
    increment of the newest stored terms (an increment changes over a contract's history: BTCUSDT 0.01 to 0.10), and
    its tenths, the coarsest all but `STRAY` of the day's prices sit on, then the greatest common divisor of the prices
    on it; a few fills off the book's grid (orders resting from before a change) do not make the day finer. `newest`
    itself without trades, or when it is finer than the stored scale (derive refuses that where it pushes)."""
    units = newest.scaleb(files.TRADE_SCALE)
    if units != units.to_integral_value() or units <= 0:
        return newest
    whole = int(units)
    shared: dict[int, int] = {}  # gcd(price, whole): its trades
    for batch in day:
        if batch.num_rows:
            values, counts = np.unique(np.gcd(batch.column("price").to_numpy(), whole), return_counts=True)
            for value, count in zip(values.tolist(), counts.tolist(), strict=True):
                shared[value] = shared.get(value, 0) + count
    if not shared:
        return newest
    trades, grid = sum(shared.values()), whole
    while grid > 1 and sum(n for value, n in shared.items() if value % grid) > trades * STRAY:
        grid = grid // 10 if grid % 10 == 0 else 1
    return Decimal(math.gcd(*(value for value in shared if value % grid == 0))).scaleb(-files.TRADE_SCALE)


@dataclass
class State(aggtrades.State):
    """One contract's inference state carried from one day to the next."""
    bid: int | None = None
    ask: int | None = None


def derive(day: Iterable[pa.RecordBatch], tick: Decimal, state: State, label: str,
           readings: dict, *, raw: bool = False) -> Iterator[pa.RecordBatch]:
    """The best bid/ask states of one day's aggTrades (agg_trade rows, batch by batch): (agg_trade_id, ts, bid, ask)
    rows at every change, a batch of them per batch read, continuing `state` (updated in place once the day is read);
    `readings` gets the day's. Refuses a sequence gap, a time reversal, a non-positive price, or, where a stale side
    is pushed, a price increment finer than the stored scale or one that would push the bid to zero or below (never
    clamped): once the day is read, the first of these in that order
    (a day held whole once took more than the import's memory, so it is read batch by batch and the refusal waits).
    Rows `merged` gives (a `fill` column) check the sequence of their aggregates only, a break accepted where fill rows
    lie between its two aggregates; a fill row's agg_trade_id is its trade id negated. `raw` rows (raw trades, as
    market.gapfill compares them) have no aggregate sequence to check, leave the state's sequence as it was and read no
    trade gaps (the day's gaps are the one thing a day holds whole)."""
    if not isinstance(tick, Decimal) or tick <= 0:
        raise refuse("SOURCE_SHAPE", f"{label}: price increment {tick} is not positive", missing=(label,))
    units = tick.scaleb(files.TRADE_SCALE)
    step = int(units) if units == units.to_integral_value() else None
    faults: dict[int, Exception] = {}  # by precedence: 0 sequence gap, 1 time reversal, 2 price, 3 scale
    before: tuple[int, int, int, int] | None = None  # the day's previous aggregate: id, time, first, last trade id
    previous: int | None = None  # the time of the day's previous row
    pending = 0  # fill rows after `before`
    trades = minutes = adjustments = changes = 0
    gaps: list[np.ndarray] = []
    bid, ask = state.bid, state.ask
    starts = (0, True)  # the day's first agg_trade_id and whether it follows the day before
    for batch in day:
        if not batch.num_rows:
            continue
        first = previous is None
        ids, times = batch.column("agg_trade_id").to_numpy(), batch.column("transact_time").to_numpy()
        firsts, lasts = batch.column("first_trade_id").to_numpy(), batch.column("last_trade_id").to_numpy()
        prices = batch.column("price").to_numpy()
        trades += len(ids)
        at_times = times if previous is None else np.concatenate(([previous], times))
        moves = np.diff(at_times)
        if not raw:
            # aggtrades.follows, aggregate against aggregate within the day (the batch after the day's aggregate before
            # it) and the day's first aggregate against the day before.
            between = None  # fill rows before each aggregate of the batch, after the aggregate before it
            if "fill" in batch.schema.names:
                kept = np.flatnonzero(~batch.column("fill").to_numpy(zero_copy_only=False))
                between = np.diff(np.concatenate(([-1 - pending], kept))) - 1
                pending = len(ids) - 1 - int(kept[-1]) if len(kept) else pending + len(ids)
                ids, at_firsts, at_lasts, agg_times = ids[kept], firsts[kept], lasts[kept], times[kept]
            else:
                at_firsts, at_lasts, agg_times = firsts, lasts, times
            if len(ids):
                if before is None:
                    joined, agg_at = ids, agg_times
                    starts = (int(ids[0]), aggtrades.follows(state.last_id, state.last_time, state.last_trade,
                                                             int(ids[0]), int(agg_times[0]), int(at_firsts[0])))
                    between = None if between is None else between[1:]
                else:
                    joined, agg_at, at_firsts, at_lasts = (np.concatenate(([value], column)) for value, column in zip(
                        before, (ids, agg_times, at_firsts, at_lasts), strict=True))
                steps = np.diff(joined)
                agg_moves = moves if between is None else np.diff(agg_at)  # without fill rows, every row's
                broken = (steps != 1) & ~((steps == 0) & (agg_moves > 0) & (at_firsts[1:] > at_lasts[:-1]))
                if between is not None:
                    broken &= between == 0
                if np.any(broken):
                    where = int(np.argmax(broken))
                    faults.setdefault(0, refuse("SEQUENCE_GAP", f"{label}: aggTrade ids are not contiguous (after "
                                                f"agg_trade_id {int(joined[where])} comes {int(joined[where + 1])})",
                                                missing=(label,)))
                before = (int(joined[-1]), int(agg_at[-1]), int(at_firsts[-1]), int(at_lasts[-1]))
        if np.any(moves < 0):
            faults.setdefault(1, refuse("SOURCE_SHAPE", f"{label}: transact_time goes backwards", missing=(label,)))
        if np.any(prices <= 0):
            faults.setdefault(2, refuse("SOURCE_SHAPE", f"{label}: a trade price is not positive", missing=(label,)))
        previous = int(times[-1])
        if not raw:
            gaps.append(moves)
        minutes += int(np.count_nonzero(np.diff(at_times // 60_000))) + first
        if faults:
            continue  # the rest of the day is read for a refusal that comes first
        ids = batch.column("agg_trade_id").to_numpy()
        # The rule is sequential (a pushed side is carried until its own next trade), so it runs trade by trade, over
        # CHUNK trades at a time with the changes kept as int64: a 5M-trade day as Python ints and tuples is over 1 GB.
        makers = batch.column("is_buyer_maker").to_numpy(zero_copy_only=False)
        changed, bids, asks = array("q"), array("q"), array("q")
        last_bid, last_ask = bid, ask
        for begin in range(0, len(ids), CHUNK):
            for at, (maker, price) in enumerate(zip(makers[begin:begin + CHUNK].tolist(),
                                                    prices[begin:begin + CHUNK].tolist(), strict=True), begin):
                if maker:
                    bid = price
                else:
                    ask = price
                if bid is None or ask is None:
                    continue
                if bid >= ask:
                    if step is None:
                        state.bid, state.ask = bid, ask
                        faults[3] = refuse("SCALE_LOSS",
                                           f"{label}: price increment {tick} has more than {files.TRADE_SCALE} "
                                           "decimals", missing=(label,))
                        break
                    if not maker and ask <= step:
                        faults[3] = refuse("INCREMENT_TOO_COARSE",
                                           f"{label}: a stale bid would be pushed to {ask - step}, one price "
                                           f"increment {tick} below the ask {ask}", missing=(label,))
                        break
                    adjustments += 1
                    if maker:
                        ask = bid + step
                    else:
                        bid = ask - step
                if bid != last_bid or ask != last_ask:
                    changed.append(at)
                    bids.append(bid)
                    asks.append(ask)
                    last_bid, last_ask = bid, ask
            if faults:
                break
        if faults:
            continue
        kept = np.frombuffer(changed, np.int64)
        changes += len(kept)
        yield pa.RecordBatch.from_arrays(
            [pa.array(ids[kept], files.INT), pa.array(times[kept], files.INT),
             pa.array(np.frombuffer(bids, np.int64), files.INT), pa.array(np.frombuffer(asks, np.int64), files.INT)],
            names=["agg_trade_id", "ts", "bid", "ask"])
    if not trades:
        raise refuse("SOURCE_SHAPE", f"{label}: no trades", missing=(label,))
    if not raw and before is None:
        faults.setdefault(0, refuse("SEQUENCE_GAP", f"{label}: fill rows without an aggregate", missing=(label,)))
    if not starts[1]:  # named after a break within the day, as a day read whole names it
        faults.setdefault(0, refuse("SEQUENCE_GAP", f"{label}: aggTrade ids are not contiguous (the day starts at "
                                    f"agg_trade_id {starts[0]}, the day before ended at {state.last_id})",
                                    missing=(label,)))
    if faults:
        raise faults[min(faults)]
    state.bid, state.ask = bid, ask
    if before is not None:
        state.last_id, state.last_time, state.last_trade = before[0], before[1], before[3]
    readings.update({"trades": trades, "quote_changes": changes, "stale_side_adjustments": adjustments,
                     "minutes_with_trades": minutes})
    if not raw:
        spread = np.concatenate(gaps)  # the day's gaps are the one thing held whole: 8 bytes a trade
        del gaps
        readings.update({"trade_gap_max_ms": int(spread.max()) if len(spread) else 0,
                         "trade_gap_p99_ms": int(np.percentile(spread, 99, overwrite_input=True)) if len(spread)
                         else 0})


def merged(day: Iterable[pa.RecordBatch], fill: dict[str, np.ndarray], label: str) -> Iterator[pa.RecordBatch]:
    """One day's aggregates (agg_trade rows with first_trade_id and last_trade_id, in order) with the day's fill rows
    (`fill`: FILL_COLUMNS arrays in trade-id order) each in its trade-id place, before the first aggregate whose first
    trade id exceeds it: never by (time, id), since aggregate ids and trade ids are different spaces. The rows keep the
    day's columns and add `fill`; a fill row's agg_trade_id is its trade id negated, its first and last trade id its
    own. Refuses (once read up to it) a break of the aggregate ids with no fill row between its two aggregates
    (SEQUENCE_GAP), and a fill row inside an aggregate's trade ids, before the day's first aggregate or after its last,
    out of trade-id order, or in no run of chain-broken aggregates (each first trade id not the last one before plus
    one) holding a break (CHECK_FAILED)."""
    tids = fill["trade_id"]
    if np.any(np.diff(tids) <= 0):
        raise refuse("CHECK_FAILED", f"{label}: fill rows are not in trade-id order", missing=(label,))

    def misplaced(why: str) -> Exception:
        return refuse("CHECK_FAILED", f"{label}: a fill row {why}", missing=(label,))

    at = 0  # the next fill row
    before: tuple[int, int, int, int] | None = None  # the previous aggregate: id, time, first, last trade id
    edge = 0  # the global index of the batch's first edge (the edge into an aggregate from the one before)
    run: list | None = None  # the open run of chain-broken edges: [its last edge, a break in it, a fill row in it]

    def close() -> None:
        if run is not None and run[2] and not run[1]:
            raise misplaced("lies in no break")

    for batch in day:
        if not batch.num_rows:
            continue
        ids, times = batch.column("agg_trade_id").to_numpy(), batch.column("transact_time").to_numpy()
        firsts, lasts = batch.column("first_trade_id").to_numpy(), batch.column("last_trade_id").to_numpy()
        if np.any(np.diff(firsts) < 0) or (before is not None and firsts[0] < before[2]):
            raise refuse("CHECK_FAILED", f"{label}: aggregate first trade ids go backwards", missing=(label,))
        stop = int(np.searchsorted(tids, firsts[-1], "left"))  # fill rows before the batch's last aggregate
        slots = np.searchsorted(firsts, tids[at:stop], "right")  # the aggregate each goes before
        if before is None and np.any(slots == 0):
            raise misplaced("lies before the day's first aggregate")
        under = np.where(slots > 0, lasts[np.maximum(slots - 1, 0)], before[3] if before is not None else 0)
        if np.any(tids[at:stop] <= under):
            raise misplaced("lies inside an aggregate")
        counts = np.bincount(slots, minlength=len(ids))
        if before is None:
            joined, at_times, at_firsts, at_lasts, between = ids, times, firsts, lasts, counts[1:]
        else:
            joined, at_times, at_firsts, at_lasts = (np.concatenate(([value], column)) for value, column in zip(
                before, (ids, times, firsts, lasts), strict=True))
            between = counts
        steps, moves = np.diff(joined), np.diff(at_times)
        broken = (steps != 1) & ~((steps == 0) & (moves > 0) & (at_firsts[1:] > at_lasts[:-1]))
        if np.any(broken & (between == 0)):
            where = int(np.argmax(broken & (between == 0)))
            raise refuse("SEQUENCE_GAP", f"{label}: aggTrade ids are not contiguous (after agg_trade_id "
                         f"{int(joined[where])} comes {int(joined[where + 1])}) and no fill row lies between",
                         missing=(label,))
        chained = at_firsts[1:] != at_lasts[:-1] + 1
        for index in np.flatnonzero(chained | broken).tolist():
            if run is None or edge + index != run[0] + 1:
                close()
                run = [edge + index, False, False]
            run[0] = edge + index
            run[1] = run[1] or bool(broken[index])
            run[2] = run[2] or bool(between[index])
        edge += len(between)
        part = slice(at, stop)
        size = len(ids) + stop - at
        places = np.arange(len(ids)) + np.cumsum(counts)
        spots = slots + np.arange(stop - at)
        columns = []
        for name in batch.schema.names:
            values = batch.column(name).to_numpy(zero_copy_only=False)
            own = {"agg_trade_id": -tids[part], "first_trade_id": tids[part], "last_trade_id": tids[part]}.get(name)
            out = np.empty(size, values.dtype)
            out[places] = values
            out[spots] = own if own is not None else fill[name][part]
            columns.append(pa.array(out, batch.schema.field(name).type))
        flags = np.zeros(size, bool)
        flags[spots] = True
        yield pa.RecordBatch.from_arrays([*columns, pa.array(flags)], names=[*batch.schema.names, "fill"])
        at = stop
        before = (int(ids[-1]), int(times[-1]), int(firsts[-1]), int(lasts[-1]))
    if at < len(tids):
        raise misplaced("lies after the day's last aggregate")
    close()


def day_fill(market: files.Market, market_day: str | None, symbol: str, low: int) -> dict[str, np.ndarray] | None:
    """The fill rows (agg_trade_fill) of `symbol`'s day starting `low` at `market_day`, FILL_COLUMNS arrays in
    trade-id order; None when it holds none."""
    found = [batch for batch in files.read_table(market, market_day, "agg_trade_fill", [symbol], low, low + DAY)
             if batch.num_rows]
    if not found:
        return None
    rows = pa.Table.from_batches(found).sort_by("trade_id")
    return {name: rows.column(name).to_numpy() for name in FILL_COLUMNS}


# Quotes at use: inferred from the stored complete aggTrades whenever an export reads them

def states(market: files.Market, market_day: str, symbol: str, tick: Decimal, low_ms: int,
           stop_ms: int) -> Iterator[np.ndarray]:
    """The inferred best bid/ask states (RULE) of `symbol` in [low_ms, stop_ms) at `market_day`, as (ts, bid, ask)
    int64 arrays in (time, aggregate trade ID) order, derived from the agg_trade files the market day reads (none for
    a month without one), a day holding fill rows (agg_trade_fill) with them in their trade-id place (`merged`). A
    month is inferred from its first day on, whole days at a time, each day read twice from its file row group by row
    group (once for its price increment, `increment` of its aggregates capped by `tick`, once to derive): neither a
    month nor a day is held whole (BTCUSDT 2021-06 held so took over 3 GB), only a day's fill rows. The day before
    the month carries the inference into it when the market holds it; else the inference starts cold on the first
    day."""
    end = min(-(-stop_ms // DAY) * DAY, files.day_end("agg_trade", market_day))
    held = files.entries(market, "agg_trade", [symbol], None, end)

    def trades(low: int, columns: list[str] = TRADE_COLUMNS) -> Iterator[pa.RecordBatch]:
        for entry in held:
            if entry.start_ms < low + DAY and entry.end_ms > low:
                yield from files.file_batches(str(market.root / entry.relative), files.AGG_TRADE, None, low, low + DAY,
                                              columns)

    def day(low: int, label: str) -> Iterable[pa.RecordBatch]:
        fill = day_fill(market, market_day, symbol, low)
        return trades(low) if fill is None else merged(trades(low), fill, label)

    for entry in held:
        if entry.end_ms <= low_ms:
            continue
        start, state = entry.start_ms, State()
        if any(earlier.start_ms < start and earlier.end_ms > start - DAY for earlier in held):
            eve = f"{symbol} {clock.ms_day(start - DAY).isoformat()}"
            for _ in derive(day(start - DAY, eve), increment(trades(start - DAY, PRICE_COLUMNS), tick), state, eve, {}):
                pass
        for low in range(start, min(entry.end_ms, end), DAY):
            label = f"{symbol} {clock.ms_day(low).isoformat()}"
            for found in derive(day(low, label), increment(trades(low, PRICE_COLUMNS), tick), state, label, {}):
                ts = found["ts"].to_numpy()
                kept = (ts >= low_ms) & (ts < stop_ms)
                if np.any(kept):
                    yield np.column_stack((ts[kept], found["bid"].to_numpy()[kept], found["ask"].to_numpy()[kept]))


TRADE_ROW = ("transact_time", "agg_trade_id", "price", "quantity", "is_buyer_maker")


def trade_rows(market: files.Market, market_day: str, symbol: str, low_ms: int, stop_ms: int) -> Iterator[np.ndarray]:
    """The stored aggregate trades of [low_ms, stop_ms) at `market_day`, streamed as (ts, agg_trade_id, price,
    quantity, is_buyer_maker) integer arrays in (time, ID) order; a day holding fill rows (agg_trade_fill) is read
    whole with them in their trade-id place (`merged`: a fill row's ID negated), times never going back."""
    def rows(low: int, high: int) -> Iterator[np.ndarray]:
        for batch in files.read_table(market, market_day, "agg_trade", [symbol], low, high):
            if batch.num_rows:
                yield np.column_stack([batch.column(name).to_numpy(zero_copy_only=False)
                                       for name in TRADE_ROW]).astype(np.int64)

    held = {entry.start_ms for entry in files.entries(market, "agg_trade", [symbol], low_ms, stop_ms)}
    days = sorted({int(at) // DAY * DAY for batch in files.read_table(market, market_day, "agg_trade_fill", [symbol],
                                                                      low_ms, stop_ms)
                   for at in np.unique(batch.column("transact_time").to_numpy())
                   if clock.day_ms(clock.ms_day(int(at)).replace(day=1)) in held})
    at = low_ms
    for day in days:
        if at < day:
            yield from rows(at, day)
        fill = day_fill(market, market_day, symbol, day)
        assert fill is not None
        whole = (batch.select([*TRADE_ROW, "first_trade_id", "last_trade_id"]) for batch in
                 files.read_table(market, market_day, "agg_trade", [symbol], day, day + DAY))
        for batch in merged(whole, fill, f"{symbol} {clock.ms_day(day).isoformat()}"):
            times = batch.column("transact_time").to_numpy()
            kept = (times >= max(at, low_ms)) & (times < stop_ms)
            if np.any(kept):
                yield np.column_stack([batch.column(name).to_numpy(zero_copy_only=False)[kept]
                                       for name in TRADE_ROW]).astype(np.int64)
        at = day + DAY
    if at < stop_ms:
        yield from rows(at, stop_ms)
