"""A stop a source exchanges while Binance has answered neither the old one nor its cancel (#6915): the cancel waits, and a new
stop that only comes too early is denied alone (live/README.md, "Exchanging a position's stop")."""
from __future__ import annotations

from decimal import Decimal

from nautilus_trader.model import OrderPendingCancel, OrderStatus
from nautilus_trader.trading import Strategy

from engine import protection
from engine.config import symbol_of
from engine.live_connection import deny_natively, entry_fields
from engine.order_rules import native_cache, stops_held, violation


# engine.order_rules.violation's answer when a stop holds too much, its last check of an exit. Were the two to differ, a
# stop sent early would end the run as any breach does.
STOPS_OVER = "the working stops of one position hold at most its quantity"
UNANSWERED = frozenset({OrderStatus.INITIALIZED, OrderStatus.SUBMITTED})


def own_stop(order) -> bool:
    return order.is_reduce_only and order.order_type.name in protection.STOP_TYPES


def early_stop(session, source, order, position, client_id, params) -> bool:
    """Deny `order` natively, never sent, when it is a stop that only comes too early: its one breach of the order rules is
    that its position's stops would hold too much, and they would not without those whose cancel Binance has not answered or
    is kept (#6915; the owner, 2027-01-01). The run goes on, and one that is stopping stops as it would have: no failure.
    The position is short of its stop meanwhile, which Session.check_protection bounds. Any other breach, and a stop submitted
    from within a denial's callbacks, ends the run."""
    if session.mode != "run" or session.entry_gate is None or session.denying or not own_stop(order):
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
    if not session.early_cancels or (cid := event.client_order_id) not in session.early_cancels:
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
