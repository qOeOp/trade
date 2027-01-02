"""Native observer callbacks and final source outcome; no duplicate execution state."""
from __future__ import annotations
from collections import Counter
from contextlib import suppress
from decimal import Decimal
from datetime import timedelta
import sys
import time
from nautilus_trader.common import SocketState
from nautilus_trader.core import UUID4
from nautilus_trader.model import (AccountId, BarType, ClientId, OrderSide, OrderStatus, OrderType, PositionChanged,
                                   PositionClosed, PositionOpened, PositionSide, Quantity, StrategyId)
from nautilus_trader.trading import Strategy, StrategyConfig
from engine import binance_ban, live_absent, live_bars, live_brake, live_commands as commands, live_connection, live_held, live_observation, live_refetch, live_settlement
from engine.config import MINUTE_NS, symbol_of
from engine.live_errors import LiveRefusal as Refusal
from engine.live_records import contract, journal, keep, owned, pending_orders
from engine.live_session import CANCEL_RETRY_SECONDS, MARK_SECONDS, Session, STOP_GRACE_SECONDS, STOP_SETTLE_SECONDS
from engine.live_source import native_event, record_native
from engine.live_venue import RETRY_AFTER_LIMIT_SECONDS, VENUES, venue_legs
from engine.order_rules import over_cap

# The periodic native account refresh. rc7's Redis cache appends every account state (about 0.85 KB) to a list it never
# trims and reads whole at each start: every 10 s that is about 2.6 GB a year, every 60 s about 0.45 GB. Each account
# read for entries refreshes it too (engine.live_observation.start_observation), so the native risk engine checks an entry's
# margin against a fresh free balance; the run's own checks read Binance over REST.
ACCOUNT_QUERY_SECONDS = 60
# The closes the STOP path submits on one tick. Pacing keeps a stop's closes, beside the instances' own orders, well
# under the native submit rate (engine.config.MAX_ORDER_SUBMIT_RATE, 300 per 10 s): even with two timer ticks in every
# second that is 100 closes in 10 s, and a stop with N positions flattens in about N/5 seconds. An order over the rate
# is denied locally and never sent; a close denied so is submitted again (engine.live_source).
CLOSES_PER_TICK = 5
# The first close waits this long for the read before it, its wait for room in Binance's minute included, then goes from
# the cache (#6580).
STOP_READ_SECONDS = 10
# The connected read failed or did not end in time: it says nothing about the account.
UNREAD = frozenset({"LIVE_ACCOUNT_UNAVAILABLE", "LIVE_OBSERVATION_STALE"})

def reported(session: Session) -> bool:
    """Whether the source of any start of this run reported a finding of its own (source_outcome's rows)."""
    try:
        rows = journal(session.output)
    except (OSError, ValueError):
        return True  # a damaged journal shows none of them: not taken for a run without
    return any(row.get("event") == "source_findings" and row.get("finding_count", 0) > row.get("entry_gate_findings", 0)
               for row in rows)


def source_outcome(session: Session, cache) -> None:
    """Keep native failures authoritative and label the source's own declared findings. A finding an instance added
    while it handled the entry gate's own denial (engine.live_source) is journalled with the rest and does not fail
    the start: the denial was the product's, and the run goes on after it. Any other fails the run when it ends, not a
    start the control starts again after (the owner, 2027-01-01; #6788): that left its positions without a strategy."""
    if session.mode not in ("run", "finish"):
        return  # Old source failures do not invalidate a later successful flat reconciliation.
    # An entry the entry gate denied in any start (engine.live_connection.deny) is no native failure, nor is a close
    # with nothing left to close.
    excused = live_connection.excused_orders(session)
    denied = session.native_order_failure or any(
        order.status in (OrderStatus.REJECTED, OrderStatus.DENIED) and str(order.client_order_id) not in excused
        for order in cache.orders())
    session.failed = session.failed or denied
    again = session.interrupting or session.rewarming
    if not session.sources:
        session.failed = session.failed or not again and reported(session)
        return
    try:
        found, gated_count = [], 0
        for source in session.sources.values():  # each instance's own findings, in the run's contract order
            part = source.replay_integrity_findings(denied)
            if not isinstance(part, list) or any(not isinstance(value, str) for value in part):
                raise ValueError("invalid source finding shape")
            found += part
            # Of this instance's findings, as many of each text as it added while handling the gate's denials.
            gated_count += sum((Counter(part) & session.gate_findings.get(str(source.strategy_id), Counter())).values())
        session.event("source_findings", strict=False, evidence="source_self_report",
                      denied_or_rejected_native_orders=denied, findings=[value[:1000] for value in found[:100]],
                      finding_count=len(found), entry_gate_findings=gated_count)
        session.failed = session.failed or not again and reported(session)  # this start's row included
    except Exception as exc:
        session.failed = True
        session.event("source_findings", strict=False, evidence="source_self_report",
                      denied_or_rejected_native_orders=denied, failure_type=type(exc).__name__)


