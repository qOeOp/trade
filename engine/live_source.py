"""Reviewed source construction and Live-specific native command/callback boundaries."""
from __future__ import annotations
from collections import Counter
import functools
import hashlib
from pathlib import Path
import time
from datetime import UTC, datetime
from typing import Any
from nautilus_trader.model import BarType, OrderSide, OrderType
from nautilus_trader.trading import Strategy
from engine import boundary, delisting, feed, flow, index_read, strategy as strategy_runtime, unsent, warmup_read, warmup_venue
from engine.live_venue import VENUES
from engine.cadence import Cadence
from engine.config import EXECUTION_BAR_MINUTES, Refusal as ContractRefusal, read_regular_file, read_universe
from engine.live_errors import LiveRefusal as Refusal
from engine import live_absent, live_bars, live_commands as commands, live_connection, live_refetch, live_settlement, live_stops
from engine.live_records import contract, owned, strategy_ids
from engine.live_refused import NOT_TAKEN, lost_alone, nothing_to_close, refused_reduction
from engine.live_session import PendingEntry, Session
from engine import order_rules
from engine.order_rules import CODE, MARKET_EXIT_DENIAL, OrderRules, denied_exiting, native_cache, strategy_ns
from engine.load import LoadedStrategy, load_strategy
from engine.membership import MONTHS, Membership, month_end_ns, opening


def source_for_run(manifest: dict) -> LoadedStrategy:
    identity = manifest["source"]
    path = Path(manifest["strategy_file"])
    return load_strategy(path, identity["entry_class"], identity["source_sha256"])


class LiveClock(strategy_runtime.GuardedClock):
    def _guard(self, api, callback):
        source, inner = self._instance, super()._guard(api, callback)
        guarded = boundary.timer(source, lambda *args, **kwargs: _handing(source._live, None, lambda: inner(*args,
                                                                                                         **kwargs)))
        return lambda *args, **kwargs: None if source._live.observe_stop_intent() else guarded(*args, **kwargs)


