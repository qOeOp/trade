"""A lost Binance connection closes entries; it no longer ends the run.

docs/plans/live-continuous-operation-design-20261110.zh.md §3.2. While any Binance socket is down, and until the venue
and the native cache agree again, entries are closed: working entries are withdrawn. An entry the source submits, or
one still waiting for its account check, is held unsent (docs/plans/live-entry-hold-20261113.zh.md): it is sent once,
unchanged, when the gate reopens within HOLD_NS of its decision and before the source receives another bar of the
type it decided on; otherwise it alone is denied natively and the run goes on (the owner, 2026-12-30; #6605). A gate closed for a reason a check
cannot clear refuses at once and ends the run (rc7's Python Strategy has no native deny_order), except a
missing bar and a contract not TRADING at Binance (the user, 2026-11-13): an entry staged then, and a new one (after a
missing bar, while a position is held), are denied natively through the run's own ExecutionAlgorithm (OrderDenied, which
the source receives), and the run goes on. So is an entry whose own account read finds the clock over its limit or fails
(LIVE_ACCOUNT_UNAVAILABLE; the owner, 2026-12-28), and one its source submits while its market exit runs (the user,
2026-11-25). A run has one instance per contract: a missing bar on any contract closes entries on all of them, and a contract not TRADING closes entries on that contract alone.
Reductions, cancels and closes travel over REST and stay allowed, so the source keeps protecting and exiting its
positions and the Observer can still stop.

Entries reopen only when every socket is connected again and two comparisons of the venue (REST) with the native cache,
COMPARE_SPACING_SECONDS apart, both agree: the strategy's positions and open orders, the account modes, nothing foreign,
and a live bar received since the reconnect with no bar missing. Native reconciliation (open orders every 18 s,
positions every 20 s) repairs what a reconnect's replay misses; two agreeing reads a cycle apart are the barrier rc7 does
not provide. Orders at the venue the cache does not know are canceled at once with every order on the contract, and
entries stay closed for the rest of the run, as they do after a missing bar. An order the cache knows may have changed
after the read and is not unknown: one in flight only disagrees until it settles, and one known only as closed, or by a
former ID, is judged unknown when the next read shows it again. No data is patched, and only a restart's
warm-up (design §3.3, §3.4) rebuilds the source's input. The same comparison runs every PERIODIC_SECONDS while entries are
open, so a feed that looks connected but is dead is found too. While the account is flat, a connection near Binance's
24 h cut is renewed natively between seconds 20 and 40 of a minute, away from the bar boundary.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
import functools
import re
import time
from typing import Any

from nautilus_trader.adapters.binance import decode_binance_futures_client_order_id
from nautilus_trader.model import ClientId, OrderPendingCancel, OrderStatus, PositionSide, TimeInForce
from nautilus_trader.common import SocketState
from nautilus_trader.trading import Strategy

from engine import delisting, live_observation, live_refused, live_settlement, protection
from engine.live_errors import LiveRefusal as Refusal
from engine.config import symbol_of
from engine.live_records import contract as contract_id, journal, keep, owned, pending_orders, strategy_ids
from engine.live_venue import require_account_mode, require_clock, require_flat, require_own_symbol, venue_legs
from engine.order_rules import GTD_MINIMUM_NS, native_cache, stops_held, unclosed, violation
from engine.realtime import RENEW_AFTER_SECONDS, RENEW_SECONDS

COMPARE_SPACING_SECONDS = 31  # while reads are answered, a native check of positions (20 s) and of open orders (18 s) falls between
COMPARE_RETRY_SECONDS = 10
PERIODIC_SECONDS = 300
LOST_SECONDS = 60  # a socket down this long is a notice (design §3.7)
HELD_SECONDS = 600  # entries held closed this long by a failing check is a notice (design §3.2.4)
# Reasons a check can clear; any other reason holds entries closed until the run ends.
LATE = "persistence_late"  # the native cache has not confirmed a write in time (Session.persistence_late)
RECOVERABLE = frozenset({"disconnected", "unverified", LATE})
# Reasons a check cannot clear for which an entry is denied natively and the run goes on (the user, 2026-11-13): a
# missing bar, and the contract not TRADING at Binance, which reopens once it trades again and a check passes.
DENIABLE = frozenset({"bars_missing", "contract_status"})
CONTRACT_SECONDS = 60  # while the contract is not TRADING, its status is read this often
PHANTOM_READS = 10  # flat reads that end a phantom however many failed between them
ORPHAN_NS = 600 * 10**9  # flat after a missing bar, reduce-only orders still at Binance this long: a notice
ORPHAN_SLACK_NS = COMPARE_RETRY_SECONDS * 10**9  # reads PERIODIC_SECONDS apart land a little early or late
HOLD_NS = 60_000_000_000  # an entry is held unsent at most this long after its decision
# Native order states whose venue state may still be changing; a comparison seeing one is not yet consistent.
IN_FLIGHT = frozenset({OrderStatus.SUBMITTED, OrderStatus.PENDING_UPDATE, OrderStatus.PENDING_CANCEL})


@dataclass
class Connection:
    disconnected: dict[str, float] = field(default_factory=dict)  # socket -> when it went down
    connected: dict[str, float] = field(default_factory=dict)  # socket -> when it (re)connected
    closed: dict[str, float] = field(default_factory=dict)  # entry gate: reason -> since
    halted: dict[str, float] = field(default_factory=dict)  # contract not TRADING -> since: its entries are denied
    observation: Any = None  # engine.live_observation.AccountObservation for a comparison
    agreed: int | None = None  # the monotonic_ns of the current check's first agreeing comparison
    suspect: bool = False  # a periodic comparison disagreed; the next one comes soon
    disputes: list[set[str] | None] = field(default_factory=list)  # `disputed` of each disagreeing one since the last agreed
    reconnected: float | None = None  # when the last socket came back; a later bar shows the feed continues
    last_compare: float | None = None
    bars: dict[tuple[str, str], int] = field(default_factory=dict)  # (instance's contract, bar type) -> its latest ts_event
    lost: set[tuple[str, int]] = field(default_factory=set)  # (bar type, close) of each longer kline that never came
    trading: frozenset[str] | None = None  # every contract Binance's latest list shows TRADING (tick)
    bar_since_reconnect: bool = True
    notified: set[str] = field(default_factory=set)
    orphans_since: int | None = None  # monotonic_ns of the first agreeing read finding only reduce-only orders, flat
    phantom_ns: int | None = None  # monotonic_ns of the first read that found Binance flat, the cache not (phantom), since a failed one or an outage
    phantom_reads: int = 0  # how many found it, failed ones between them or not
    held_cover: dict | None = None  # a held start's latest journalled verdict on its positions' stops (held_verdict)
    stale_orders: dict[str, list[list[str]]] = field(default_factory=dict)  # compare's, of the latest complete read
    native_only: dict[str, list[str]] = field(default_factory=dict)  # compare's, of the latest complete read
    unsent_since: float | None = None  # monotonic: entries wait since a late answer of the native cache, and none was sent or denied yet
    withdrawn_ns: int | None = None  # monotonic, when a held start first asked for inherited entries' cancels (held_withdraw)
    withdraw_failed: set[str] = field(default_factory=set)  # entries whose cancel request raised, journalled once


def socket_key(event) -> str:
    return f"{event.client_id} {event.endpoint}"


def reasons(session, symbol: str | None = None) -> set[str]:
    """Why entries on `symbol` are closed: the run's reasons, LATE among them while the native cache's answer is, and
    contract_status while that contract is not TRADING (None: the run's reasons alone)."""
    found = set(session.connection.closed)
    if session.persistence_late:
        found.add(LATE)
    if symbol is not None and symbol in session.connection.halted:
        found.add("contract_status")
    return found


def entries_open(session, symbol: str | None = None) -> bool:
    return not reasons(session, symbol)


def close_entries(session, reason: str, *, withdraw: bool = True, **fields) -> None:
    """Close the gate for `reason`; `withdraw` working entries too when no process is sure to protect a fill."""
    state = session.connection
    if reason in state.closed:
        return
    state.closed[reason] = time.monotonic()
    state.agreed = None
    session.event("entries_closed", reason=reason, strict=False, **fields)
    try:
        if holdable(session):
            hold_queued(session)
        elif deniable(session):
            deny_staged(session, reason)
        else:
            deny_queued(session, reason)
    finally:
        if withdraw:
            session.cancel_entries(reason)


def open_entries(session) -> None:
    state = session.connection
    reasons = sorted(state.closed)
    state.closed.clear()
    state.agreed = None
    state.notified -= {"held"}
    session.event("entries_opened", strict=False, reasons=reasons)
    next_entry(session)  # the held entries, in order, as any queued entry


def holdable(session, symbol: str | None = None) -> bool:
    """The gate is closed only for reasons a check can clear: an entry may wait for it."""
    closed = reasons(session, symbol)
    return bool(closed) and closed <= RECOVERABLE


def deniable(session, symbol: str | None = None) -> bool:
    """The gate is closed for a missing bar or the contract not TRADING and for no other reason a check cannot clear:
    an entry is denied natively and the run goes on (the user, 2026-11-13)."""
    lasting = reasons(session, symbol) - RECOVERABLE
    return bool(lasting) and lasting <= DENIABLE


def deny(session, order, detail: str, held_ns: int | None = None, reason: str | None = None) -> None:
    """Deny an entry natively, never sent: the run's ExecutionAlgorithm gives the source's order OrderDenied in the
    native cache and its callbacks (engine.live_node). That OrderDenied is not a native failure (excused_orders). An
    order the cache already knows, or one submitted from within a denial's callbacks, is refused instead."""
    symbol = symbol_of(order.instrument_id)
    if session.entry_gate is None or session.denying:
        raise Refusal("LIVE_CONNECTION_UNVERIFIED", f"entries are closed ({gate_reason(session, symbol)}) and the "
                                                    "entry cannot be denied natively")
    source = session.any_source()
    if source is not None and native_cache(source).order(order.client_order_id) is not None:
        raise Refusal("LIVE_ORDER_UNSUPPORTED", "an order the native cache already holds is not a new entry")
    deny_natively(session, order, reason or gate_reason(session, symbol))
    session.event("entry_denied", strict=False, detail=detail, reasons=sorted(reasons(session, symbol)),
                  held_ns=held_ns, **entry_fields(order))


def deny_natively(session, order, reason: str) -> None:
    cid = str(order.client_order_id)
    session.denied.add(cid)  # before the call: its callbacks run at once
    session.denying = True
    try:
        session.entry_gate.deny_order(order, reason)
    except BaseException:
        session.denied.discard(cid)
        raise
    finally:
        session.denying = False


# engine.order_rules.violation's answer when a stop holds too much, its last check of an exit. Were the two to differ, a
# stop sent early would end the run as any breach does.
STOPS_OVER = "the working stops of one position hold at most its quantity"
UNANSWERED = frozenset({OrderStatus.INITIALIZED, OrderStatus.SUBMITTED})


def own_stop(order) -> bool:
    return order.is_reduce_only and order.order_type.name in protection.STOP_TYPES


def early_stop(session, source, order, position, client_id, params) -> bool:
    """Deny `order` natively, never sent, when it is a stop that only comes too early: its one breach of the order rules is
    that its position's stops would hold too much, and they would not without those whose cancel Binance has not answered or
    is kept (#6915; the owner, 2027-01-01). The run goes on; the position is short of its stop meanwhile, which
    Session.check_protection bounds. Any other breach, and a stop submitted from within a denial's callbacks, ends the run."""
    if session.mode != "run" or session.stopping or session.entry_gate is None or session.denying or not own_stop(order):
        return False
    cache = native_cache(source)
    if cache.order(order.client_order_id) is not None or violation(source, order, position.id, client_id, params) != STOPS_OVER:
        return False
    canceling = sum((found.leaves_qty.as_decimal() for found in protection.orders_of(cache, position.id)
                     if own_stop(found) and not found.is_closed and (found.status == OrderStatus.PENDING_CANCEL or found.client_order_id in session.early_cancels)), Decimal(0))
    if stops_held(cache, position.id) - canceling + order.quantity.as_decimal() > position.quantity.as_decimal():
        return False
    deny_natively(session, order, "the position's stop is still being canceled")
    session.event("stop_denied", strict=False, symbol=symbol_of(order.instrument_id), position_id=str(position.id),
                  held=str(position.quantity), canceling=str(canceling), **entry_fields(order))
    return True


def early_cancel(session, source, cid) -> bool:
    """Keep the source's cancel of its own stop that Binance has not answered yet until it has (answered_stop): one that
    overtakes its stop is refused, and the stop stays (#6915)."""
    order = native_cache(source).order(cid)
    if session.mode != "run" or session.stopping or order is None or order.status not in UNANSWERED or not own_stop(order) \
            or order.strategy_id != Strategy.strategy_id.__get__(source, type(source)):
        return False
    if cid not in session.early_cancels:
        session.early_cancels.add(cid)
        session.event("stop_cancel_held", strict=False, client_order_id=str(cid))
    return True


def answered_stop(session, source, event) -> None:
    """After the source has handled `event` of its order: a cancel kept for it is sent once Binance has taken the order."""
    cid = event.client_order_id
    if cid not in session.early_cancels:
        return
    if isinstance(event, OrderPendingCancel):  # a native market exit has asked for it, and holds the cache meanwhile
        session.early_cancels.discard(cid)
        return
    order = native_cache(source).order(cid)
    if order.status in UNANSWERED:
        return  # its own OrderSubmitted
    session.early_cancels.discard(cid)
    if order.is_open and not session.stopping:  # a run that stops cancels every order itself
        source.cancel_order(cid)


def excused_orders(session) -> set[str]:
    """The refused orders of any start of this run that are no native failure: they stay DENIED or REJECTED in the native
    cache a resumed start reloads (engine.live_cache). The entries and stops denied here (deny, early_stop), and the closes with nothing left to
    close (engine.live_refused) but those not judged yet; one judged a failure ended the run, which says so itself."""
    try:
        rows = journal(session.output)
    except (OSError, ValueError):
        rows = []  # a damaged journal names none: each such order counts as a native failure
    return set(session.denied) | {row["client_order_id"] for row in rows if row.get("event") in ("entry_denied", "stop_denied", "close_refused")
                                  and isinstance(row.get("client_order_id"), str)} - set(session.refused_closes)


def deny_staged(session, reason: str, symbol: str | None = None, native: str | None = None, only=lambda pending: True) -> None:
    """Entries staged when a missing bar closed the gate, those on `symbol` when that contract stopped TRADING (waiting
    for their account check, or held), or held ones at their limit (`only`): each is denied natively, never sent, and the
    run goes on. `native`: the reason its source reads, by default the gate's."""
    chosen = [pending for pending in session.pending_entries
              if only(pending) and (symbol is None or symbol_of(pending.order.instrument_id) == symbol)]
    if not chosen:
        return
    if session.entry_gate is None:
        deny_queued(session, reason)
        return
    if session.connection.unsent_since is not None:
        session.connection.unsent_since = time.monotonic()  # the next entry waits its own minute
    if session.pending_entries[0] is chosen[0]:  # the account check under way is for a denied entry
        live_observation.drop_observation(session)
    for pending in chosen:
        if pending not in session.pending_entries:
            continue  # gone while its source handled the denial before it: cancelled, or refused with the queue
        session.pending_entries.remove(pending)
        try:
            deny(session, pending.order, reason, pending.held_ns(), native)
        except Exception as exc:
            # Not denied: this one and the rest are refused like any entry, and the run ends.
            refused(session, pending, getattr(exc, "code", type(exc).__name__), str(exc)[:1000])
            refuse_entries(session, "LIVE_CONNECTION_UNVERIFIED", reason)
            return
    next_entry(session)  # the entries on other contracts, in order


def deadline(order) -> int:
    """The latest send time of a held entry: HOLD_NS after its decision, and for a GTD order the last moment its
    send-time rule (more than GTD_MINIMUM_NS left) can still hold, as for an entry never held (#4212)."""
    found = order.ts_init + HOLD_NS
    if order.time_in_force == TimeInForce.GTD:
        found = min(found, order.expire_time_ns - GTD_MINIMUM_NS)
    return found


def entry_fields(order) -> dict:
    return {"client_order_id": str(order.client_order_id), "ts_init": order.ts_init, "side": order.side.name,
            "type": order.order_type.name, "price": str(order.price) if getattr(order, "has_price", False) else None,
            "trigger_price": str(order.trigger_price) if getattr(order, "has_trigger_price", False) else None,
            "quantity": str(order.quantity),
            "expire_time_ns": order.expire_time if order.time_in_force == TimeInForce.GTD else None}


def hold(session, pending) -> None:
    """Hold an admitted entry unsent while the gate is closed for recoverable reasons; no account observation runs. While
    only the native cache's answer is late, at most engine.live_cache.STALL_SECONDS, it waits as any queued entry does,
    without a deadline of its own."""
    symbol = symbol_of(pending.order.instrument_id)
    if pending.deadline_ns is None and reasons(session, symbol) != {LATE}:
        pending.deadline_ns = deadline(pending.order)
    if not pending.held:
        pending.held = True
        session.event("entry_held", strict=False, reasons=sorted(reasons(session, symbol)),
                      deadline_ns=pending.deadline_ns, **entry_fields(pending.order))
    if pending not in session.pending_entries:
        session.pending_entries.append(pending)


def hold_queued(session) -> None:
    """The gate closed while entries waited for their account check: drop the check, hold the entries."""
    live_observation.drop_observation(session)
    for pending in session.pending_entries:
        hold(session, pending)


def expired(pending) -> bool:
    return pending.deadline_ns is not None and time.time_ns() > pending.deadline_ns


def in_time(order) -> bool:
    """A GTD order can still be sent: Binance takes it with more than GTD_MINIMUM_NS left."""
    return order.time_in_force != TimeInForce.GTD or order.expire_time_ns - time.time_ns() > GTD_MINIMUM_NS


def require_send_time(pending) -> None:
    """Every entry is sent with time left on a GTD order, and a held one by its deadline. A GTD entry asks at send only
    Binance's own minimum: rule 5's SEND_MARGIN_NS is the margin its account check spends (#4212)."""
    if not in_time(pending.order):
        raise Refusal("LIVE_ORDER_UNSUPPORTED", "a GTD entry is sent with more than 600 seconds left")
    if expired(pending):
        raise Refusal("LIVE_CONNECTION_UNVERIFIED", "entry_hold_expired: the gate did not reopen in time")


def refused(session, pending, code: str, detail: str | None) -> None:
    session.event("entry_refused", strict=False, code=code, detail=detail,
                  reasons=sorted(reasons(session, symbol_of(pending.order.instrument_id))), held_ns=pending.held_ns(),
                  **entry_fields(pending.order))


def deny_queued(session, reason: str, detail: str | None = None) -> None:
    """Entries still waiting to be sent are refused like a new one, so the run ends."""
    if session.pending_entries:
        refuse_entries(session, "LIVE_CONNECTION_UNVERIFIED", detail or reason)


def held_bar(session, bar) -> bool:
    """A bar of the type a held entry was decided on, while it is unsent, denies the entry natively before the source sees
    it: the source never decides again on an entry the native cache does not hold yet. Whether the run ends instead, as
    when the entry cannot be denied: the source then sees no bar."""
    deny_staged(session, "entry_hold_bar", native="entry_hold_bar", only=lambda pending: pending.deadline_ns is not None and (
        pending.bar is None or pending.bar.bar_type == bar.bar_type))
    return session.stopping


def gate_reason(session, symbol: str | None = None) -> str:
    return ",".join(sorted(reasons(session, symbol))) or "open"


def on_socket_state(session, event) -> None:
    state, key, now = session.connection, socket_key(event), time.monotonic()
    if event.state == SocketState.DISCONNECTED:
        state.disconnected.setdefault(key, now)
        state.connected.pop(key, None)
        close_entries(session, "disconnected", socket=key)
    elif event.state == SocketState.CONNECTED:
        state.connected[key] = now
        state.notified.discard("lost:" + key)  # its next outage is a notice again
        if state.disconnected.pop(key, None) is not None and not state.disconnected:
            # No comparison ran meanwhile, and native reconciliation's reads may have failed (#6679).
            state.reconnected, state.bar_since_reconnect, state.phantom_ns = now, False, None
            if "disconnected" in state.closed:
                del state.closed["disconnected"]
                state.closed.setdefault("unverified", now)
                state.agreed = None
                session.event("entries_checking", strict=False, reasons=sorted(state.closed))


def rewarm_due(session) -> bool:
    """rewarm_pending without the cache: a missing bar closed entries, and nothing else holds them closed that a
    restart's own checks would not clear. A contract that does not trade is waited for, unless Binance has delisted it
    for good: the next start leaves it out (engine.live_settlement.traded) while another is left."""
    closed, ended = session.connection.closed, session.settlement.ended
    return (session.mode == "run" and not session.stopping and not session.persistence_late and not session.pending_entries
            and set(session.connection.halted) <= ended < set(session.manifest["symbols"]) and "bars_missing" in closed
            and set(closed) - {"bars_missing"} <= RECOVERABLE)


def rewarm_pending(session, cache) -> bool:
    """rewarm_due, and this strategy holds nothing: no position, no order, no entry waiting to be sent. Its source
    decides on nothing more (it is rebuilt by the next start) and the venue comparison decides the restart (design
    §3.2 item 3)."""
    if not rewarm_due(session):
        return False
    return not owned(cache.positions_open, session.manifest) and not owned(
        lambda strategy_id: pending_orders(cache, strategy_id), session.manifest)


def rewarm(session) -> None:
    """End this start without closing anything; the control starts the run again (engine.live INTERRUPTED) and its
    warm-up reads Binance's complete bars: the data is not patched."""
    session.rewarming = True
    session.begin_stop("rewarming")


def position_differences(snapshot: dict, cache, manifest: dict) -> list[dict]:
    """The contracts of the run on which Binance's positions per side differ from the instance's own in the native
    cache. A read whose position rows cannot be judged raises KeyError, TypeError, ValueError or ArithmeticError."""
    strategies = strategy_ids(manifest)
    legs = venue_legs(snapshot)
    venue = {symbol: {side: legs.get((symbol, side), Decimal(0)) for side in ("LONG", "SHORT")} for symbol in strategies}
    found = []
    for symbol, strategy in strategies.items():
        native = {"LONG": Decimal(0), "SHORT": Decimal(0)}
        for position in cache.positions_open(instrument_id=contract_id(symbol)):
            if position.strategy_id == strategy:
                native["LONG" if position.side == PositionSide.LONG else "SHORT"] += position.quantity.as_decimal()
        if venue[symbol] != native:
            found.append({"symbol": symbol, "venue": {side: str(value) for side, value in venue[symbol].items()},
                          "native": {side: str(value) for side, value in native.items()}})
    return found


def entry_differences(session, snapshot: dict) -> dict:
    """compare's `positions`, `stale_orders` and `unknown_orders` for an entry's own account read
    (engine.live_commands.dispatch_entry): an entry is not sent while Binance's positions differ from the native cache's
    (finding 20261114-25), or while Binance works an order on the run's contracts that the cache does not hold as
    working. rc7 judges a cancel whose outcome it cannot learn as done after about 30 seconds while Binance may still
    work the order (finding 20261114-29), and such a stop would act on the entry's new position."""
    source = session.any_source()
    if source is None:
        return {}
    found = compare(snapshot, native_cache(source), session.manifest)
    if "response" in found:
        raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not supply complete position and order observations")
    return {name: found[name] for name in ("positions", "stale_orders", "unknown_orders") if name in found}


def phantom(session, cache, snapshot: dict) -> bool:
    """Binance holds nothing at all (no position on any symbol, no open or conditional order) while the native cache
    still holds an open position of the run: a close the cache never received (a stop triggered while no process
    heard it, a liquidation, a close by hand), which native reconciliation does not match."""
    try:
        require_flat(snapshot)
    except Refusal:
        return False
    return bool(owned(cache.positions_open, session.manifest))


def venue_flat_exit(session, cache, snapshot: dict) -> None:
    """End the run as a reconciliation that finds the whole account flat does (engine.live venue_flat): nothing is
    sent, since a close of a position Binance no longer holds can only be rejected; the read is the record, and the
    next run starts from a fresh native identity. Each position of the run the cache still holds open is journalled
    `venue_closed` (Binance holds none of it), as the STOP path journals a leg closed outside the run (#5248)."""
    observation = keep(session.output, "final-account", snapshot)
    for position in owned(cache.positions_open, session.manifest):
        session.event("venue_closed", strict=False, position_id=str(position.id), native=str(position.quantity), venue="0")
    session.venue_flat = True
    session.event("venue_flat", strict=False, observation=observation, native_positions=True)
    session.begin_stop("venue_flat")


def compare(snapshot: dict, cache, manifest: dict) -> dict:
    """What the venue's REST read and the native cache disagree on, contract by contract; empty when they agree.
    `unknown_orders` maps each contract to the venue's orders on it the cache does not know; `stale_orders`, to those
    it knows only as a closed order's or by a former ID (the read may be older than the cache)."""
    found: dict = {}
    strategies = strategy_ids(manifest)
    for check, name in ((require_account_mode, "account_mode"), (require_own_symbol, "foreign"),
                        (lambda read, _: require_clock(read), "clock")):
        try:
            check(snapshot, manifest)
        except Refusal as exc:
            # A slow or incomplete read says nothing about the account: the check reads again.
            transient = exc.code in {"LIVE_OBSERVATION_STALE", "LIVE_ACCOUNT_RESPONSE"}
            found.setdefault("observation" if transient else name, []).append(exc.code)
    try:
        differences = position_differences(snapshot, cache, manifest)
        at_venue: dict[str, list[tuple[set[str], str]]] = {symbol: [] for symbol in strategies}
        for row in (*snapshot["orders"], *snapshot["algo_orders"]):
            if row["symbol"] in at_venue:
                at_venue[row["symbol"]].append((
                    {str(row[name]) for name in ("orderId", "algoId", "actualOrderId")
                     if row.get(name) not in (None, "", 0)},
                    # Binance holds the client ID the native adapter encoded; decoded, it is the native one
                    decode_binance_futures_client_order_id(str(row.get("clientOrderId") or row.get("clientAlgoId") or ""))))
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return {"response": ["LIVE_ACCOUNT_RESPONSE"]}
    if differences:
        found["positions"] = differences
    for symbol, strategy in strategies.items():
        instrument = contract_id(symbol)
        for position in cache.positions_open(instrument_id=instrument):
            if position.strategy_id != strategy:
                found.setdefault("foreign", []).append(str(position.id))
        ids: set[str] = set()  # of working orders
        in_flight: set[str] = set()  # in-flight orders' venue and client IDs (one may have no venue ID yet)
        for order in unclosed(cache, {"instrument_id": instrument}):
            current = None if order.venue_order_id is None else str(order.venue_order_id)
            if order.status == OrderStatus.INITIALIZED:
                continue
            if order.status in IN_FLIGHT or current is None:
                in_flight.update({str(order.client_order_id), current or ""} - {""})
                found.setdefault("in_flight", {}).setdefault(symbol, []).append(str(order.client_order_id))
                continue
            if order.strategy_id != strategy:
                found.setdefault("foreign", []).append(str(order.client_order_id))
            ids.add(current)
        former: set[str] | None = None  # closed orders', and every order's former ones: read only for an unmatched row
        for row, client in at_venue[symbol]:
            if row & ids or row & in_flight or client in in_flight:
                continue
            if former is None:  # Cache.orders builds each order the run ever sent on the contract
                former = set()
                for order in cache.orders(instrument_id=instrument):
                    former.update(map(str, order.venue_order_ids))
                    if order.is_closed and order.venue_order_id is not None:
                        former.add(str(order.venue_order_id))
            found.setdefault("stale_orders" if row & former else "unknown_orders", {}).setdefault(
                symbol, []).append(sorted(row))
        missing = sorted(ids - set().union(*(row for row, _ in at_venue[symbol])))
        if missing:
            found.setdefault("native_only", {})[symbol] = missing
    return found


def disputed(found: dict) -> set[str] | None:
    """The contracts a disagreement is about; None when any of it is about the read or the account."""
    by_contract = [found.get(name, {}) for name in ("in_flight", "native_only", "stale_orders")]
    if len(found) > sum(map(bool, by_contract)) + ("positions" in found):
        return None
    return {row["symbol"] for row in found.get("positions", ())}.union(*by_contract)


def tick(session, observer, now: float) -> None:
    """Drive the comparisons from the Observer's 1 s timer, after the run's start was verified."""
    state = session.connection
    live_refused.settle_refused(session, observer.cache)
    if session.stopping:
        return
    if any(expired(pending) for pending in session.pending_entries):
        deny_staged(session, "entry_hold_expired", native="entry_hold_expired", only=expired)
        return
    for symbol in session.settlement.delivery:
        if live_settlement.due(session, symbol):
            halt(session, symbol, None)
    if session.delisting is not None:  # sooner than the next account read (contract)
        rows = [row for row in session.delisting.tick(functools.partial(hand, session)) or () if isinstance(row, dict)]
        if rows:
            state.trading = frozenset(row["symbol"] for row in rows if "symbol" in row and row.get("status") == "TRADING")
        for row in rows:
            if row.get("symbol") in session.manifest["symbols"]:
                live_settlement.scheduled(session, row["symbol"], row)
        deny_scheduled(session)
    live_settlement.follow(session, observer.cache)
    if live_settlement.unbookable(session) and not session.gaps.since:
        session.interrupt_requested.set()  # nothing is closed: the next start holds around the other positions
        return
    for key, since in list(state.disconnected.items()):
        if now - since >= LOST_SECONDS and "lost:" + key not in state.notified:
            state.notified.add("lost:" + key)
            session.event("connection_lost", strict=False, socket=key, seconds=int(now - since))
    held = [since for reason, since in state.closed.items() if reason in RECOVERABLE]
    if held and now - min(held) >= HELD_SECONDS and "held" not in state.notified:
        state.notified.add("held")
        session.event("entries_held", strict=False, reasons=sorted(state.closed), seconds=int(now - min(held)))
    if session.persistence_late:
        if state.observation is not None:  # nothing is judged on a cache whose writes are not confirmed; a later read is
            state.observation.result.cancel()
            state.observation, state.last_compare = None, float("-inf")  # asked again at once after the answer
        if session.pending_entries and state.unsent_since is not None and (now - state.unsent_since) * 10**9 > HOLD_NS:
            # Late again and again, so that no entry's account read was finished: the first is not sent any more.
            deny_staged(session, "entry_hold_expired", symbol_of(session.pending_entries[0].order.instrument_id),
                        "the native cache kept answering late")
        return
    if state.observation is not None:
        try:
            snapshot = live_observation.observed_account(session, "compare", state.observation)
        except Refusal as exc:
            state.observation, state.agreed, state.phantom_ns = None, None, None  # native reconciliation's reads failed too
            session.event("comparison", strict=False, agreed=False, found={"observation": [exc.code]})
            return
        if snapshot is not None:
            state.observation = None
            judge(session, observer.cache, snapshot)
        return
    if state.disconnected:
        return  # the check starts when every socket is back
    if state.last_compare is None:
        state.last_compare = now  # the start's own account check just agreed; the periodic one follows
        return
    checking = bool(state.closed) and set(state.closed) <= RECOVERABLE or rewarm_pending(session, observer.cache)
    interval = live_settlement.pace(session) if session.settlement.awaited else \
        (COMPARE_RETRY_SECONDS if state.agreed is None or not checking else COMPARE_SPACING_SECONDS) \
        if checking or state.suspect else CONTRACT_SECONDS if state.halted else PERIODIC_SECONDS
    if now - state.last_compare >= interval or not all(refused.flat for refused in session.refused_closes.values()):
        state.last_compare = now
        state.observation = live_observation.observe_account(session, "compare")
    elif not state.closed:
        renew(session, observer, now)


def halt(session, symbol: str, status: str | None) -> None:
    """Entries on `symbol` alone close: it does not trade (`status`), or its delisting time has come (None: before a
    read showed it)."""
    if symbol not in session.connection.halted:
        session.connection.halted[symbol] = time.monotonic()
        session.event("entries_closed", reason="contract_status", strict=False, symbol=symbol, status=status)
        deny_staged(session, "contract_status", symbol)


def deny_scheduled(session) -> None:
    """The entries waiting to be sent on a contract whose delisting Binance has scheduled are denied like a new one."""
    for instrument_id in {str(pending.order.instrument_id) for pending in session.pending_entries}:
        if delisting.scheduled(instrument_id):
            deny_staged(session, "entry_outside_membership", symbol_of(instrument_id), "not_a_member")


def hand(session, source, status) -> None:
    """A PRE_CLOSE the runner hands the source (engine.delisting), journalled first: `live compare` gives it to the replay at
    this instant."""
    session.event("instrument_status", strict=False, symbol=symbol_of(status.instrument_id), action=status.action.name,
                  ts_event=status.ts_event, reason=status.reason)
    source.on_instrument_status(status)


def contract(session, snapshot: dict) -> None:
    """Binance's status of each contract of the run, from a comparison's read or an entry's own (the user,
    2026-11-13): not TRADING closes entries on that contract alone, and an entry on it is then denied natively and the
    run goes on; working entries and positions with their exchange stops stay. Back at TRADING, the run's entries
    reopen once the account check passes; entries waiting to be sent are held until then, and each is read again. A
    contract still TRADING whose delisting Binance has scheduled leaves the pool and is PRE_CLOSE to the sources that
    follow its status (engine.delisting.listed), as a replay's lifecycle gives it: entries on it are denied from then on,
    those waiting to be sent too; a resting one is the source's to cancel, as there."""
    rows = {}
    for symbol in session.manifest["symbols"]:
        try:
            row = snapshot["symbols"][symbol]["instrument"]
            status = row["status"]
        except (KeyError, TypeError, IndexError):
            continue  # an incomplete read says nothing about the contract
        rows[symbol] = row
        live_settlement.scheduled(session, symbol, row)
        if not isinstance(status, str) or not re.fullmatch(r"[A-Z_]{1,40}", status):
            continue
        state = session.connection
        if status != "TRADING" or live_settlement.due(session, symbol):
            halt(session, symbol, status)
        elif symbol in state.halted:
            del state.halted[symbol]
            state.closed.setdefault("unverified", time.monotonic())
            state.agreed = None
            session.event("entries_checking", strict=False, reasons=sorted(state.closed), symbol=symbol,
                          status=status)
            if holdable(session):
                hold_queued(session)
    delisting.listed(lambda instrument_id: rows.get(symbol_of(instrument_id)), time.time_ns(),
                     functools.partial(hand, session))
    deny_scheduled(session)


def settle_stale(state: Connection, found: dict) -> None:
    """A stale order that the previous complete read already showed was not changing then: it is an unknown one. One read
    runs at a time, so this one began after the previous was judged."""
    if "response" in found:
        return  # says nothing about orders
    previous, state.stale_orders = state.stale_orders, found.pop("stale_orders", {})
    for symbol, rows in state.stale_orders.items():
        before = {identity for row in previous.get(symbol, ()) for identity in row}
        for row in rows:
            name = "unknown_orders" if before.intersection(row) else "stale_orders"
            found.setdefault(name, {}).setdefault(symbol, []).append(row)


def missing_orders(session, cache, found: dict) -> None:
    """The run's working orders that two complete reads in a row did not list (#6603): an order that ended while the user
    stream was down stays accepted in the cache, as rc7's open-order check passes over what it misses. Such a stop no
    longer counts as coverage (Session.check_protection), until a read lists it again. Binance is asked for each natively,
    again at each read until the answer ends it in the cache. The answer also books what a stop filled unheard: it fills
    under a new ID, and rc7's position check drops trades whose ID it does not know. A canceled one's books nothing, so a
    position closed at Binance too stays in the cache: it needs no stop while the others cover what Binance holds."""
    if "response" in found:
        return  # says nothing about orders
    state = session.connection
    previous, state.native_only = state.native_only, found.get("native_only", {})
    session.missing = {symbol: both for symbol, ids in state.native_only.items()
                       if (both := set(ids).intersection(previous.get(symbol, ())))}
    strategies, before, session.closed_at_venue = strategy_ids(session.manifest), session.closed_at_venue, set()
    for row in found.get("positions", ()) if session.missing or before else ():
        scope = {"instrument_id": contract_id(row["symbol"]), "strategy_id": strategies[row["symbol"]]}
        gone = session.missing.get(row["symbol"], ())
        listed = [protection.native(order, session.matching) for order in unclosed(cache, scope)
                  if str(order.venue_order_id) not in gone]
        for side, sign in (("LONG", 1), ("SHORT", -1)):
            held = Decimal(row["venue"][side])
            if held < Decimal(row["native"][side]) and protection.covered(sign * held, listed):
                session.closed_at_venue |= {str(position.id) for position in cache.positions_open(**scope)
                                            if position.side.name == side and (str(position.id) in before or any(
                                                str(order.venue_order_id) in gone
                                                for order in protection.orders_of(cache, position.id)))}
    for symbol, ids in session.missing.items():
        for order in unclosed(cache, {"instrument_id": contract_id(symbol), "strategy_id": strategies[symbol]}):
            if str(order.venue_order_id) in ids:
                Strategy.query_order(session.owner(strategies[symbol]), order)


def judge(session, cache, snapshot: dict) -> None:
    state = session.connection
    live_refused.settle_refused(session, cache, snapshot)
    if session.stopping:
        return
    contract(session, snapshot)
    live_settlement.prove(session, cache, snapshot)
    if live_settlement.booking(session) or session.settlement.young:
        return  # compared once the engine has booked the settlement
    found = compare(snapshot, cache, session.manifest)
    if "response" not in found:
        session.matching = frozenset(str(row["orderId"]) for row in snapshot["orders"] if "orderId" in row)
    settle_stale(state, found)
    missing_orders(session, cache, found)
    if state.reconnected is not None and not state.bar_since_reconnect:
        found.setdefault("bars", []).append("no bar since the reconnect")
    rewarming = rewarm_pending(session, cache)
    checking = bool(state.closed) and set(state.closed) <= RECOVERABLE or rewarming
    observation = None
    if found or checking:
        # Kept when it disagrees or decides a check; a periodic agreement adds nothing to keep.
        observation = keep(session.output, "compare-account", snapshot)
    session.event("comparison", strict=False, agreed=not found, found=found, observation=observation,
                  entries=gate_reason(session))
    if not found:
        # After two about different contracts one agreement does not end the watch: a silent stream can agree in between.
        state.suspect, state.phantom_ns, state.phantom_reads, state.disputes = len(state.disputes) > 1, None, 0, []
        orphans(session, cache, snapshot["monotonic_ns"])
        if not checking:
            return
        if state.agreed is None:
            state.agreed = snapshot["monotonic_ns"]
        elif snapshot["monotonic_ns"] - state.agreed >= (COMPARE_SPACING_SECONDS - 1) * 1_000_000_000:
            # Two agreeing reads since the gap: the venue holds nothing the cache does not know.
            rewarm(session) if rewarming else open_entries(session)
        return
    state.agreed = None
    if "positions" in found and phantom(session, cache, snapshot):
        # Two reads a native position check apart both find Binance flat and the cache holding a position: no fill in
        # flight explains that, and native reconciliation had its cycle, as no comparison failed between them (#6679), unless
        # its own read alone did. While reads keep failing now and then, PHANTOM_READS flat ones are enough. The run ends
        # there (venue_flat_exit).
        state.phantom_reads += 1
        if state.phantom_reads >= PHANTOM_READS or state.phantom_ns is not None and \
                snapshot["monotonic_ns"] - state.phantom_ns >= (COMPARE_SPACING_SECONDS - 1) * 1_000_000_000:
            venue_flat_exit(session, cache, snapshot)
            return
        if state.phantom_ns is None:
            state.phantom_ns = snapshot["monotonic_ns"]
    else:
        state.phantom_ns, state.phantom_reads = None, 0
    if "unknown_orders" in found:
        state.suspect = state.suspect or "stale_orders" in found  # another contract's: the next read settles it soon
        close_entries(session, "unknown_orders", orders=found["unknown_orders"])
        for symbol in found["unknown_orders"]:
            source = session.owner(strategy_ids(session.manifest)[symbol])
            if source is not None:
                # Every order on the contract, at the venue (HTTP cancel-all for regular and conditional orders):
                # the cache cannot say which of them protect a position.
                Strategy.cancel_all_orders(source, contract_id(symbol), None, None, False)
        return
    for reason in ("account_mode", "foreign"):
        if reason in found:
            close_entries(session, reason)
    if entries_open(session):
        # An order or fill in flight disagrees for a moment: a second disagreeing read, soon after, closes entries,
        # whatever each found on the contract (one fault can show as an order in flight, then as a position). Two reads
        # about different contracts can be two such moments (#6538): then the third in a row closes, whatever it is about.
        contracts = disputed(found)
        if len(state.disputes) > 1 or any(contracts is None or earlier is None or contracts & earlier
                                          for earlier in state.disputes):
            close_entries(session, "unverified")
        state.disputes.append(contracts)
        state.suspect = True
    elif "stale_orders" in found:
        state.suspect = True  # the next read settles it soon, whatever holds entries closed


def orphans(session, cache, read_ns: int) -> None:
    """Flat after a missing bar, with reduce-only orders that Binance still holds (this read agreed with the cache):
    the run cannot warm up again while they stay. After ORPHAN_NS the user is told once; nothing cancels them and
    entries stay closed (the user, 2026-11-13)."""
    state = session.connection
    left = "bars_missing" in state.closed and not owned(cache.positions_open, session.manifest) and \
        owned(lambda strategy_id: pending_orders(cache, strategy_id), session.manifest)
    if not left or not all(order.is_reduce_only for order in left):
        state.orphans_since = None
        state.notified.discard("orphans")
        return
    if state.orphans_since is None:
        state.orphans_since = read_ns
    elif read_ns - state.orphans_since >= ORPHAN_NS - ORPHAN_SLACK_NS and "orphans" not in state.notified:
        state.notified.add("orphans")
        session.event("orphan_orders", strict=False, orders=sorted(str(order.client_order_id) for order in left),
                      seconds=(read_ns - state.orphans_since) // 10**9)


def renew(session, observer, now: float) -> None:
    """Move Binance's 24 h disconnect into a flat moment: renew an old connection natively while nothing is open."""
    state = session.connection
    old = [key for key, since in state.connected.items() if now - since >= RENEW_AFTER_SECONDS]
    if not old or session.pending_entries or time.gmtime().tm_sec not in RENEW_SECONDS:
        return
    cache = observer.cache
    if cache.positions_open() or pending_orders(cache):
        return
    client, endpoint = old[0].split(" ", 1)
    state.connected[old[0]] = now  # one attempt per day; the socket events that follow drive the check
    session.event("connection_renewed", strict=False, socket=old[0])
    observer.reconnect_socket(ClientId(client), endpoint)


def next_entry(session) -> None:
    """While entries are open, the first entry still waiting takes its own account check."""
    if session.pending_entries and session.account_observation is None and entries_open(session):
        live_observation.start_observation(session, "entry")


def discard_observation(session, code: str = "LIVE_ENTRY_STOPPED", detail: str | None = None) -> None:
    """Drop the outstanding observation and every entry still waiting to be sent; each is journaled as refused."""
    live_observation.drop_observation(session)
    for pending in [*session.pending_entries, *session.source_canceled]:
        refused(session, pending, code, detail)
    session.pending_entries.clear()
    session.source_canceled.clear()


def refuse_entries(session, code: str, detail: str | None = None) -> None:
    """An entry refused before it is sent ends the run, the same way wherever it is refused (decision
    docs/plans/live-entry-hold-20261113.zh.md, rule 5): every entry still waiting is journaled as refused, the run is
    marked failed and takes the STOP path, where the Observer withdraws working entries and closes the run's positions."""
    discard_observation(session, code, detail)
    session.failed = True
    session.begin_stop("entry_admission_failed")
