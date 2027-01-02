"""Existing command admission; native dispatch remains native."""
from __future__ import annotations
from decimal import Decimal
import functools
import time
from typing import Any, TYPE_CHECKING
from collections.abc import Callable
from nautilus_trader.model import Currency, OrderStatus, TimeInForce, Venue
from nautilus_trader.trading import Strategy
from engine import live_absent, live_brake, live_connection, live_held, live_observation, live_settlement, live_terms, unsent
from engine.live_errors import EntryRefusal, LiveRefusal as Refusal
from engine.live_venue import moment, require_admission, require_account_mode, require_clock, require_flat
from engine.order_rules import ENTRY_EQUITY_MULTIPLE, VENUE, exposure, native_cache, usdt_equity
from engine.config import symbol_of
from engine.live_records import keep, strategy_ids
if TYPE_CHECKING:
    from engine.live_session import PendingEntry, Session


# The account reads an entry takes at most while they keep finding something else. A read weighs about 120, so five are over a third
# of the 1 650 a minute the account reads have (engine.rest_pace.ACCOUNT_WEIGHT_PER_MINUTE); each waits for its room there.
ENTRY_READS = 5
DECISION_NS = 30 * 10**9  # half the shortest bar: entries decided on no bar this far apart are two decisions (waiting)


def require_connection(session: Session) -> None:
    """Reductions, cancels and closes travel over REST: only a run whose start was never verified refuses them
    (engine.live_connection gates entries alone)."""
    if not session.account_verified or session.connection_failed:
        raise Refusal("LIVE_CONNECTION_UNVERIFIED", "order commands require a run whose connected start was verified")


def verify_connected_account(session: Session, snapshot: dict) -> None:
    stopping = session.observe_stop_intent()
    if session.connection_failed or stopping and not session.stop_verifies():
        raise Refusal("LIVE_CONNECTION_UNVERIFIED", "a stopped connection cannot accept an account observation")
    observation = keep(session.output, "connected-account", snapshot)
    if stopping:  # a run stopped before it was verified admits nothing: it ends on the STOP path, flat
        require_account_mode(snapshot, session.manifest)
        require_flat(snapshot)
    elif session.mode == "run":
        # A contract not TRADING closes entries on it alone (engine.live_connection.contract); the others are admitted.
        live_connection.contract(session, snapshot)
        symbols = [symbol for symbol in session.manifest["symbols"] if symbol not in session.connection.halted]
        # A start again trades on the terms it loaded, which Binance may have changed since the run was armed (#6931).
        terms = None if session.armed_ns is None else live_terms.terms(session, snapshot, symbols)
        require_admission(snapshot, session.manifest, session.brake.budget, first=session.brake.wallet, terms=terms,
                          symbols=[symbol for symbol in symbols if symbol not in session.connection.changed])
    else:
        require_account_mode(snapshot, session.manifest)
    session.event({"run": "started", "reconcile": "reconciled", "held": "held", "finish": "held"}[session.mode], mode=session.mode,
                  source_callbacks=bool(session.sources), observation=observation)
    if session.mode == "held":
        live_held.held_verdict(session, snapshot, observation)
    session.account_verified = True
    session.account_observation = None


def require_order_identity(session: Session, order, strategy_id) -> None:
    source = session.owner(strategy_id)
    if (source is None or order.strategy_id != strategy_id
            or order.trader_id != Strategy.trader_id.__get__(source, type(source))):
        raise Refusal("LIVE_ORDER_OWNERSHIP", "the order must use its instance's native strategy and trader identity")


def require_entry(session: Session, order) -> None:
    """The entry's custody: its running source and identity, an unsent order, the native instrument. Its shape is
    engine.order_rules' (checked before this at submit, and again when it is sent); its size is checked at dispatch
    (require_entry_size), against the equity of the account observation taken for it. Entries may join the run's open
    positions and orders (user, 2026-11-11). The entry gate (engine.live_connection) is checked before this, by the
    caller."""
    require_connection(session)
    strategy = strategy_ids(session.manifest).get(symbol_of(order.instrument_id))
    source = session.owner(strategy) if strategy is not None else None
    if source is None or not Strategy.is_running(source):
        raise Refusal("LIVE_ENTRY_STOPPED", "only a running native source may dispatch its entry")
    require_order_identity(session, order, strategy)
    # An interruption found here came during the caller's own check and is no refusal: its entry is discarded unsent (#6752).
    if session.observe_stop_intent() and not session.interrupting or not session.check_storage():
        raise Refusal("LIVE_ENTRY_STOPPED", "new entries require an active run and healthy persistence")
    if order.status != OrderStatus.INITIALIZED:
        raise Refusal("LIVE_ORDER_UNSUPPORTED", "an entry is dispatched once, before the venue has seen it")
    if order.time_in_force == TimeInForce.GTD and order.expire_time_ns <= time.time_ns():
        raise Refusal("LIVE_ENTRY_STOPPED", "an expired entry cannot be dispatched after an account observation")
    cache = native_cache(source)
    if cache.instrument(order.instrument_id) is None:
        raise Refusal("LIVE_INSTRUMENT_UNKNOWN", "entry valuation requires the native instrument")