class _LiveConfigured(boundary.Ordered, warmup_venue.Warming, feed.Feed, delisting.Follows, unsent.Waiting):
    config: Any
    _runner_orders_allowed: Any  # engine.order_rules.OrderRules, after this class in the source's bases
    _runner_submit_held: Any
    _source_constructor_args: tuple[tuple, dict]
    _runner_reads_funding: bool

    def __new__(cls, session, loaded, symbol, start, membership):
        iid = contract(symbol)
        args = (iid, BarType.from_str(f"{iid}-1-MINUTE-LAST-EXTERNAL"))
        kwargs = dict(
            trade_start_ns=start, execution_bar_minutes=EXECUTION_BAR_MINUTES,
            strategy_id=strategy_ids(session.manifest)[symbol],
            universe_membership=membership)
        return strategy_runtime.allocate_strategy(cls, kwargs["strategy_id"], args, kwargs)

    def __init__(self, session: Session, loaded: LoadedStrategy, symbol: str, start: int, membership: Membership):
        self._live = session
        self._live_symbol = symbol  # the instance's own contract: it orders on nothing else (engine.order_rules)
        args, kwargs = self._source_constructor_args
        del self._source_constructor_args
        self._runner_membership = kwargs["universe_membership"]
        strategy_runtime.declare(self, loaded.warmup)
        self._warming_setup(kwargs["strategy_id"], args[0], kwargs["trade_start_ns"], loaded.warmup, loaded.funding,
                            functools.partial(warmup_read.fetch, catalog=session.catalog(),
                                              proxy_url=session.manifest["config"].get("proxy_url"),
                                              base=VENUES[session.manifest["config"]["environment"]]["rest"]),
                            follows=self._runner_reads_funding)
        self._runner_feed(index_read.kinds(loaded.metrics, session.manifest["config"].get("proxy_url")))
        super().__init__(*args, **kwargs)
        self._replay_input_start_ns = kwargs["trade_start_ns"]
        self._live_cadence: dict[str, Cadence] = {}  # instrument ID -> its updates'
        strategy_runtime.require_source_config(self, kwargs["strategy_id"])
        strategy_runtime.STRATEGIES[str(args[0])] = self  # type: ignore[assignment]  # self is a combined Strategy subclass

    def _runner_unfollow(self, kind: feed.Kind, instrument_id: str) -> None:
        """An unsubscribe of rows the source followed goes to the evidence pack: `live compare` expects no row after
        it (crosscheck.fed.compare)."""
        if (kind.name, instrument_id) in self._runner_followed:
            self._live.evidence.market("unsubscribed", kind.name, instrument_id)
        super()._runner_unfollow(kind, instrument_id)

    def on_historical_bars(self, bars):
        return None if live_refetch.answered(self, bars) else super().on_historical_bars(bars)

    def submit_order(self, order, position_id=None, client_id=None, params=None):
        commands.require_connection(self._live)
        if not order.is_reduce_only and not self._live.check_storage():
            raise Refusal("LIVE_ENTRY_STOPPED", "new entries require healthy private persistence")
        symbol = self._live_symbol
        if self._live.observe_stop_intent() and not order.is_reduce_only:
            if not self._live.interrupting or self._live.denying:
                raise Refusal("LIVE_ENTRY_STOPPED", "new entries are disabled while Live is stopping")
            # Most often the source's answer to a cancel the interruption itself sent: only this entry is denied, natively,
            # and the run starts again (the owner, 2026-12-30). A breach of the rules is still raised.
            commands.require_order_identity(self._live, order, strategy_ids(self._live.manifest)[symbol])
            self._live_over_with_lost(order, position_id, client_id, params)
            live_connection.deny(self._live, order, "entry_while_interrupted", reason="the run is being interrupted")
            return None
        # Live custody first; engine.order_rules follows (OrderRules comes after this class) and checks the order's
        # shape and contract, as in replay and Paper.
        if order.is_reduce_only:
            commands.require_order_identity(self._live, order, strategy_ids(self._live.manifest)[symbol])
            position = self._live_owned_position(position_id)
            if live_stops.early_stop(self._live, self, order, position, client_id, params):
                return None
            return super().submit_order(order, position_id=position.id, client_id=client_id, params=params)
        pending = PendingEntry(order, functools.partial(self._runner_submit_held, strategy_ns(self)), client_id,
                               self._live.deciding, order_rules.usdt_equity(self), commands.open_result(self))  # rule 5's lead counts from this submit, as in Paper (#4681)
        try:
            if self._live.denying:  # not a new decision, even with entries open (engine.live_connection.deny)
                raise Refusal("LIVE_CONNECTION_UNVERIFIED", "an entry submitted from within a denial's callbacks is refused")
            closed = self._live.account_verified and not live_connection.entries_open(self._live, symbol)
            halted = live_connection.shut(self._live, symbol)
            # Denied natively: with a position of the run held after a missing bar, while this contract is not
            # TRADING (the user, 2026-11-13), or while the account holds what is not the run's (the owner, 2027-01-02; #6933).
            holdable = live_connection.holdable(self._live, symbol)
            foreign = "foreign" in self._live.connection.closed
            denied = closed and not holdable and live_connection.deniable(self._live, symbol) and (halted or foreign or bool(
                owned(native_cache(self).positions_open, self._live.manifest)))
            if closed and not holdable and not denied:
                raise Refusal("LIVE_CONNECTION_UNVERIFIED", f"entries are closed "
                              f"({live_connection.gate_reason(self._live, symbol)}) until the venue and the native "
                              "cache agree again")
            over = self._live_over_with_lost(order, position_id, client_id, params)
            commands.require_entry(self._live, order)
            if over:
                live_connection.deny(self._live, order, "entry_over_with_lost", reason=live_absent.OVER)
                return None
            if not self._runner_membership.member_at(self._warming_clock().timestamp_ns()):
                # Outside its contract's membership at the native clock, where Paper does not send it: denied
                # natively, the run goes on and the contract only reduces (engine.membership).
                live_connection.deny(self._live, order, "entry_outside_membership", reason="not_a_member")
                return None
            if denied and foreign and not halted:
                live_connection.deny(self._live, order, "entry_while_foreign")
                return None
            if denied:
                # Only this entry, which passed every entry check, is denied, natively.
                live_connection.deny(self._live, order, "entry_while_contract_not_trading" if halted
                                     else "entry_while_bars_missing")
                return None
            if denied_exiting(self, order):
                # A replay denies it too; queued, its read's timing would decide whether a real order is sent.
                live_connection.deny(self._live, order, "entry_during_market_exit", reason=MARKET_EXIT_DENIAL)
                return None
            if self._live.connection.awaiting and self._live.deciding is None:
                # Held, it would leave its source, which cannot see it in the native cache, a minute to enter again (#7040).
                live_connection.deny(self._live, order, "entry_before_first_data", reason="first_data")
                return None
            if commands.waiting(self._live, order):
                # Its source, which cannot see that one in the native cache, is told as of any denial; the run goes on.
                live_connection.deny(self._live, order, "entry_while_another_waits", reason="another entry waits")
                return None
            # Again: require_entry may just have found the native cache's answer late, or come.
            if self._live.persistence_late or self._live.account_verified and not live_connection.entries_open(self._live, symbol):
                live_connection.hold(self._live, pending)
            else:
                commands.queue_entry(self._live, pending)
        except Exception as exc:
            if pending not in self._live.pending_entries:
                live_connection.refused(self._live, pending, getattr(exc, "code", type(exc).__name__), str(exc))
            live_connection.refuse_entries(self._live, getattr(exc, "code", type(exc).__name__), str(exc))
            raise

    def _live_over_with_lost(self, order, position_id, client_id, params) -> bool:
        """Check the entry against engine.order_rules, which raises on a breach (_live_breach); True when its only one, the last
        they check, is the limit passed with an entry counted that is proven absent (engine.live_absent)."""
        if (order_rules.violation(self, order, position_id, client_id, params) or "").startswith("the strategy's exposure") and \
                live_absent.only_over_with_lost(self._live, native_cache(self), order, order_rules.usdt_equity(self)):
            return True
        self._runner_orders_allowed(order, position_id, client_id, params)
        return False

    def cancel_order(self, client_order_id, client_id=None, params=None):
        if not params and live_stops.early_cancel(self._live, self, client_order_id):
            return None
        return super().cancel_order(client_order_id, client_id, params)

    def cancel_orders(self, client_order_ids, client_id=None, params=None):
        ids = list(client_order_ids)
        rest = ids if params else [cid for cid in ids if not live_stops.early_cancel(self._live, self, cid)]
        return super().cancel_orders(rest, client_id, params) if rest or not ids else None

    def cancel_all_orders(self, instrument_id, order_side=None, client_id=None, strategy_only=True, params=None):
        if strategy_only and not params:
            found = [order for order in order_rules.unclosed(native_cache(self), {"instrument_id": instrument_id, "strategy_id": Strategy.strategy_id.__get__(self)})
                     if order_side in (None, OrderSide.NO_ORDER_SIDE, order.side)]
            if kept := {order.client_order_id for order in found if live_stops.early_cancel(self._live, self, order.client_order_id)}:
                # Natively it would cancel those too: the others one by one, and the entries that wait unsent.
                self._unsent_cancel(lambda order: order.instrument_id == instrument_id and order_side in (None, OrderSide.NO_ORDER_SIDE, order.side))
                for order in found:
                    if order.client_order_id not in kept and not order.is_pending_cancel:
                        self.cancel_order(order.client_order_id, client_id)
                return None
        return super().cancel_all_orders(instrument_id, order_side, client_id, strategy_only, params)

    def _live_owned_position(self, position_id):
        cache = native_cache(self)
        position = cache.position(position_id) if position_id is not None else None
        if (position is None or not position.is_open
                or position.strategy_id != strategy_ids(self._live.manifest)[self._live_symbol]
                or str(position.account_id) != self._live.manifest["account_id"]
                or position.instrument_id != contract(self._live_symbol)):
            raise Refusal("LIVE_ORDER_OWNERSHIP", "a reduction needs this strategy's current native account position")
        return position

    def _unsent_held(self) -> list[tuple[Any, bool]]:
        own = strategy_ids(self._live.manifest)[self._live_symbol]
        return [(pending.order, pending.order.strategy_id == own)
                for pending in [*self._live.pending_entries, *self._live.source_canceled]]

    def _unsent_cancel(self, match) -> set:
        own = strategy_ids(self._live.manifest)[self._live_symbol]
        return commands.cancel_unsent(self._live, lambda order: order.strategy_id == own and match(order))

    def _unsent_holds(self, instrument_id) -> bool:
        return instrument_id == contract(self._live_symbol)

    def _unsent_check(self, kind: str) -> bool:
        commands.require_connection(self._live)
        return False

    def _unsent_refuse(self) -> None:
        """A cancel the order rules refuse, of an entry that waits unsent, ends the run: none may be sent after it."""
        live_connection.refuse_entries(self._live, CODE, "a strategy cancels only its own orders, without parameters")

    def close_position(self, position, client_id=None, tags=None, time_in_force=None,
                       reduce_only=None, quote_quantity=None, params=None):
        commands.require_connection(self._live)
        current = self._live_owned_position(position.id if position is not None else None)
        return super().close_position(current, client_id, tags, time_in_force, reduce_only, quote_quantity, params)

    def shutdown_system(self, reason=None):
        self._live.begin_stop("source_shutdown", source_reason=str(reason)[:1000] if reason is not None else None)

    def _warming_failed(self, code: str, text: str) -> None:
        """No order went out before the warm-up (engine.order_rules.WARMING): the run stops. The first failure after a
        start to warm up again after a missing bar starts the run once more (the user, 2026-11-13)."""
        live = self._live
        retry = live.warmup_retry and not live.stopping
        live.event("warmup_refused", strict=False, code=code, detail=text[:1000], retry=retry)
        if retry:
            live.warmup_retry, live.warmup_retried, live.rewarming = False, True, True
            live.begin_stop("rewarming")
            return
        live.begin_stop("warmup_failed")

    def _runner_boundary(self, calls, trigger) -> None:
        """What engine.boundary releases: a longer kline that never came closes entries first (kline_lost); a flat run
        then decides on nothing more, neither a bar nor an event due with it (flat_after_gap)."""
        live = self._live
        if live.observe_stop_intent():
            return
        live_bars.kline_lost(live, self)
        if live_bars.flat_after_gap(live, lambda: native_cache(self), self._live_symbol):
            return
        for call, _ in calls:
            call()

    def _warming_begin(self) -> None:
        state = self._warming_state()
        self._live.evidence.market("warmup", state["instrument_id"], state["delivered"])
        self._live.event("warmup", strict=False, at_ns=state["at"])
        self._live.begun = state["at"], time.time_ns()
        warmup_venue.Warming._warming_begin(self)


