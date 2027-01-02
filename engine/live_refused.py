"""A close the source sent itself that is refused because nothing was left to close (#6718): its position's stop or target
filled meanwhile. The refusal is no failure of the run once that position is found flat at Binance and in the native cache.
And a stop whose submission Binance answered with a 429 or 5xx, once it is known not to be there (#6736)."""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any

from nautilus_trader.adapters.binance import decode_binance_futures_client_order_id
from nautilus_trader.model import OrderSide, OrderStatus, OrderType

from engine import protection
from engine.config import symbol_of
from engine.live_records import contract
from engine.live_venue import venue_legs
from engine.order_rules import unclosed

# rc7's Binance futures adapter sends OrderRejected with this reason only when the request certainly left no order at
# Binance: not sent (validation, credentials), or a definite venue answer that is neither retryable nor ambiguous
# (crates/adapters/binance futures/execution.rs and common/failure.rs at v2.0.0rc7). A submit whose outcome it could
# not learn stays in flight for reconciliation and may end INFLIGHT_TIMEOUT, when Binance may still have filled it.
NOT_TAKEN = "submit-order-error: "
REDUCE_ONLY_REFUSED = "Binance error -2022 "  # "ReduceOnly Order is rejected."; read from the loopback venue only
REDUCE_ONLY_DENIED = "REDUCE_ONLY_WOULD_INCREASE_POSITION"  # Nautilus's reason for a close of a position it holds closed
# Binance's codes for an entry refused alone (lost_alone), from its list of error codes and the loopback venue only: "Margin is
# insufficient.", "Order would immediately trigger." and its conditional orders' own, and a post-only order that would trade; then
# (the owner, 2027-01-02; #6933) a limit price above the contract's band or below it, the best opposite price outside it, more than the
# leverage allows on the contract, and less than its minimum notional. A code of the key, the account or its modes is none of these.
LOST_ALONE = {-2019: "entry_margin_insufficient", -2021: "entry_trigger_passed", -4142: "entry_trigger_passed", -5022: "entry_would_trade",
              -4016: "entry_price_outside_band", -4024: "entry_price_outside_band", -4131: "entry_counterparty_outside_band",
              -2027: "entry_over_position_limit", -4164: "entry_under_minimum"}
MARGIN_DENIED = "INITIAL_MARGIN_EXCEEDS_FREE_BALANCE"  # Nautilus's reason for one order (no order list reaches it)
# A close of the source's refused for having nothing to close is judged within this long, a comparison under way and its own
# included, once the native cache answers (Session.persistence_late); then it fails the run (settle_refused).
REFUSED_NS = 15 * 10**9
# Two reads count as two only this far apart (unlisted_stops); while a refused close is judged, one runs every second.
APART_NS = 9 * 10**9


@dataclass
class RefusedClose:
    refused_ns: int  # monotonic
    judged_from_ns: int  # monotonic: REFUSED_NS counts from here, the refusal or the last tick without the native cache's answer
    position_id: Any
    flat: bool = False  # a read begun after the refusal found nothing on the position's contract and side


def refused_reduction(event) -> bool:
    """Whether a refusal says that a reduce-only order had nothing to reduce: Nautilus's denial, or Binance's -2022."""
    name, reason = type(event).__name__, str(getattr(event, "reason", ""))
    return name == "OrderDenied" and reason.startswith(REDUCE_ONLY_DENIED) or \
        name == "OrderRejected" and reason.startswith(NOT_TAKEN + REDUCE_ONLY_REFUSED)


def lost_alone(event) -> str | None:
    """Why a refusal costs the run no more than the order, when that is an entry (`entry_denied`'s detail), or None: its margin is
    not covered, by Nautilus's denial or Binance's -2019 (#6845), or Binance's code names another (LOST_ALONE; #6873, #6933). A conditional order Binance refuses only once it has triggered ends as "REJECTED" in rc7, with
    no cause to tell."""
    name, reason = type(event).__name__, str(getattr(event, "reason", ""))
    if name == "OrderDenied" and reason.startswith(MARGIN_DENIED):
        return "entry_margin_insufficient"
    if name == "OrderRejected" and reason.startswith(NOT_TAKEN):
        return next((detail for code, detail in LOST_ALONE.items() if reason.startswith(f"{NOT_TAKEN}Binance error {code} ")), None)
    return None


