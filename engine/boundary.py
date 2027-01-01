"""Paper and Live hand a source its bars, funding, metrics and timers in a replay's order at a minute's close C
(engine.run.market_events): every bar closing at C (stamped C - 1 ms), by the run's order of contracts and, within a
contract, the minute first and then the longer periods, the shorter first; then what is due from C until the next
close. Binance sends each minute and kline as its own message in no fixed order, and a funding update, metrics row or
timer at C comes before them (docs/plans/venue-klines-20261208.zh.md, 5). So the bars closing at C wait until every
bar type the source subscribed to that closes at C has come, and an event due from C on waits for them too. Nothing
waits for what the source did not subscribe to, nor for a type whose close before C did not come (a delisted or
stalled contract; the close at or before a subscription counts as come, as its warm-up history holds it; a source with
`_runner_awaits` says for which longer kline it waits again: Paper, engine.paper_klines.awaited), nor past the
next minute: a clock alert a minute after C hands what C has, and is cancelled once C is handed, so a minute or kline
Binance never sends delays the rest by at most a minute, once (Paper: at each close whose longer kline it waits for). A kline the source also
subscribed the trades and taker buys of (engine.flow; the client sends them right after it) waits for them, however late
it comes, and hands them right after itself; without them within a minute it goes alone, said on stderr, and they are
dropped if they still come. A replay needs none of this; a Paper recovery's back-fill hands
its items in the replay's order itself (`passing`).

What is released goes on through the source's `_runner_boundary(calls, trigger)` if it has one: Paper holds each call
until the fills of the one before are applied (engine.paper_source); Live runs them in order. Each first looks for a
kline that never came (`lost`).
"""
from __future__ import annotations

import functools
import sys
from collections.abc import Callable
from contextlib import contextmanager

from nautilus_trader.trading import Strategy

from engine import flow, strategy as strategy_runtime, warmup
from engine.config import MINUTE_NS
from engine.order_rules import native_cache

STATE = "_runner_closes"  # where a source keeps its state (`_state`)
PASSING = [False]  # a Paper recovery's back-fill: every callback runs as it comes


@contextmanager
def passing():
    PASSING[0] = True
    try:
        yield
    finally:
        PASSING[0] = False


def _state(source) -> dict:
    """Of a source: the latest close of each bar type that came, its waiting bars (close -> [(bar, deliver)]) and events
    ([(close before it, call, held)]), the closes a clock alert is set for, the latest close handed and the latest instant
    seen; of the klines' trades and taker buys (`flows`), per bar type the latest that waits for its kline (close, data,
    deliver), and the latest close handed with or without them (`paired`); `until`: when a late kline goes without them;
    `lost`: missed."""
    return source.__dict__.setdefault(STATE, {"came": {}, "bars": {}, "events": [], "alerts": set(), "handed": -1,
                                       "seen": -1, "flows": {}, "paired": {}, "until": {}, "lost": {}})


@functools.cache
def parts(kind: str) -> tuple[str | None, str | None]:
    """(instrument ID, period) of a Binance kline's bar type; (None, None) for any other."""
    found = strategy_runtime.KLINE_BARS.fullmatch(kind)
    return (found["iid"], found["period"]) if found else (None, None)


