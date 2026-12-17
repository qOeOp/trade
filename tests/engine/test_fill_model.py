"""The venue's native fill model on one-minute bars: a touched-only limit does not fill, a traded-through
one fills at its limit, no fill lies beyond its limit or trigger price, and each bar visits the extreme
nearer its open first."""

import contextlib
import csv
import importlib.metadata
import io
import json
import tempfile
import unittest
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from nautilus_trader.backtest import BacktestEngine, BacktestEngineConfig
from nautilus_trader.common import LoggerConfig, LogLevel
from nautilus_trader.execution import MakerTakerFeeModel
from nautilus_trader.model import (
    Bar, BarType, CryptoPerpetual, QuoteTick, Currency, InstrumentId, MarkPriceUpdate, OrderSide, Price, Quantity, StrategyId,
    Symbol, TimeInForce, TraderId, Venue,
)
from nautilus_trader.persistence import ParquetDataCatalog
from nautilus_trader.trading import Strategy, StrategyConfig

from engine.audit import audit, uncovered_intervals
from engine.config import parse_window, utc_text
from engine.report import Replay, write_fill_volumes, write_native_reports
from engine.run import ACCOUNT_CONTRACT, add_venue
from market.instrument import ASSUMED
from tests.engine.helpers import runner_market


BAR_NS = 60_000_000_000
INSTRUMENT_ID = InstrumentId(Symbol("AAAUSDT-PERP"), Venue("BINANCE"))
INSTRUMENT = CryptoPerpetual(
    INSTRUMENT_ID, Symbol("AAAUSDT"), Currency.from_str("BTC"), Currency.from_str("USDT"), Currency.from_str("USDT"),
    False, 2, 3, Price.from_str("0.01"), Quantity.from_str("0.001"), 0, 0, margin_init=Decimal(0),
    margin_maint=Decimal(0))
BAR_TYPE = BarType.from_str(f"{INSTRUMENT_ID}-1-MINUTE-LAST-EXTERNAL")


def fees() -> MakerTakerFeeModel:
    """The exporter's assumed rates (market.instrument.ASSUMED), as the replay's venue charges them."""
    return MakerTakerFeeModel(Decimal("0.0002"), Decimal("0.0005"))


START = int(datetime(2026, 1, 1, tzinfo=UTC).timestamp() * 1e9)
FLAT = ("100.00", "101.00", "99.00", "100.00")  # the open is as far from the high as from the low
LOW_NEARER = ("100.00", "101.00", "99.60", "100.20")
HIGH_NEARER = ("100.00", "100.40", "99.00", "99.80")


class Orders(Strategy):
    def __init__(self, case):
        super().__init__(StrategyConfig(strategy_id=StrategyId("P-1")))
        self.case, self.count = case, 0

    def on_start(self):
        self.subscribe_bars(BAR_TYPE)

    def on_bar(self, bar):
        self.count += 1
        if self.count != 2:
            return
        factory, qty = self.order_factory, Quantity.from_str("0.500")
        if self.case in ("touch", "through"):
            price = "99.00" if self.case == "touch" else "99.50"  # every bar's low is 99.00
            self.submit_order(factory.limit(INSTRUMENT_ID, OrderSide.BUY, qty, Price.from_str(price)))
        elif self.case in ("long", "short"):  # market entry; stop and target both inside every later bar
            side = OrderSide.BUY if self.case == "long" else OrderSide.SELL
            stop, target = ("99.80", "100.30") if self.case == "long" else ("100.30", "99.80")
            self.submit_order_list(factory.bracket(INSTRUMENT_ID, side, qty, sl_trigger_price=Price.from_str(stop),
                                                   tp_price=Price.from_str(target)))


def replay(case: str, ohlc=FLAT) -> list[dict]:
    """Every fill with its order's type, side, limit and trigger price."""
    engine = BacktestEngine(BacktestEngineConfig(trader_id=TraderId(ACCOUNT_CONTRACT["trader_id"]),
                                                 logging=LoggerConfig(stdout_level=LogLevel.ERROR)))
    try:
        add_venue(engine, fees())
        engine.add_instrument(INSTRUMENT)
        engine.add_strategy(Orders(case))
        data = []
        for index in range(12):
            ts = START + (index + 1) * BAR_NS - 1_000_000
            prices = [Price.from_str(value) for value in (FLAT if index < 2 else ohlc)]
            data += [Bar(BAR_TYPE, *prices, Quantity.from_str("40.000"), ts, ts),
                     MarkPriceUpdate(INSTRUMENT_ID, prices[3], ts, ts)]
        engine.add_data(data)
        engine.run()
        orders = {row["client_order_id"]: row for row in engine.generate_orders_report().reset_index().to_dict("records")}
        return [{"type": orders[row["client_order_id"]]["type"], "side": str(row["order_side"]),
                 "px": Decimal(str(row["last_px"])), "price": orders[row["client_order_id"]].get("price"),
                 "trigger": orders[row["client_order_id"]].get("trigger_price")}
                for row in engine.generate_fills_report().reset_index().to_dict("records")]
    finally:
        engine.dispose()


