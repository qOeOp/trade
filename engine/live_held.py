"""A held start: a resumed run that holds around an open position reads the account until it is flat, journals
whether its positions have their stops, and withdraws the entry orders it inherited (engine.live, design §3.4)."""
from __future__ import annotations
from decimal import Decimal
import time

from nautilus_trader.trading import Strategy

from engine import live_observation, live_settlement, protection
from engine.live_connection import PHANTOM_READS
from engine.live_errors import LiveRefusal as Refusal
from engine.live_records import keep, owned, pending_orders
from engine.live_venue import require_flat, venue_legs


HELD_READ_SECONDS = 30
HELD_FAILED_READS = 3  # in a row: what protects the positions is then not known, and the user is told
TOLD_AGAIN_SECONDS, LASTING_READS = 3600, 20  # reads that fail now and then are told at most this often, unless so many in a row
# Binance's names of the order types engine.protection counts as stops, as its native names.
VENUE_STOPS = {"STOP_MARKET": "STOP_MARKET", "STOP": "STOP_LIMIT", "TRAILING_STOP_MARKET": "TRAILING_STOP_MARKET"}


def held_cover(snapshot: dict) -> dict:
    """What one account read shows a held run to lack. `positions`: each side of a contract that holds more than the
    stops at Binance that close it (engine.protection's judgment on the venue's own rows, conditional and regular
    orders alike; a Hedge order closes the side it names when it sells a LONG or buys a SHORT). `entries`: the
    orders at Binance that would open or add to a position, which no process would protect once filled. Both empty:
    every position has its stops and nothing can add to one. `holding`: how many sides of contracts hold a position
    (none: only orders keep the account from flat)."""
    try:
        held = venue_legs(snapshot)
        closing: dict[tuple[str, str], list[protection.Order]] = {}
        entries = []
        for row in (*snapshot["orders"], *snapshot["algo_orders"]):
            # Live admits only hedge-mode accounts (engine.live_venue): a row of another side cannot be judged.
            side = {"LONG": "LONG", "SHORT": "SHORT"}[row["positionSide"]]
            closes = row["side"] == ("SELL" if side == "LONG" else "BUY")
            key = (row["symbol"], side)
            if not closes:
                entries.append({"symbol": row["symbol"], "side": side})
                continue
            kind = row["type"] if "type" in row else row["orderType"]  # openAlgoOrders rows say `type` too
            if row.get("closePosition") is True:
                leaves = held.get(key, Decimal(0))  # closes whatever the side holds
            elif "quantity" in row:  # a conditional order
                leaves = Decimal(row["quantity"])
            else:
                leaves = Decimal(row["origQty"]) - Decimal(row.get("executedQty", "0"))
            closing.setdefault(key, []).append(
                protection.Order(row["side"], VENUE_STOPS.get(kind, kind), True, "ACCEPTED", leaves))
        positions = []
        for (symbol, side), quantity in sorted(held.items()):
            stops = protection.stop_quantity(quantity if side == "LONG" else -quantity, closing.get((symbol, side), ()))
            if stops < quantity:
                positions.append({"symbol": symbol, "side": side, "position": str(quantity), "stops": str(stops)})
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not supply complete position/order observations") from exc
    return {"holding": len(held), "positions": positions,
            "entries": sorted(entries, key=lambda row: (row["symbol"], row["side"]))}


UNREADABLE: dict = {"holding": None, "positions": [], "entries": [], "entries_kept": False, "unreadable": True}


def held_failed(session, code: str, now: float) -> None:
    """A read failed or answered without the account (`code`). The HELD_FAILED_READS-th in a row is journalled as an
    unreadable answer, unless that was the latest verdict; the next read judged then says what it shows (#6912)."""
    state = session.connection
    state.held_failures += 1
    if (state.held_failures >= HELD_FAILED_READS and state.held_cover != UNREADABLE
            and (state.unread_since is None or now - state.unread_since >= TOLD_AGAIN_SECONDS
                 or state.held_failures >= LASTING_READS)):
        state.held_cover, state.unread_since = UNREADABLE, now
        session.event("held_uncovered", strict=False, code=code, **UNREADABLE)