RATE_LIMITED = "RATE_LIMIT_EXCEEDED"  # Nautilus's reason for an order its risk engine denies over the submit rate


CLOSE_RESENDS = 3  # a close rejected or expired this often is left: the same answer would come again


def resend_close(session, cache, event) -> None:
    """The Observer's close of a position (engine.live_lifecycle) that did not close it is sent again on a later tick:
    one the native submit rate denied, and up to CLOSE_RESENDS times one Binance certainly did not take (NOT_TAKEN;
    re-judge D-155) or ended as expired with some of it unfilled (#6786), so a transient refusal such as a price outside
    PERCENT_PRICE in a fast market does not leave the position open. A denial or rejection itself still fails the run, as
    any other. Only a reduce-only MARKET order that expires is such a close: a stop or an entry of the source is not."""
    name, reason, expired = type(event).__name__, str(getattr(event, "reason", "EXPIRED")), False
    if name == "OrderExpired":
        order = cache.order(event.client_order_id)
        expired = order is not None and order.is_reduce_only and order.order_type == OrderType.MARKET
    rejected = expired or name == "OrderRejected" and reason.startswith(NOT_TAKEN)
    if not (rejected or name == "OrderDenied" and reason == RATE_LIMITED):
        return
    position = str(cache.position_id(event.client_order_id))
    if position not in session.exits or rejected and session.resent[position] >= CLOSE_RESENDS:
        return
    if rejected:
        session.resent[position] += 1
        session.event("close_resent", strict=False, position_id=position, reason=reason)
    del session.exits[position]
    if expired and position in session.stop_held:  # less what this close filled of what Binance held at the stop's read
        session.stop_held[position] -= order.filled_qty.as_decimal()