class ProtectedEntry(Strategy):
    """A market entry with its reduce-only stop, held to the end."""

    def __init__(self):
        super().__init__(StrategyConfig(strategy_id=StrategyId("R1-AAA")))
        self.count = 0

    def on_start(self):
        self.subscribe_bars(BAR_TYPE)

    def on_bar(self, bar):
        self.count += 1
        if self.count == 2:
            factory, qty = self.order_factory, Quantity.from_str("0.500")
            self.submit_order(factory.market(INSTRUMENT_ID, OrderSide.BUY, qty))
            self.submit_order(factory.stop_market(INSTRUMENT_ID, OrderSide.SELL, qty, Price.from_str("90.00"),
                                                  reduce_only=True))

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, failed=False):
        return []


def audited_replay(output: Path, count: int = 12) -> dict:
    """A native replay whose reports the product writes and audits: the packaged-runtime check in
    .github/scripts/check-native-runtime.py runs it in the image and compares its reports across CPUs."""
    engine = BacktestEngine(BacktestEngineConfig(trader_id=TraderId(ACCOUNT_CONTRACT["trader_id"]),
                                                 logging=LoggerConfig(stdout_level=LogLevel.ERROR)))
    try:
        add_venue(engine, fees())
        engine.add_instrument(INSTRUMENT)
        source = ProtectedEntry()
        engine.add_strategy(source)
        data = []
        for index in range(count):
            ts = START + (index + 1) * BAR_NS - 1_000_000
            prices = [Price.from_str(value) for value in FLAT]
            data += [Bar(BAR_TYPE, *prices, Quantity.from_str("40.000"), ts, ts),
                     MarkPriceUpdate(INSTRUMENT_ID, prices[3], ts, ts)]
        engine.add_data(data)
        engine.run()
        end = START + count * BAR_NS
        runner_market(output.parent, output, [item for item in data if isinstance(item, Bar)], engine.cache,
                      Price.from_str(FLAT[3]), end - 1_000_000)
        window = parse_window(utc_text(START), None, utc_text(end))
        observer = SimpleNamespace(timestamps=count, findings=[], lifecycle={}, carried=[])
        with contextlib.redirect_stdout(io.StringIO()):
            write_native_reports(output, Replay(engine, engine.get_result(), observer, {"R1-AAA": START}),
                                 {"AAA": source}, [{"coin": "AAA", "instrument_id": INSTRUMENT_ID, "counts": {},
                                                    "catalog_path": output.parent}],
                                 {"market_day": "c" * 32, "engine_version": importlib.metadata.version("nautilus_trader")},
                                 window, ACCOUNT_CONTRACT, [], count)
        (output.parent / "input-coverage.json").write_text(json.dumps({
            "format": "execution-input-coverage-v1", "input_identity": {"market_day": "c" * 32},
            "effective_config": {"start": window.start, "trade_start": window.trade_start, "end": window.end},
            "membership": {"market_day": "c" * 32, "membership": {"AAAUSDT": [[START, end]]}},
            "export_receipts": {"AAAUSDT": {"assumed": ASSUMED, "pieces": [
                {"index": None, "instrument_id": str(INSTRUMENT_ID), "last_bar_ns": end - 1_000_000}]}}}))
    finally:
        engine.dispose()
    return audit(output)


