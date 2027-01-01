"""The Paper source: the replay's class around the strategy source, with the live cadence and the journal, and a held
run's stand-in for it (Holder). engine.paper's module docstring says how its data callbacks wait for the fills their
data caused."""

from __future__ import annotations

from contextlib import suppress
import functools
import itertools
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from collections.abc import Callable

from nautilus_trader.model import BarType, InstrumentId, StrategyId
from nautilus_trader.trading import Strategy

from engine import boundary, delisting, feed, flow, paper_klines, paper_terms, strategy as strategy_runtime, warmup_read, warmup_venue
from engine.order_rules import OrderRules, denied_exiting, violation
from engine.paper_session import Session
from engine.cadence import Cadence
from engine.config import EXECUTION_BAR_MINUTES
from engine.load import LoadedStrategy
from engine import membership as membership_months
from engine import paper_journal

# The order in which data callbacks were held, across strategies (release_before).
SEQUENCE = itertools.count()
HOLDING: dict[int, Any] = {}  # id -> each strategy that may hold a data callback (_hold), so a dispatch reads only them


class PaperClock(strategy_runtime.GuardedClock):
    """A timer which already fired must not be recreated by on_start during recovery."""

    def __getattr__(self, name):
        found = super().__getattr__(name)
        if name not in strategy_runtime.CLOCK_CALLBACK_APIS:
            return found

        def register(*args, **kwargs):
            self._instance._paper_user_timers = True
            return found(*args, **kwargs)
        return register

    def _guard(self, api, callback):
        return boundary.timer(self._instance, super()._guard(api, callback))


def _paper_clock(self):
    return PaperClock(Strategy.clock.__get__(self, type(self)), self)