def held_verdict(session, snapshot: dict, observation: str | None = None) -> None:
    """Journal what a held run's account read shows, once per change: `held_covered`, or `held_uncovered` with the
    positions short of stops and the entry orders still working. `entries_kept`: the read began after this start
    asked for its inherited entries' cancels (held_withdraw) and still shows entry orders, so they could not be
    withdrawn. `unreadable`: the answer's rows could not be judged, which shows no stop either. (One read that failed
    is not judged at all: held_tick reads again, and says `unreadable` after HELD_FAILED_READS.)"""
    state = session.connection
    try:
        found = held_cover(snapshot)
        kept = bool(found["entries"]) and state.withdrawn_ns is not None and snapshot["monotonic_ns"] > state.withdrawn_ns
        verdict = {**found, "entries_kept": kept, "unreadable": False}
    except (Refusal, KeyError, TypeError):
        verdict = UNREADABLE
    if verdict == state.held_cover:
        return
    state.held_cover = verdict
    observation = observation or keep(session.output, "held-account", snapshot)
    if verdict["positions"] or verdict["entries"] or verdict["unreadable"]:
        session.event("held_uncovered", strict=False, observation=observation, **verdict)
    else:
        session.event("held_covered", strict=False, observation=observation, holding=verdict["holding"])


def held_withdraw(session, cache, now: float) -> None:
    """A held start withdraws the entry orders it inherited: no source will place a stop behind their fills. Each
    gets a native cancel through the run's registered identity, repeated while the order stays open
    (Session.cancel_open). An order at Binance the native cache does not hold cannot be cancelled from here; the
    account reads say whether any entry order is still working (held_verdict)."""
    state = session.connection
    for order in owned(lambda strategy_id: pending_orders(cache, strategy_id), session.manifest):
        if order.is_reduce_only:
            continue
        cid = str(order.client_order_id)
        first = cid not in session.canceled
        try:
            session.cancel_open(cache, [order], now)
        except Exception as exc:
            session.canceled[cid] = now  # asked again after the usual interval
            if cid not in state.withdraw_failed:
                state.withdraw_failed.add(cid)
                session.event("entry_cancel_failed", reason="held", client_order_id=cid,
                              failure_type=type(exc).__name__, strict=False)
        else:
            if first:
                session.event("entry_cancel_requested", reason="held", client_order_id=cid, strict=False)
    if state.withdrawn_ns is None:
        state.withdrawn_ns = time.monotonic_ns()


def held_tick(session, cache, now: float) -> None:
    """A resumed run holding around an open position reads the account until it is flat (its exchange stops, or the
    user at Binance); then it ends this start so the next one trades again (engine.live, design §3.4). Each read
    that is not flat is judged for stops and working entries (held_verdict). A flat read with a position still in the
    cache (a stop's fill rc7's reconciliation dropped), or with an inherited order Binance has not answered (it may
    have filled it while no process heard it, #5248), first queries the run's open orders natively (#4025); the order's
    end is waited for, and after a failed read the position asked for again, until PHANTOM_READS reads found it flat (#6679)."""
    state = session.connection
    live_settlement.follow(session, cache)
    if state.observation is None:
        interval = live_settlement.pace(session) if session.settlement.awaited else HELD_READ_SECONDS
        if state.last_compare is None or now - state.last_compare >= interval:
            state.last_compare = now
            state.observation = live_observation.observe_account(session, "held")
        return
    try:
        snapshot = live_observation.observed_account(session, "held", state.observation)
    except Refusal as exc:
        state.observation, state.phantom_ns = None, None
        held_failed(session, exc.code, now)
        return
    if snapshot is None:
        return
    state.observation = None
    live_settlement.prove(session, cache, snapshot)
    try:
        require_flat(snapshot)
    except Refusal as exc:
        if exc.code == "LIVE_ACCOUNT_NOT_FLAT":
            state.held_failures = 0
            held_verdict(session, snapshot)
        else:
            held_failed(session, exc.code, now)
        return
    state.held_failures = 0
    state.phantom_reads += 1
    if state.phantom_reads < PHANTOM_READS and (
            session.submitted or state.phantom_ns is None and owned(cache.positions_open, session.manifest)):
        state.phantom_ns = snapshot["monotonic_ns"]
        for order in owned(cache.orders, session.manifest):
            if not order.is_closed:
                Strategy.query_order(session.owner(order.strategy_id), order)
        return
    observation = keep(session.output, "held-account", snapshot)
    session.held_flat = True
    session.event("venue_flat_while_held", strict=False, observation=observation)
    session.begin_stop("held_flat")
