"""Behaviours of the pinned Nautilus that the product relies on and does not implement itself, each locked by a minimal
native case on the replay's own venue (engine.run.add_venue) so that an upgrade which changes one fails here first.

- Bar execution splits a bar's volume over its four prices (a quarter each, rounded to the size step): a limit larger
  than a quarter fills in quarters, a market order's remainder fills one tick worse, and a bar whose quarter rounds to
  nothing fills nothing (engine/README.md, fills).
- A reduce-only order is resized to what is left of its position and cancelled when the position closes
  (`sync_reduce_only_orders`); Binance does neither, which the strategy-authoring rules tell sources. An order still
  submitted is not resized: a stop sent on the first of two fills at one timestamp keeps that fill's quantity until
  the source replaces it (the strategy-authoring rule: check again on the stop's OrderAccepted). Orders sent at a
  stamp make the venue match a resting entry again against the same bar, so it fills again (the rule: replace a stop
  at most once per timestamp; #5209).
- An unsent order routed to an execution algorithm ends CANCELED without reaching the venue (engine.unsent, Paper's
  cancel of an entry that waits for its terms read).
- The risk engine denies an entry whose initial margin exceeds the free balance (order_rules' three-times-equity cap
  relies on it below a leverage of 3).
- The risk engine's submit rate (engine.config.MAX_ORDER_SUBMIT_RATE, Binance's 300 orders in 10 s) lets a burst of
  that many at one stamp through and denies the next one in the same window (OrderDenied RATE_LIMIT_EXCEEDED), not
  queued; the window then reopens. Replay, Paper and Live share the constant.
- A SUBMITTED order is in the cache's in-flight index: Live follows its submissions from that index alone
  (engine.live_session.follow_submissions, every second), never building each order the run ever sent.
"""

from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from nautilus_trader.backtest import BacktestEngine, BacktestEngineConfig
from nautilus_trader.risk import RiskEngineConfig
from nautilus_trader.common import LoggerConfig, LogLevel
from nautilus_trader.data import DataEngineConfig
from nautilus_trader.model import (
    Bar, ExecAlgorithmId, OrderSide, Price, Quantity, StrategyId, TimeInForce, TraderId,
)
from nautilus_trader.trading import ExecutionAlgorithm, ExecutionAlgorithmConfig, Strategy, StrategyConfig

from engine import unsent
from engine.live_records import strategy_ids
from engine.live_session import Session
from engine.run import ACCOUNT_CONTRACT, add_venue, with_margins
from tests.engine.test_fill_model import BAR_NS, BAR_TYPE, FLAT, INSTRUMENT, INSTRUMENT_ID, START, fees

GATE = ExecAlgorithmId("TEST-GATE")


class Script(Strategy):
    """Calls `act(self, n)` on the n-th one-minute bar; keeps the denials."""

    def __init__(self, act):
        super().__init__(StrategyConfig(strategy_id=StrategyId("P-1")))
        self.act, self.count, self.denied = act, 0, []

    def on_start(self):
        self.subscribe_bars(BAR_TYPE)

    def on_bar(self, bar):
        self.count += 1
        self.act(self, self.count)

    def on_order_denied(self, event):
        self.denied.append(str(event.reason))

    def open_position(self):
        return self.cache.positions_open()[0]


def replay(act=lambda source, count: None, *, volume="40.000", bars=6, instrument=INSTRUMENT,
           script=Script, algorithm=None, commander=None):
    """(fills as (side, quantity, price), orders as (type, status, quantity), the source) of a replay of `bars` flat
    one-minute bars of `volume`."""
    account = ACCOUNT_CONTRACT
    engine = BacktestEngine(BacktestEngineConfig(
        trader_id=TraderId(account["trader_id"]), logging=LoggerConfig(stdout_level=LogLevel.ERROR),
        risk_engine=RiskEngineConfig(max_order_submit_rate=account["max_order_submit_rate"]),
        data_engine=DataEngineConfig(time_bars_timestamp_on_close=account["time_bars_timestamp_on_close"],
                                     time_bars_skip_first_non_full_bar=account["time_bars_skip_first_non_full_bar"],
                                     validate_data_sequence=account["validate_data_sequence"])))
    try:
        add_venue(engine, fees())
        engine.add_instrument(instrument)
        if algorithm is not None:
            engine.add_strategy(commander)
            engine.add_exec_algorithm(ExecutionAlgorithm(ExecutionAlgorithmConfig(exec_algorithm_id=algorithm)))
        source = script(act)
        engine.add_strategy(source)
        prices = [Price.from_str(value) for value in FLAT]
        engine.add_data([Bar(BAR_TYPE, *prices, Quantity.from_str(volume), START + index * BAR_NS,
                             START + index * BAR_NS) for index in range(1, bars + 1)])
        engine.run()
        fills = [(str(row["order_side"]).rsplit(".", 1)[-1], row["last_qty"], row["last_px"])
                 for row in engine.generate_fills_report().reset_index().to_dict("records")]
        orders = [(order.order_type.name, order.status.name, str(order.quantity)) for order in engine.cache.orders()]
        return fills, orders, source
    finally:
        engine.dispose()