class PassedStop(Strategy):
    """A short whose STOP_LIMIT one minute runs past; with `close`, it closes as strategy-authoring.md says."""

    def __init__(self, close: bool):
        super().__init__(StrategyConfig(strategy_id=StrategyId("R1-AAA")))
        self.close, self.due, self.stop, self.price = close, False, None, 100.0

    def on_start(self):
        self.subscribe_bars(BAR_TYPE)

    def send_stop(self, position_id, quantity, trigger: float):
        order = self.order_factory.stop_limit(
            INSTRUMENT_ID, OrderSide.BUY, quantity, price=Price.from_str(f"{trigger * 1.05:.2f}"),
            trigger_price=Price.from_str(f"{trigger:.2f}"), reduce_only=True)
        self.stop = order.client_order_id
        self.submit_order(order, position_id=position_id)

    def send_limit(self, side, quantity, price: float, **closing):
        self.submit_order(self.order_factory.limit(INSTRUMENT_ID, side, quantity, Price.from_str(f"{price:.2f}"),
                                                   time_in_force=TimeInForce.IOC, reduce_only=bool(closing)), **closing)

    def on_bar(self, bar):
        self.price = float(bar.close)
        if self.stop is None:
            self.send_limit(OrderSide.SELL, Quantity.from_str("3.000"), 99.0)
            return
        stop = self.cache.order(self.stop)
        self.due |= self.close and stop.is_open and bar.close > stop.price
        for position in self.cache.positions_open() if self.due else ():
            self.send_limit(OrderSide.BUY, position.quantity, self.price * 1.005, position_id=position.id)

    def on_order_filled(self, event):
        if not self.cache.order(event.client_order_id).is_reduce_only:
            self.send_stop(event.position_id, event.last_qty, 105.0)

    def on_order_canceled(self, event):
        stop = self.cache.order(self.stop)
        for position in self.cache.positions_open():
            if event.client_order_id == self.stop:
                self.send_stop(position.id, position.quantity, self.price * 1.05)
            elif stop.is_open and self.price > float(str(stop.price)):
                self.cancel_order(self.stop)


def passed_stop(close: bool, thin: int) -> tuple[list[dict], list[dict], int]:
    """(uncovered intervals, order events, open positions at the end) when the fourth minute runs from 100 to 150 past
    the stop's trigger and limit, and it and the minutes after it, `thin` in all, trade 2.000."""
    engine = BacktestEngine(BacktestEngineConfig(trader_id=TraderId(ACCOUNT_CONTRACT["trader_id"]),
                                                 logging=LoggerConfig(stdout_level=LogLevel.ERROR)))
    try:
        add_venue(engine, fees())
        engine.add_instrument(INSTRUMENT)
        engine.add_strategy(PassedStop(close))
        data = []
        for index in range(12):
            ts = START + (index + 1) * BAR_NS - 1_000_000
            last = 100 if index < 3 else 147 + index
            prices = [Price.from_str(f"{value}.00") for value in ((100, 150, 100, 150) if index == 3 else (last,) * 4)]
            volume = Quantity.from_str("2.000" if 3 <= index < 3 + thin else "400.000")
            data += [MarkPriceUpdate(INSTRUMENT_ID, prices[3], ts, ts), Bar(BAR_TYPE, *prices, volume, ts, ts)]
        engine.add_data(data)
        engine.run()
        events = [event.to_dict() for order in engine.cache.orders() for event in order.events()]
        return uncovered_intervals(events, ts), events, len(engine.cache.positions_open())
    finally:
        engine.dispose()


class FillModelTests(unittest.TestCase):
    def test_a_source_that_closes_past_its_stops_limit_is_never_unprotected(self):
        """#5475: one minute runs past a stop's limit; left alone the position stays open with no stop."""
        uncovered, _, still_open = passed_stop(close=False, thin=0)
        self.assertEqual((len(uncovered), still_open), (1, 1))
        for thin in (0, 2, 6):
            with self.subTest(thin_minutes=thin):
                uncovered, events, still_open = passed_stop(close=True, thin=thin)
                self.assertEqual((uncovered, still_open), ([], 0))
                self.assertFalse({"OrderDenied", "OrderRejected"} & {event["type"] for event in events})

    def test_a_touched_only_limit_does_not_fill_and_a_traded_through_one_fills_at_its_limit(self):
        self.assertEqual(replay("touch"), [])
        self.assertEqual([fill["px"] for fill in replay("through")], [Decimal("99.50")])

    def test_no_fill_lies_beyond_its_limit_or_trigger(self):
        fills = [fill for case, ohlc in (("through", FLAT), ("long", LOW_NEARER), ("long", HIGH_NEARER),
                                         ("short", LOW_NEARER), ("short", HIGH_NEARER))
                 for fill in replay(case, ohlc)]
        self.assertEqual({fill["type"] for fill in fills}, {"MARKET", "LIMIT", "STOP_MARKET"})
        for fill in fills:
            buy = fill["side"].endswith("BUY")
            if fill["type"] == "LIMIT":
                bound = Decimal(str(fill["price"]))
                self.assertTrue(fill["px"] <= bound if buy else fill["px"] >= bound, fill)
            elif fill["type"] == "STOP_MARKET":  # triggered inside a bar, not on a gap
                self.assertEqual(fill["px"], Decimal(str(fill["trigger"])), fill)

    def test_the_extreme_nearer_the_open_is_visited_first(self):
        def exit_type(case, ohlc):
            return [fill["type"] for fill in replay(case, ohlc)][1:]
        self.assertEqual(exit_type("long", LOW_NEARER), ["STOP_MARKET"])
        self.assertEqual(exit_type("long", HIGH_NEARER), ["LIMIT"])
        self.assertEqual(exit_type("short", LOW_NEARER), ["LIMIT"])
        self.assertEqual(exit_type("short", HIGH_NEARER), ["STOP_MARKET"])