def refused_alone(session, cache, event) -> bool:
    """Whether an entry, and no reduction, was refused for a cause that costs the run no more than the entry (lost_alone), by Nautilus
    before it was sent or by Binance, which then certainly holds nothing of it: recorded as denied alone, and the run goes on (the
    owner, 2026-12-31; #6845, #6873)."""
    detail = lost_alone(event) if session.mode == "run" else None
    order = cache.order(event.client_order_id) if detail else None
    if detail is None or order is None or order.is_reduce_only:
        return False
    live_connection.record_denial(session, order, detail, reason=str(event.reason))
    return True


def record_native(session, owner, kind: str, event, *, stop: bool) -> None:
    """Journal an instance's native order or position event. A denial the entry gate did not make, or a rejection,
    fails the run (and, with `stop`, begins its stop), but for an entry refused alone (refused_alone) and a close
    with nothing left to close (nothing_to_close); a close that never reached Binance, or expired there, is sent again."""
    name = type(event).__name__
    if kind == "order" and name in {"OrderDenied", "OrderRejected"} and not (
            stop and name == "OrderDenied" and str(event.client_order_id) in session.denied) and not (
            stop and (refused_alone(session, native_cache(owner), event)
                      or nothing_to_close(session, native_cache(owner), event))):
        session.native_order_failure = session.failed = True
        if stop:
            session.begin_stop("native_order_failure")
    if kind == "order" and name in {"OrderDenied", "OrderRejected", "OrderExpired"}:
        resend_close(session, native_cache(owner), event)  # read only here: a dispatching cache is borrowed
    try:
        payload = native_event(event)
    except Exception:
        session.failed = session.journal_failed = True
        if stop:
            session.begin_stop("native_event_encoding")
    else:
        session.event(kind, native=payload, strict=False)


