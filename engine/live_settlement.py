"""Binance settles a delisted contract by closing the run's position itself (#6394).

At the delisting time (exchangeInfo deliveryDate) Binance ends trading and closes each position with an order of its
own, which it names SETTLEMENTS. rc7 does not book that fill: engine.live_node filters the external orders no strategy
claims. A claim made before the settlement would be worse: the user stream's report of the order has no reduce-only,
so in hedge mode the engine opens an opposite position with it. Its periodic position check does book a claimed
contract's trades as Binance lists them, reduce-only, at their price and fee.

So from LEAD_NS before the delisting time entries on the contract stay closed, and while its instance still holds a
position there, the account is read every few seconds. A read that finds the contract's position gone also reads
Binance's orders on it since the delisting time and the trades of those named a settlement. Only a SETTLING contract
whose positions of the instance were closed whole by such orders is a settlement: it is journalled
(`contract_settled`), and where each position has one order of one trade the instance claims the contract. The next
position check then books the trade, the position closes and the run goes on. A check that met the trade before the
claim never books it (#6558). After the user stream's report checks wait 15 seconds (engine.live_node), longer than a
claim takes unless the account cannot be read; one can come first when the stream lost the report. Nothing here makes an
order, a fill or a position.

rc7 cannot book the others: of an order it did not send it books the first trade alone, as a filled order of that
size, and rejects the rest; its order report has no reduce-only and would open an opposite position. So a settlement
of several trades, or a claimed one not booked within BOOK_SECONDS, ends this start as an interrupt does: nothing is
closed at market and every stop stays at Binance. The next start holds around the other positions, opens nothing
(engine.live_held), and the run ends once the account is flat, as for a settlement made while the run was down (rc7
loads no contract that is not TRADING and drops its trades).

Whatever is not proven so ends the run as before: a close under any other name (a liquidation, an ADL, by hand), a
settlement Binance never scheduled. The 90 seconds without a stop (engine.protection) are checked as before for every
position but a proven settlement's, which Binance no longer holds, and so are the 60 without a mark price; while another position is without its stop the start
does not end, so that check still decides."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
import time

from nautilus_trader.model import PositionSide
from nautilus_trader.trading import Strategy

from engine.contract_terms import ended
from engine.delisting import UNSCHEDULED_MS
from engine.live_errors import LiveRefusal as Refusal
from engine.live_records import contract, keep, strategy_ids

SETTLEMENTS = ("settlement_autoclose-", "delivery_autoclose-")  # rc7 futures OrderUpdateData.is_settlement
LEAD_NS = 5 * 10**9  # the first of 32 delistings read on 2026-12-25 settled in the second of the delisting time
HEARD_NS = 5 * 10**9  # age of a settlement order before it counts: its user-stream report must meet no claim
AWAIT_SECONDS, YOUNG_SECONDS = 10, 2  # a claim takes at most the first, and a read's time
BOOK_SECONDS = 60  # the engine books a claimed settlement at its next position check, which runs every 20 s


@dataclass
class Settlement:
    delivery: dict[str, int] = field(default_factory=dict)  # contract -> its delisting time (ms), of the latest read
    ended: set[str] = field(default_factory=set)  # contracts the latest read shows delisted for good
    awaited: set[str] = field(default_factory=set)  # contracts past it whose instance holds a position not settled yet
    settled: set[str] = field(default_factory=set)  # journalled `contract_settled`
    unbooked: set[str] = field(default_factory=set)  # of those, the ones still open in the native cache
    claimed: set[str] = field(default_factory=set)  # of those, the ones the engine can book
    young: bool = False  # the latest read found a settlement of less than HEARD_NS: read again soon
    since: float = 0.0  # when the latest was claimed (monotonic)


def scheduled(session, symbol: str, row: Mapping) -> None:
    """Keep the contract's delisting time from its exchangeInfo row; none, or a postponed one, replaces it. Whether it
    is delisted for good (engine.contract_terms.ended) too."""
    when = row.get("deliveryDate")
    if type(when) is int and 1 <= when < UNSCHEDULED_MS:
        session.settlement.delivery[symbol] = when
    else:
        session.settlement.delivery.pop(symbol, None)
    (session.settlement.ended.add if ended(row, time.time_ns()) else session.settlement.ended.discard)(symbol)


def traded(session) -> list[str]:
    """The run's contracts a trading start builds an instance for: all but those delisted for good, whose instrument rc7
    does not load, so that no history could warm an instance up. All of them when none is left."""
    symbols = list(session.manifest["symbols"])
    return [symbol for symbol in symbols if symbol not in session.settlement.ended] or symbols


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


def _legs(rows) -> dict[str, Decimal]:
    total: dict[str, Decimal] = {}
    for side, quantity in rows:
        total[side] = total.get(side, Decimal(0)) + quantity
    return total


def prove(session, cache, snapshot: Mapping) -> None:
    """Journal each contract whose every open position an account read shows closed whole by Binance's settlement, with
    that read, which holds the orders and their trades; claim it where the engine can book that."""
    state = session.settlement
    state.young = False
    for symbol, rows in snapshot.get("settlements", {}).items():
        try:
            fills = [[Decimal(trade["qty"]) for trade in row["trades"]] for row in rows]
            closed = [(row["side"], Decimal(row["executedQty"])) for row in rows]
            if symbol in state.settled or not rows or not settling(snapshot, symbol):
                continue
            if time.time_ns() - max(row["updateTime"] for row in rows) * 1_000_000 < HEARD_NS:
                state.young = True
                continue
            if [sum(found) for found in fills] != [quantity for _, quantity in closed]:
                continue
        except (KeyError, TypeError, ValueError, ArithmeticError):
            continue  # an answer that cannot be judged proves nothing
        held = [("SELL" if position.side == PositionSide.LONG else "BUY", position.quantity.as_decimal())
                for position in positions(session, cache, symbol)]
        if _legs(closed) != _legs(held):
            continue
        state.settled.add(symbol)
        state.unbooked.add(symbol)
        session.event("contract_settled", strict=False, symbol=symbol,
                      observation=keep(session.output, "settlement-account", dict(snapshot)))
        if sorted(closed) == sorted(held) and all(len(found) == 1 for found in fills):
            state.claimed.add(symbol)
            state.since = time.monotonic()
            claim(session, symbol)


def follow(session, cache) -> None:
    """Release the claim of each settlement the engine has booked, and note the contracts one is still awaited on."""
    state = session.settlement
    for symbol in [symbol for symbol in state.unbooked if not positions(session, cache, symbol)]:
        state.unbooked.discard(symbol)
        if symbol in state.claimed:
            state.claimed.discard(symbol)
            claim(session, symbol, False)
    state.awaited = {symbol for symbol in state.delivery if symbol not in state.settled and due(session, symbol)
                     and positions(session, cache, symbol)}


def pace(session) -> float:
    """Seconds between the account reads while a settlement is awaited; a young one is read again soon."""
    return YOUNG_SECONDS if session.settlement.young else AWAIT_SECONDS


def booking(session) -> bool:
    """The engine has still to book a settlement: Binance's account and the native cache differ by it."""
    return bool(session.settlement.unbooked)


def unbookable(session) -> bool:
    """A proven settlement the engine cannot book, or has not in BOOK_SECONDS."""
    state = session.settlement
    return bool(state.unbooked - state.claimed) or booking(session) and time.monotonic() - state.since >= BOOK_SECONDS