def on_second_bar(make):
    def act(source, count):
        if count == 2:
            source.submit_order(make(source.order_factory))
    return act


class BarExecutionTests(unittest.TestCase):
    def test_a_limit_larger_than_a_quarter_of_the_bar_fills_in_quarters(self):
        fills, _, _ = replay(on_second_bar(lambda factory: factory.limit(
            INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("25.000"), Price.from_str("99.50"))))
        self.assertEqual(fills, [("BUY", "10.000", "99.50"), ("BUY", "10.000", "99.50"), ("BUY", "5.000", "99.50")])

    def test_a_market_order_fills_a_quarter_at_the_price_and_the_rest_one_tick_worse(self):
        fills, _, _ = replay(on_second_bar(lambda factory: factory.market(
            INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("25.000"))))
        self.assertEqual(fills, [("BUY", "10.000", "100.00"), ("BUY", "15.000", "100.01")])

    def test_a_bar_whose_quarter_rounds_to_nothing_fills_nothing(self):
        def limit(factory):
            return factory.limit(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("0.002"), Price.from_str("99.50"))
        fills, orders, _ = replay(on_second_bar(limit), volume="0.001")  # one size step: a quarter rounds to 0
        self.assertEqual((fills, orders), ([], [("LIMIT", "ACCEPTED", "0.002")]))
        fills, _, _ = replay(on_second_bar(limit), volume="0.004")
        self.assertEqual(fills, [("BUY", "0.001", "99.50"), ("BUY", "0.001", "99.50")])


class ReduceOnlyTests(unittest.TestCase):
    def test_a_reduce_only_stop_follows_its_position_down_and_is_cancelled_when_it_closes(self):
        def act(source, count):
            factory, quantity = source.order_factory, Quantity.from_str
            if count == 2:
                source.submit_order(factory.market(INSTRUMENT_ID, OrderSide.BUY, quantity("0.500")))
            elif count == 3:
                source.held_stop = factory.stop_market(INSTRUMENT_ID, OrderSide.SELL, quantity("0.500"),
                                                  Price.from_str("90.00"), reduce_only=True)
                source.submit_order(source.held_stop, position_id=source.open_position().id)
            elif count == 4:
                source.submit_order(factory.market(INSTRUMENT_ID, OrderSide.SELL, quantity("0.200"), reduce_only=True),
                                    position_id=source.open_position().id)
            elif count == 5:
                source.after_partial = str(source.cache.order(source.held_stop.client_order_id).quantity)
                source.submit_order(factory.market(INSTRUMENT_ID, OrderSide.SELL, quantity("0.300"), reduce_only=True),
                                    position_id=source.open_position().id)
        _, orders, source = replay(act)
        self.assertEqual(source.after_partial, "0.300")
        self.assertEqual(orders[1], ("STOP_MARKET", "CANCELED", "0.300"))


class Events(Script):
    def __init__(self, act):
        super().__init__(act)
        self.events, self.kept = [], []

    def on_order_event(self, event):
        self.events.append(type(event).__name__)
        if type(event).__name__ == "OrderCanceled":  # the source reads and orders as after any native cancel
            order = self.cache.order(event.client_order_id)
            self.submit_order(self.order_factory.limit(INSTRUMENT_ID, OrderSide.BUY, order.quantity,
                                                       Price.from_str("90.00"), time_in_force=TimeInForce.GTC))