def require_entry_size(session: Session, order, equity: Decimal) -> None:
    """The strategy's exposure on the contract with this entry (engine.order_rules.exposure: open positions at their
    average open price, open entries and this one at their limit or trigger price) is at most ENTRY_EQUITY_MULTIPLE
    times `equity`, the USDT equity require_admission read from the account observation this entry goes out on."""
    source = session.any_source()
    cache = native_cache(source)
    found = exposure(cache, order)
    if found is None or not 0 < found <= ENTRY_EQUITY_MULTIPLE * equity:
        raise Refusal("LIVE_BUDGET", "the strategy's exposure with this entry exceeds 3 times the account's USDT equity")


def open_result(source) -> Decimal | None:
    """The open positions' result in USDT in the native portfolio (0 with none open), or None when it is not known."""
    if not native_cache(source).positions_open():
        return Decimal(0)
    found = Strategy.portfolio.__get__(source, type(source)).unrealized_pnls(Venue(VENUE))
    value = (found or {}).get(Currency.from_str("USDT"))
    return value.as_decimal() if value is not None else None


def outgrown(session: Session, pending: PendingEntry, equity: Decimal, wallet: Decimal) -> bool:
    """Whether only the open positions' loss since its submit takes the entry past ENTRY_EQUITY_MULTIPLE times `equity`
    (the owner, 2026-12-31; #6816): with the open result of its submit beside the `wallet` it fits. One past it for
    another reason (more exposure, a smaller wallet, no open position) is a breach. `wallet` may hold a gain realized
    since, which was in that open result: the equity of its submit bounds both."""
    cache = native_cache(session.any_source())
    found = exposure(cache, pending.order)
    if found is None or pending.equity is None or pending.open_result is None or not cache.positions_open():
        return False
    return ENTRY_EQUITY_MULTIPLE * equity < found <= ENTRY_EQUITY_MULTIPLE * min(pending.equity, wallet + pending.open_result)


PAST_LIMIT = {"entry_equity_fell": "the open positions' loss since its submit", "entry_over_with_lost": live_absent.OVER}


def past_limit(session: Session, pending: PendingEntry, equity: Decimal, wallet: Decimal) -> str | None:
    """For an entry past the limit that is denied alone: the denial's detail (PAST_LIMIT); None when it is within, or a breach."""
    if session.entry_gate is None:
        return None
    if outgrown(session, pending, equity, wallet):
        return "entry_equity_fell"
    if live_absent.only_over_with_lost(session, native_cache(session.any_source()), pending.order, equity):
        return "entry_over_with_lost"
    return None


def queue_entry(session: Session, entry: PendingEntry) -> None:
    """Queue an admitted entry; they wait in order for an account observation begun after this (dispatch_entry)."""
    entry.queued = time.monotonic()
    session.pending_entries.append(entry)
    if session.account_observation is None:
        live_observation.start_observation(session, "entry")


def waiting(session, order) -> bool:
    """An entry of an earlier decision on `order`'s contract still waits to be sent (#6597; the owner, 2026-12-28): a
    source that asks the native cache whether it is flat does not see it, and would enter twice. Entries decided on
    one kline are one decision (a ladder), as are those within DECISION_NS of each other when one was decided on no bar.
    Time alone does not tell: klines of two types close together, and a late one has the source handed two minutes at once
    (engine.boundary)."""
    deciding = session.deciding
    return any(pending.order.instrument_id == order.instrument_id and (
        order.ts_init - pending.order.ts_init >= DECISION_NS if pending.bar is None or deciding is None
        else (pending.bar.bar_type, pending.bar.ts_event) != (deciding.bar_type, deciding.ts_event)) for pending in session.pending_entries)


def _same(identity, order) -> bool:
    return order.client_order_id == identity