class OrderFilled(SimpleNamespace):
    """A native fill as write_fill_volumes reads it (its type name, time, contract and ID)."""


class FillMarketTests(unittest.TestCase):
    def test_a_quote_fill_is_bounded_by_every_state_of_its_nanosecond(self):
        """#5182: the export keeps several quote states of a trade burst in one millisecond and the engine may fill on
        any of them, so a quote fill's market spans the last state before its nanosecond and every state at it."""
        stamp = START + BAR_NS
        states = [(START, "100.00", "100.10"), (stamp, "100.30", "100.40"), (stamp, "99.50", "99.60")]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ParquetDataCatalog(temp).write_quote_ticks([
                QuoteTick(INSTRUMENT_ID, Price.from_str(bid), Price.from_str(ask), Quantity.from_str("1.000"),
                          Quantity.from_str("1.000"), at, at) for at, bid, ask in states])
            fill = OrderFilled(ts_event=stamp, instrument_id=INSTRUMENT_ID, event_id="F-1")
            order = SimpleNamespace(client_order_id="O-1", events=lambda: [fill])
            write_fill_volumes([order], [{"instrument_id": INSTRUMENT_ID, "catalog_path": temp}],
                               root / "fill_volumes.csv", "quotes")
            with (root / "fill_volumes.csv").open(newline="") as stream:
                row, = csv.DictReader(stream)
        self.assertEqual((row["price_low"], row["price_high"]), ("99.5", "100.4"))


    def test_a_bars_fill_between_stamps_has_the_volume_of_the_bar_it_met(self):
        """A fill between two bars' stamps (an order sent from a timer) meets the earlier bar's close, so its row holds
        that bar's open and volume beside its prices, not those of the bar of its own minute."""
        bar_type = BarType.from_str(f"{INSTRUMENT_ID}-1-MINUTE-LAST-EXTERNAL")
        bars = [(START, "100.00", "5.000"), (START + BAR_NS, "200.00", "9.000")]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ParquetDataCatalog(temp).write_bars([
                Bar(bar_type, Price.from_str(price), Price.from_str(price), Price.from_str(price), Price.from_str(price),
                    Quantity.from_str(volume), opened + BAR_NS - 1_000_000, opened + BAR_NS - 1_000_000)
                for opened, price, volume in bars])
            fill = OrderFilled(ts_event=START + BAR_NS + 5_000_000_000, instrument_id=INSTRUMENT_ID, event_id="F-1")
            order = SimpleNamespace(client_order_id="O-1", events=lambda: [fill])
            write_fill_volumes([order], [{"instrument_id": INSTRUMENT_ID, "catalog_path": temp}],
                               root / "fill_volumes.csv", "bars")
            with (root / "fill_volumes.csv").open(newline="") as stream:
                row, = csv.DictReader(stream)
        self.assertEqual((row["bar_ts_open_ns"], row["bar_volume"], row["price_low"], row["price_high"]),
                         (str(START), "5", "100", "100"))


class AuditedReplayTests(unittest.TestCase):
    def test_the_packaged_runtime_replay_passes_its_audit_and_compares_with_itself(self):
        from engine.compare_reports import compare_reports  # host-side: the replay image imports this module without it
        with tempfile.TemporaryDirectory() as temp:
            runs = [Path(temp) / name / "reports" for name in ("a", "b")]
            for output in runs:
                result = audited_replay(output)
                self.assertTrue(result["passed"], result["findings"])
            self.assertTrue(compare_reports(*runs)["passed"])
