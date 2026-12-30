"""A kline Binance did not push is read once from its REST while engine.boundary still waits for it, so that a push lost
at a close does not cost the source that close (#6704).

SETTLE_NS after a close, by when Binance's REST gives a closed kline's final values, each kline due at it that has not come is
read: one request of weight 1 each, all of them or none. None when they do not fit what is left of the minute for public reads
(engine.rest_pace), during a ban, or once the weight Binance reports for the IP, another run's included, leaves too little
(Pace): what was read by then is dropped. The bar goes the way of a warm-up's (engine.warmup_venue): into the run's
Catalog, from which each instance that waits for it requests it natively, so Nautilus puts it into its cache; the instance then gets it as a pushed one, with the trades and taker buys if it follows them, in the
replay's order (engine.boundary). A Python data client could hand it over at once, but rc7 refuses one beside the Redis cache. A
push that still comes is a repeat (engine.live_bars.bar), which Nautilus would count again in an indicator registered with it:
a run whose source has one reads nothing here. What a source does not have within the minute is missing, as before, and a
later answer reaches none.

Nothing is read or handed over while entries are closed, as after a drop of a stream: they would open again within the minute
and send what the source decided on it. Only a kline whose last one was pushed is read, so never two closes of a kline in a
row: a stream that stays silent is no stream to trade on.
"""
from __future__ import annotations

import contextlib
import functools
import threading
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
from engine.warmup import MILLISECOND_NS
from engine.warmup_venue import POOL, SETTLE_NS

HANDED = 4  # klines in the Catalog and requested at a time: rc7 lists all of it for every request (engine.warmup_venue.Turns)

USED_HEADER = "X-MBX-USED-WEIGHT-1M"  # on every successful answer: the IP's weight in Binance's current minute, of 2 400
USED = 1400  # these reads take it no further: the rest is for the account's reads (770 beside 1 030 klines) and Nautilus's own


class Pace:
    """What is left to send of a close's reads, and whether Binance's minute still has room for all of it. Each read is counted
    (engine.rest_pace) as it is sent: weight counted and not sent would hide another run in what Binance reports (#6758)."""

    def __init__(self, left: int = 0, base: str = "") -> None:
        self.base, self.left, self.used, self.stopped, self.lock = base, left, 0, False, threading.Lock()

    def start(self) -> None:
        """Before each read, on POOL: at most its few threads' reads are on their way unreported."""
        with self.lock:
            self.stopped = self.stopped or self.used + self.left > USED or binance_ban.left(self.base) > 0 \
                or not rest_pace.claim(self.base, 1)
            if self.stopped:
                raise OSError("not sent: a ban, or too little of Binance's minute is left")
            self.left -= 1

    def heard(self, headers) -> None:
        with self.lock:
            self.used = max(self.used, int(headers.get(USED_HEADER, USED)))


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
    reading: dict[str, tuple[Any, list]] = field(default_factory=dict)  # bar type -> its kline's running read, and who waited
    pace: Pace = field(default_factory=Pace)
    asked: dict[str, Asked] = field(default_factory=dict)  # bar type -> its kline, on its way
    fetched: dict[str, int] = field(default_factory=dict)  # bar type -> the latest close read here
    handed: list[str] = field(default_factory=list)  # since the last klines_fetched event
    failed: list[str] = field(default_factory=list)


def tick(session, now: int) -> None:
    """From the Observer's 1 s timer: at a close's SETTLE_NS read what has not come, then hand over what was read."""
    state, close = session.refetch, now // MINUTE_NS * MINUTE_NS
    if state.close != close:
        _drop(state)  # read or handed over too late: missing
        state.failed += sorted(state.asked)
        _tell(session)
        for asked in state.asked.values():
            _remove(asked.file)
        state.asked.clear()
        if now >= close + SETTLE_NS:
            state.close = close
            _read(session, close)
    _hand(session)
    _tell(session)


def _remove(file: Path) -> None:
    """With its directory: an empty one costs every later request as much as a file (engine.warmup_venue.Turns)."""
    file.unlink(missing_ok=True)
    with contextlib.suppress(OSError):  # another file of the bar type is still there
        file.parent.rmdir()


def _drop(state: Refetch) -> None:
    for read, _ in state.reading.values():
        read.cancel()  # one still queued would hold back the other reads of POOL
    state.failed += sorted(state.reading)
    state.reading.clear()


def _tell(session) -> None:
    """At most once a tick: an event is a write to disk."""
    state = session.refetch
    if state.handed or state.failed:
        session.event("klines_fetched", strict=False, close_ns=state.close, bar_types=state.handed, unread=state.failed)
        state.handed, state.failed = [], []