def native_event(event) -> dict:
    encoder = getattr(event, "to_dict", None)
    if callable(encoder):
        return encoder()
    # rc7 position events expose native fields but no Python to_dict method.
    fields = ("account_id", "avg_px_close", "avg_px_open", "closing_order_id", "currency", "duration",
        "entry", "event_id", "instrument_id", "last_px", "last_qty", "opening_order_id", "peak_quantity",
        "position_id", "quantity", "realized_pnl", "realized_return", "side", "signed_qty", "strategy_id",
        "trader_id", "ts_closed", "ts_event", "ts_init", "ts_opened", "unrealized_pnl")
    return {"type": type(event).__name__, **{name: value if isinstance(value, (int, float, bool)) else str(value)
        for name in fields if (value := getattr(event, name, None)) is not None}}


# The bars and fed rows (engine.feed) the source receives go to the evidence pack (engine.live_evidence), whether or not it handles
# them; its warm-up's histories go there as digests when it has warmed (_warming_begin).
RECORDED = {"on_bar": "bar", "on_data": "fed"}


def _gated(name: str, method):
    """The callback, unless a stop was asked for; a bar or fed row it receives is recorded first."""
    kind = RECORDED.get(name)

    def call(self, *args, **kwargs):
        if self._live.observe_stop_intent():
            return None
        if kind == "bar":
            self._live.evidence.market("bar", args[0])
            if live_bars.bar(self._live, args[0], self._live_symbol, boundary.latest(self, args[0].bar_type)):
                return None  # a repeated bar: the source decided on it already
            if live_connection.held_bar(self._live, args[0]):
                return None  # the run ends before the source decides again (engine.live_connection.held_bar)
            if live_bars.flat_after_gap(self._live, lambda: native_cache(self), self._live_symbol):
                return None  # a flat source decides on nothing after a gap: the next start warms it up again
            if method is None:
                return None
            self._live.deciding = args[0]
            try:
                return method(self, *args, **kwargs)
            finally:
                self._live.deciding = None
        elif kind == "fed":
            self._live.evidence.market("fed", args[0])
        return method(self, *args, **kwargs) if method else None
    return call


