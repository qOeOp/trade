"""Binance settles a delisted contract by closing the run's position itself (#6394).

At the delisting time (exchangeInfo deliveryDate) Binance ends trading and closes each position with an order of its
own, which it names SETTLEMENTS. rc7 does not book that fill: engine.live_node filters the external orders no strategy
claims. A claim made before the settlement would be worse: the user stream's report of the order has no reduce-only,
so in hedge mode the engine opens an opposite position with it. Its periodic position check does book a claimed
contract's trades as Binance lists them, reduce-only, at their price and fee.

So from LEAD_NS before the delisting time entries on the contract stay closed, and while its instance still holds a
position there, the account is read every few seconds. A read that finds the contract's position gone also reads
Binance's orders on it since the delisting time and the trades of those named a settlement. Only a SETTLING contract
whose every position of the instance was closed whole by such an order is a settlement: it is journalled
(`contract_settled`), and where each order is one trade the instance claims the contract. The next position check then
books the trade, the position closes and the run goes on. Nothing here makes an order, a fill or a position.

Recorded but not booked, so the run ends as it did: a settlement order of several trades (rc7 books only the first,
each trade read alone being an order of its own quantity), and one a start finds already made (rc7 loads no contract
that is not TRADING and drops its trades). Neither recorded nor claimed: a close under any other name (a liquidation,
an ADL, by hand), a leg of several positions, a settlement Binance never scheduled. No check on a position still open
changes (engine.protection, the 90 seconds without a stop)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
import time

from nautilus_trader.model import PositionSide
from nautilus_trader.trading import Strategy

from engine.delisting import UNSCHEDULED_MS
from engine.live_errors import LiveRefusal as Refusal
from engine.live_records import contract, strategy_ids

SETTLEMENTS = ("settlement_autoclose-", "delivery_autoclose-")  # rc7 futures OrderUpdateData.is_settlement
LEAD_NS = 5 * 10**9  # the first of 32 delistings read on 2026-12-25 settled in the second of the delisting time
HEARD_NS = 5 * 10**9  # age of a settlement order before it counts: its user-stream report must meet no claim
BOOK_SECONDS = 60  # a claimed settlement not booked by then (the position check runs every 30 s) is a difference again


@dataclass
class Settlement:
    delivery: dict[str, int] = field(default_factory=dict)  # contract -> its delisting time (ms), of the latest read
    awaited: set[str] = field(default_factory=set)  # contracts past it whose instance holds a position not settled yet
    settled: set[str] = field(default_factory=set)  # journalled `contract_settled`
    claimed: set[str] = field(default_factory=set)  # of those, the ones the engine has still to book
    since: float = 0.0  # when the latest was claimed (monotonic)


def scheduled(session, symbol: str, row: Mapping) -> None:
    """Keep the contract's delisting time from its exchangeInfo row; none, or a postponed one, replaces it."""
    when = row.get("deliveryDate")
    if type(when) is int and 1 <= when < UNSCHEDULED_MS:
        session.settlement.delivery[symbol] = when
    else:
        session.settlement.delivery.pop(symbol, None)


def due(session, symbol: str) -> bool:
    """The contract's delisting time has come: no entry on it, whatever its latest status."""
    when = session.settlement.delivery.get(symbol)
    return when is not None and time.time_ns() >= when * 1_000_000 - LEAD_NS


def read(reader, snapshot: Mapping, awaited: Mapping[str, int]) -> dict[str, list[dict]]:
    """Of the `awaited` contracts (-> delisting time) Binance holds no position on, the filled settlement orders, each
    with its `trades`. Read after the snapshot's positions, so a position gone there has its order here."""
    try:
        held = {row["symbol"] for row in snapshot["positions"] if Decimal(row["positionAmt"])}
        return {symbol: [{**row, "trades": reader.get("/fapi/v1/userTrades", symbol=symbol, orderId=row["orderId"])}
                         for row in reader.get("/fapi/v1/allOrders", symbol=symbol, startTime=when)
                         if str(row["clientOrderId"]).startswith(SETTLEMENTS) and row["status"] == "FILLED"]
                for symbol, when in awaited.items() if symbol not in held}
    except Refusal:  # a ValueError too: Binance not reached keeps its own code
        raise
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not supply complete order observations") from exc


