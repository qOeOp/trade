"""What Binance's REST read and the native cache disagree on, and how long a disagreement is not one yet; engine.live_connection
decides what follows from it."""
from __future__ import annotations

from decimal import Decimal

from nautilus_trader.model import OrderStatus, PositionSide

from engine import live_refused
from engine.live_errors import LiveRefusal as Refusal
from engine.live_records import contract as contract_id, strategy_ids
from engine.live_venue import outside, require_account_mode, require_clock, venue_legs
from engine.order_rules import unclosed

# Native order states whose venue state may still be changing; a comparison seeing one is not yet consistent.
IN_FLIGHT = frozenset({OrderStatus.SUBMITTED, OrderStatus.PENDING_UPDATE, OrderStatus.PENDING_CANCEL})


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


def compare(snapshot: dict, cache, manifest: dict, absent=frozenset()) -> dict:
    """What the venue's REST read and the native cache disagree on, contract by contract; empty when they agree.
    `foreign` maps each contract to what of it is not the run's: a position or order on a contract outside the run, or an order the
    cache does not hold at all. `unknown_orders`, to the run's own that it holds as ended and under no ID Binance lists;
    `stale_orders`, to those it knows only as a closed order's or by a former ID (the read may be older than the cache). An order in `absent` counts as in
    flight only once Binance lists it."""
    found: dict = {}
    strategies = strategy_ids(manifest)
    try:
        if elsewhere := outside(snapshot, manifest):
            found["foreign"] = elsewhere
    except Refusal as exc:
        found["observation"] = [exc.code]
    for check, name in ((require_account_mode, "account_mode"), (lambda read, _: require_clock(read), "clock")):
        try:
            check(snapshot, manifest)
        except Refusal as exc:
            # A slow or incomplete read says nothing about the account: the check reads again.
            transient = exc.code in {"LIVE_OBSERVATION_STALE", "LIVE_ACCOUNT_RESPONSE"}
            found.setdefault("observation" if transient else name, []).append(exc.code)
    try:
        differences = position_differences(snapshot, cache, manifest)
        at_venue = live_refused.venue_orders(snapshot, strategies)
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return {"response": ["LIVE_ACCOUNT_RESPONSE"]}
    if differences:
        found["positions"] = differences
    for symbol, strategy in strategies.items():
        instrument = contract_id(symbol)
        for position in cache.positions_open(instrument_id=instrument):
            if position.strategy_id != strategy:
                found.setdefault("foreign", {}).setdefault(symbol, []).append(str(position.id))
        ids: set[str] = set()  # of working orders
        silent: set[str] = set()  # those in `absent` that Binance still has not answered
        in_flight: set[str] = set()  # in-flight orders' venue and client IDs (one may have no venue ID yet)
        for order in unclosed(cache, {"instrument_id": instrument}):
            current = None if order.venue_order_id is None else str(order.venue_order_id)
            if order.status == OrderStatus.INITIALIZED:
                continue
            if order.status in IN_FLIGHT or current is None:
                in_flight.update({str(order.client_order_id), current or ""} - {""})
                if current is None and str(order.client_order_id) in absent:
                    silent.add(str(order.client_order_id))
                    continue
                found.setdefault("in_flight", {}).setdefault(symbol, []).append(str(order.client_order_id))
                continue
            if order.strategy_id != strategy:
                found.setdefault("foreign", {}).setdefault(symbol, []).append(str(order.client_order_id))
            ids.add(current)
        former: set[str] | None = None  # closed orders', and every order's former ones: read only for an unmatched row
        sent: set[str] = set()  # the client ID of each
        for row, client in at_venue[symbol]:
            if row & ids or row & in_flight or client in in_flight:
                if client in silent:
                    found.setdefault("in_flight", {}).setdefault(symbol, []).append(client)
                continue
            if former is None:  # Cache.orders builds each order the run ever sent on the contract
                former = set()
                for order in cache.orders(instrument_id=instrument):
                    sent.add(str(order.client_order_id))
                    former.update(map(str, order.venue_order_ids))
                    if order.is_closed and order.venue_order_id is not None:
                        former.add(str(order.venue_order_id))
            found.setdefault("stale_orders" if row & former else "unknown_orders" if client in sent else "foreign", {}).setdefault(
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


def settle_stale(state, found: dict) -> None:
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