def subscribed(source, bar_type, now: int) -> None:
    """The source subscribes to a kline at `now`: its close at or before `now` counts as come, so the first close after
    it is waited for while the source is subscribed (engine.strategy.klines_of)."""
    kind, (_, period) = str(bar_type), parts(str(bar_type))
    if period is not None:
        came, step = _state(source)["came"], warmup.period_ns(period)
        came[kind] = max(came.get(kind, -1), now // step * step)


def pending(source) -> bool:
    """Whether a bar or event waits (a Paper cut and pause wait for it)."""
    found = source.__dict__.get(STATE)
    return bool(found and (found["bars"] or found["events"]))


def bar(source, value, deliver: Callable) -> None:
    """Hand `value` to `deliver(source, value)` in the replay's order."""
    state, close = _state(source), value.ts_event + warmup.MILLISECOND_NS
    kind = str(value.bar_type)
    state["came"][kind] = max(state["came"].get(kind, close), close)
    if kind in strategy_runtime.klines_of(source)["flows"] and not PASSING[0]:
        now = max(state["seen"], Strategy.clock.__get__(source, type(source)).timestamp_ns())
        if close <= state["handed"] or now >= close + MINUTE_NS:  # late: only what follows it is waited for
            state["until"].setdefault(close, now + MINUTE_NS)
    elif PASSING[0] or parts(kind)[1] is None or close <= state["handed"]:
        # a back-fill, a type the run refuses, or late: its close was handed without it
        _hand(source, [(lambda: deliver(source, value), True)], value)
        return
    state["bars"].setdefault(close, []).append((value, deliver))
    _settle(source, state, close, value)


def flow_row(source, data, deliver: Callable) -> None:
    """Hand a kline's trades and taker buys (engine.flow) to `deliver(source, data)` right after the kline."""
    row = data.data
    if PASSING[0]:
        _hand(source, [(lambda: deliver(source, data), True)], row)
        return
    state, kind, close = _state(source), str(row.bar_type), row.ts_event + warmup.MILLISECOND_NS
    if close <= state["paired"].get(kind, -1):
        return  # repeated, or its kline went without it
    state["flows"][kind] = (close, data, deliver)
    if any(str(value.bar_type) == kind for value, _ in state["bars"].get(close, ())):
        _settle(source, state, close, row)


def event(source, at: int, call: Callable[[], object], held: bool = True, trigger=None) -> None:
    """Run `call`, an event due at `at`, after every subscribed bar closing at or before `at` (or once a minute has
    passed). `held`: Paper holds it as data (funding, metrics), unlike a timer. `trigger`: what brought it."""
    state = _state(source)
    if PASSING[0]:
        _hand(source, [(call, held)], trigger)
        return
    state["events"].append((at // MINUTE_NS * MINUTE_NS, call, held))
    _settle(source, state, at, trigger)


def expected(source, close: int) -> set[str]:
    """The klines the source is subscribed to whose latest close to come is the one before `close`, and the longer ones due
    at `close` whose one before was lost that it waits for again (`_runner_awaits`); none once `close` was handed."""
    if close <= _state(source)["handed"]:
        return set()
    came, again, found = _state(source)["came"], getattr(source, "_runner_awaits", None), set()
    for kind in strategy_runtime.klines_of(source)["bars"]:
        iid, period = parts(kind)
        if not period or (latest := came.get(kind)) is None:
            continue
        before = close - (step := warmup.period_ns(period))
        if latest == before or again and latest < before and step > MINUTE_NS and close % step == 0 and again(iid, before):
            found.add(kind)
    return found


def latest(source, bar_type) -> int | None:
    """The latest close of `bar_type` that reached the source, at first the close at or before its subscription."""
    return _state(source)["came"].get(str(bar_type))


def current(source, now: int, trades: Callable[[str], bool]) -> bool:
    """Whether every kline the source subscribed to that closed by `now` has come, of the contracts that trade (`lost`)."""
    return all((latest(source, kind) or -1) >= now // (step := warmup.period_ns(period)) * step
               for kind in strategy_runtime.klines_of(source)["bars"]
               if (period := parts(kind)[1]) and trades(str(parts(kind)[0])))


def missed(source) -> dict[str, int]:
    """Paper's (engine.paper_klines): bar type -> the latest close of a longer kline the source decided without, until it is
    handed that one or a later one."""
    return _state(source)["lost"]


def behind(source, by: int = -1) -> list[tuple[str, str, int, int]]:
    """The klines longer than a minute subscribed by the source whose close due by the latest close handed, or by `by`, has
    not come: (bar type, instrument ID, latest close that came, close due)."""
    found, handed = [], max(_state(source)["handed"], by)
    for kind in strategy_runtime.klines_of(source)["bars"]:
        iid, period = parts(kind)
        if iid and period and (step := warmup.period_ns(period)) > MINUTE_NS and \
                (came := latest(source, kind)) is not None and came < (due := handed // step * step):
            found.append((kind, iid, came, due))
    return found


def lost(source, trades: Callable[[str], bool], by: int = -1) -> list[tuple[str, str, int, int]]:
    """Those `behind` that Binance should have sent: their contract trades (`trades`, of its instrument ID) and its minutes
    did not stop too. Live and Paper ask before the source decides (engine.live_bars, engine.paper_klines)."""
    found = []
    for kind, iid, came, due in behind(source, by):
        if not trades(iid):
            continue
        minute = native_cache(source).bar(warmup.bar_type(iid, "1-MINUTE"))
        if minute is None or minute.ts_event + warmup.MILLISECOND_NS >= due:
            found.append((kind, iid, came, due))
    return found


def _settle(source, state: dict, now: int, trigger) -> None:
    """Hand, close by close, each close whose subscribed bars all came or that a minute has passed: its bars in the
    replay's order, then the events due from it."""
    state["seen"] = max(state["seen"], now)
    rank = {iid: index for index, iid in enumerate(strategy_runtime.STRATEGIES)}

    def place(value) -> tuple[int, int]:  # among the bars of one close
        iid, period = parts(str(value.bar_type))
        return rank.get(str(iid), len(rank)), warmup.period_ns(str(period))
    calls: list[tuple[Callable, bool]] = []
    while True:
        due = [item for item in state["events"] if item[0] <= state["handed"]]
        state["events"] = [item for item in state["events"] if item[0] > state["handed"]]
        calls += [(call, held) for _, call, held in due]
        closes = set(state["bars"]) | {close for close, _, _ in state["events"]}
        if not closes:
            break
        close = min(closes)
        came = state["bars"].get(close, [])
        kinds, late = {str(value.bar_type) for value, _ in came}, state["until"].get(close)
        follow = kinds & strategy_runtime.klines_of(source)["flows"]
        alone = {kind for kind in follow if state["flows"].get(kind, (-1,))[0] != close}
        until = close + MINUTE_NS if late is None else late
        if not ((late is not None or not expected(source, close)) and not alone or state["seen"] >= until):
            _alert(source, state, until)
            break
        for kind in sorted(alone):
            print(f"{kind}: the kline closing at {close} came without its trades and taker buys within a minute; the "
                  "source gets the bar alone", file=sys.stderr, flush=True)
        state["bars"].pop(close, None)
        state["until"].pop(close, None)
        for value, deliver in sorted(came, key=lambda item: place(item[0])):
            calls.append(((lambda value, deliver: lambda: deliver(source, value))(value, deliver), True))
            kind = str(value.bar_type)
            if kind in follow:
                state["paired"][kind] = close
                if kind not in alone:
                    _, data, handed = state["flows"].pop(kind)
                    calls.append((_follow(source, kind, data, handed), True))
        state["handed"] = max(state["handed"], close)
        if until in state["alerts"]:  # handed before its alert: a timer left would hold a Paper cut
            state["alerts"].discard(until)
            Strategy.clock.__get__(source, type(source)).cancel_timer(f"boundary-{until}")
    if calls:
        _hand(source, calls, trigger)


def _follow(source, kind: str, data, deliver: Callable) -> Callable[[], object]:
    """The hand-over of a kline's trades and taker buys, unless the source unsubscribed from them on its bar."""
    return lambda: deliver(source, data) if kind in strategy_runtime.klines_of(source)["flows"] else None


def _alert(source, state: dict, at: int) -> None:
    """A clock alert at `at` hands what waits for a close a minute before, if nothing came since to hand it."""
    if at in state["alerts"]:
        return
    state["alerts"].add(at)

    def due(event) -> None:
        state["alerts"].discard(at)
        _settle(source, state, at, event)
    RunnerClock(Strategy.clock.__get__(source, type(source)), source).set_time_alert_ns(f"boundary-{at}", at, due)


def _hand(source, calls: list[tuple[Callable, bool]], trigger) -> None:
    hand = getattr(source, "_runner_boundary", None)
    if hand is None:
        for call, _ in calls:
            call()
    else:
        hand(calls, trigger)


class Ordered:
    """Paper's and Live's runner side: notes when the source subscribes to a kline (`subscribed`)."""

    def subscribe_bars(self, bar_type, *args, **kwargs):
        subscribed(self, bar_type, Strategy.clock.__get__(self, type(self)).timestamp_ns())
        return super().subscribe_bars(bar_type, *args, **kwargs)  # type: ignore[misc]


ORDERED = ("on_bar", "on_funding_rate", "on_data")  # the callbacks `callbacks` hands in the replay's order


def callbacks(found: dict) -> dict:
    """Live's bar, funding and fed (engine.feed) callbacks of `found` (engine.strategy.guarded_callbacks) in the replay's order
    (`bar`, `event`); a fed row is due at its ts_init, a funding settlement at its ts_event."""
    ordered = dict(found)
    on_bar = found.get("on_bar") or (lambda self, value: None)  # what is due after a bar waits for it, handled or not
    ordered["on_bar"] = lambda self, value: bar(self, value, on_bar)
    if found.get("on_funding_rate"):
        ordered["on_funding_rate"] = (lambda method: lambda self, update: event(
            self, update.ts_event, lambda: method(self, update)))(found["on_funding_rate"])
    if found.get("on_data"):
        ordered["on_data"] = (lambda method: lambda self, data: event(self, data.ts_init, lambda: method(self, data))
                              if strategy_runtime.fed(data) else flow_row(self, data, method) if flow.is_flow(data)
                              else method(self, data))(found["on_data"])
    return ordered


def timer(source, callback):
    """A timer callback of the source, run in the replay's order (`event`; not held as data by Paper)."""
    def ordered(event_value, *args, **kwargs):
        return event(source, event_value.ts_event, lambda: callback(event_value, *args, **kwargs), held=False,
                     trigger=event_value)
    return receipted("timer", ordered, source)


# Nautilus writes an exception out of a callback to its log and goes on, so one the runner's own code raises around a source
# would end the source's bars and nothing else (#6910): the outermost of what Paper and Live put around it records it.

def receipted(stage: str, call: Callable, source=None) -> Callable:
    """`call`, whose exception leaves a receipt (engine.strategy.execution_failure) unless what it ran left one, and so counts as
    one of the source's own: it stops a Live run, and fails a Paper run's result. `source`: whose call it is, without it the first argument."""
    def receipts() -> int:
        return sum(receipt["count"] for receipt in strategy_runtime.FAILURES)

    @functools.wraps(call)
    def recorded(*args, **kwargs):
        before = receipts()
        try:
            return call(*args, **kwargs)
        except Exception as exc:
            if receipts() == before:
                strategy_runtime.execution_failure(stage, exc, args[0] if source is None else source)
            raise
    return recorded


class RunnerClock(strategy_runtime.GuardedClock):
    """A source's native clock for the runner's own timers on it, each `receipted`."""

    def _guard(self, api: str, callback):
        return receipted(f"{api}:{getattr(callback, '__name__', 'callback')}", callback, self._instance)


def outermost(combined: type, *more: str) -> type:
    """Paper's or Live's class around a source, each native callback it defines and `more` of its own `receipted`."""
    for name in (*(name for name in dir(Strategy) if name.startswith("on_")), *more):
        if (found := getattr(combined, name, None)) is not None and found is not getattr(Strategy, name, None):
            setattr(combined, name, receipted(name, found))
    return combined