def record_missed(session: Session, cache) -> None:
    """Journal the instances' native events the journal lacks (#6578): rc7 hands a strategy only the events of its
    running time, so none hears of what startup reconciliation books, nor of what came after an earlier start's
    strategies had stopped. A fill is known by its trade: one booked again after a kill has a new event ID. A position
    such a fill touched gets the event of its state now."""
    def key(row: dict) -> tuple:
        return (row["client_order_id"], row["trade_id"]) if row.get("type") == "OrderFilled" else (row.get("event_id"),)

    try:
        known = {key(row["native"]) for row in journal(session.output) if row.get("event") == "order"}
    except (OSError, ValueError):
        return  # a damaged journal: nothing is written behind it
    missed = set()
    for order in owned(cache.orders, session.manifest):
        rows = [native_event(event) for event in order.events()]
        # Only what came after the last known one: an acceptance booked again would show an ended order as working.
        for row in rows[max((i + 1 for i, row in enumerate(rows) if key(row) in known), default=0):]:
            missed.add(key(row))
            session.event("order", native=row, strict=False)
    for position in owned(cache.positions, session.manifest):
        fills = position.events()
        found = [(str(fill.client_order_id), str(fill.trade_id)) in missed for fill in fills]
        if any(found):
            kind = PositionClosed if position.is_closed else PositionOpened if found[0] else PositionChanged
            session.event("position", native=native_event(kind.create(position, fills[-1], UUID4(), fills[-1].ts_init)),
                          strict=False)


class Keeper(Strategy):
    """An instance's identity in a start without its source: one that finishes an earlier start's stop (only the STOP
    path's closes) or holds around an open position (only the cancels of inherited entries). Its native order and
    position events are journalled as an instance's are (engine.live_source)."""

    def __new__(cls, session: Session, config: StrategyConfig):
        return super().__new__(cls, config)  # type: ignore[call-arg]  # native: (cls, config)

    def __init__(self, session: Session, config: StrategyConfig):
        super().__init__(config)
        self.session = session

    def on_order_event(self, event):
        record_native(self.session, self, "order", event, stop=False)  # its stop begins once it is verified

    def on_position_event(self, event):
        record_native(self.session, self, "position", event, stop=False)