def _handing(live: Session, bar, call, follows=None):
    """`call`, a callback engine.boundary hands the source when it hands it (a close's later bars and the events due
    with them, or a minute's alert past every gate): nothing once a stop was asked for, nor a `bar` of the type a held
    entry was decided on (engine.live_connection.held_bar: a bar handed after the one that held it); a bar is decided
    on as its own type, what follows it (`follows`: engine.flow) as its kline's, and anything else on no bar."""
    if live.observe_stop_intent() or bar is not None and live_connection.held_bar(live, bar):
        return None
    decided = follows if bar is None else bar
    before, live.deciding = live.deciding, decided
    try:
        return call()
    finally:
        live.deciding = before


def _handed(name: str, method):
    return lambda self, *args, **kwargs: _handing(self._live, args[0] if name == "on_bar" else None,
                                                  lambda: method(self, *args, **kwargs),
                                                  args[0].data if name == "on_data" and flow.is_flow(args[0]) else None)


def _ordered(guarded: dict) -> dict:
    """engine.boundary.callbacks over the source's callbacks, each gated as boundary hands it (`_handed`)."""
    return boundary.callbacks({**guarded, **{name: _handed(name, guarded[name]) for name in boundary.ORDERED
                                             if guarded.get(name)}})


def _live_breach(self, code: str, text: str):
    """A subscription or order command outside the contract is refused at once (engine.strategy, engine.order_rules)."""
    raise ContractRefusal(code, text)


def _deliver(method):
    return lambda self, passed, _: method(self, passed)


def _reported(source, hook) -> list[str] | None:
    """The source's own findings now, from its unguarded hook; None when it cannot say."""
    try:
        found = hook(source, False)
    except Exception:
        return None
    return found if isinstance(found, list) and all(isinstance(value, str) for value in found) else None


def _own_denial(method, hook):
    """`method`, an order callback of the source, measured around the entry gate's own denials. The gate's OrderDenied
    reaches the source so it can end its plan (engine.live_connection.deny), and a source that reports every denied
    order as a finding reports this one too. The denial is known by its client order ID (Session.denied), and what
    the instance's findings gained while it handled that event is counted for the gate (Session.gate_findings):
    engine.live_lifecycle.source_outcome does not fail the start for those. A refused reduction, or a refusal lost_alone names, is measured too:
    one that is a failure fails the run itself. Any other refusal is not measured."""
    def handled(self, event):
        live = self._live
        if hook is None or not (refused_reduction(event) or lost_alone(event) or type(event).__name__ == "OrderDenied"
                                and str(event.client_order_id) in live.denied):
            return method(self, event)
        before = _reported(self, hook)
        try:
            return method(self, event)
        finally:
            try:
                after = _reported(self, hook)
                if before is not None and after is not None:
                    live.gate_findings.setdefault(str(self.strategy_id), Counter()).update(
                        Counter(after) - Counter(before))
            except Exception:
                pass  # the measurement never fails the source's callback; what it missed counts as before
    return handled