class _PaperConfigured(boundary.Ordered, warmup_venue.Warming, feed.Feed, delisting.Follows, paper_terms.Waiting, OrderRules,
                       strategy_runtime.Subscriptions):
    """Construct the source's entry class from the paper runner's inputs (the same source arguments as Replay).
    Paper trading streams no trades, so any trade subscription stops the run (TRADES_NOT_SERVED): its orders
    would match the bars, as a replay's in the bar environment. Metrics and index klines come from REST (engine.feed)."""

    _source_constructor_args: tuple[tuple, dict]
    _runner_warmup: tuple[tuple[str, int], ...]
    _runner_funding: int
    _runner_reads_funding: bool

    def __new__(cls, inputs: PaperInputs):
        iid = InstrumentId.from_str(inputs.instrument_id)
        args = (iid, BarType.from_str(f"{iid}-1-MINUTE-LAST-EXTERNAL"))
        strategy_id = StrategyId(inputs.strategy_id)
        kwargs = dict(
            trade_start_ns=inputs.input_start_ns,
            execution_bar_minutes=EXECUTION_BAR_MINUTES,
            strategy_id=strategy_id,
            universe_membership=inputs.universe_membership,  # a Membership, growing month by month
        )
        return strategy_runtime.allocate_strategy(cls, strategy_id, args, kwargs)

    def __init__(self, inputs: PaperInputs):
        self._paper_user_timers = False
        args, kwargs = self._source_constructor_args
        del self._source_constructor_args
        declared = vars(type(self))["_runner_warmup"]
        strategy_runtime.declare(self, declared)
        self._warming_setup(kwargs["strategy_id"], args[0], inputs.warm_at, declared,
                            vars(type(self))["_runner_funding"], inputs.fetch,
                            follows=vars(type(self))["_runner_reads_funding"],
                            reads=inputs.instrument_id in paper_journal.SESSION.working,
                            since=paper_journal.SESSION.since)
        self._runner_feed(inputs.feeds)
        super().__init__(*args, **kwargs)
        strategy_runtime.require_source_config(self, kwargs["strategy_id"])
        self._replay_input_start_ns = inputs.input_start_ns
        self._paper_instrument_id = inputs.instrument_id
        self._runner_membership = inputs.universe_membership
        self._paper_entry_terms = inputs.entry_terms
        self._paper_cadence: dict[str, Cadence] = {}  # instrument ID -> its updates'
        self._paper_held: list = []  # data callbacks waiting for the execution their data caused (release_before)
        self._paper_released_ns = 0  # the clock at the latest dispatch whose held callbacks ran
        self._paper_subscription_changes = False
        strategy_runtime.STRATEGIES[inputs.instrument_id] = self  # type: ignore[assignment]

    def submit_order(self, order, position_id=None, client_id=None, params=None):
        """An entry of a contract outside its membership now is not sent, the journal records it and it ends CANCELED
        (engine.paper_terms); the run goes on and the contract only reduces (coverage U9). An order that breaks the order rules is their breach first,
        before membership and a back-filled bar, as in Live (engine.live_source) and a replay. An order on a
        back-filled bar that cannot wait for T is not sent either: the recovery is refused
        (engine.paper_session.Session.submitted). Any other entry waits for its terms read, unless Nautilus denies it
        or the order rules refuse it now (rule 8 during the warm-up: refused at once, as in a replay, as Live checks an
        entry before its account read; engine.paper_terms). The order rules see every order sent."""
        now = NOW()
        if violation(self, order, position_id, client_id, params):
            return super().submit_order(order, position_id, client_id, params)  # the order rules report it
        if self._paper_ended("order", order):
            return None
        if not order.is_reduce_only and not self._runner_membership.member_at(now):
            return self._paper_wait(order, position_id, client_id, params,
                                    withheld={"code": "PAPER_NOT_A_MEMBER", "ts_ns": now})
        if paper_journal.SESSION.submitted(order):
            return None
        if order.is_reduce_only or denied_exiting(self, order):
            return super().submit_order(order, position_id, client_id, params)
        return self._paper_wait(order, position_id, client_id, params)

    def _paper_missing(self, now: int) -> list[str]:
        return paper_klines.missing(now)

    def _runner_awaits(self, instrument_id: str, since: int) -> bool:
        return paper_klines.awaited(self, instrument_id, since)

    def _paper_ended(self, what: str, order=None) -> bool:
        """Whether Binance delisted the contract (engine.settlement) or had paused it when the run resumed, and `what` is
        journalled as not sent: a replay's engine takes no order after a delisting either, and here the Sandbox would fill
        it at the last price."""
        session = paper_journal.SESSION
        ended = self._paper_instrument_id in session.ended
        if ended:
            paper_journal.journal("entry_not_sent", code="PAPER_INSTRUMENT", instrument_id=self._paper_instrument_id,
                                  reason=("Binance had paused the contract when the run resumed" if self._paper_instrument_id
                                          in session.paused else "Binance delisted the contract") + f"; the {what} is not sent",
                                  client_order_id=None if order is None else str(order.client_order_id))
        return ended

    def _unsent_check(self, kind: str) -> bool:
        """The recovery's gate on the source's cancels and market exit (engine.paper_session.Session.command), and a
        delisted contract's on the exit."""
        return bool(paper_journal.SESSION.command(kind)) or kind == "exit" and self._paper_ended("market exit")

    def close_position(self, position, client_id=None, tags=None, time_in_force=None, reduce_only=None,
                       quote_quantity=None, params=None):
        """A close on a back-filled bar is a MARKET order the recovery refuses; after a refusal none is sent
        (engine.paper_session.Session.command)."""
        if paper_journal.SESSION.command("close") or self._paper_ended("position close"):
            return None
        return super().close_position(position, client_id, tags, time_in_force, reduce_only, quote_quantity, params)

    def subscribe_bars(self, bar_type, *args, **kwargs):
        if paper_journal.SESSION.ready or args or kwargs:
            self._paper_subscription_changes = True
        return super().subscribe_bars(bar_type, *args, **kwargs)

    def subscribe_data(self, data_type, *args, **kwargs):  # a kline's trades and taker buys: fixed as subscribe_bars'
        if data_type.type_name == flow.KIND:
            self._paper_subscription_changes |= paper_journal.SESSION.ready or paper_journal.SESSION.handing is not None
        return super().subscribe_data(data_type, *args, **kwargs)

    def unsubscribe_data(self, data_type, *args, **kwargs):
        if data_type.type_name == flow.KIND:
            self._paper_subscription_changes = True
        return super().unsubscribe_data(data_type, *args, **kwargs)

    def _runner_follow(self, kind: feed.Kind, instrument_id: str, after_ns: int | None = None) -> None:  # fixed as subscribe_bars'
        session = paper_journal.SESSION
        self._paper_subscription_changes |= session.ready or session.handing is not None
        super()._runner_follow(kind, instrument_id, session.feed_after() if after_ns is None else after_ns)

    def _runner_unfollow(self, kind: feed.Kind, instrument_id: str) -> None:
        """Journalled: `paper compare` expects no row after it (crosscheck.fed.compare), as Live does."""
        if (kind.name, instrument_id) in self._runner_followed:
            self._paper_subscription_changes = True  # a recovery's on_start would follow it again
            paper_journal.MARKET.unsubscribed(kind.name, instrument_id)
        super()._runner_unfollow(kind, instrument_id)

    def unsubscribe_bars(self, bar_type, *args, **kwargs):
        self._paper_subscription_changes = True
        return super().unsubscribe_bars(bar_type, *args, **kwargs)

    @paper_journal.mutation
    def _warming_begin(self):
        """Journal the history the source received; a recovering source then loads its saved state. Every source
        gets here once all have warmed (engine.history.begin); they start with the recorder once the recovery's
        checks pass (engine.paper_session.Session.start)."""
        paper_journal.MARKET.warmup(self._paper_instrument_id, self._warming_state()["delivered"])
        session = paper_journal.SESSION
        session.restore_source(self, self._paper_instrument_id)
        session.start(lambda: _begin(self))