class Observer(Strategy):
    """Observe native state; only a start with sources (a run's first, or a resumed one on a flat account), or one that
    finishes an earlier start's stop, may exit owned positions."""

    def __init__(self, session: Session):
        super().__init__(StrategyConfig(strategy_id=StrategyId("LIVE-OBSERVER")))
        self.session = session
        self.last_query = 0.0
        self.minute: int | None = None  # the minute of the latest mark price, on the venue's clock

    def on_start(self):
        self.session.started = time.monotonic()
        record_missed(self.session, self.cache)  # before any instance runs: it is registered first
        self.subscribe_socket_state(client_id=ClientId("BINANCE"), priority=100)
        # The first tick runs after start_trader and buffered startup socket events.
        # Source on_start may subscribe/request data, but cannot submit before admission.
        self.clock.set_timer("live-observe", timedelta(seconds=1), callback=self.tick)
        if self.session.mode == "run":
            self.session.connection.awaited, self.session.connection.awaiting = dict.fromkeys(self.session.manifest["symbols"], 0), True
            for symbol in self.session.manifest["symbols"]:
                self.subscribe_mark_prices(contract(symbol))
        if not self.session.check_storage():
            self.session.node.handle().stop()
        elif not self.session.account_verified and not self.session.connection_failed and not self.session.stopping:
            live_settlement.follow(self.session, self.cache)
            live_observation.start_observation(self.session, "connected")

    def on_stop(self):
        if self.minute is not None:
            # The minute the run stops in, so its chart ends where the run did.
            now = time.monotonic()
            self.session.record_minute(self.cache, self.clock.timestamp_ns() // MINUTE_NS * MINUTE_NS,
                                       {symbol: value for symbol, (at, value) in self.session.marks.items()
                                        if now - at < MARK_SECONDS})
        live_connection.discard_observation(self.session)
        self.clock.cancel_timer("live-observe")
        self.unsubscribe_socket_state(client_id=ClientId("BINANCE"))

    def on_socket_state(self, event):
        # Nautilus would log an exception and go on, with entries open over a lost connection (#6934). A stop under way goes on:
        # it admits no entry, and ending the node would leave its closes undone.
        try:
            self._socket_state(event)
        except Exception as exc:
            if self.session.stopping:
                print(f"socket state not taken up: {type(exc).__name__}", file=sys.stderr)
            else:
                self._failed(exc)

    def _socket_state(self, event):
        session = self.session
        session.event("socket_state", strict=False, client_id=str(event.client_id),
                      endpoint=str(event.endpoint), state=str(event.state))
        if session.connection_failed:
            return
        if event.state == SocketState.DISCONNECTED and not session.account_verified:
            if not session.give_back("venue_disconnected"):  # the start was not verified: nothing was admitted
                session.lose_connection("venue_disconnected")
        else:
            live_connection.on_socket_state(session, event)

    def on_mark_price(self, update):
        # Not guarded as on_socket_state is: one failure loses a chart row, and lasting ones end the run by mark_missing, which closes.
        symbol = symbol_of(update.instrument_id)
        minute = update.ts_event // MINUTE_NS
        if self.minute is None or minute > self.minute:
            # The run's result once a minute: a minute's first mark ends the minute before it, valued at the marks it
            # ended with (this contract's own when it had none), as a replay values a minute after its close.
            prices = {name: value for name, (_, value) in self.session.marks.items()}
            prices.setdefault(symbol, update.value)
            self.minute = minute
            self.session.record_minute(self.cache, (minute - 1) * MINUTE_NS, prices)
        self.session.marks[symbol] = (time.monotonic(), update.value)

    def tick(self, _event):
        try:
            self.session.record_kline_events()
            self.session.evidence.flush()
            self.observe()
        except Exception as exc:
            self._failed(exc)

    def _failed(self, exc: Exception) -> None:
        """A check of the runner's own failed. It closes nothing: the ending event first, as in Session.lose_connection."""
        self.session.event("unresolved", failure_type=type(exc).__name__, reason="observer_failure", strict=False)
        self.session.begin_stop("observer_failure")
        # No retry of an ambiguous closing request; retain any venue protection and custody.
        try:
            self.session.cancel_entries("observer_failure")
        finally:
            self.session.node.handle().stop()

    def observe(self):
        session = self.session
        now = time.monotonic()
        if session.connection_failed:
            return
        healthy = session.check_storage()
        session.observe_source_state()
        if not session.account_verified:
            if not healthy or session.observe_stop_intent() and not session.stop_verifies():
                live_connection.discard_observation(session)
                session.node.handle().stop()
                return
            if session.persistence_late:
                return  # nothing is verified, and no source admitted, before the native cache answers
            try:
                if session.account_observation is None:
                    live_observation.start_observation(session, "connected")
                try:
                    snapshot = live_observation.observed_account(session, "connected")
                except Refusal as exc:
                    if exc.code not in UNREAD or not session.give_back("connected_account_unverified"):
                        raise
                    print(str(exc), file=sys.stderr)  # `live logs` shows the line
                    return
                if snapshot is None:
                    return
                commands.verify_connected_account(session, snapshot)
                live_settlement.prove(session, self.cache, snapshot)
                if session.mode in ("run", "finish") and live_connection.phantom(session, self.cache, snapshot):
                    # A start again on a flat account whose reloaded cache still holds a position: its close came
                    # while no process heard it (finding 20261114-25). Nothing of this start is in flight.
                    live_connection.venue_flat_exit(session, self.cache, snapshot)
                session.finish_stop()
            except Exception as exc:
                if isinstance(exc, Refusal):
                    print(str(exc), file=sys.stderr)  # `live logs` shows the line; the event has its code alone
                session.lose_connection("connected_account_unverified", exc)
                return
        if healthy and now - self.last_query >= ACCOUNT_QUERY_SECONDS:
            self.query_account(AccountId(session.manifest["account_id"]))
            self.last_query = now
        if session.mode in ("run", "finish", "held"):
            # A held start settles the SUBMITTED entries it inherited too: one Binance filled while no process heard
            # it would otherwise be cancelled for the whole hold and settled only by the next start (#5248).
            session.follow_submissions(self.cache, now)
            live_absent.tick(session, self.cache, now)
        if not session.observe_stop_intent():
            commands.end_canceled(session, self)
        if not session.observe_stop_intent():  # its source callbacks may stop the run
            live_bars.first_data(session, self.cache, time.time_ns())
            commands.dispatch_entry(session)
            if session.mode == "run":
                live_refetch.tick(session, time.time_ns())
                live_connection.tick(session, self, now)
                session.check_protection(self.cache, now)
                with suppress(Exception):  # a notice only: check_protection just judged whether the cache reads
                    session.check_excess(self.cache, now)
                live_brake.tick(session, session.check_mark(self.cache, now), now)
                rest = VENUES[session.manifest["config"]["environment"]]["rest"]
                if binance_ban.left(rest) > RETRY_AFTER_LIMIT_SECONDS and not (
                        self.cache.positions_open() or pending_orders(self.cache, absent=session.absent.orders)):
                    # rc7 reconciles every 18 s through a ban and cannot be paused (#4039): a run holding nothing ends
                    # this start as an interruption does, and its next start waits for the ban's end (engine.live).
                    session.interrupt_requested.set()
            elif session.mode == "held":
                live_held.held_withdraw(session, self.cache, now)
                live_held.held_tick(session, self.cache, now)
            if not session.observe_stop_intent():
                return
        if getattr(session.account_observation, "purpose", None) != "stop":
            live_connection.discard_observation(session)
        if session.mode == "run" and not session.sources:
            # Stopped before its source was built (engine.live_node): the connected read found the account flat.
            session.native_flat = not (session.persistence_failed or session.journal_failed)
        if (session.mode not in ("run", "finish") or not (session.sources or session.keepers) or session.venue_flat
                or session.stop_venue_flat):
            # Nothing (more) to close: no source, Binance holds nothing (venue_flat_exit), or the closes are done.
            session.node.handle().stop()
            return
        if not (session.interrupting or session.rewarming):
            live_absent.take_back(session, now)
        positions = owned(self.cache.positions_open, session.manifest)
        pending = owned(lambda strategy_id: pending_orders(self.cache, strategy_id, session.absent.orders), session.manifest)
        entries = [order for order in pending if not order.is_reduce_only]
        session.cancel_open(self.cache, live_absent.cancelable(session, entries), now)
        if session.interrupting or session.rewarming:
            # Positions and their reduce-only exchange orders stay; only entries, which nothing would protect, go.
            timed_out = session.stop_at is not None and now - session.stop_at > STOP_GRACE_SECONDS
            session.awaiting_cancels = session.interrupting and bool(entries) and not timed_out
            if not entries or timed_out and session.interrupting and all(order.venue_order_id is None for order in entries):
                # An entry Binance never answered is the next start's to follow (Session.follow_submissions, #6605).
                session.node.handle().stop()
            elif timed_out:
                session.failed = True
                session.event("unresolved", reason="interrupt_entry_timeout", strict=False)
                session.node.handle().stop()
            return
        closing = [order for order in pending if order.is_reduce_only and order.order_type == OrderType.MARKET]
        # The entries and closes in flight get a moment to end, but for an entry proven absent before (#6771); one whose outcome stays unknown then holds back no other
        # position's close (#6707). A position is not closed again while a close of it is in flight.
        waited = [order for order in entries if str(order.client_order_id) not in session.absent.lost or order.venue_order_id is not None]
        session.stop_waited = session.stop_waited or not (waited or closing) or now - session.stop_at > STOP_SETTLE_SECONDS
        filled = {str(found.id): entered(self.cache, found) for found in positions}
        # The positions a close is in flight for: every one of its contract when it names none.
        named = [(self.cache.position_id(order.client_order_id), order) for order in closing]
        busy = {str(found.id) for found in positions for at, order in named
                if at == found.id or at is None and order.instrument_id == found.instrument_id}
        # No answer is taken up with one of the stop's own closes in flight: it may show a fill that the cache has not heard.
        # Nor is a position another close is in flight for judged by it.
        held, judged = session.stop_held, [found for found in positions if str(found.id) not in busy]
        if judged and session.stop_waited and not (closing and session.exits):
            held = venue_held(session, judged, filled)
        if session.stop_waited and held is not None:
            for position in [found for found in positions if str(found.id) not in busy
                             and filled[str(found.id)] > session.exits.get(str(found.id), Decimal(-1)) and (
                                 session.mode != "finish" or priced(self, found.instrument_id, now))][:CLOSES_PER_TICK]:
                # Many positions take many ticks; a close sent again gives no more time, one of what filled since does.
                if str(position.id) not in session.closed or str(position.id) in session.exits:
                    session.stop_at = now
                    session.closed.add(str(position.id))
                close_held(session, position, held, filled)
                closing.append(position)
        # What Binance no longer holds of a position (closed outside the run: by hand, a liquidation) is not closed again;
        # what it still held is waited for, and so is a close in flight or sent in this tick.
        left = bool(closing and positions or [found for found in positions if str(found.id) not in session.phantoms
                                              or found.quantity.as_decimal() > session.phantoms[str(found.id)]])
        if session.stop_waited and not left:
            # Binance held nothing at the stop's read: the working orders the cache still holds (a stop that triggered
            # while no event reached the cache) are not there, and their cancels could only be rejected.
            gone = live_connection.phantom(session, self.cache, session.stop_read)
            if not gone:
                session.cancel_open(self.cache, live_absent.cancelable(session, pending), now)
            if entries:
                pass  # one of unknown outcome may still fill: it is asked for until the stop's time runs out
            elif positions and (gone or not pending):
                session.stop_venue_flat = True  # engine.live.start reads Binance again once the node stops (#3727)
                session.node.handle().stop()
                return
            elif not pending:
                session.native_flat = not (session.persistence_failed or session.journal_failed)
                session.node.handle().stop()
                return  # also past the grace, which an order's proof or the last close's fill can be
        if session.stop_at is not None and now - session.stop_at > STOP_GRACE_SECONDS and (
                left or not live_absent.awaited(session, self.cache, pending)):
            session.failed, session.unsettled = True, [str(order.client_order_id) for order in entries]
            session.event("unresolved", reason="native_exit_timeout" if left or not entries else "entry_unsettled", strict=False,
                          **({"client_order_ids": session.unsettled} if entries else {}))
            session.node.handle().stop()


