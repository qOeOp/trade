"""Keeping a position's one stop at the position's size while its entry fills in parts. Copy what the class holds into the
entry class (a source is one file), with these imports and `position_orders` of passed_stop.py; write `submit_stop`.

In __init__, after `super().__init__()` (never an argument), set `self.stop_cancels, self.stop_replaced = set(), {}`; on_save needs
neither. Call `keep_stop(position_id)` where the position or its stop may have changed:
    on_position_opened, on_position_changed    the event's position
    on_order_accepted                          `self.cache.position_id(event.client_order_id)`
    on_order_canceled                          the same, only for an ID in `self.stop_cancels`, which it discards first
    on_bar, each one-minute bar                every open position but those `close_passed_stops` returns
In on_order_cancel_rejected only discard. That, and a close that ended unfilled or in part, waits for the next one-minute bar:
answering it at once would send orders without end at one instant.
Where the trigger is already passed `submit_stop` closes instead: cancel what is left of the entry, then one reduce-only IOC
limit for the position; so do on_order_rejected and on_order_denied of a stop, when `closing(position_id)` is false. A target
that must hold the position's size is kept the same way, by its own tag."""

from nautilus_trader.model import OrderType, TimeInForce


class KeptStop:
    STOP_TYPES = (OrderType.STOP_MARKET, OrderType.STOP_LIMIT, OrderType.TRAILING_STOP_MARKET)

    def closing(self, position_id):
        """Whether an order that closes the position is on its way: a stop or a second close beside it would be too much."""
        return any(order.is_reduce_only and not order.is_closed and order.order_type not in self.STOP_TYPES
                   and (order.order_type == OrderType.MARKET or order.time_in_force in (TimeInForce.IOC, TimeInForce.FOK))
                   for order in self.position_orders(position_id))

    def keep_stop(self, position_id):
        """Send the position's stop when it has none, or cancel one that holds too little, or too much beside another
        open position on its side; its OrderCanceled comes back here and sends the new one. One step at a time: parts
        that fill before the exchange has answered are counted when it has."""
        position = None if position_id is None else self.cache.position(position_id)
        if position is None or position.is_closed:
            self.stop_replaced.pop(position_id, None)
            return
        if self.closing(position_id):
            return
        stops = [order for order in self.position_orders(position_id)
                 if order.is_reduce_only and order.order_type in self.STOP_TYPES and not order.is_closed]
        if not stops:
            self.submit_stop(position)
            return
        stop = stops[-1]
        if not stop.is_open or stop.client_order_id in self.stop_cancels:
            return  # sent and not accepted yet, or its cancel is not answered yet
        held = stop.init_event.quantity.as_decimal() - stop.filled_qty.as_decimal()  # what Binance holds of it
        size = position.quantity.as_decimal()
        beside = len(self.cache.positions_open(instrument_id=self.instrument_id, side=position.side)) > 1
        # Once per instant of the clock, not of the fills, which share one: in a replay a command can fill a resting entry
        # again at the same instant, without end; in Live the clock has moved on by the new stop's acceptance.
        now = self.clock.timestamp_ns()
        if (held < size or held > size and beside) and self.stop_replaced.get(position_id) != now:
            self.stop_replaced[position_id] = now
            self.stop_cancels.add(stop.client_order_id)
            self.cancel_order(stop.client_order_id)

    def submit_stop(self, position):
        """The source's own: one reduce-only stop for `position.quantity` on the closing side (the close above when its
        trigger is passed), with its tags and `position_id=position.id`."""
        raise NotImplementedError
