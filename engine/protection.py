"""Stop-loss coverage, one judgment for the research audit, Paper and Live (docs/plans/r1-runtime-contract-20261110.zh.md, 7.2).

A position is covered when its own reduce-only stop orders (those submitted for its position ID) on its closing side,
accepted and neither triggered nor filled (native status ACCEPTED), hold at least its quantity in their unfilled
quantity. Positions are HEDGING, several to a contract (engine.order_rules); the research audit, which reads events
without a stop's position, sums positions and stops per side instead, which order rule 3 makes the same judgment of coverage. A gap
counts once it lasts longer than ALLOWANCE_NS of event time, the one execution bar a source has to place its stop.
A triggered stop that is closing the position starts that time again with each of its fills (filling; #5474, owner
2026-12-17), so closing over several thin minutes is no gap and one minute without a fill is. The audit does so only
for a side with one open position. On a live clock (Paper, its seal's audit) a closing stop has LIVE_DETECTION_NS more,
because the next minute's bar, and its fill, arrives late.
Live adds LIVE_DETECTION_NS: a stop accepted over REST is confirmed by the WebSocket's order update when Binance sends
one, and otherwise native code's open-order check confirms it a few seconds later; the allowance covers both.

The module reads plain values, so the audit can apply it to order state rebuilt from events and Paper and Live to
the native cache.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from collections.abc import Collection, Iterable, Mapping

ALLOWANCE_NS = 60_000_000_000  # one execution bar (engine.config.EXECUTION_BAR_MINUTES)
LIVE_DETECTION_NS = 30_000_000_000  # open-order check: 5 s threshold + 18 s interval (engine.live_node), with margin; not for one whose read failed
TRIGGERED = ("TRIGGERED", "PARTIALLY_FILLED")  # a stop fills only once triggered
STOP_TYPES = frozenset({"STOP_MARKET", "STOP_LIMIT", "TRAILING_STOP_MARKET", "TRAILING_STOP_LIMIT"})


@dataclass(frozen=True)
class Order:
    side: str  # BUY or SELL
    order_type: str  # native OrderType name
    reduce_only: bool
    status: str  # native OrderStatus name
    leaves: Decimal  # unfilled quantity
    filled: Decimal = Decimal(0)


def native(order, matching: Collection[str] = ()) -> Order:
    """A native order's coverage fields. rc7's Binance adapter reports a stop's trigger only by replacing the
    conditional order's venue ID with the new matching order's, and leaves the order ACCEPTED (#5482). The product
    modifies no order (engine.order_rules), so an accepted stop with a second venue ID has triggered. So has one whose
    only ID is among `matching`, the IDs Binance's matching engine lists as open: its acceptance was never heard."""
    kind, status = order.order_type.name, order.status.name
    if status == "ACCEPTED" and kind in STOP_TYPES and (
            len(set(map(str, order.venue_order_ids))) > 1 or str(order.venue_order_id) in matching):
        status = "TRIGGERED"
    return Order(order.side.name, kind, bool(order.is_reduce_only), status,
                 order.leaves_qty.as_decimal(), order.filled_qty.as_decimal())


def orders_of(cache, position_id) -> list:
    """The native orders submitted for one position: Cache.orders_for_position, and every other order the cache links
    to it (Cache.position_id). A cache loaded from its database (Paper's recovery, Live's restart) rebuilds
    orders_for_position from the position's fills alone, so a stop or target that has not filled is only in the
    order's own link (rc7 Cache.build_index; docs/plans/paper-recovery-open-orders-20261117.zh.md). Both consumers
    count only unfinished orders, so only open and in-flight ones are looked up there."""
    found = {order.client_order_id: order for order in cache.orders_for_position(position_id)}
    for order in [*cache.orders_open(), *cache.orders_inflight()]:
        if order.client_order_id not in found and cache.position_id(order.client_order_id) == position_id:
            found[order.client_order_id] = order
    return list(found.values())


def of_position(cache, position, matching: Collection[str] = ()) -> list[Order]:
    """The coverage fields (native) of the native orders submitted for `position` (orders_of) on its contract."""
    return [native(order, matching) for order in orders_of(cache, position.id)
            if order.instrument_id == position.instrument_id]


def _closing(held: Decimal, orders: Iterable[Order]) -> list[Order]:
    """The reduce-only stops among `orders` that close a signed quantity `held`, whatever their status."""
    closing = "SELL" if held > 0 else "BUY"
    return [order for order in orders if held and order.reduce_only and order.order_type in STOP_TYPES
            and order.side == closing]


def stop_quantity(held: Decimal, orders: Iterable[Order]) -> Decimal:
    """The unfilled quantity of the resting stops that close a signed quantity `held`; `orders` are the orders that
    may close it (one position's, or in the audit one side's)."""
    return sum((order.leaves for order in _closing(held, orders) if order.status == "ACCEPTED" and order.leaves > 0),
               Decimal(0))


def filling(held: Decimal, orders: Iterable[Order]) -> tuple[Decimal, bool]:
    """(what the stops of one position `held` have filled so far, finished ones included; whether a triggered one is
    closing it, so that the unfilled quantity of the resting and triggered ones still holds all of it). Gaps starts a
    gap again when the first grows while the second holds."""
    stops = _closing(held, orders)
    triggered = sum((order.leaves for order in stops if order.status in TRIGGERED), Decimal(0))
    return (sum((order.filled for order in stops), Decimal(0)),
            triggered > 0 and triggered + stop_quantity(held, stops) >= abs(held))


def covered(held: Decimal, orders: Iterable[Order]) -> bool:
    return stop_quantity(held, orders) >= abs(held)


class Gaps:
    """When each uncovered position's gap began, or its stops last filled, by event time; `update` takes the uncovered
    positions with their filling and returns the keys whose gap just outlasted the allowance, once per gap.
    `bar_delay_ns` is added while a stop is closing the position, for a clock that runs on before the next bar, and
    its fill, arrives."""

    def __init__(self, allowance_ns: int = ALLOWANCE_NS, bar_delay_ns: int = 0):
        self.allowance_ns, self.bar_delay_ns = allowance_ns, bar_delay_ns
        self.since: dict = {}
        self.filled: dict = {}  # key -> what its stops had filled; none yet for a gap restored from disk
        self.reported: set = set()

    def update(self, now_ns: int, uncovered: Mapping[str, tuple[Decimal, bool]]) -> list:
        again = {key for key, (filled, closing) in uncovered.items()
                 if closing and filled > self.filled.get(key, filled)}
        self.since = {key: now_ns if key in again else self.since.get(key, now_ns) for key in uncovered}
        self.filled = {key: filled for key, (filled, _) in uncovered.items()}
        self.reported &= uncovered.keys() - again
        late = sorted(key for key, since in self.since.items() if key not in self.reported
                      and now_ns - since > self.allowance_ns + (self.bar_delay_ns if uncovered[key][1] else 0))
        self.reported.update(late)
        return late