class UnsentCancelTests(unittest.TestCase):
    def test_an_unsent_order_ends_canceled_without_reaching_the_venue(self):
        def act(source, count):
            factory, quantity = source.order_factory, Quantity.from_str("1.000")
            if count == 2:  # both would fill on this flat bar or the next
                for order in (factory.limit(INSTRUMENT_ID, OrderSide.BUY, quantity, Price.from_str("105.00"),
                                            time_in_force=TimeInForce.GTD, expire_time=START + 20 * BAR_NS, tags=["a"]),
                              factory.stop_market(INSTRUMENT_ID, OrderSide.BUY, quantity, Price.from_str("99.00"))):
                    unsent.cancel(commander, order, GATE)
                    cached = source.cache.order(order.client_order_id)
                    source.kept.append({key for key, value in cached.to_dict().items()
                                        if key in order.to_dict() and order.to_dict()[key] != value})

        commander = Strategy(StrategyConfig(strategy_id=StrategyId("GATE-unsent")))
        fills, orders, source = replay(act, script=Events, algorithm=GATE, commander=commander)
        self.assertEqual(source.events, ["OrderInitialized", "OrderCanceled", "OrderInitialized"] * 2
                         + ["OrderSubmitted"] * 2 + ["OrderAccepted"] * 2)
        self.assertEqual(fills, [])
        self.assertEqual(sorted(orders), [("LIMIT", "ACCEPTED", "1.000")] * 2 + [
            ("LIMIT", "CANCELED", "1.000"), ("STOP_MARKET", "CANCELED", "1.000")])
        for changed in source.kept:
            self.assertLessEqual(changed, {"exec_algorithm_id", "exec_spawn_id", "status", "events", "event_count",
                                           "last_event", "ts_last", "ts_closed"})


class StopOnFirstFill(Script):
    """Submits a reduce-only stop for the position on the entry's first fill; with `replace`, on the stop's
    OrderAccepted it cancels a stop smaller than the position and submits one for it on OrderCanceled."""

    replace = False

    def __init__(self, act):
        super().__init__(act)
        self.stop = None

    def submit_stop(self):
        position = self.open_position()
        self.stop = self.order_factory.stop_market(INSTRUMENT_ID, OrderSide.SELL, position.quantity,
                                                   Price.from_str("90.00"), reduce_only=True)
        self.submit_order(self.stop, position_id=position.id)

    def on_order_filled(self, event):
        if self.stop is None and event.order_side == OrderSide.BUY:
            self.submit_stop()

    def on_order_accepted(self, event):
        stop = self.stop and self.cache.order(self.stop.client_order_id)
        if self.replace and stop and event.client_order_id == stop.client_order_id \
                and stop.quantity < self.open_position().quantity:
            self.cancel_order(stop.client_order_id)

    def on_order_canceled(self, event):
        if self.stop is not None and event.client_order_id == self.stop.client_order_id:
            self.submit_stop()


class BurstStopTests(unittest.TestCase):
    def test_a_stop_sent_on_the_first_of_two_fills_at_one_stamp_keeps_its_quantity_until_replaced(self):
        entry = on_second_bar(lambda factory: factory.limit(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("15.000"),
                                                            Price.from_str("100.50")))
        for replace, held in ((False, "10.000"), (True, "15.000")):
            with self.subTest(replace=replace):
                script = type("Probe", (StopOnFirstFill,), {"replace": replace})
                fills, orders, _ = replay(entry, script=script)
                self.assertEqual(fills, [("BUY", "10.000", "100.00"), ("BUY", "5.000", "100.50")])
                self.assertEqual(orders[-1], ("STOP_MARKET", "ACCEPTED", held))

    def test_each_order_sent_at_a_stamp_fills_a_resting_entry_again_against_the_same_bar(self):
        entry = on_second_bar(lambda factory: factory.limit(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("500.000"),
                                                            Price.from_str("101.50")))

        def sending(count):
            def on_order_filled(source, event):
                if event.order_side == OrderSide.BUY and source.sent < count:
                    source.sent += 1
                    source.submit_order(source.order_factory.limit(
                        INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("0.001"), Price.from_str("50.00")))
            return type("Sender", (Script,), {"sent": 0, "on_order_filled": on_order_filled})

        filled = {count: len(replay(entry, script=sending(count), bars=3)[0]) for count in (0, 5)}
        self.assertEqual(filled, {0: 5, 5: 9})  # orders sent at the stamp make the venue match the entry again


