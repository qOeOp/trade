"""Paper and Live hand a source its bars, funding, metrics and timers in a replay's order at a minute's close C
(engine.run.market_events): every bar closing at C (stamped C - 1 ms), by the run's order of contracts and, within a
contract, the minute first and then the longer periods, the shorter first; then what is due from C until the next
close. Binance sends each minute and kline as its own message in no fixed order, and a funding update, metrics row or
timer at C comes before them (docs/plans/venue-klines-20261208.zh.md, 5). So the bars closing at C wait until every
bar type the source subscribed to that closes at C has come, and an event due from C on waits for them too. Nothing
waits for what the source did not subscribe to, nor for a type whose close before C did not come (a delisted or
stalled contract; the close at or before a subscription counts as come, as its warm-up history holds it), nor past the
next minute: a clock alert a minute after C hands what C has, and is cancelled once C is handed, so a minute or kline
Binance never sends delays the rest by at most a minute, once. A replay needs none of this; a Paper recovery's back-fill hands
its items in the replay's order itself (`passing`).

What is released goes on through the source's `_boundary_hand(calls, trigger)` if it has one: Paper holds each call
until the fills of the one before are applied (engine.paper_source); Live runs them in order.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from contextlib import contextmanager

from nautilus_trader.trading import Strategy

from engine import strategy as strategy_runtime, warmup
from engine.config import MINUTE_NS

KLINE = re.compile(r"(?P<iid>.+?)-(?P<period>\d+-(MINUTE|HOUR|DAY))-LAST-EXTERNAL")  # engine.strategy.KLINE_BARS
PASSING = [False]  # a Paper recovery's back-fill: every callback runs as it comes


@contextmanager
def passing():
    PASSING[0] = True
    try:
        yield
    finally:
        PASSING[0] = False


def _state(source) -> dict:
    """The source's kline subscriptions (bar type -> (instrument ID, period, from)), the latest close of each type
    that came, its waiting bars (close -> [(bar, deliver)]) and events ([(close before it, call, held)]), the closes a
    clock alert is set for, the latest close handed and the latest instant seen."""
    return source.__dict__.setdefault("_boundary", {"subscribed": {}, "came": {}, "bars": {}, "events": [],
                                                    "alerts": set(), "handed": -1, "seen": -1})


def _parts(bar_type) -> tuple[str | None, str | None]:
    """(instrument ID, period) of a Binance kline's bar type; (None, None) for any other."""
    found = KLINE.fullmatch(str(bar_type))
    return (found["iid"], found["period"]) if found else (None, None)


