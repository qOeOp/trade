"""research-round's kept_stop.py on the replay's own venue: an entry larger than a minute offers fills in parts (#6915). Its parts in Live:
tests/live_loopback/test_kept_stop.py."""

import unittest
from unittest import mock

from nautilus_trader.model import OrderSide, OrderType, Price, Quantity, TimeInForce

from engine.run import ACCOUNT_CONTRACT
from tests.engine.test_fill_model import INSTRUMENT_ID
from tests.engine.test_nautilus_behaviour import RISING, Script, on_second_bar, replay
from tests.helpers import load_script

TEMPLATES = ".agents/skills/research-round/templates/"
KeptStop = load_script(TEMPLATES + "kept_stop.py").KeptStop
PassedStop = load_script(TEMPLATES + "passed_stop.py").PassedStop


class Keeper(KeptStop, PassedStop, Script):
    def __init__(self, act):
        super().__init__(act)
        self.instrument_id = INSTRUMENT_ID
        self.stop_cancels, self.stop_replaced = set(), {}

    def on_bar(self, bar):
        super().on_bar(bar)
        for position in self.cache.positions_open():
            self.keep_stop(position.id)

    def on_position_opened(self, event):
        self.keep_stop(event.position_id)

    on_position_changed = on_position_opened

    def on_order_accepted(self, event):
        self.keep_stop(self.cache.position_id(event.client_order_id))

    def on_order_canceled(self, event):
        if event.client_order_id in self.stop_cancels:
            self.stop_cancels.discard(event.client_order_id)
            self.keep_stop(self.cache.position_id(event.client_order_id))

    def submit_stop(self, position):
        self.submit_order(self.order_factory.stop_market(INSTRUMENT_ID, OrderSide.SELL, position.quantity,
                                                         Price.from_str("90.00"), reduce_only=True), position_id=position.id)

    def on_stop(self):
        stops = [order for order in self.cache.orders_open() if order.order_type == OrderType.STOP_MARKET]
        self.ended = [str(order.init_event.quantity) for order in stops], str(self.open_position().quantity)


class Closer(Keeper):
    """Its stop's trigger is passed already, so it closes instead, at `price`."""

    price = "99.00"

    def submit_stop(self, position):
        self.submit_order(self.order_factory.limit(INSTRUMENT_ID, OrderSide.SELL, position.quantity, Price.from_str(self.price),
                                                   time_in_force=TimeInForce.IOC, reduce_only=True), position_id=position.id)

    def on_stop(self):
        pass


class KeptStopReplayTests(unittest.TestCase):
    def test_a_close_sent_instead_of_a_stop_is_sent_once(self):
        entry = on_second_bar(lambda factory: factory.limit(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("1.000"),
                                                            Price.from_str("101.50")))
        _, orders, source = replay(entry, script=Closer, volume=RISING)
        self.assertEqual((orders, source.denied), ([("LIMIT", "FILLED", "1.000")] * 2, []))

    def test_a_close_that_fills_in_part_or_not_at_all_is_sent_again_once_a_bar(self):
        entry = on_second_bar(lambda factory: factory.limit(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("30.000"),
                                                            Price.from_str("101.50")))
        for price in ("99.00", "150.00"):
            with self.subTest(price=price):
                _, orders, source = replay(entry, script=type("Probe", (Closer,), {"price": price}), volume=RISING)
                self.assertEqual(source.denied, [])
                self.assertIn(("LIMIT", "CANCELED"), {order[:2] for order in orders})
                self.assertLessEqual(len(orders), 1 + 2 * len(RISING))

    def test_where_the_entry_fills_at_once_it_trades_as_a_source_that_sends_one_stop(self):
        class Once(Keeper):
            def keep_stop(self, position_id):
                if position_id is not None and not self.stop_replaced:
                    self.stop_replaced[position_id] = True
                    self.submit_stop(self.cache.position(position_id))

        entry = on_second_bar(lambda factory: factory.market(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("1.000")))
        crash = {5: ("101.00", "101.00", "89.00", "89.50")}
        for prices in ({}, crash):
            with self.subTest(prices=prices):
                kept, once = (replay(entry, script=type("Probe", (script,), {"on_stop": lambda source: None}),
                                     volume=RISING, prices=prices)[:2] for script in (Keeper, Once))
                self.assertEqual(kept, once)
                self.assertEqual(len(kept[0]), 1 + bool(prices))

    def test_after_a_partial_exit_the_stop_is_cut_only_beside_another_position_on_its_side(self):
        for beside in (False, True):
            def act(source, count):
                if count == 2 or count == 3 and beside:
                    source.submit_order(source.order_factory.market(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("2.000")))
                elif count == 4:
                    position = min(source.cache.positions_open(), key=lambda found: found.ts_opened)
                    source.submit_order(source.order_factory.market(INSTRUMENT_ID, OrderSide.SELL, Quantity.from_str("1.500"),
                                                                    reduce_only=True), position_id=position.id)

            with self.subTest(beside=beside):
                _, _, source = replay(act, script=Keeper, volume=RISING)
                self.assertEqual((sorted(source.ended[0]), source.denied), (["0.500", "2.000"] if beside else ["2.000"], []))

    def test_the_stop_sent_last_has_the_positions_size_and_nothing_is_denied(self):
        """Also where each command fills the resting entry again at one instant, as under quotes execution: 400 fills, and a
        denied stop, came of one replacement a fill (#5209)."""
        def act(source, count):
            if count == 2:
                source.entry = source.order_factory.limit(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("2500.000"),
                                                          Price.from_str("101.50"))
                source.submit_order(source.entry)
            elif count == 5:
                source.cancel_order(source.entry.client_order_id)  # bar 6 makes up for what filled last

        for consumed in (True, False):
            with self.subTest(consumed=consumed), mock.patch.dict(ACCOUNT_CONTRACT, liquidity_consumption=consumed):
                fills, orders, source = replay(act, script=Keeper, volume=RISING)
                stops, held = source.ended
                self.assertEqual((stops, source.denied), ([held], []))
                self.assertGreater(len(fills), 2)
                self.assertLessEqual(len(orders), 1 + 2 * len(RISING))  # the entry; at most a replacement an instant


if __name__ == "__main__":
    unittest.main()
