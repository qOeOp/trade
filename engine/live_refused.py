"""A close the source sent itself that is refused because nothing was left to close (#6718): its position's stop or target
filled meanwhile. The refusal is no failure of the run once that position is found flat at Binance and in the native cache."""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any

from nautilus_trader.model import OrderSide, OrderType

from engine.config import symbol_of
from engine.live_venue import venue_legs

# rc7's Binance futures adapter sends OrderRejected with this reason only when the request certainly left no order at
# Binance: not sent (validation, credentials), or a definite venue answer that is neither retryable nor ambiguous
# (crates/adapters/binance futures/execution.rs and common/failure.rs at v2.0.0rc7). A submit whose outcome it could
# not learn stays in flight for reconciliation and may end INFLIGHT_TIMEOUT, when Binance may still have filled it.
NOT_TAKEN = "submit-order-error: "
REDUCE_ONLY_REFUSED = "Binance error -2022 "  # "ReduceOnly Order is rejected."; read from the loopback venue only
REDUCE_ONLY_DENIED = "REDUCE_ONLY_WOULD_INCREASE_POSITION"  # Nautilus's reason for a close of a position it holds closed
# A close of the source's refused for having nothing to close is judged within this long, a comparison under way and its own
# included, once the native cache answers (Session.persistence_late); then it fails the run (settle_refused).
REFUSED_NS = 15 * 10**9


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


def nothing_to_close(session, cache, event) -> bool:
    """Whether a close the source sent itself was refused because nothing was left to close, its stop or target having filled
    meanwhile (#6718): a reduce-only MARKET or LIMIT order that names its position. It fails the run unless that position is
    then found flat (settle_refused)."""
    if not refused_reduction(event):
        return False
    cid = event.client_order_id
    order, position = cache.order(cid), cache.position_id(cid)
    if session.mode != "run" or session.stopping or position is None or not order.is_reduce_only \
            or order.order_type not in (OrderType.MARKET, OrderType.LIMIT):
        return False
    session.refused_closes[str(cid)] = RefusedClose(now := time.monotonic_ns(), now, position)
    session.event("close_refused", strict=False, client_order_id=str(cid), position_id=str(position), reason=str(event.reason))
    return True


def fail_refused(session) -> None:
    session.refused_closes.clear()
    session.native_order_failure = session.failed = True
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