class NoHistory:
    """A native cache whose Cache.orders, which builds every order ever sent, may not be read."""

    def __init__(self, cache):
        self.cache = cache

    def __getattr__(self, name):
        if name == "orders":
            raise AssertionError("Cache.orders read")
        return getattr(self.cache, name)


class Followed(Script):
    """Follows the run's submissions (engine.live_session) on each OrderSubmitted, with closed orders in the cache."""

    MANIFEST = {"run_id": "followed", "symbols": ["AAAUSDT"], "config": {"duration_seconds": None}}

    def __init__(self, act):
        Strategy.__init__(self, StrategyConfig(strategy_id=strategy_ids(self.MANIFEST)["AAAUSDT"]))
        self.act, self.count, self.denied, self.followed = act, 0, [], []
        self.output = tempfile.TemporaryDirectory()
        self.session = Session(self.MANIFEST, Path(self.output.name), "run")

    def on_order_submitted(self, event):
        self.session.follow_submissions(NoHistory(self.cache), 0.0)
        self.followed.append((str(event.client_order_id), list(self.session.submitted)))


class SubmissionTests(unittest.TestCase):
    def test_a_submitted_order_is_in_the_in_flight_index(self):
        def act(source, count):
            if count == 1:
                source.submit_order(source.order_factory.market(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("1.000")))
            elif count == 2:
                source.close_position(source.open_position())
            elif count == 3:
                source.submit_order(source.order_factory.limit(
                    INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("1.000"), Price.from_str("50.00")))
        _, orders, source = replay(act, bars=4, script=Followed)
        source.output.cleanup()
        self.assertEqual([status for _, status, _ in orders], ["FILLED", "FILLED", "ACCEPTED"])
        self.assertEqual([found for _, found in source.followed], [[cid] for cid, _ in source.followed])


class SubmitRateTests(unittest.TestCase):
    def test_a_burst_up_to_the_ten_second_window_passes_and_the_next_order_in_it_is_denied(self):
        limit = int(ACCOUNT_CONTRACT["max_order_submit_rate"].split("/")[0])

        def act(source, count):
            for _ in range(limit + 1 if count == 2 else 1 if count == 3 else 0):  # bar 3 is a minute later
                source.submit_order(source.order_factory.limit(
                    INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("0.100"), Price.from_str("60.00")))
        _, orders, source = replay(act, bars=3)
        self.assertEqual(ACCOUNT_CONTRACT["max_order_submit_rate"], "300/00:00:10")
        self.assertEqual([status for _, status, _ in orders].count("ACCEPTED"), limit + 1)
        self.assertEqual(source.denied, ["RATE_LIMIT_EXCEEDED"])


class MarginTests(unittest.TestCase):
    def test_an_entry_whose_initial_margin_exceeds_the_free_balance_is_denied(self):
        account = ACCOUNT_CONTRACT
        instrument = with_margins(INSTRUMENT, (account["initial_margin_rate"], account["maintenance_margin_rate"]))
        equity, leverage = Decimal(account["starting_balance_usdt"]), Decimal(account["default_leverage"])
        for multiple, filled in (("2.9", True), ("3.1", False)):
            quantity = Quantity.from_str(f"{equity * Decimal(multiple) / 100:.3f}")  # at the bars' price of 100
            with self.subTest(multiple=multiple):
                fills, orders, source = replay(on_second_bar(lambda factory: factory.market(
                    INSTRUMENT_ID, OrderSide.BUY, quantity)), volume="100000.000", instrument=instrument)
                self.assertEqual(bool(fills), filled)
                if not filled:
                    self.assertEqual(orders, [("MARKET", "DENIED", str(quantity))])
                    self.assertRegex(source.denied[0], "^INITIAL_MARGIN_EXCEEDS_FREE_BALANCE")
        self.assertEqual(leverage, 3)  # the multiple above is the replay's default leverage


if __name__ == "__main__":
    unittest.main()