@dataclass
class PaperInputs:
    instrument_id: str
    input_start_ns: int  # the run's input start: the replay's trade start and input start alike
    strategy_id: str
    universe_membership: Membership
    warm_at: int  # T of this process's warm-up: the input start, or for a recovery the first minute it can be
    # The warm-up's fetch (fetch_at: engine.warmup_read.fetch into this run's Catalog), what it reads for
    # its sources' subscriptions (engine.index_read.kinds) and, for each entry, the terms Binance's differ in from the market's (TERMS_CHANGED).
    fetch: Callable
    feeds: dict[str, feed.Kind]
    entry_terms: Callable


def fetch_at(instrument_id, at: int, declared, precisions: tuple[int, int], *, catalog: Path, proxy_url: str | None,
             session: Session, **kwargs):
    """engine.warmup_read.fetch, and for a recovery of a contract with working orders the contract's klines of the
    interruption on the same reader thread (engine.paper_session.Session.read_downtime)."""
    found = warmup_read.fetch(instrument_id, at, declared, precisions, catalog, proxy_url,
                              ended=str(instrument_id) in session.ended, **kwargs)
    if str(instrument_id) in session.working and not kwargs.get("prime"):
        session.read_downtime(instrument_id, at, precisions, proxy_url)
    return found


def _begin(source) -> None:
    """Lift the order rule's warm-up gate and run the source's on_start (engine.history.Warming)."""
    warmup_venue.Warming._warming_begin(source)


# The attributes of Nautilus order and position events the live view draws from (fills as markers, working
# orders as price lines, positions as shading); an event without one leaves it out.
EVENT_FIELDS = ("client_order_id", "venue_order_id", "order_side", "order_type", "quantity", "price", "trigger_price",
                "reduce_only", "contingency_type", "parent_order_id", "linked_order_ids", "order_list_id", "tags",
                "time_in_force", "last_qty", "last_px", "commission", "liquidity_side", "trade_id", "position_id",
                "reason", "side", "signed_qty", "avg_px_open", "avg_px_close", "realized_pnl", "opening_order_id",
                "closing_order_id")


def _field(value):
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, list | tuple):
        return [str(item) for item in value]
    return str(value)


def _event_fields(event) -> dict:
    """engine.paper_source._event_fields: an order or position event's journal fields, its repr included."""
    fields = {name: _field(getattr(event, name)) for name in EVENT_FIELDS
              if getattr(event, name, None) is not None}
    return {**fields, "type": type(event).__name__, "instrument_id": str(getattr(event, "instrument_id", "")),
            "ts_event": getattr(event, "ts_event", None), "event": repr(event)}


def dispatch_of(value) -> tuple:
    """The data event a callback came with, the same for every subscriber of one dispatch."""
    return (type(value).__name__, str(getattr(value, "bar_type", None) or getattr(value, "instrument_id", None)),
            getattr(value, "ts_init", None))