def unsettled(session: Session, reader) -> dict:
    """What the ending event says of the entries that still had no end when the stop's time ran out (#6707): their
    client order IDs, and what one last account read shows of the account: the positions short of stops and the entry
    orders still working (engine.live_held.held_cover), each None when it could not be read. `live logs` shows it."""
    if not session.unsettled:
        return {}
    found: dict = {"client_order_ids": session.unsettled, "positions": None, "entries": None}
    try:
        snapshot = reader.snapshot(session.manifest["symbols"])
        found["observation"] = keep(session.output, "final-account", snapshot)
        cover = live_held.held_cover(snapshot)
        found.update(positions=cover["positions"], entries=cover["entries"])
    except Exception as exc:  # the run is over either way
        found["read_failure"] = type(exc).__name__
    print(f"the outcome of these entries is unknown: {', '.join(session.unsettled)}; Binance now shows positions without "
          f"enough stops: {found['positions']}, entry orders: {found['entries']} (None: not read)", file=sys.stderr)
    return found


def priced(observer, instrument_id, now: float) -> bool:
    """Whether the native risk engine can value a market order on the contract: it reads the cached quote, trade or bar
    and denies the order without one. A finishing start follows no market data, so it asks for the latest bars, again
    every CANCEL_RETRY_SECONDS until they are there."""
    bars = BarType.from_str(f"{instrument_id}-1-MINUTE-LAST-EXTERNAL")
    if observer.cache.bar(bars) is not None:
        return True
    if now - observer.session.priced.get(str(instrument_id), float("-inf")) >= CANCEL_RETRY_SECONDS:
        observer.session.priced[str(instrument_id)] = now
        observer.request_bars(bars, limit=2)
    return False