def instrument(snapshot: Mapping, symbol: str) -> Mapping:
    """The contract's exchangeInfo row of an account read; empty when the read was incomplete."""
    return snapshot.get("symbols", {}).get(symbol, {}).get("instrument") or {}


def settling(snapshot: Mapping, symbol: str) -> bool:
    return instrument(snapshot, symbol).get("status") == "SETTLING"


def claim(session, symbol: str, claimed: bool = True) -> None:
    """The contract's instance owns the external orders of its contract, or no longer does."""
    Strategy.set_external_order_instrument_ids(session.owner(strategy_ids(session.manifest)[symbol]),
                                               [contract(symbol)] if claimed else [])


def positions(session, cache, symbol: str) -> list:
    return cache.positions_open(instrument_id=contract(symbol), strategy_id=strategy_ids(session.manifest)[symbol])


def prove(session, cache, snapshot: Mapping) -> None:
    """Journal each contract whose every open position an account read shows closed whole by Binance's settlement, and
    claim it where the engine can book that."""
    state = session.settlement
    for symbol, rows in snapshot.get("settlements", {}).items():
        try:
            fills = [[Decimal(trade["qty"]) for trade in row["trades"]] for row in rows]
            closed = sorted((row["side"], Decimal(row["executedQty"])) for row in rows)
            if symbol in state.settled or not rows or not settling(snapshot, symbol) \
                    or time.time_ns() - max(row["updateTime"] for row in rows) * 1_000_000 < HEARD_NS \
                    or [sum(found) for found in fills] != [Decimal(row["executedQty"]) for row in rows]:
                continue
            events = [_event(symbol, row, state.delivery[symbol]) for row in rows]
        except (KeyError, TypeError, ValueError, ArithmeticError):
            continue  # an answer that cannot be judged proves nothing
        if closed != sorted(("SELL" if position.side == PositionSide.LONG else "BUY", position.quantity.as_decimal())
                            for position in positions(session, cache, symbol)):
            continue
        state.settled.add(symbol)
        for event in events:
            session.event("contract_settled", strict=False, **event)
        if all(len(found) == 1 for found in fills):
            state.claimed.add(symbol)
            state.since = time.monotonic()
            claim(session, symbol)


def _event(symbol: str, row: Mapping, delivery: int) -> dict:
    """Binance's own account of the settlement order; rc7 books its trade under the venue order ID."""
    fees: dict[str, Decimal] = {}
    for trade in row["trades"]:
        fees[trade["commissionAsset"]] = fees.get(trade["commissionAsset"], Decimal(0)) + Decimal(trade["commission"])
    return {"symbol": symbol, "client_order_id": str(row["orderId"]), "cause": row["clientOrderId"],
            "delisted_ns": delivery * 1_000_000,
            "side": row["side"], "quantity": row["executedQty"], "price": row["avgPrice"], "trades": len(row["trades"]),
            "commission": [f"{fee} {asset}" for asset, fee in fees.items()]}


def follow(session, cache) -> None:
    """Release the claim of each settlement the engine has booked, and note the contracts one is still awaited on."""
    state = session.settlement
    for symbol in [symbol for symbol in state.claimed if not positions(session, cache, symbol)]:
        state.claimed.discard(symbol)
        claim(session, symbol, False)
    state.awaited = {symbol for symbol in state.delivery if symbol not in state.settled and due(session, symbol)
                     and positions(session, cache, symbol)}


def booking(session) -> bool:
    """The engine has still to book a settlement: Binance's account and the native cache differ by it, for BOOK_SECONDS."""
    state = session.settlement
    return bool(state.claimed) and time.monotonic() - state.since < BOOK_SECONDS