def release_before(value) -> None:
    """A data event is being dispatched, so the live runner has processed every execution event and command queued
    before it (engine.paper's docstring): run every strategy's held data callbacks but those of this same dispatch, in
    the order they came. One that raises was recorded by its guard and does not stop the rest."""
    dispatch, due = dispatch_of(value), []
    for key, strategy in list(HOLDING.items()):  # not every source: every contract's mark and funding come here
        kept: list = []
        for index, item in enumerate(strategy._paper_held):  # a chained call waits for a dispatch after the one
            if item[1] == dispatch or item[5] and index or kept and kept[-1][5]:  # before it ran, and so does the rest
                kept.append(item)
            else:
                due.append((item, strategy))
        strategy._paper_held = kept
        if not kept:
            del HOLDING[key]
    for (_, _, held_ns, callback, data, _), strategy in sorted(due, key=lambda pair: pair[0][0]):
        strategy._paper_released_ns = max(strategy._paper_released_ns, held_ns)
        with suppress(Exception):  # engine.strategy.execution_failure recorded it
            callback(strategy, data)


def _hold(self, callback, value, dispatched, *, release: bool = True) -> None:
    """Queue a data callback until the next data dispatch (release_before); `dispatched` is the data that came. Data
    that no dispatch brought (`release` False: a row the Feed hands over from its timer, which rc7's live
    runner takes before the execution events queued with it) releases nothing: it only joins the queue."""
    if release:
        release_before(dispatched)
    clock = Strategy.clock.__get__(self, type(self))
    self._paper_held.append((next(SEQUENCE), dispatch_of(dispatched), clock.timestamp_ns(), callback, value, False))
    HOLDING[id(self)] = self


def _runner_boundary(self, calls, trigger) -> None:
    """The calls engine.boundary releases, in its order: each held as data, the first until the next dispatch and each
    later one until a dispatch after the one before it ran, so it sees the fills that one caused, as in a replay; so
    does the first when a call is held already (a row the Feed hands over on its timer, with no dispatch
    releasing the bar before it). A timer with nothing held runs at once, as a timer does. A longer kline that never came
    is recorded first (engine.paper_klines)."""
    paper_klines.note(self)
    clock, chained = Strategy.clock.__get__(self, type(self)), bool(self._paper_held)
    for call, held in calls:
        if not held and not self._paper_held:
            call()
            continue
        self._paper_held.append((next(SEQUENCE), dispatch_of(trigger), clock.timestamp_ns(),
                                 (lambda call: lambda strategy, data: call())(call), None, chained or not held))
        chained = True
        HOLDING[id(self)] = self


def _late(self, event) -> None:
    """PAPER_RELEASE_LATE: a fill stamped before a dispatch whose held callbacks already ran reached the cache after
    them, so they ran without it."""
    if type(event).__name__ == "OrderFilled" and event.ts_event <= self._paper_released_ns:
        paper_journal.journal("release_late", code="PAPER_RELEASE_LATE", client_order_id=str(event.client_order_id),
                ts_event=event.ts_event, released_ns=self._paper_released_ns)


def _repeated(self, bar) -> bool:
    """An external bar stamped no later than the latest of its type the source had: Binance pushing a closed kline
    again, revised or not (rc7's validate_data_sequence passes an equal stamp). It is journalled and the source does
    not see it, or it decides twice on one bar, as engine.live_bars.bar does for Live. A replay never repeats a
    bar, so this keeps parity. A longer kline received late is journalled first (MarketRows.kline)."""
    paper_journal.MARKET.kline(bar)
    kind = bar.bar_type
    if not (isinstance(kind, BarType) and kind.is_externally_aggregated()):
        return False
    latest = self.__dict__.setdefault("_paper_latest_bar", {})
    previous = latest.get(str(kind))
    if previous is not None and bar.ts_event <= previous:
        paper_journal.journal("bar_repeated", bar_type=str(kind), after_ns=previous, received_ns=bar.ts_event)
        return True
    latest[str(kind)] = bar.ts_event
    return False