def cancel_unsent(session: Session, match: Callable[[Any], bool]) -> set:
    """A source cancels its entries whose order matches while they wait to be sent: none is sent, and the Observer's
    next tick ends each natively (end_canceled), after the source's callback as a venue's answer would come. Their
    client order IDs, and those of matching ones already waiting for that end."""
    found = [pending for pending in session.pending_entries if match(pending.order)]
    if found and found[0] is session.pending_entries[0]:  # the account check under way is for a cancelled entry
        live_observation.drop_observation(session)
    session.pending_entries[:] = [pending for pending in session.pending_entries if pending not in found]
    session.source_canceled += found
    return {pending.order.client_order_id for pending in session.source_canceled if match(pending.order)}


def end_canceled(session: Session, observer: Strategy) -> None:
    """End the entries their sources cancelled unsent (engine.unsent), as CANCELED, with the commands from `observer`;
    then the first entry still waiting takes an account check."""
    if not session.source_canceled:
        return
    for _ in range(len(session.source_canceled)):  # one cancelled within these callbacks waits for the next tick
        if not session.source_canceled:
            break
        pending = session.source_canceled.pop(0)  # removed first: its callbacks run at once
        identity = pending.order.client_order_id
        # A resubmission of the same order before its end ends with it, as in a replay.
        cancel_unsent(session, functools.partial(_same, identity))
        session.source_canceled[:] = [item for item in session.source_canceled
                                      if item.order.client_order_id != identity]
        try:
            if observer.cache.order(identity) is not None:  # an order the source submitted before
                Strategy.cancel_order(session.owner(pending.order.strategy_id), identity)
            else:
                unsent.cancel(observer, pending.order, session.entry_gate.exec_algorithm_id)
        except Exception as exc:
            code = getattr(exc, "code", type(exc).__name__)
            live_connection.refused(session, pending, code, str(exc)[:1000])
            live_connection.refuse_entries(session, code, str(exc))
            return
    live_connection.next_entry(session)


def lasting(before: dict, now: dict) -> bool:
    """Whether what two reads in a row found (live_connection.entry_differences) is more than orders still filling, which move on between
    them: the same sizes on a leg, the same stale order, in either an order the run holds as ended, or now only what is not the run's."""
    def parts(found):
        return {(row["symbol"], side, row["venue"][side], row["native"][side]) for row in found.get("positions", ())
                for side in ("LONG", "SHORT") if row["venue"][side] != row["native"][side]} | {
                    (symbol, one) for symbol, orders in found.get("stale_orders", {}).items() for ids in orders for one in ids}
    return bool(before) and ("unknown_orders" in {**before, **now} or set(now) == {"foreign"} or bool(parts(before) & parts(now)))


def holds_less(differences: dict) -> bool:
    """Whether all that differs is that Binance holds less of the run's positions, on no leg more, than the native cache."""
    return set(differences) == {"positions"} and all(
        Decimal(row["venue"][side]) <= Decimal(row["native"][side]) for row in differences["positions"] for side in ("LONG", "SHORT"))


def shares(session: Session, sent: PendingEntry, read, snapshot: dict) -> bool:
    """Whether the first entry waiting goes out on the account read `sent` was just judged on, in the same tick (the owner,
    2026-12-31; #6815): decided at the same close and queued before the read began. The native cache hears of no fill or cancel
    within a tick, so what the read was compared with still holds but for this batch's own entries. For the same reason a refusal of
    one of them is heard only once the others have left. A read about to be too old to admit one (30 s) serves no more."""
    session.observe_source_state()  # a callback of `sent` may have stopped a source, asked for a stop or closed the gate
    if not session.pending_entries or session.account_observation is not None or session.refused_closes \
            or session.observe_stop_intent() or not live_connection.entries_open(session):
        return False
    entry = session.pending_entries[0]
    return live_observation.together(sent, entry) and entry.queued < read.begun and session.group_room > 0 \
        and max(now - snapshot[clock] for clock, now in moment().items()) < 29 * 10**9


def dispatch_entry(session: Session) -> None:
    """Send the first entry waiting on its account read, once that has ended, and with it those that share it."""
    read = session.account_observation
    try:
        settled, found = _dispatch(session)
        while settled is not None and found is not None and shares(session, settled, read, found[0]):
            session.account_observation = read
            settled, found = _dispatch(session, found)
        if settled is not None:
            live_connection.next_entry(session)
    except Exception as exc:  # to the STOP path, as in _dispatch
        live_connection.refuse_entries(session, getattr(exc, "code", type(exc).__name__), str(exc))


