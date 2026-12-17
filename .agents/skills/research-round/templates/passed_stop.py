"""Closing a position whose STOP_LIMIT the price ran past. Copy what the class holds into the entry class (a source is
one file), with these imports.

Call it on each closed one-minute bar of the contract, and leave the positions it returns alone on that bar:
    closing = self.close_passed_stops(bar)
In on_order_canceled and on_order_expired, return when `self.passed_stop_ended(event)` is true, before code of the source's
own that replaces a cancelled stop. on_position_closed still cancels a closed position's remaining stop.
Keep one stop per position. The state is the native orders' tags, the new stop's included (Paper's recovery forgets a
closing order that filled nothing), so on_save needs nothing for it."""

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from nautilus_trader.model import BarType, OrderSide, OrderType, Price, TimeInForce


class PassedStop:
    CLOSE_SLIP = Decimal("0.005")  # how far past the last close the closing limit still pays: a choice of the source
    NEW_STOP_GAP = Decimal("0.05")  # a new stop's trigger past the last close, and its limit past the trigger: as well
    CLOSING_TAG = "passed-stop"

    def close_passed_stops(self, bar):
        """The IDs of the open positions being closed. One starts when `bar` closes past both the trigger and the limit
        of its open STOP_LIMIT, and goes on, one reduce-only IOC limit a bar, until it is flat."""
        closing = set()
        for position in self.cache.positions_open(instrument_id=self.instrument_id, strategy_id=self.strategy_id):
            orders = self.position_orders(position.id)
            stops = [order for order in orders if self.is_passed_stop(order, bar.close.as_decimal())]
            begun = [order for order in orders if self.CLOSING_TAG in (order.tags or ())]
            if not stops and not begun:
                continue
            closing.add(position.id)
            if any(order.time_in_force == TimeInForce.IOC and not order.is_closed for order in begun):
                continue  # Live: the last one is still on its way
            stop = (stops or begun)[-1]
            self.submit_order(self.order_factory.limit(
                self.instrument_id, stop.side, position.quantity,
                self.price_past(bar.close.as_decimal(), stop.side, self.CLOSE_SLIP),
                time_in_force=TimeInForce.IOC, reduce_only=True, tags=self.closing_tags(stop)), position_id=position.id)
        return closing

    def passed_stop_ended(self, event):
        """Whether the cancelled or expired order is one of these. A close that left the position open cancels the
        passed stop; that stop's cancellation puts a new one past the last close, which the next close may fill beside."""
        order = self.cache.order(event.client_order_id)
        position = self.cache.position_for_order(event.client_order_id)
        last = self.cache.bar(BarType.from_str(f"{self.instrument_id}-1-MINUTE-LAST-EXTERNAL"))
        tagged = self.CLOSING_TAG in (order.tags or ())
        if position is None or position.is_closed or last is None:
            return tagged
        close = last.close.as_decimal()
        orders = self.position_orders(position.id)
        if tagged and order.time_in_force == TimeInForce.IOC:
            for stop in orders:
                if self.is_passed_stop(stop, close) and not stop.is_pending_cancel:
                    self.cancel_order(stop.client_order_id)
            return True
        if not tagged and not any(self.CLOSING_TAG in (other.tags or ()) for other in orders):
            return False
        if order.order_type != OrderType.STOP_LIMIT or not order.is_reduce_only:
            return tagged
        trigger = self.price_past(close, order.side, self.NEW_STOP_GAP)
        self.submit_order(self.order_factory.stop_limit(
            self.instrument_id, order.side, position.quantity, trigger_price=trigger,
            price=self.price_past(trigger.as_decimal(), order.side, self.NEW_STOP_GAP), reduce_only=True,
            tags=self.closing_tags(order)), position_id=position.id)
        return True

    def position_orders(self, position_id):
        """Every order of the position. After a restart orders_for_position holds only those with a fill."""
        found = {order.client_order_id: order for order in self.cache.orders_for_position(position_id)}
        for order in [*self.cache.orders_open(), *self.cache.orders_inflight()]:
            if self.cache.position_id(order.client_order_id) == position_id:
                found[order.client_order_id] = order
        return sorted(found.values(), key=lambda order: order.ts_init)

    @staticmethod
    def is_passed_stop(order, close):
        """By price: Live never sets is_triggered."""
        if order.order_type != OrderType.STOP_LIMIT or not order.is_reduce_only or not order.is_open:
            return False
        levels = order.trigger_price.as_decimal(), order.price.as_decimal()
        return close > max(levels) if order.side == OrderSide.BUY else close < min(levels)

    def price_past(self, price, side, share):
        """`price` moved by `share` against an order of `side`, on the tick beyond."""
        buys = side == OrderSide.BUY
        instrument = self.cache.instrument(self.instrument_id)
        tick = instrument.price_increment.as_decimal()
        ticks = (price * (1 + share if buys else 1 - share) / tick).to_integral_value(ROUND_CEILING if buys else ROUND_FLOOR)
        return Price.from_decimal_dp(max(ticks, 1) * tick, instrument.price_precision)

    def closing_tags(self, order):
        """The plan tag of the order it takes over from, then the exit's: the report reads both."""
        return [*(tag for tag in order.tags or () if tag.startswith("plan:")), "exit:stop", self.CLOSING_TAG]
