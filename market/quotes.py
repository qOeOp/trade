"""Best bid and ask inferred from Binance aggTrades (market.quotes, market.import_quotes).

The rule `RULE`: a trade whose buyer is the maker was a sell hitting the best bid, so its price is the
best bid at that moment; a trade whose buyer is the taker lifted the best ask. Each side is carried
forward until that side trades again. When the carried side has gone stale and crosses the fresh one,
the stale side is pushed one price increment off the fresh side (counted, never silent); the increment is the
day's own (`increment`), since a contract's increment changes over its history and its terms are observed only
at import. Every state change is kept: thinning to per-second extremes was measured to move a liquidation to the
second's adverse extreme up to a second late.

Nothing here is a strategy or an exchange rule: it is the declared derivation the quote import applies to
the stored complete aggTrades (market.aggtrades) before storing rows, with the checks that refuse a day the
derivation cannot trust (an aggTrade id sequence gap, a time reversal, an increment outside the stored scale).
Prices are integers at the trade scale (files.TRADE_SCALE), as agg_trade stores them.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import math
from collections.abc import Iterable, Iterator
from pathlib import Path

import numpy as np
import pyarrow as pa

from market import aggtrades, files, instrument, store
from market.sources import DAY
from shared import clock
from shared.refusals import refuse


RULE = "binance-aggtrades-bbo-v2"
CHUNK = 1 << 16  # trades turned into Python ints at a time
TRADE_COLUMNS = ["transact_time", "agg_trade_id", "price", "first_trade_id", "last_trade_id", "is_buyer_maker"]
PRICE_COLUMNS = ["transact_time", "price"]  # what `increment` reads (the time selects the day)
STRAY = 0.1  # the share of a day's trades `increment` lets lie off the day's increment


def increment(day: Iterable[pa.RecordBatch], newest: Decimal) -> Decimal:
    """The price increment one day of trades (agg_trade rows with a price column) was traded at: of `newest`, the
    increment of the newest stored terms, and of its tenths, hundredths and so on, the coarsest that all but at most
    `STRAY` of the day's prices sit on, then the greatest common divisor of `newest` and the prices on it. The terms
    are observed at import and an increment changes over a contract's history (BTCUSDT 0.01 to 0.10 on 2022-02-15,
    SOLUSDT 0.001 to 0.01 on 2024-10-14), so the newest alone is too coarse for earlier days; the prices alone could be
    too coarse on a thin day. The stray share is for fills off the day's grid: orders resting from before a change
    (SOLUSDT: 47% of the change day's trades, 9.5% the day after, 0.2% three months on) and prints off any grid
    (BTCUSDT 2023-06: up to 90 a day of about a million). An exact divisor of every price took each such day to the
    finer increment, so a stale side was pushed a tenth of the book's increment; a day traded at the finer increment
    leaves most of its prices off a coarser one (83% off 0.10 on BTCUSDT's 0.01 days), and a change day keeps the
    finer one unless it was in effect for little of the day. `newest` itself without trades, or when it is finer than
    the stored scale (derive refuses that where it pushes)."""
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
           readings: dict) -> Iterator[pa.RecordBatch]:
    """The best bid/ask states of one day's aggTrades (agg_trade rows, batch by batch): (agg_trade_id, ts, bid, ask)
    rows at every change, a batch of them per batch read, continuing `state` (updated in place once the day is read);
    `readings` gets the day's. Refuses a sequence gap, a time reversal, a non-positive price, or, where a stale side
    is pushed, a price increment finer than the stored scale or one that would push the bid to zero or below (never
    clamped): once the day is read, the first of these in that order
    (a day held whole once took more than the import's memory, so it is read batch by batch and the refusal waits)."""
    if not isinstance(tick, Decimal) or tick <= 0:
        raise refuse("SOURCE_SHAPE", f"{label}: price increment {tick} is not positive", missing=(label,))
    units = tick.scaleb(files.TRADE_SCALE)
    step = int(units) if units == units.to_integral_value() else None
    faults: dict[int, Exception] = {}  # by precedence: 0 sequence gap, 1 time reversal, 2 price, 3 scale
    before: tuple[int, int, int, int] | None = None  # the day's previous row: agg_trade_id, time, first, last trade id
    trades = minutes = adjustments = changes = 0
    gaps: list[np.ndarray] = []
    bid, ask = state.bid, state.ask
    starts = (0, True)  # the day's first agg_trade_id and whether it follows the day before
    for batch in day:
        if not batch.num_rows:
            continue
        first = before is None
        ids, times = batch.column("agg_trade_id").to_numpy(), batch.column("transact_time").to_numpy()
        firsts, lasts = batch.column("first_trade_id").to_numpy(), batch.column("last_trade_id").to_numpy()
        prices = batch.column("price").to_numpy()
        trades += len(ids)
        # aggtrades.follows, row against row within the day (the batch after the day's row before it) and the day's
        # first row against the day before.
        if before is None:
            joined, at_times, at_firsts, at_lasts = ids, times, firsts, lasts
            starts = (int(ids[0]), aggtrades.follows(state.last_id, state.last_time, state.last_trade, int(ids[0]),
                                                     int(times[0]), int(firsts[0])))
        else:
            joined, at_times, at_firsts, at_lasts = (np.concatenate(([value], column)) for value, column in
                                                     zip(before, (ids, times, firsts, lasts), strict=True))
        steps, moves = np.diff(joined), np.diff(at_times)
        broken = (steps != 1) & ~((steps == 0) & (moves > 0) & (at_firsts[1:] > at_lasts[:-1]))
        if np.any(broken):
            where = int(np.argmax(broken))
            faults.setdefault(0, refuse("SEQUENCE_GAP", f"{label}: aggTrade ids are not contiguous (after agg_trade_id "
                                        f"{int(joined[where])} comes {int(joined[where + 1])})", missing=(label,)))
        if np.any(moves < 0):
            faults.setdefault(1, refuse("SOURCE_SHAPE", f"{label}: transact_time goes backwards", missing=(label,)))
        if np.any(prices <= 0):
            faults.setdefault(2, refuse("SOURCE_SHAPE", f"{label}: a trade price is not positive", missing=(label,)))
        before = (int(ids[-1]), int(times[-1]), int(firsts[-1]), int(lasts[-1]))
        gaps.append(moves)
        minutes += int(np.count_nonzero(np.diff(at_times // 60_000))) + first
        if faults:
            continue  # the rest of the day is read for a refusal that comes first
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
    if not starts[1]:  # named after a break within the day, as a day read whole names it
        faults.setdefault(0, refuse("SEQUENCE_GAP", f"{label}: aggTrade ids are not contiguous (the day starts at "
                                    f"agg_trade_id {starts[0]}, the day before ended at {state.last_id})",
                                    missing=(label,)))
    if faults:
        raise faults[min(faults)]
    assert before is not None
    state.bid, state.ask = bid, ask
    state.last_id, state.last_time, state.last_trade = before[0], before[1], before[3]
    spread = np.concatenate(gaps)  # the day's gaps are the one thing held whole: 8 bytes a trade
    del gaps
    readings.update({"trades": trades, "quote_changes": changes, "stale_side_adjustments": adjustments,
                     "minutes_with_trades": minutes,
                     "trade_gap_max_ms": int(spread.max()) if len(spread) else 0,
                     "trade_gap_p99_ms": int(np.percentile(spread, 99, overwrite_input=True)) if len(spread) else 0})


# market.import_quotes: best bid/ask inferred from the stored complete aggTrades under RULE

def import_quotes(profile: dict, month: date, cache_root: Path, symbols: list[str] | None = None, log=print) -> dict:
    """market.import_quotes: one ended UTC month of inferred best bid/ask (RULE) of `symbols` (default: the
    month's universe members), one file per contract, never written again (store.import_contracts). The trades are
    the contract's agg_trade file of the month, which must be held (TRADES_NOT_HELD). Every state change is stored:
    thinning to per-second extremes moves a liquidation to the second's adverse extreme up to a second late
    (measured), so there is no thinned form."""
    def run(market: files.Market, scope: list[str] | None, start_ms: int, end_ms: int) -> dict:
        return _import_quotes(market, month, start_ms, end_ms, Path(cache_root), scope, log)
    return store.import_contracts(profile, month, symbols, store.closed_month, run,
                                  "the market holds no bars yet; quotes need the contracts' terms")


def _import_quotes(market: files.Market, month: date, start_ms: int, end_ms: int, cache: Path,
                   scope: list[str] | None, log) -> dict:
    label = f"{month:%Y-%m}"
    if scope is None:
        scope = sorted(store._members(market, month))
        if not scope:
            raise refuse("UNIVERSE_UNKNOWN",
                         f"{label} has no universe members in the market; import its bars first or name --symbols",
                         missing=(label,))
    stored = [symbol for symbol in scope if files.entries(market, "quote", [symbol], start_ms, end_ms)]
    if stored:
        raise refuse("MONTH_EXISTS", f"the market already holds {label} quotes of {stored}", missing=(label,))
    jobs = []
    for symbol in scope:
        # The newest terms cap each day's increment (`increment`).
        found = instrument.history(market, symbol)
        if not found:
            raise refuse("TERMS_UNKNOWN", f"{symbol}: the market holds no contract terms", missing=(symbol,))
        if not files.entries(market, "agg_trade", [symbol], start_ms, end_ms):
            raise refuse("TRADES_NOT_HELD",
                         f"{symbol}: the market holds no {label} aggTrades, which the quotes are inferred from; import "
                         "them first", missing=(symbol,))
        jobs.append({"root": str(market.root), "symbol": symbol, "cache": str(cache), "start": start_ms, "end": end_ms,
                     "tick": found[-1]["price_increment"],
                     "trades": files.entries(market, "agg_trade", [symbol], start_ms - DAY, end_ms),
                     "earlier": store.earlier_file(market, "quote", symbol, start_ms)})
    return {"through": clock.ms_day(end_ms).isoformat(), "quote_rule": RULE,
            "per_symbol": store.contract_files(market, jobs, quote_month, 1, log)}


def quote_month(job: dict) -> dict:
    """One contract's month of quotes, written as one file: {written, result}. Each day's trades are read from the
    agg_trade files of `trades`, once for the day's price increment (`increment`, capped by `tick`) and once to
    derive. The day before the month carries the inference into it: read from the file holding it, else from its
    archive (the trade import read the same one), else, unpublished for the contract's first quotes, the inference
    starts cold on the first day."""
    symbol, tick, start, end = job["symbol"], Decimal(job["tick"]), job["start"], job["end"]
    market = store.worker_market(job)

    def trades(low: int, columns: list[str] = TRADE_COLUMNS) -> Iterator[pa.RecordBatch]:
        """One UTC day's stored trades, row group by row group from the file holding it, read by path: neither the
        month's file nor the day is held whole (BTCUSDT 2021-06 held so took over 3 GB)."""
        for entry in job["trades"]:
            if entry.start_ms < low + DAY and entry.end_ms > low:
                yield from files.file_batches(str(market.root / entry.relative), files.AGG_TRADE, None, low, low + DAY,
                                              columns)

    state = State()
    eve = clock.ms_day(start - DAY).isoformat()
    if any(entry.start_ms < start for entry in job["trades"]):
        eve_tick = increment(trades(start - DAY, PRICE_COLUMNS), tick)
        for _ in derive(trades(start - DAY), eve_tick, state, f"{symbol} {eve}", {}):
            pass
        read_eve = True
    else:
        archive = aggtrades.eve_archive(Path(job["cache"]), symbol, start, job["earlier"])
        if archive is not None:  # parsed twice, never held: once for its increment, once to derive
            eve_tick = increment(aggtrades.batches(archive, symbol, eve, aggtrades.State()), tick)
            for _ in derive(aggtrades.batches(archive, symbol, eve, aggtrades.State()), eve_tick, state,
                            f"{symbol} {eve}", {}):
                pass
        read_eve = archive is not None
    readings = {"trades": 0, "quote_changes": 0, "stale_side_adjustments": 0, "minutes_with_trades": 0,
                "trade_gap_max_ms": 0, "trade_gap_p99_ms": 0}
    written_rows = 0

    def rows():
        # Batch by batch: derive, write, drop (a month of BTCUSDT is tens of millions of states).
        nonlocal written_rows
        for low in range(start, end, DAY):
            day = clock.ms_day(low).isoformat()
            day_readings: dict = {}
            day_tick = increment(trades(low, PRICE_COLUMNS), tick)
            for found in derive(trades(low), day_tick, state, f"{symbol} {day}", day_readings):
                if found.num_rows:
                    yield pa.RecordBatch.from_arrays(
                        [pa.repeat(symbol, found.num_rows), found["ts"], found["agg_trade_id"], found["bid"],
                         found["ask"]], schema=files.QUOTE.schema)
                written_rows += found.num_rows
            for key, value in day_readings.items():
                readings[key] = max(readings[key], value) if key.startswith("trade_gap") else readings[key] + value

    written = files.write_file(market, "quote", clock.ms_day(start), symbol, rows())
    return {"written": written, "result": {**readings, "rows": written_rows, "eve": read_eve,
                                           "days": (end - start) // DAY}}