def paper_callbacks(strategy_class: type) -> dict:
    """engine.strategy.guarded_callbacks, with MARK and funding at the replay's cadence, every data callback run once
    the fills its data caused are applied, and every order and position event journalled before the source
    sees it."""
    found = strategy_runtime.deferred_start(strategy_runtime.guarded_callbacks(strategy_class))
    source = {name: found.get(name) for name in ("on_mark_price", "on_funding_rate", "on_order_event",
                                                 "on_position_event", "on_data")}
    held = {name: (lambda callback: lambda self, value: _hold(self, callback, value, value))(found[name])
            for name in strategy_runtime.DATA_CALLBACKS
            if found.get(name) and name not in ("on_mark_price", "on_funding_rate", "on_data")}
    on_bar_of = found.get("on_bar") or (lambda self, bar: None)  # every bar is noted as come, handled or not

    def handed(self, bar):
        paper_klines.handed(self, bar)
        on_bar_of(self, bar)

    def on_bar(self, bar):
        release_before(bar)
        if not _repeated(self, bar):
            paper_klines.arrived(self, bar)
            boundary.bar(self, bar, handed)
    held["on_bar"] = on_bar

    def at_cadence(name: str):
        method = source[name]

        def deliver(self, passed, update):
            release_before(update)
            if method is None:
                return
            if name == "on_funding_rate":
                boundary.event(self, passed.ts_event, lambda: method(self, passed), trigger=update)
            else:
                _hold(self, method, passed, update, release=False)
        return Cadence.wrap(name, "_paper_cadence", deliver, release_before)

    on_mark_price, on_funding_rate = at_cadence("on_mark_price"), at_cadence("on_funding_rate")

    def on_data(self, data):
        """A row the Feed hands the source (engine.feed) is journalled as it comes, whether or not the
        source handles it, before it is held: `paper compare` checks it against the archive's as `live compare`
        does (crosscheck.fed.compare). The Feed hands it over on a timer, not a data dispatch, so it
        releases no held callback: one released there could run before the fills its own bar caused."""
        row = getattr(data, "data", None)
        handed = strategy_runtime.fed(data)
        paper_journal.MARKET.fed(data)
        if flow.is_flow(data):
            release_before(row)
            boundary.flow_row(self, data, source["on_data"] or (lambda self, data: None))
        elif source["on_data"] and handed:
            boundary.event(self, data.ts_init, lambda: source["on_data"](self, data), trigger=data)
        elif source["on_data"]:
            _hold(self, source["on_data"], data, data)

    def _status_handed(self, status):
        """A PRE_CLOSE or CLOSE the runner hands the source (engine.delisting), journalled as the recorder journals a native
        status, then held as its on_instrument_status. It comes on the recorder's timer, not a data dispatch, so it
        releases no held callback, as a fed row (on_data above)."""
        paper_journal.journal("instrument_status", instrument_id=str(status.instrument_id), status=repr(status),
                              source="delisting", action=status.action.name, ts_event=status.ts_event)
        if found.get("on_instrument_status"):
            _hold(self, found["on_instrument_status"], status, status, release=False)

    def _warming_settled(self, update):
        """The settlement of T's hour (engine.history, step 6): data like any other, held until the next dispatch."""
        _hold(self, source["on_funding_rate"], update, update)

    def on_order_event(self, event):
        paper_journal.journal("order", strategy_id=str(event.strategy_id), **_event_fields(event))
        _late(self, event)
        if source["on_order_event"]:
            return source["on_order_event"](self, event)

    def on_position_event(self, event):
        paper_journal.journal("position", strategy_id=str(event.strategy_id), **_event_fields(event))
        if source["on_position_event"]:
            return source["on_position_event"](self, event)

    callbacks = {**found, **held, "on_mark_price": on_mark_price, "on_funding_rate": on_funding_rate,
                 "on_order_event": on_order_event, "on_position_event": on_position_event, "on_data": on_data,
                 "_status_handed": _status_handed, "_warming_settled": _warming_settled, "_runner_reads_funding": bool(source["on_funding_rate"])}
    return {**{name: paper_journal.mutation(value) if callable(value) else value for name, value in callbacks.items()},
            "clock": property(_paper_clock), "_runner_boundary": _runner_boundary}