def entered(cache, position) -> Decimal:
    """How much the entries of a position have filled so far, by their orders: rc7 opens a position again under its ID
    when its entry fills more after the close, and its own events and quantities then begin anew."""
    return sum((order.filled_qty.as_decimal() for order in cache.orders_for_position(position.id)
                if order.side == position.entry), Decimal(0))


def venue_held(session, positions: list, filled: dict) -> dict | None:
    """How much of each of `positions` Binance still holds, read once before the STOP path's first close (re-judge
    C-140, doctor 20261114-25): a leg closed outside the run (by hand, a liquidation) is still open in the native
    cache, and a close of it from there can only be rejected. The run's positions on a contract and side take
    Binance's quantity there in turn; what an entry adds after the read was asked for (`filled`: entered of each) is not
    in question. None while the read is outstanding, for STOP_READ_SECONDS; {} from then on, or when it failed or could not
    be read, which leaves every close to the cache. A later answer still counts: a position it shows smaller is closed
    again, for what Binance holds. The run is never released on this read (engine.live start)."""
    if session.stop_read is not None:
        return session.stop_held
    try:
        if session.account_observation is None:
            session.stop_asked = {str(position.id): filled[str(position.id)] for position in positions}
            live_observation.start_observation(session, "stop")
            session.stop_at = time.monotonic()  # the entries' cancels had the grace until here
        snapshot = live_observation.observed_account(session, "stop")
        if snapshot is None:
            return None if time.monotonic() - session.account_observation.asked <= STOP_READ_SECONDS else {}
        legs = venue_legs(snapshot)
        held = {}
        for position in [found for found in positions if str(found.id) in session.stop_asked]:
            leg = (symbol_of(position.instrument_id), "LONG" if position.side == PositionSide.LONG else "SHORT")
            added = filled[str(position.id)] - session.stop_asked[str(position.id)]
            asked = max(position.quantity.as_decimal() - added, Decimal(0))
            held[str(position.id)] = min(asked, legs.get(leg, Decimal(0)))
            legs[leg] = legs.get(leg, Decimal(0)) - held[str(position.id)]
            if held[str(position.id)] < asked:
                session.exits.pop(str(position.id), None)
    except Exception as exc:
        live_connection.discard_observation(session)
        session.event("stop_read_failed", strict=False, failure_type=type(exc).__name__)
        session.stop_read, session.stop_held = {}, {}
        return {}
    live_connection.discard_observation(session)
    session.stop_read, session.stop_held = snapshot, held
    return held


