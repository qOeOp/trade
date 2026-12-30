"""A kline Binance did not push is read once from its REST while engine.boundary still waits for it, so that a short
drop of the market stream at a close does not cost the source that close (#6704).

FETCH_NS after a close, by when Binance's REST gives a closed kline's final values, each kline due at it that has not come is
read: one request of weight 1 each, all of them or, when they do not fit what is left of the minute for public reads
(engine.rest_pace), none; none during a ban. The bar, and the trades and taker buys of a source that follows them, go into the
native data engine as Nautilus's own Binance client puts a pushed one (Client), so the cache and every instance get
them, in the replay's order (engine.boundary); a push that still comes is a repeat (engine.live_bars.bar). What is not
read within the minute is missing, as before (engine.live_bars).

Only a kline whose last one was pushed is read, so never two closes of a kline in a row: a stream that stays silent is no
stream to trade on, and a kline read here does not show that klines arrive again after a reconnect.
"""
from __future__ import annotations

import functools
import time
from dataclasses import dataclass, field
from typing import Any

from nautilus_trader.live import DataClientConfig
from nautilus_trader.live.clients import DataClient, DataClientFactory
from nautilus_trader.model import Bar

from engine import binance_ban, boundary, flow, klines, rest_pace, strategy as strategy_runtime, warmup
from engine.config import MINUTE_NS, symbol_of
from engine.live_venue import VENUES
from engine.order_rules import native_cache
from engine.warmup_venue import POOL

FETCH_NS = 15 * 1_000_000_000
NAME = "KLINES"


class Client(DataClient):
    """Hands the bars read here to the native data engine; it subscribes to nothing and connects nowhere."""

    async def _connect(self) -> None:
        pass

    async def _disconnect(self) -> None:
        pass


@dataclass
class Refetch:
    client: Any = None
    close: int = -1  # the latest close looked at
    reading: dict[str, Any] = field(default_factory=dict)  # bar type -> the running read of its kline
    fetched: dict[str, int] = field(default_factory=dict)  # bar type -> the latest close read here


def add_client(builder, session) -> None:
    session.refetch = Refetch()

    class Factory(DataClientFactory):
        @staticmethod
        def create(*, name, config, cache, clock):
            session.refetch.client = Client(name=name, config=config, cache=cache, clock=clock)
            return session.refetch.client
    builder.add_data_client(NAME, Factory, DataClientConfig())


def tick(session, now: int) -> None:
    """From the Observer's 1 s timer: at a close's FETCH_NS ask for what has not come, then hand over what was read."""
    state, close = session.refetch, now // MINUTE_NS * MINUTE_NS
    if state is None:
        return
    if state.close != close:
        if state.reading:  # read too late: missing
            for read in state.reading.values():
                read.cancel()  # one still queued would hold back the other reads of POOL
            session.event("klines_fetched", strict=False, close_ns=state.close, bar_types=[], unread=sorted(state.reading))
            state.reading.clear()
        if now >= close + FETCH_NS:
            state.close = close
            _read(session, close)
    done = [kind for kind, read in state.reading.items() if read.done()]
    handed, failed = [], []
    missing = _missing(session, close) if done else set()
    for kind in done:
        read = state.reading.pop(kind)
        row = None if read.exception() is not None else read.result()
        if row is not None and kind not in missing:
            continue  # pushed meanwhile
        try:
            if row is None:
                raise ValueError("Binance has no such kline")
            _hand(session, kind, close, row)
            handed.append(kind)
        except Exception:  # or a row that is not this kline: missing, as if it had not been read
            failed.append(kind)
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
    wanted = sorted(kind for kind in _missing(session, close) if kind not in state.fetched
                    or state.fetched[kind] != close - warmup.period_ns(_parts(kind)[1]))
    if not wanted:
        return
    if binance_ban.left(base) > 0 or not rest_pace.claim(base, len(wanted)):
        session.event("klines_fetched", strict=False, close_ns=close, bar_types=[], unread=wanted)
        return
    get = functools.partial(klines.get_json, paced=False)
    for kind in wanted:
        state.reading[kind] = POOL.submit(_row, kind, close, session.manifest["config"].get("proxy_url"), get, base)


def _parts(kind: str) -> tuple[str, str]:
    found = strategy_runtime.KLINE_BARS.fullmatch(kind)
    assert found is not None  # engine.boundary.expected names Binance klines only
    return found["iid"], found["period"]


def _row(kind: str, close: int, proxy_url: str | None, get, base: str) -> list | None:
    """Binance's row of the kline of `kind` that closed at `close`; None when it has none."""
    iid, period = _parts(kind)
    opened = close - warmup.period_ns(period)
    found = klines.rows(iid, period, opened, opened, proxy_url, get, base)
    return found[0] if found else None


def _hand(session, kind: str, close: int, row: list) -> None:
    """The kline to every instance through the native data engine, then its trades and taker buys if one follows them."""
    state, (iid, period) = session.refetch, _parts(kind)
    source = session.any_source()
    instrument = native_cache(source).instrument(warmup.bar_type(iid, period).instrument_id)
    [read] = klines.to_bars(iid, period, [row], close, (instrument.price_precision, instrument.size_precision))
    bar = Bar(read.bar_type, read.open, read.high, read.low, read.close, read.volume, read.ts_event, time.time_ns())
    state.fetched[kind] = close
    state.client._handle_data(bar)
    if any(kind in strategy_runtime.klines_of(one)["flows"] for one in session.sources.values()):
        state.client._handle_data(flow.of_kline(bar, row))
