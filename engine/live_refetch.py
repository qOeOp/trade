"""A kline Binance did not push is read once from its REST while engine.boundary still waits for it, so that a short
drop of the market stream at a close does not cost the source that close (#6704).

FETCH_NS after a close, by when Binance's REST gives a closed kline's final values, each kline due at it that has not come is
read: one request of weight 1 each, all of them or, when they do not fit what is left of the minute for public reads
(engine.rest_pace), none; none during a ban. The bar goes the way of a warm-up's (engine.warmup_venue): into the run's
Catalog, from which each instance that waits for it requests it natively, so Nautilus puts it into its cache; the instance then gets it as a pushed one, with the trades and taker buys if it follows them, in the
replay's order (engine.boundary). A Python data client could hand it over at once, but rc7 refuses one beside the Redis cache. A
push that still comes is a repeat (engine.live_bars.bar), which Nautilus would count again in an indicator registered with it:
a run whose source has one reads nothing here. What is not read within the minute is missing, as before.

Only a kline whose last one was pushed is read, so never two closes of a kline in a row: a stream that stays silent is no
stream to trade on, and a kline read here does not show that klines arrive again after a reconnect.
"""
from __future__ import annotations

import functools
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nautilus_trader.model import Bar
from nautilus_trader.persistence import ParquetDataCatalog
from nautilus_trader.trading import Strategy

from engine import binance_ban, boundary, flow, history, klines, rest_pace, strategy as strategy_runtime, warmup
from engine.config import MINUTE_NS, symbol_of
from engine.live_venue import VENUES
from engine.order_rules import native_cache
from engine.warmup_venue import POOL

FETCH_NS = 15 * 1_000_000_000
HANDED = 50  # klines requested at a time: rc7 lists the whole Catalog for every request (engine.warmup_venue.Turns)


@dataclass
class Asked:
    """A kline requested from the Catalog, until the last of `sources` has it."""
    bar: Bar
    row: list
    file: Path
    sources: list


@dataclass
class Refetch:
    close: int = -1  # the latest close looked at
    reading: dict[str, Any] = field(default_factory=dict)  # bar type -> the running read of its kline
    asked: dict[str, Asked] = field(default_factory=dict)  # bar type -> its kline, on its way
    fetched: dict[str, int] = field(default_factory=dict)  # bar type -> the latest close read here


def tick(session, now: int) -> None:
    """From the Observer's 1 s timer: at a close's FETCH_NS read what has not come, then hand over what was read."""
    state, close = session.refetch, now // MINUTE_NS * MINUTE_NS
    if state.close != close:
        if state.reading:  # read too late: missing
            for read in state.reading.values():
                if not read.cancel():  # one still queued would hold back the other reads of POOL
                    read.add_done_callback(_drop)
            session.event("klines_fetched", strict=False, close_ns=state.close, bar_types=[], unread=sorted(state.reading))
            state.reading.clear()
        for asked in state.asked.values():
            asked.file.unlink(missing_ok=True)
        state.asked.clear()
        if now >= close + FETCH_NS:
            state.close = close
            _read(session, close)
    done = [kind for kind, read in state.reading.items() if read.done()][:HANDED - len(state.asked)]
    handed, failed = [], []
    missing = _missing(session, close) if done else set()
    for kind in done:
        read = state.reading.pop(kind)
        if read.exception() is not None:
            failed.append(kind)
        elif kind in missing:
            _ask(session, kind, close, *read.result())
            handed.append(kind)
        else:  # pushed meanwhile
            _drop(read)
    if handed or failed:
        session.event("klines_fetched", strict=False, close_ns=close, bar_types=handed, unread=failed)


def _missing(session, close: int) -> set[str]:
    """The klines due at `close` that a source waits for (engine.boundary.expected), on contracts that trade."""
    connection = session.connection
    return {kind for source in session.sources.values() for kind in boundary.expected(source, close)
            if (symbol := symbol_of(kind)) not in connection.halted
            and symbol not in session.settlement.ended
            and (connection.trading is None or symbol in connection.trading)}


