"""Behaviours of the pinned Nautilus that the product relies on and does not implement itself, each locked by a minimal
native case on the replay's own venue (engine.run.add_venue) so that an upgrade which changes one fails here first.

- Bar execution splits a bar's volume over its four prices (a quarter each, rounded to the size step): a limit larger
  than a quarter fills in quarters, a market order's remainder fills one tick worse, and a bar whose quarter rounds to
  nothing fills nothing (engine/README.md, fills).
- A reduce-only order is resized to what is left of its position and cancelled when the position closes
  (`sync_reduce_only_orders`); Binance does neither, which the strategy-authoring rules tell sources. A stop sent on
  the first of two fills in one bar ends at the position. With consumed liquidity on (#5209), orders sent at a stamp
  do not fill a resting entry again against the same bar; a level's taken size returns only when the level's size
  changes, so a bar repeating a quarter fills less there and a market order finding it taken is REJECTED.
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
from types import SimpleNamespace
import unittest
from unittest import mock

from nautilus_trader.backtest import BacktestEngine, BacktestEngineConfig
from nautilus_trader.risk import RiskEngineConfig
from nautilus_trader.common import LoggerConfig, LogLevel
from nautilus_trader.data import DataEngineConfig
from nautilus_trader.model import (
    Bar, BarType, CryptoPerpetual, DataType, ExecAlgorithmId, InstrumentId, OrderSide, Price, Quantity, StrategyId, TimeInForce, TraderId,
)
from nautilus_trader.trading import ExecutionAlgorithm, ExecutionAlgorithmConfig, Strategy, StrategyConfig

from engine import strategy, unsent
from engine.fill import minute_levels
from engine.warmup import bar_type
from engine.live_records import strategy_ids
from engine.live_session import Session
from engine.run import ACCOUNT_CONTRACT, add_venue, with_margins
from tests.engine.test_fill_model import BAR_NS, BAR_TYPE, FLAT, INSTRUMENT, INSTRUMENT_ID, START, fees, native_engine

GATE = ExecAlgorithmId("TEST-GATE")


def with_levels(data: list, rows: list[dict]) -> list:
    """`data` as the replay streams it (engine.run.market_events): each contract's one-minute bars through
    engine.fill.minute_levels, the rest as they are."""
    steps = {bar_type(row["instrument_id"], "1-MINUTE"): row["instrument"].size_increment for row in rows}
    carried, out = {kind: [None] for kind in steps}, []
    for event in data:
        kind = getattr(event, "bar_type", None)
        out.extend(minute_levels([event], steps[kind], carried[kind], [0]) if kind in steps else [event])
    return out

class Script(Strategy):
    """Calls `act(self, n)` on the n-th one-minute bar; keeps the denials."""

    identity = "P-1"

    def __init__(self, act):
        super().__init__(StrategyConfig(strategy_id=StrategyId(self.identity)))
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
           script=Script, algorithm=None, commander=None, prices=None):
    """(fills as (side, quantity, price), orders as (type, status, quantity), the source) of a replay of `bars` flat
    one-minute bars of `volume`, or of each bar's volume in a list (a level's taken size returns only when the next
    bar's quarter differs); `prices` maps a bar's number to its (open, high, low, close) instead of FLAT."""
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
        volumes = [volume] * bars if isinstance(volume, str) else volume
        data = [Bar(BAR_TYPE, *(Price.from_str(value) for value in (prices or {}).get(index, FLAT)),
                    Quantity.from_str(volumes[index - 1]), START + index * BAR_NS, START + index * BAR_NS) for index in range(1, bars + 1)]
        engine.add_data(with_levels(data, [{"instrument_id": INSTRUMENT_ID, "instrument": instrument}]))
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


RISING = ["40.000", "44.000", "48.000", "52.000", "56.000", "60.000"]  # each bar's quarters differ: no level stays taken


class BarExecutionTests(unittest.TestCase):
    def test_a_limit_larger_than_a_quarter_of_the_bar_fills_in_quarters(self):
        fills, _, _ = replay(on_second_bar(lambda factory: factory.limit(
            INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("25.000"), Price.from_str("99.50"))), volume=RISING)
        self.assertEqual(fills, [("BUY", "12.000", "99.50"), ("BUY", "13.000", "99.50")])  # the lows of bars 3, 4

    def test_a_level_whose_quarter_repeats_stays_taken(self):
        fills, _, _ = replay(on_second_bar(lambda factory: factory.limit(
            INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("25.000"), Price.from_str("99.50"))))
        self.assertEqual(fills, [("BUY", "10.000", "99.50")])  # equal flat bars: the low's 10 never returns

    def test_a_market_order_fills_a_quarter_at_the_price_and_the_rest_one_tick_worse(self):
        fills, _, _ = replay(on_second_bar(lambda factory: factory.market(
            INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("25.000"))))
        self.assertEqual(fills, [("BUY", "10.000", "100.00"), ("BUY", "15.000", "100.01")])

    def test_a_bar_whose_quarter_rounds_to_nothing_fills_nothing(self):
        def limit(factory):
            return factory.limit(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("0.002"), Price.from_str("99.50"))
        fills, orders, _ = replay(on_second_bar(limit), volume="0.001")  # one size step: a quarter rounds to 0
        self.assertEqual((fills, orders), ([], [("LIMIT", "ACCEPTED", "0.002")]))
        fills, _, _ = replay(on_second_bar(limit), volume=["0.004", "0.004", "0.004", "0.008", "0.004", "0.004"])
        self.assertEqual(fills, [("BUY", "0.001", "99.50"), ("BUY", "0.001", "99.50")])


MOVED, STILL, RANGED, NEXT = ("100.40",) * 4, ("100.00",) * 4, ("100.40", "100.60", "100.20", "100.40"), ("100.50",) * 4


class ThinMinuteTests(unittest.TestCase):
    """engine.fill (#5317): bar 1 leaves 100.000 at 100.00, and orders sent at bar 2's close meet what bar 2 traded."""

    def fills(self, *bars, orders=((OrderSide.SELL, "500.000", "99.00", {}),)):
        """The fills and statuses of `orders` (a price or None for a market order) with `bars` (prices, volume) after bar 1."""
        def act(source, count):
            if count == 2:
                for side, quantity, price, options in orders:
                    arguments = (INSTRUMENT_ID, side, Quantity.from_str(quantity))
                    source.submit_order(source.order_factory.market(*arguments) if price is None else
                                        source.order_factory.limit(*arguments, Price.from_str(price), **options))
        fills, found, self.source = replay(act, volume=["400.000", *(volume for _, volume in bars)], bars=len(bars) + 1,
                                           prices={1: FLAT, **{index: bar for index, (bar, _) in enumerate(bars, 2)}})
        return fills, [status for _, status, _ in found]

    def test_a_limit_meets_only_what_its_own_minute_traded(self):
        for name, bar, volume, quantity, price in (
                ("flat, no volume", MOVED, "0.000", None, None), ("range, no volume", RANGED, "0.000", None, None),
                ("three steps", RANGED, "0.003", None, None), ("flat, uneven quarters", STILL, "0.007", "0.004", "100.00"),
                ("flat at the previous close", STILL, "40.000", "10.000", "100.00"),
                ("flat at a new price", MOVED, "40.000", "10.000", "100.40"), ("range", RANGED, "40.000", "10.000", "100.40"),
                ("range closing at the previous close", ("100.00", "100.20", "99.90", "100.00"), "40.000", "10.000", "100.00")):
            with self.subTest(name):
                self.assertEqual(self.fills((bar, volume)), ([("SELL", quantity, price)] if quantity else [],
                                                             ["PARTIALLY_FILLED" if quantity else "ACCEPTED"]))

    def test_the_rest_waits_for_a_minute_that_trades(self):
        for name, bars, expected in (
                ("thin minutes", [(MOVED, "0.000")] * 3 + [(NEXT, "44.000")], [("SELL", "11.000", "99.00")]),
                ("flat, thin, traded", [(STILL, "40.000"), (STILL, "0.000"), (NEXT, "48.000")],
                 [("SELL", "10.000", "100.00"), ("SELL", "12.000", "99.00")])):
            with self.subTest(name):
                self.assertEqual(self.fills(*bars)[0], expected)

    def test_limits_of_one_side_share_a_flat_minute_and_a_cancelled_fok_takes_none_of_it(self):
        sell = lambda quantity, price="99.00", **options: (OrderSide.SELL, quantity, price, options)  # noqa: E731
        fills, statuses = self.fills((STILL, "40.000"), orders=(
            sell("15.000", time_in_force=TimeInForce.FOK), sell("10.000", "100.01"), sell("7.000"), sell("7.000"),
            (OrderSide.BUY, "7.000", "101.00", {})))
        self.assertEqual(fills, [("SELL", "7.000", "100.00"), ("SELL", "3.000", "100.00"), ("BUY", "7.000", "100.00")])
        self.assertEqual(statuses, ["CANCELED", "ACCEPTED", "FILLED", "PARTIALLY_FILLED", "FILLED"])

    def test_a_source_can_neither_read_nor_publish_a_level(self):
        """A level comes ahead of its bar, so reading it would be look-ahead."""
        source = SimpleNamespace(strategy_id="S-1", breaches=[])
        source._runner_breach = lambda *found: source.breaches.append(found)
        strategy.Subscriptions.subscribe_data(source, DataType(strategy.MINUTE_LEVEL))
        strategy.Subscriptions.publish_data(source, DataType(strategy.MINUTE_LEVEL), None)
        self.assertEqual([code for code, _ in source.breaches], [strategy.OUTSIDE] * 2)

    def test_the_clients_own_data_is_refused_and_a_sources_own_is_served(self):
        """rc7's Binance client sends a BinanceBar with every kline, which no replay streams; a native type's name gets
        nothing in any mode (#6436)."""
        asked: list = []

        native = type("Native", (), {"subscribe_data": lambda self, data_type: asked.append(data_type.type_name)})
        source = type("Source", (strategy.Subscriptions, native), {"strategy_id": "S-1"})()
        breaches: list = []
        source._runner_breach = lambda *found: breaches.append(found)
        for name in ("BinanceBar", "BinanceFuturesTicker", "BinanceFuturesLiquidation", "QuoteTick", "Bar",
                     "MarkPriceUpdate", "OrderBookDeltas", "TradeTick", "MySignal", "BinancePremium", "YieldCurve"):
            source.subscribe_data(DataType(name))
        self.assertEqual(([code for code, _ in breaches], asked), ([strategy.OUTSIDE] * 7 + ["TRADES_NOT_SERVED"], ["MySignal", "BinancePremium", "YieldCurve"]))

    def test_metadata_beyond_the_contract_is_refused(self):
        """#6911: a replay streamed none of it, Paper and Live did."""
        asked: list = []
        native = type("Native", (), {"subscribe_data": lambda self, data_type: asked.append(data_type.metadata)})
        source = type("Source", (strategy.Subscriptions, native), {"strategy_id": "S-1"})()
        breaches: list = []
        source._runner_breach = lambda *found: breaches.append(found)
        with mock.patch.dict(strategy.SERVED, {"PremiumIndex": {"A"}}):
            for metadata in ({"instrument_id": "A"}, {"instrument_id": "A", "period": "1h"}):
                source.subscribe_data(DataType("PremiumIndex", metadata=metadata))
            source.subscribe_data(DataType("PremiumIndex", metadata={"instrument_id": "A"}, identifier="x"))
        self.assertEqual(([code for code, _ in breaches], asked), ([strategy.OUTSIDE] * 2, [{"instrument_id": "A"}]))

    def test_a_custom_type_nobody_publishes_is_refused_and_a_contract_of_the_run_is_held_without_its_instrument(self):
        """#6911; a contract delisted before a later start of a Paper or Live run has no instrument there."""
        asked: list = []
        native = type("Native", (), dict.fromkeys(("subscribe_data", "subscribe_mark_prices"), lambda self, given: asked.append(given)))
        source = type("Source", (strategy.Subscriptions, native), {"strategy_id": "S-1", "cache": mock.Mock(**{
            "instrument.return_value": None, "instruments.return_value": [mock.Mock(raw_symbol="LUNAUSDT")]})})()
        breaches: list = []
        source._runner_breach = lambda *found: breaches.append(found)
        for source._runner_publishes in (True, False):
            source.subscribe_data(DataType("Mine"))
        with mock.patch.dict(strategy.SERVED, {"Metrics": {"A"}}):
            for name in ("A", "B", "LUNAUSDT-PERP.BINANCE"):
                source.subscribe_mark_prices(name)
        self.assertEqual(([code for code, _ in breaches], len(asked), asked[1]), ([strategy.OUTSIDE] * 2, 3, "A"))

    def test_a_flat_minute_fills_only_what_was_sent_at_its_close(self):
        """A remainder does not fill there because some command made the venue match again (#5209)."""
        def act(source, count):
            if count == 2:
                source.submit_order(source.order_factory.limit(INSTRUMENT_ID, OrderSide.SELL, Quantity.from_str("500.000"),
                                                               Price.from_str("99.00")))
            elif count == 3:
                source.submit_order(source.order_factory.limit(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("1.000"),
                                                               Price.from_str("50.00")))
        fills, _, _ = replay(act, volume=["400.000", "40.000", "40.000"], bars=3, prices={1: FLAT, 2: MOVED, 3: MOVED})
        self.assertEqual(fills, [("SELL", "10.000", "100.40")])

    def test_a_market_order_takes_from_what_a_limit_is_offered(self):
        fills, statuses = self.fills((STILL, "40.000"), orders=((OrderSide.SELL, "7.000", None, {}),
                                                                (OrderSide.SELL, "7.000", "99.00", {})))
        self.assertEqual((fills, statuses), ([("SELL", "7.000", "100.00"), ("SELL", "3.000", "100.00")],
                                             ["FILLED", "PARTIALLY_FILLED"]))

    def test_a_market_order_meets_what_a_limit_left_of_a_flat_minute_and_the_rest_one_tick_worse(self):
        """As in a minute with a range (#5209), not on bar 1's 100 at 100.00."""
        market = (OrderSide.SELL, "30.000", None, {})
        self.assertEqual(self.fills((STILL, "40.000"), orders=((OrderSide.SELL, "10.000", "99.00", {}), market)),
                         ([("SELL", "10.000", "100.00")], ["FILLED", "REJECTED"]))
        self.assertEqual(self.fills((STILL, "40.000"), orders=((OrderSide.SELL, "4.000", "99.00", {}), market))[0],
                         [("SELL", "4.000", "100.00"), ("SELL", "6.000", "100.00"), ("SELL", "24.000", "99.99")])

    def test_a_market_order_and_an_immediate_limit_there(self):
        self.assertEqual(self.fills((MOVED, "0.000"), orders=((OrderSide.SELL, "10.000", None, {}),
                                                              (OrderSide.SELL, "10.000", None, {}))), (
            [("SELL", "10.000", "100.00")] * 2, ["FILLED"] * 2))  # the engine's own: bar 1's level
        self.assertEqual(self.fills((MOVED, "0.000"), orders=((OrderSide.SELL, "10.000", "99.00", {
            "time_in_force": TimeInForce.IOC}),)), ([], ["CANCELED"]))

    def test_a_stop_triggers_and_expiry_falls_where_they_did(self):
        """The levels reach neither the venue nor the cache, so only a limit's fill in such a minute differs."""
        def act(source, count):
            if count == 2:
                source.submit_order(source.order_factory.stop_market(INSTRUMENT_ID, OrderSide.SELL,
                                                                     Quantity.from_str("5.000"), Price.from_str("99.50")))
                source.submit_order(source.order_factory.limit(
                    INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("5.000"), Price.from_str("99.50"),
                    time_in_force=TimeInForce.GTD, expire_time=START + 2 * BAR_NS + BAR_NS // 2))
            self.assertIsNone(source.cache.quote(INSTRUMENT_ID))
        bars = {1: FLAT, 2: STILL, 3: ("100.00", "100.00", "99.00", "99.00"), 4: STILL}
        fills, orders, _ = replay(act, volume=["400.000", "40.000", "44.000", "48.000"], bars=4, prices=bars)
        self.assertEqual((fills, [status for _, status, _ in orders]), (
            [("SELL", "5.000", "99.50"), ("BUY", "5.000", "99.50")], ["FILLED", "FILLED"]))

    def other_contract(self, sees_own: bool, sent: int, *bars):
        """Another contract's (status, filled) after `bars`: its limit is sent on bar `sent` of its own or of BAR_TYPE,
        whose bar of each minute comes first and has a command: the venue then matches every contract."""
        other = InstrumentId.from_str("BBBUSDT-PERP.BINANCE")
        terms = INSTRUMENT.to_dict() | {"id": str(other), "raw_symbol": "BBBUSDT"}
        kind = BarType.from_str(f"{other}-1-MINUTE-LAST-EXTERNAL")

        class Other(Script):
            identity = "P-2"

            def on_start(self):
                self.subscribe_bars(kind if sees_own else BAR_TYPE)

        def resting(source, count):
            if count == sent:
                source.submit_order(source.order_factory.limit(other, OrderSide.SELL, Quantity.from_str("500.000"),
                                                               Price.from_str("99.00")))
        engine = self.enterContext(native_engine(Script(lambda source, count: source.submit_order(
            source.order_factory.market(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("1.000"))))))
        engine.add_instrument(CryptoPerpetual.from_dict(terms))
        engine.add_strategy(second := Other(resting))
        data = [Bar(bar, *map(Price.from_str, prices), Quantity.from_str(volume), START + index * BAR_NS, START + index * BAR_NS)
                for index, own in enumerate(bars, 1)
                for bar, prices, volume in ((BAR_TYPE, RANGED if index % 2 else FLAT, "40.000"), (kind, *own))]
        rows = [{"instrument_id": iid, "instrument": INSTRUMENT} for iid in (INSTRUMENT_ID, other)]
        engine.add_data(with_levels(data, rows))
        engine.run()
        (order,) = second.cache.orders(instrument_id=other)
        return order.status.name, str(order.filled_qty)

    def test_another_contracts_command_fills_nothing_on_an_old_level(self):
        traded, flat, thin = (FLAT, "400.000"), (STILL, "40.000"), (MOVED, "0.000")
        self.assertEqual(self.other_contract(True, 2, traded, thin, thin, thin), ("ACCEPTED", "0.000"))
        with self.subTest("sent before its own flat bar, matched a minute later"):
            self.assertEqual(self.other_contract(False, 3, traded, flat, flat, thin), ("ACCEPTED", "0.000"))
        with self.subTest("sent before its own bar that trades, it still meets bar 1's 100 at 100.00"):
            # rc7 matches it at once on the book's old level; the audit refuses that fill (FILL_BEYOND_MARKET)
            self.assertEqual(self.other_contract(False, 2, traded, (RANGED, "40.000"), (NEXT, "44.000")),
                             ("PARTIALLY_FILLED", "141.000"))

    def test_a_resting_limit_meets_nothing_before_its_own_bar(self):
        """#5964: limits sent from another contract's bar, whose bar comes first, a sell before bar 1 and a buy before
        bar 2. At stamp 2 the venue matches the sell again before its own bar 2; rc7 alone then moves its contract's last
        price to the sell's limit, so bar 2 gets an open leg at 100.55 it never traded, which fills both orders."""
        other = InstrumentId.from_str("BBBUSDT-PERP.BINANCE")
        kind = BarType.from_str(f"{other}-1-MINUTE-LAST-EXTERNAL")
        sent = {1: (OrderSide.SELL, "20.000", "100.54"), 2: (OrderSide.BUY, "100.000", "100.57")}

        class Other(Script):
            identity = "P-2"

            def on_start(self):
                self.subscribe_bars(BAR_TYPE)

            def on_bar(self, bar):
                if (order := sent.get((bar.ts_event - START) // BAR_NS)) is not None:
                    side, quantity, price = order
                    self.submit_order(self.order_factory.limit(other, side, Quantity.from_str(quantity),
                                                               Price.from_str(price)))

        engine = self.enterContext(native_engine(Script(lambda source, count: None)))
        engine.add_instrument(CryptoPerpetual.from_dict(INSTRUMENT.to_dict() | {"id": str(other), "raw_symbol": "BBBUSDT"}))
        engine.add_strategy(Other(lambda source, count: None))
        own = ((("100.55",) * 4, "4.000"), (("100.55", "100.58", "100.55", "100.58"), "48.289"))
        data = [Bar(bar, *map(Price.from_str, prices), Quantity.from_str(volume), START + index * BAR_NS,
                    START + index * BAR_NS)
                for index, mine in enumerate(own, 1) for bar, prices, volume in ((BAR_TYPE, FLAT, "40.000"), (kind, *mine))]
        rows = [{"instrument_id": iid, "instrument": INSTRUMENT} for iid in (INSTRUMENT_ID, other)]
        engine.add_data(with_levels(data, rows))
        engine.run()
        fills = sorted(((row["ts_event"].value - START) // BAR_NS, str(row["order_side"]).rsplit(".", 1)[-1],
                        row["last_qty"], row["last_px"])
                       for row in engine.generate_fills_report().reset_index().to_dict("records")
                       if str(row["instrument_id"]) == str(other))
        # bar 1's open leg, then bar 2's only leg, its high (the buy's 1.000 at stamp 2 is #5960's earlier level)
        self.assertEqual(fills, [(1, "SELL", "1.000", "100.54"), (2, "BUY", "1.000", "100.55"),
                                 (2, "SELL", "12.072", "100.54")])

    def test_an_error_in_the_model_fails_the_run(self):
        self.addCleanup(strategy.clear_failures)
        with mock.patch.object(strategy, "write_failures"), mock.patch("engine.fill.OrderBook", side_effect=ValueError("x")):
            self.fills((MOVED, "0.000"))
        self.assertEqual({(row["stage"], row["exception_type"]) for row in strategy.FAILURES}, {("fill_model", "ValueError")})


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
    def test_a_stop_sent_on_the_first_of_two_fills_in_one_bar_ends_at_the_position(self):
        entry = on_second_bar(lambda factory: factory.limit(INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("20.000"),
                                                            Price.from_str("100.50")))
        prices = {2: ("101.00", "101.50", "100.80", "101.00"), 3: ("101.00", "101.00", "99.00", "99.00")}
        for replace in (False, True):
            with self.subTest(replace=replace):
                script = type("Probe", (StopOnFirstFill,), {"replace": replace})
                fills, orders, _ = replay(entry, script=script, volume=RISING, prices=prices)
                self.assertEqual(fills, [("BUY", "12.000", "100.50"), ("BUY", "8.000", "100.50")])  # bar 3's low, close
                self.assertEqual(orders[-1], ("STOP_MARKET", "ACCEPTED", "20.000"))

    def test_orders_sent_at_a_stamp_do_not_fill_a_resting_entry_again_against_the_same_bar(self):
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
        self.assertEqual(filled, {0: 3, 5: 3})  # the entry's fills do not depend on what the source sends

    def test_market_orders_at_one_stamp_share_the_close_quarter_and_the_one_finding_it_taken_is_rejected(self):
        def three(source, count):
            if count == 2:
                for size in ("5.000", "6.000", "5.000"):  # the first two take all of the close's quarter of 11
                    source.submit_order(source.order_factory.market(INSTRUMENT_ID, OrderSide.BUY,
                                                                    Quantity.from_str(size)))
        fills, orders, _ = replay(three, volume=RISING)  # no level repeats: the stamp alone shares it
        self.assertEqual(fills, [("BUY", "5.000", "100.00"), ("BUY", "6.000", "100.00")])
        self.assertEqual([status for _, status, _ in orders], ["FILLED", "FILLED", "REJECTED"])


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
        self.session.submitted = {}  # it has looked before: these orders are its own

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