def nothing_to_close(session, cache, event) -> bool:
    """Whether a close the source sent itself was refused because nothing was left to close, its stop or target having filled
    meanwhile (#6718): a reduce-only MARKET or LIMIT order that names its position. It fails the run unless that position is
    then found flat (settle_refused), or the run was already being stopped: its close and the source's met, and the stop ends clean
    only on a read that finds the account flat (#7042; the owner, 2027-01-02)."""
    if not refused_reduction(event):
        return False
    cid = event.client_order_id
    order, position = cache.order(cid), cache.position_id(cid)
    if session.mode != "run" or session.interrupting or session.rewarming or position is None or not order.is_reduce_only \
            or order.order_type not in (OrderType.MARKET, OrderType.LIMIT):
        return False
    if not session.stopping:
        session.refused_closes[str(cid)] = RefusedClose(now := time.monotonic_ns(), now, position)
    session.event("close_refused", strict=False, client_order_id=str(cid), position_id=str(position), reason=str(event.reason))
    return True


def fail_refused(session) -> None:
    session.refused_closes.clear()
    session.native_order_failure = True
    session.begin_stop("native_order_failure")


def settle_refused(session, cache, snapshot: dict | None = None) -> None:
    """A close of the source's own refused for having nothing to close (nothing_to_close) is no failure once
    a read begun after it shows nothing on its contract and side at Binance and the native cache holds its position
    closed (#6718). One that Binance still holds something of, or that is not found so within REFUSED_NS, fails the run as
    any other refusal does."""
    for cid, refused in list(session.refused_closes.items()):
        position = cache.position(refused.position_id)
        if snapshot is not None and snapshot["monotonic_ns"] > refused.refused_ns:
            try:
                refused.flat = (symbol_of(position.instrument_id), "LONG" if position.entry == OrderSide.BUY else "SHORT") \
                    not in venue_legs(snapshot)
            except (KeyError, TypeError, ValueError, ArithmeticError):
                pass  # it says nothing: read again
            else:
                if not refused.flat:
                    return fail_refused(session)
        if refused.flat and position.is_closed:
            del session.refused_closes[cid]
            session.event("close_unneeded", strict=False, client_order_id=cid, position_id=str(position.id))
        elif session.persistence_late:  # no comparison is judged meanwhile (engine.live_connection.tick)
            refused.judged_from_ns = time.monotonic_ns()
        elif time.monotonic_ns() - refused.judged_from_ns > REFUSED_NS:
            return fail_refused(session)


def venue_orders(snapshot: dict, symbols) -> dict[str, list[tuple[set[str], str]]]:
    """The open orders a read lists on each contract: every ID Binance gives one, and its client order ID."""
    listed: dict[str, list[tuple[set[str], str]]] = {symbol: [] for symbol in symbols}
    for row in (*snapshot["orders"], *snapshot["algo_orders"]):
        if row["symbol"] in listed:
            listed[row["symbol"]].append((
                {str(row[name]) for name in ("orderId", "algoId", "actualOrderId") if row.get(name) not in (None, "", 0)},
                # Binance holds the client ID the native adapter encoded; decoded, it is the native one
                decode_binance_futures_client_order_id(str(row.get("clientOrderId") or row.get("clientAlgoId") or ""))))
    return listed


def unlisted_stops(session, cache, snapshot: dict, found: dict) -> None:
    """The run's stops still SUBMITTED that two complete reads in a row, both begun after the submission, did not list
    (#6736): Binance answered it with a 429 or 5xx, which rc7 takes as unknown, and holds none. Session.check_protection
    then does not wait the allowance out. A read that is slow or failed says nothing. Nor does one of a contract on which
    Binance holds another quantity than the cache, an order the cache does not know so, or a stop of the run's in flight:
    the stop may have filled, or an earlier one may still protect the position."""
    if "response" in found or "observation" in found:
        return
    state, read_ns, before = session.connection, snapshot["monotonic_ns"], session.connection.unlisted
    state.unlisted = {}
    unsure = {row["symbol"] for row in found.get("positions", ())}.union(
        found.get("unknown_orders", ()), found.get("stale_orders", ()), found.get("foreign", ()))
    flying = found.get("in_flight", {}).keys() - unsure
    listed = venue_orders(snapshot, flying) if flying else {}
    for symbol in flying:
        sent = {str(order.client_order_id): order for order in unclosed(cache, {"instrument_id": contract(symbol)})
                if str(order.client_order_id) in found["in_flight"][symbol]
                and order.is_reduce_only and order.order_type.name in protection.STOP_TYPES}
        ids = {str(order.venue_order_id) for order in sent.values() if order.venue_order_id is not None}
        if any(client in sent or row & ids for row, client in listed[symbol]):
            continue
        for cid, order in sent.items():
            if order.status == OrderStatus.SUBMITTED and cid in session.submitted \
                    and read_ns > session.submitted[cid][0] * 10**9:
                state.unlisted[cid] = before.get(cid, read_ns)
    session.unplaced = {cid for cid, first in state.unlisted.items() if read_ns - first >= APART_NS}