def close_held(session, position, held: dict, filled: dict) -> None:
    """Close `position` in full, or only what Binance still held of it (venue_held); what it no longer holds is
    journalled once as `venue_closed` and not closed again. A position venue_held did not see closes in full, and one
    closed before only for what its entry filled since: no close covers the same fill twice. None is for
    more than is left by now (#6786). A close
    above the market orders' cap, which Binance refuses (order rule 9), is not sent: it is journalled `close_over_cap`
    and the run fails once the other positions are closed (STOP_GRACE_SECONDS)."""
    owner = session.owner(position.strategy_id)
    key, whole = str(position.id), position.quantity.as_decimal()
    there = min(whole, held.get(key, whole))
    if key in held and (added := filled[key] - session.stop_asked[key]):
        there = min(whole, there + added)
    before, session.exits[key] = session.exits.get(key), filled[key]
    close = there if before is None else min(there, session.exits[key] - before)
    if capped := over_cap(position.instrument_id, close):
        session.failed = True
        session.event("close_over_cap", strict=False, position_id=key, reason=capped)
        return
    if close == whole:
        owner.close_position(position, reduce_only=True)  # the native engine owns the order and its fills
        return
    if there < whole and key not in session.phantoms:
        session.phantoms[key] = whole - there
        session.event("venue_closed", strict=False, position_id=key, native=str(position.quantity), venue=str(there))
    if close:
        side = OrderSide.SELL if position.side == PositionSide.LONG else OrderSide.BUY
        owner.submit_order(owner.order_factory.market(position.instrument_id, side,
                                                      Quantity(close, position.quantity.precision),
                                                      reduce_only=True), position_id=position.id)


Observer.__module__ = "engine.live"