def _hand(session) -> None:
    """Once every read has been sent, request the klines read, HANDED at a time; each answer calls for more (answered)."""
    state = session.refetch
    if state.pace.stopped:
        _drop(state)
    if state.pace.left or time.time_ns() >= state.close + MINUTE_NS:
        return
    # One no source waits for any more was pushed meanwhile.
    for kind in [kind for kind, (read, _) in state.reading.items() if read.done()]:
        if len(state.asked) >= HANDED:
            return
        read, sources = state.reading.pop(kind)
        if read.exception() is not None:
            state.failed.append(kind)
        elif _trades(session, kind) and (
                waiting := [source for source in sources if kind in boundary.expected(source, state.close)]):
            try:
                _ask(session, kind, waiting, *read.result())
            except OSError:  # the Catalog could not be written
                state.failed.append(kind)


def _trades(session, kind: str) -> bool:
    connection, symbol = session.connection, symbol_of(kind)
    return symbol not in connection.halted and symbol not in session.settlement.ended and (
        connection.trading is None or symbol in connection.trading)


def _missing(session, close: int) -> dict[str, list]:
    """The klines due at `close` and the sources that wait for each (engine.boundary.expected), on contracts that trade."""
    found: dict[str, list] = {}
    for source in session.sources.values():
        for kind in boundary.expected(source, close):
            if _trades(session, kind):
                found.setdefault(kind, []).append(source)
    return found


def _read(session, close: int) -> None:
    state, base = session.refetch, VENUES[session.manifest["config"]["environment"]]["rest"]
    if session.connection.closed:
        return
    if any(source.registered_indicators for source in session.sources.values()):
        return
    missing = _missing(session, close)
    wanted = sorted(kind for kind in missing if kind not in state.fetched
                    or state.fetched[kind] != close - warmup.period_ns(_parts(kind)[1]))
    if not wanted:
        return
    cache = native_cache(session.any_source())
    terms = {kind: cache.instrument(warmup.bar_type(*_parts(kind)).instrument_id) for kind in wanted}
    if None in terms.values() or binance_ban.left(base) > 0 or not rest_pace.claim(base, len(wanted), count=False):
        session.event("klines_fetched", strict=False, close_ns=close, bar_types=[], unread=wanted)
        return
    state.pace = Pace(len(wanted), base)
    get = functools.partial(klines.get_json, paced=False, heard=state.pace.heard)
    for kind, instrument in terms.items():
        state.reading[kind] = POOL.submit(_kline, kind, close, (instrument.price_precision, instrument.size_precision),
                                          session.manifest["config"].get("proxy_url"), get, base, state.pace), missing[kind]


def _parts(kind: str) -> tuple[str, str]:
    found = strategy_runtime.KLINE_BARS.fullmatch(kind)
    assert found is not None  # engine.boundary.expected names Binance klines only
    return found["iid"], found["period"]


def _kline(kind: str, close: int, precisions: tuple[int, int], proxy_url: str | None, get, base: str,
           pace: Pace) -> tuple[Bar, list]:
    """On POOL: Binance's kline of `kind` that closed at `close`, as its bar and its row."""
    pace.start()
    iid, period = _parts(kind)
    opened = close - warmup.period_ns(period)
    [row] = klines.rows(iid, period, opened, opened, proxy_url, get, base)
    [bar] = klines.to_bars(iid, period, [row], close, precisions)
    return bar, row


def _ask(session, kind: str, sources: list, bar: Bar, row: list) -> None:
    state, catalog = session.refetch, session.catalog()
    file = catalog / ParquetDataCatalog(str(catalog)).write_bars([bar], start=bar.ts_init, end=bar.ts_init)
    state.fetched[kind] = state.close
    state.asked[kind] = Asked(bar, row, file, list(sources))
    at = history.utc(bar.ts_init)
    for source in sources:
        Strategy.request_bars(source, bar.bar_type, start=at, end=at)


def answered(source, bars) -> bool:
    """Whether `bars`, which the source requested, are a kline read here; it gets the bar as a pushed one, unless its minute is
    over, the push came, the source went on without either (the system clock may be set back), or entries closed meanwhile."""
    state = source._live.refetch
    if not bars or bars[0].ts_event + MILLISECOND_NS != state.fetched.get(kind := str(bars[0].bar_type)):
        return False  # by ts_event: an answer's ts_init is when it came
    asked = state.asked.get(kind)
    if asked is None or source not in asked.sources:
        return True
    late = time.time_ns() >= state.close + MINUTE_NS or source._live.connection.closed \
        or kind not in boundary.expected(source, state.close)
    asked.sources.remove(source)
    if not asked.sources:
        del state.asked[kind]
        (state.failed if late else state.handed).append(kind)
        _remove(asked.file)
    if late:
        return True
    bar = asked.bar
    bar = Bar(bar.bar_type, bar.open, bar.high, bar.low, bar.close, bar.volume, bar.ts_event, time.time_ns())
    if _parts(kind)[1] == "1-MINUTE":
        for actor in history.ACTORS:  # it checks the first live minute
            actor.on_bar(bar)
    source.on_bar(bar)
    if kind in strategy_runtime.klines_of(source)["flows"]:
        source.on_data(flow.of_kline(bar, asked.row))
    if not asked.sources:
        _hand(source._live)
    return True