def _read(session, close: int) -> None:
    state, base = session.refetch, VENUES[session.manifest["config"]["environment"]]["rest"]
    if "bars_missing" in session.connection.closed:
        return  # the next start warms up on complete klines
    if any(source.registered_indicators for source in session.sources.values()):
        return
    wanted = sorted(kind for kind in _missing(session, close) if kind not in state.fetched
                    or state.fetched[kind] != close - warmup.period_ns(_parts(kind)[1]))
    if not wanted:
        return
    cache = native_cache(session.any_source())
    terms = {kind: cache.instrument(warmup.bar_type(*_parts(kind)).instrument_id) for kind in wanted}
    if None in terms.values() or binance_ban.left(base) > 0 or not rest_pace.claim(base, len(wanted)):
        session.event("klines_fetched", strict=False, close_ns=close, bar_types=[], unread=wanted)
        return
    get = functools.partial(klines.get_json, paced=False)
    for kind, instrument in terms.items():
        state.reading[kind] = POOL.submit(_kline, kind, close, (instrument.price_precision, instrument.size_precision),
                                          session.catalog(), session.manifest["config"].get("proxy_url"), get, base)


def _drop(read) -> None:
    """The file of a kline no instance waits for any more."""
    if read.exception() is None:
        read.result()[2].unlink(missing_ok=True)


def _parts(kind: str) -> tuple[str, str]:
    found = strategy_runtime.KLINE_BARS.fullmatch(kind)
    assert found is not None  # engine.boundary.expected names Binance klines only
    return found["iid"], found["period"]


def _kline(kind: str, close: int, precisions: tuple[int, int], catalog: Path, proxy_url: str | None, get,
           base: str) -> tuple[Bar, list, Path]:
    """On POOL: Binance's kline of `kind` that closed at `close`, as its bar and its row, and the bar's file in the Catalog."""
    iid, period = _parts(kind)
    opened = close - warmup.period_ns(period)
    [row] = klines.rows(iid, period, opened, opened, proxy_url, get, base)
    [bar] = klines.to_bars(iid, period, [row], close, precisions)
    return bar, row, catalog / ParquetDataCatalog(str(catalog)).write_bars([bar], start=bar.ts_init, end=bar.ts_init)


def _ask(session, kind: str, close: int, bar: Bar, row: list, file: Path) -> None:
    state = session.refetch
    state.fetched[kind] = close
    sources = [source for source in session.sources.values() if kind in boundary.expected(source, close)]
    state.asked[kind] = Asked(bar, row, file, list(sources))
    at = history.utc(bar.ts_init)
    for source in sources:
        Strategy.request_bars(source, bar.bar_type, start=at, end=at)


def answered(source, bars) -> bool:
    """Whether `bars`, which the source requested, are a kline read here; it gets the bar as a pushed one."""
    state = source._live.refetch
    asked = state.asked.get(str(bars[0].bar_type)) if bars else None
    if asked is None or source not in asked.sources or bars[0].ts_event != asked.bar.ts_event:
        return False
    asked.sources.remove(source)
    if not asked.sources:
        del state.asked[str(asked.bar.bar_type)]
        asked.file.unlink(missing_ok=True)
    bar = asked.bar
    bar = Bar(bar.bar_type, bar.open, bar.high, bar.low, bar.close, bar.volume, bar.ts_event, time.time_ns())
    if _parts(str(bar.bar_type))[1] == "1-MINUTE":
        for actor in history.ACTORS:  # it checks the first live minute
            actor.on_bar(bar)
    source.on_bar(bar)
    if str(bar.bar_type) in strategy_runtime.klines_of(source)["flows"]:
        source.on_data(flow.of_kline(bar, asked.row))
    return True