def subscribed(source, bar_type, now: int) -> None:
    """A kline subscription of the source from `now` on (engine.strategy.Subscriptions); its close at or before `now`
    counts as come, so the first close after it is waited for."""
    iid, period = _parts(bar_type)
    if period is not None:
        state, step = _state(source), warmup.period_ns(period)
        state["subscribed"][str(bar_type)] = (iid, period, now)
        state["came"][str(bar_type)] = max(state["came"].get(str(bar_type), -1), now // step * step)


def unsubscribed(source, bar_type) -> None:
    _state(source)["subscribed"].pop(str(bar_type), None)


def pending(source) -> bool:
    """Whether a bar or event waits (a Paper cut and pause wait for it)."""
    found = source.__dict__.get("_boundary")
    return bool(found and (found["bars"] or found["events"]))


def bar(source, value, deliver: Callable) -> None:
    """Hand `value` to `deliver(source, value)` in the replay's order."""
    state, close = _state(source), value.ts_event + warmup.MILLISECOND_NS
    kind = str(value.bar_type)
    state["came"][kind] = max(state["came"].get(kind, close), close)
    if PASSING[0] or _parts(value.bar_type)[1] is None or close <= state["handed"]:
        # a back-fill, a type the run refuses, or late: its close was handed without it
        _hand(source, [(lambda: deliver(source, value), True)], value)
        return
    state["bars"].setdefault(close, []).append((value, deliver))
    _settle(source, state, close, value)


def event(source, at: int, call: Callable[[], object], held: bool = True, trigger=None) -> None:
    """Run `call`, an event due at `at`, after every subscribed bar closing at or before `at` (or once a minute has
    passed). `held`: Paper holds it as data (funding, metrics), unlike a timer. `trigger`: what brought it."""
    state = _state(source)
    if PASSING[0]:
        _hand(source, [(call, held)], trigger)
        return
    state["events"].append((at // MINUTE_NS * MINUTE_NS, call, held))
    _settle(source, state, at, trigger)


def _expected(state: dict, close: int) -> set[str]:
    """The subscribed types closing at `close` whose close before it came."""
    return {kind for kind, (_, period, since) in state["subscribed"].items()
            if close > since and close % (step := warmup.period_ns(period)) == 0
            and state["came"].get(kind, -1) >= close - step}


def _settle(source, state: dict, now: int, trigger) -> None:
    """Hand, close by close, each close whose subscribed bars all came or that a minute has passed: its bars in the
    replay's order, then the events due from it."""
    state["seen"] = max(state["seen"], now)
    rank = {iid: index for index, iid in enumerate(strategy_runtime.STRATEGIES)}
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
        if not (_expected(state, close) <= {str(value.bar_type) for value, _ in came}
                or state["seen"] >= close + MINUTE_NS):
            _alert(source, state, close + MINUTE_NS)
            break
        state["bars"].pop(close, None)
        for value, deliver in sorted(came, key=lambda item: (rank.get(str(_parts(item[0].bar_type)[0]), len(rank)),
                                                             warmup.period_ns(str(_parts(item[0].bar_type)[1])))):
            calls.append(((lambda value, deliver: lambda: deliver(source, value))(value, deliver), True))
        state["handed"] = close
        if close + MINUTE_NS in state["alerts"]:  # handed before its alert: a timer left would hold a Paper cut
            state["alerts"].discard(close + MINUTE_NS)
            Strategy.clock.__get__(source, type(source)).cancel_timer(f"boundary-{close + MINUTE_NS}")
    if calls:
        _hand(source, calls, trigger)


def _alert(source, state: dict, at: int) -> None:
    """A clock alert at `at` hands what waits for a close a minute before, if nothing came since to hand it."""
    if at in state["alerts"]:
        return
    state["alerts"].add(at)

    def due(event) -> None:
        state["alerts"].discard(at)
        _settle(source, state, at, event)
    Strategy.clock.__get__(source, type(source)).set_time_alert_ns(f"boundary-{at}", at, due)


def _hand(source, calls: list[tuple[Callable, bool]], trigger) -> None:
    hand = getattr(source, "_boundary_hand", None)
    if hand is None:
        for call, _ in calls:
            call()
    else:
        hand(calls, trigger)


class Ordered:
    """Paper's and Live's runner side: records the source's kline subscriptions (`subscribed`)."""

    def subscribe_bars(self, bar_type, *args, **kwargs):
        subscribed(self, bar_type, Strategy.clock.__get__(self, type(self)).timestamp_ns())
        return super().subscribe_bars(bar_type, *args, **kwargs)  # type: ignore[misc]

    def unsubscribe_bars(self, bar_type, *args, **kwargs):
        unsubscribed(self, bar_type)
        return super().unsubscribe_bars(bar_type, *args, **kwargs)  # type: ignore[misc]


def is_metrics(data) -> bool:
    return type(getattr(data, "data", None)).__name__ == "Metrics"


ORDERED = ("on_bar", "on_funding_rate", "on_data")  # the callbacks `callbacks` hands in the replay's order


def callbacks(found: dict) -> dict:
    """Live's bar, funding and metrics callbacks of `found` (engine.strategy.guarded_callbacks) in the replay's order
    (`bar`, `event`); a metrics row is due at its ts_init, a funding settlement at its ts_event."""
    ordered = dict(found)
    if found.get("on_bar"):
        ordered["on_bar"] = (lambda method: lambda self, value: bar(self, value, method))(found["on_bar"])
    if found.get("on_funding_rate"):
        ordered["on_funding_rate"] = (lambda method: lambda self, update: event(
            self, update.ts_event, lambda: method(self, update)))(found["on_funding_rate"])
    if found.get("on_data"):
        ordered["on_data"] = (lambda method: lambda self, data: event(self, data.ts_init, lambda: method(self, data))
                              if is_metrics(data) else method(self, data))(found["on_data"])
    return ordered


def timer(source, callback):
    """A timer callback of the source, run in the replay's order (`event`; not held as data by Paper)."""
    def ordered(event_value, *args, **kwargs):
        return event(source, event_value.ts_event, lambda: callback(event_value, *args, **kwargs), held=False,
                     trigger=event_value)
    return ordered