def live_source(loaded: LoadedStrategy, session: Session, *, source_module: str = "engine.live") -> dict:
    """One instance of the source per contract of the run that Binance has not delisted for good
    (engine.live_settlement.traded), each trading only its own (the user, 2026-11-13): symbol -> instance. Instances coordinate through state the source shares between them, as in a replay."""
    callbacks = _ordered(strategy_runtime.guarded_callbacks(loaded.strategy_class))
    funding = callbacks.get("on_funding_rate")
    # The settlement of T's hour reaches the source as the stream's would, past the cadence (engine.history, step 6).
    callbacks["_runner_reads_funding"] = funding is not None
    if funding:
        callbacks["_warming_settled"] = _gated("on_funding_rate", funding)
    Cadence.published = functools.partial(warmup_read.published_settlements,
                                           proxy_url=session.manifest["config"].get("proxy_url"),
                                           base=VENUES[session.manifest["config"]["environment"]]["rest"])
    for name in ("on_mark_price", "on_funding_rate"):  # as a replay gives them (engine.cadence)
        if callbacks.get(name):
            callbacks[name] = Cadence.wrap(name, "_live_cadence", _deliver(callbacks[name]))
    for name in (*strategy_runtime.DATA_CALLBACKS, "on_start", "on_historical_data", "on_historical_bars",
                 "on_historical_funding_rates"):
        original = callbacks.get(name)
        if original or name in RECORDED:
            callbacks[name] = _gated(name, original)
    hook = getattr(loaded.strategy_class, "replay_integrity_findings", None)  # the source's own, unguarded
    for name in ("on_order_denied", "on_order_rejected", "on_order_event"):
        if callbacks.get(name):
            callbacks[name] = _own_denial(callbacks[name], hook)
    for name in ("on_order_event", "on_position_event"):
        original = callbacks.get(name)
        def wrapped(self, event, _original=original, _kind=name[3:-6]):
            record_native(self._live, self, _kind, event, stop=True)
            if _original:
                _original(self, event)
            if _kind == "order":
                live_stops.answered_stop(self._live, self, event)
        callbacks[name] = wrapped
    callbacks["clock"] = property(lambda self: LiveClock(Strategy.clock.__get__(self, type(self)), self))
    # type() otherwise infers this extracted module. Preserve the entry point's
    # original definition context, including __main__ for python -m engine.live.
    callbacks["__module__"] = source_module
    callbacks["_runner_breach"] = _live_breach
    # The runner warms the source before its on_start (engine.history.Warming).
    callbacks = strategy_runtime.deferred_start(callbacks)
    combined = boundary.outermost(type(
        "LiveSource_" + loaded.content_hash,
        (strategy_runtime.Subscriptions, _LiveConfigured, OrderRules, loaded.strategy_class), callbacks))
    symbols = live_settlement.traded(session)
    warmup_read.preread_source(loaded, [str(contract(symbol)) for symbol in symbols],  # T follows it
                               session.manifest["config"].get("proxy_url"), VENUES[session.manifest["config"]["environment"]]["rest"])
    # One T for every instance: each is warmed then (engine.warmup_venue), and its input starts with the minute after it.
    start = warmup_read.start(symbols, VENUES[session.manifest["config"]["environment"]]["rest"])
    universe = Path(session.manifest["universe_file"])
    if hashlib.sha256(read_regular_file(universe)).hexdigest() != session.manifest["universe_sha256"]:
        raise Refusal("LIVE_IDENTITY_CHANGED", "the captured universe does not match the manifest")
    # The universe file holds the months to the market day's; each later month comes from the control's month files
    # beside it, as Paper's (engine.membership; live.runs.write_month_locked).
    known = month_end_ns(int(datetime.fromisoformat(session.manifest["market"]["market_day"]).replace(
        tzinfo=UTC).timestamp()) * 10**9)
    intervals = read_universe(universe, symbols)

    def record(kind: str, **fields) -> None:
        session.event(kind, strict=False, **fields)
    return {symbol: combined(session, loaded, symbol, start, Membership(
        symbol, opening(intervals[symbol], start, known), known, universe.parent / MONTHS, now=time.time_ns,
        record=record, stale_code="LIVE_MEMBERSHIP_STALE")) for symbol in symbols}