@functools.cache
def paper_class(loaded: LoadedStrategy) -> type:
    return type(f"PaperExternal_{loaded.content_hash}_{loaded.entry_class}", (_PaperConfigured, loaded.strategy_class),
                {"__module__": __name__, "_runner_warmup": loaded.warmup,
                 "_runner_funding": loaded.funding,
                 **paper_callbacks(loaded.strategy_class)})


class Holder(Strategy):
    """A held start's stand-in for the source of one contract (engine.paper_session, held): the source's strategy ID
    and native configuration, so the restored orders' events reach it and it can cancel them (2026-11-17 probe), and
    nothing of the source. At T + SETTLE_NS it reads the interruption's klines of its contract when that holds a
    restored order (Session.read_downtime, retried as a warm-up until T + DEADLINE_NS; what it cannot read fails the
    check), then joins the start barrier. Once every restored order is proven untouched it withdraws the entries it
    inherited (working orders that are not reduce-only), as Live's held start does, and places nothing."""

    def __new__(cls, inputs: PaperInputs, proxy_url: str | None = None):
        return Strategy.__new__(cls, strategy_runtime.source_config(StrategyId(inputs.strategy_id)))  # type: ignore[call-arg]

    def __init__(self, inputs: PaperInputs, proxy_url: str | None = None):
        super().__init__()
        self._paper_instrument_id = inputs.instrument_id
        self._paper_proxy_url = proxy_url
        self._paper_held: list = []  # no data callback is ever held (the cut reads it)
        self._paper_reader: threading.Thread | None = None
        strategy_runtime.STRATEGIES[inputs.instrument_id] = self

    @paper_journal.mutation
    def on_start(self):
        session = paper_journal.SESSION
        if self._paper_instrument_id not in session.working:
            return session.start(self._held_begin)
        when = session.warm_at + warmup_venue.SETTLE_NS
        if self.clock.timestamp_ns() >= when:
            return self._held_read()
        self.clock.set_time_alert_ns("held-read", when, self._held_read)

    @paper_journal.mutation
    def _held_read(self, _event=None):
        session, iid, proxy_url = paper_journal.SESSION, self._paper_instrument_id, self._paper_proxy_url
        instrument = self.cache.instrument(InstrumentId.from_str(iid))

        def work():
            if instrument is None:
                return
            try:
                warmup_venue.read_until(lambda: session.read_downtime(iid, session.warm_at, (
                    instrument.price_precision, instrument.size_precision), proxy_url),
                    session.warm_at + warmup_venue.DEADLINE_NS)
            except Exception as exc:  # the minutes stay unread, so the check refuses the recovery
                print(f"Paper held read of {iid} failed: {type(exc).__name__}: {exc}", flush=True)

        self._paper_reader = threading.Thread(target=work, name=f"held-{iid}", daemon=True)
        self._paper_reader.start()
        self.clock.set_timer("held-read-wait", warmup_venue.WAIT, callback=self._held_wait)

    @paper_journal.mutation
    def _held_wait(self, _event=None):
        if self._paper_reader is None or self._paper_reader.is_alive():
            return
        self._paper_reader = None
        self.clock.cancel_timer("held-read-wait")
        paper_journal.SESSION.start(self._held_begin)

    def _held_begin(self):
        for order in self.cache.orders_open():
            if str(order.instrument_id) == self._paper_instrument_id and not order.is_reduce_only:
                self.cancel_order(order.client_order_id)

    @paper_journal.mutation
    def on_order_event(self, event):
        paper_journal.journal("order", strategy_id=str(event.strategy_id), **_event_fields(event))

    @paper_journal.mutation
    def on_position_event(self, event):
        paper_journal.journal("position", strategy_id=str(event.strategy_id), **_event_fields(event))


NOW = time.time_ns  # the instant a membership is read at (a test sets it)


class Membership(membership_months.Membership):
    """A Paper contract's `universe_membership` (engine.membership): read at NOW, journalled with Paper's code."""

    def __init__(self, symbol: str, intervals, known_until_ns: int, months: Path | None):
        super().__init__(symbol, intervals, known_until_ns, months, now=lambda: NOW(),
                         record=lambda kind, **fields: paper_journal.journal(kind, **fields),
                         stale_code="PAPER_MEMBERSHIP_STALE")