def deny_first(session: Session, detail: str, reason: str) -> None:
    """Deny only the entry whose account read has ended or is overdue, natively; the run goes on, and the next entry waits
    for a new read. Removed first, as before a submit: its callbacks run at once."""
    deny_taken(session, detail, reason)
    live_connection.next_entry(session)


def deny_taken(session: Session, detail: str, reason: str) -> None:
    pending = session.pending_entries.pop(0)
    session.account_observation, session.connection.unsent_since = None, None
    live_connection.deny(session, pending.order, detail, pending.held_ns(), reason=reason)


def _dispatch(session: Session, shared: tuple[dict, str] | None = None) -> tuple[PendingEntry | None, tuple[dict, str] | None]:
    """Judge the first entry waiting on its account read, or on `shared`, the read (and its record's name) another of its batch was
    just judged on. Returns the entry and the read once the read was found to agree with the native cache and the entry was sent, or
    denied for its own sake; else None twice: the entry waits, reads again or was denied for what the read says, or the run ends."""
    waits = (None, None)
    if not session.pending_entries:
        session.connection.unsent_since = None
        return waits
    if session.refused_closes:  # none goes out while a refused close may end the run
        return waits
    if not live_connection.entries_open(session):
        if not live_connection.holdable(session):
            live_connection.deny_queued(session, live_connection.gate_reason(session))  # ends the run
        return waits  # held entries wait for the gate (engine.live_connection.hold)
    if session.account_observation is None:
        if live_settlement.booking(session):
            return waits
        live_observation.start_observation(session, "entry")
        return waits
    pending = session.pending_entries[0]
    symbol = symbol_of(pending.order.instrument_id)
    try:
        try:
            snapshot = shared[0] if shared else live_observation.observed_account(session, "entry")
        except Refusal as exc:
            if exc.code not in ("LIVE_ACCOUNT_UNAVAILABLE", "LIVE_OBSERVATION_STALE") or session.entry_gate is None:
                raise
            deny_first(session, "entry_account_unavailable", str(exc))  # the owner, 2026-12-28 (#6652), -31 (#6787)
            return waits
        if snapshot is None:
            return waits
        if shared:
            observation = shared[1]
        elif not (allowed := live_observation.may_leave(session)):  # one that rested filled during the read
            session.account_observation = None
            return waits
        else:
            session.group_room = allowed
            if live_observation.refreshed_again(session):
                return waits
            observation = keep(session.output, "entry-account", snapshot)
            live_connection.contract(session, snapshot)
            live_settlement.prove(session, native_cache(session.any_source()), snapshot)
        if live_settlement.booking(session):
            session.account_observation = None  # the entry reads again once the engine has booked the settlement
            return waits
        if not live_connection.entries_open(session, symbol):
            return waits  # its contract is not TRADING (denied natively) or another is again (held)
        if pending not in session.pending_entries:
            return waits  # a source cancelled it while it handled such a denial
        # Of every entry waiting, the first one's contract last: all are denied on this read, and only one more starts.
        terms = live_terms.terms(session, snapshot,
                                 [*dict.fromkeys(symbol_of(item.order.instrument_id) for item in session.pending_entries)][::-1])
        if pending not in session.pending_entries:
            return waits  # Binance changed its contract's terms: denied natively
        small = None
        try:
            equity = require_admission(snapshot, session.manifest, session.brake.budget, flat=False, symbols=[symbol], terms=terms)
        except EntryRefusal as exc:
            if session.entry_gate is None:
                raise
            small, equity = exc, exc.equity
            live_brake.observe(session, snapshot, time.monotonic())
            if session.stopping:
                return waits  # at the brake's line this read closes everything
        require_entry(session, pending.order)
        if session.persistence_late or session.interrupting:
            return waits  # found by this check: the entry waits and reads the account again (engine.live_connection), or goes with the run
        past = past_limit(session, pending, equity, live_brake.wallet(snapshot))
        differences = {} if shared else live_connection.entry_differences(session, snapshot)
        # What is not the run's takes its share of the equity, and the entry is denied for it below.
        if past is None and "foreign" not in differences and not (small and small.detail == "entry_minimum_too_large"):  # no order of that contract is within it
            require_entry_size(session, pending.order, equity)
        if session.entry_gate is None:
            live_connection.require_send_time(pending)
        elif live_observation.expired(pending):
            deny_first(session, "entry_hold_expired", "entry_hold_expired")
            return waits
        if differences:
            # Binance's positions or orders are not the native cache's (findings 20261114-25 and -29). A fill or cancel
            # between the read and now disagrees for a moment, so this entry reads again while each read finds something
            # else (#6599; the owner, 2026-12-28). A lasting difference (lasting), or any in the
            # ENTRY_READS-th read, sends nothing. Empty positions here mean the orders differ; the read is the
            # observation.
            pending.disagreed += 1
            stays = lasting(pending.differed, differences)
            less = holds_less(differences) and not {"unknown_orders", "foreign"} & pending.differed.keys()
            pending.differed = differences
            if not stays and pending.disagreed < ENTRY_READS:
                session.event("entry_reread", strict=False, client_order_id=str(pending.order.client_order_id),
                              positions=differences.get("positions", []), observation=observation)
                session.account_observation = None
                live_observation.start_observation(session, "entry")
                return waits
            if live_connection.phantom(session, cache := native_cache(session.any_source()), snapshot):
                live_connection.venue_flat_exit(session, cache, snapshot)  # the STOP path journals the waiting entries
                return waits
            if session.entry_gate is not None and less:  # the owner, 2026-12-31 (#6816)
                session.pending_entries.pop(0)  # before the gate closes, which holds the entries behind it
                session.account_observation, session.connection.unsent_since = None, None
                live_connection.close_entries(session, "unverified", observation=observation, positions=differences["positions"])
                live_connection.deny(session, pending.order, "entry_position_smaller", pending.held_ns(),
                                     reason="Binance holds less of a position than the run")
                return waits
            if set(differences) == {"foreign"}:
                session.account_observation, session.connection.unequal = None, 0  # the positions match
                # Denies every entry waiting, this one first, or refuses them and ends the run where none can be denied.
                live_connection.close_entries(session, "foreign", symbol=sorted(differences["foreign"])[0], foreign=differences["foreign"],
                                              observation=observation)
                return waits
            raise Refusal("LIVE_CONNECTION_UNVERIFIED", "Binance's positions or orders differ from the native cache "
                                                        f"in {pending.disagreed} reads, so no entry is sent: {differences}")
        if small:  # the owner, 2027-01-02 (#6933)
            deny_taken(session, small.detail, str(small))
            return pending, (snapshot, observation)
        try:
            behind_ms = require_clock(snapshot)  # each read for entries has the venue's time too (design §3.9)
        except Refusal as exc:
            if getattr(exc, "code", None) != "LIVE_CLOCK" or session.entry_gate is None:
                raise
            deny_first(session, "entry_clock_skew", "clock")  # over the limit and nothing else (the user, 2026-11-13)
            return waits
        if not live_observation.in_time(pending.order, behind_ms):
            deny_first(session, "entry_hold_expired", "entry_hold_expired")
            return waits
        source = session.any_source()  # the submit checks the native equity too, where one past it ends the run (engine.order_rules)
        own, result = usdt_equity(source), open_result(source)
        if past is None and own is not None and result is not None:
            past = past_limit(session, pending, own, own - result)
        if past is not None:
            deny_taken(session, past, PAST_LIMIT[past])
            return pending, (snapshot, observation)
        session.event("entry_verified", observation=observation)
        # Native submit may synchronously dispatch callbacks. Remove this
        # unsubmitted intent first; no retries or fabricated native events.
        session.pending_entries.pop(0)
        session.account_observation, session.connection.unsent_since = None, None
        if pending.held:
            session.event("entry_released", strict=False, client_order_id=str(pending.order.client_order_id),
                          held_ns=pending.held_ns(), observation=observation)
        session.group.append(pending.order.client_order_id)
        session.group_room -= 1
        pending.submit(pending.order, client_id=pending.client_id)
        return pending, (snapshot, observation)
    except Exception as exc:
        # Not raised: the Observer's own failure path stops the node without closing anything, and the run may hold
        # positions (entries join them). The Observer goes on to the STOP path in this same tick.
        code = getattr(exc, "code", type(exc).__name__)
        if code == "LIVE_ACCOUNT_RESPONSE" and session.entry_gate is not None and session.pending_entries[:1] == [pending]:
            try:  # Binance's answer was incomplete: it says nothing of the account (the owner, 2026-12-31; #6816)
                deny_first(session, "entry_account_incomplete", str(exc))
                return waits
            except Exception as denial:
                exc, code = denial, getattr(denial, "code", type(denial).__name__)
        if pending not in session.pending_entries:  # taken out to be denied or sent
            live_connection.refused(session, pending, code, str(exc)[:1000])
        live_connection.refuse_entries(session, code, str(exc))
        return waits
