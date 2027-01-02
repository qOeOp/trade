"""Live admission and reductions dispatch through the pinned native engine.

Only read-only account I/O is delayed by a fixture. Orders, positions, risk,
cache, source loading, admission and deferred submission remain product/native.
The streaming backtest clock is controlled; this is not live-socket evidence.
"""

import contextlib
import copy
from concurrent.futures import Future
from datetime import UTC, datetime
from decimal import Decimal
from functools import partial
import gc
import hashlib
import functools
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from nautilus_trader.backtest import BacktestEngine, BacktestEngineConfig
from nautilus_trader.common import LoggerConfig, LogLevel, SocketState
from nautilus_trader.execution import MakerTakerFeeModel
from nautilus_trader.infrastructure import RedisCacheConfig
from nautilus_trader.model import (
    AccountType, BookType, CryptoPerpetual, Currency, ExecAlgorithmId, InstrumentId, MarkPriceUpdate, Money,
    OmsType, OrderSide, OrderStatus, OrderType, PositionId, PositionSide, Price, Quantity, QuoteTick,
    StrategyId, Symbol, TimeInForce, Venue, ClientId, ClientOrderId, TriggerType,
)
from nautilus_trader.risk import RiskEngineConfig
from nautilus_trader.trading import ExecutionAlgorithm, ExecutionAlgorithmConfig, Strategy, StrategyConfig

from engine import binance_ban, contract_terms, history, live, live_brake, order_rules, protection, rest_pace
from engine import live_absent, live_commands as commands, live_connection, live_lifecycle, live_observation, live_node, live_refused, live_session, live_source as live_source_runtime, live_stops
from engine.config import MAX_ORDER_SUBMIT_RATE, MINUTE_NS, Refusal
from engine.live_errors import LiveRefusal
from engine.live_venue import VENUES, Credentials, moment
from engine.membership import month_end_ns
from tests.engine.test_live import SOURCE
from tests.engine.test_live_venue import fixture, venue_clock
from tests.helpers import refused


class DeferredAccount:
    """The real observation worker calls this reader; it owns no native objects."""

    def __init__(self, snapshot):
        self.snapshot_value = copy.deepcopy(snapshot)
        self.started = threading.Event()
        self.release = threading.Event()
        self.calls = []
        self.failure, self.failures, self.wait = None, 0, 0.0

    def clock(self):
        return venue_clock()

    def crowded(self):
        return self.wait

    def wait_room(self, symbols, **_):
        pass

    def snapshot(self, symbols, fees=False):
        self.calls.append(tuple(symbols))
        self.started.set()
        if not self.release.wait(5):
            raise TimeoutError("test did not release account observation")
        if self.failure is not None:
            raise self.failure
        return copy.deepcopy(self.snapshot_value)


def configured_risk(session):
    """Read build_node's actual config before construction can connect any client."""
    original = live_node.LiveRiskEngineConfig
    captured = []

    class CapturedConfig(Exception):
        pass

    def capture(*args, **kwargs):
        captured.append(original(*args, **kwargs))
        raise CapturedConfig

    with patch.object(live_node, "LiveRiskEngineConfig", side_effect=capture):
        try:
            live.build_node(session, Credentials("offline-placeholder", "offline-placeholder"),
                            RedisCacheConfig(host="127.0.0.1", port=1))
        except CapturedConfig:
            pass
        else:
            raise AssertionError("build_node no longer constructs its native risk config")
    config = captured[0]
    # Live and Backtest expose separate native config types with these same fields.
    fields = ("bypass", "max_order_submit_rate", "max_order_modify_rate",
              "max_notional_per_order", "full_position_exit_venues", "debug")
    return config, RiskEngineConfig(**{name: getattr(config, name) for name in fields})


def with_submit_rate(rate):
    """Run the test with Live's native submit rate set to `rate` instead of engine.config.MAX_ORDER_SUBMIT_RATE."""
    def mark(test):
        test.submit_rate = rate
        return test
    return mark


def with_margin_rate(rate):
    """Run the test on an instrument of which Nautilus asks `rate` times an order's value as margin, instead of none."""
    def mark(test):
        test.margin_rate = Decimal(rate)
        return test
    return mark


# Hands the next mark price it receives to its `decide`, once.
DECIDING = SOURCE.replace("self.findings = []", "self.findings, self.decide, self.iid = [], None, instrument_id") + '''
    def on_start(self):
        self.subscribe_mark_prices(self.iid)
    def on_mark_price(self, mark):
        decide, self.decide = self.decide, None
        if decide:
            decide(mark)
'''


def with_deciding_source(test):
    """Run the test on the source DECIDING instead of SOURCE."""
    test.source = DECIDING
    return test


def with_liquidity_consumption(test):
    """Run the test on a venue where a fill takes the quote's size, so a small quote fills an entry in part."""
    test.liquidity_consumption = True
    return test


class NativeEntryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(rest_pace._spent, clear=True))  # each test its own minute of Binance's weight
        self.addCleanup(live.strategy_runtime.clear_failures)
        rest_pace.clear()  # the process's weight of the last minute: other tests' reads would hold this one's back
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        live.strategy_runtime.begin_run(self.root, {"Metrics": {"BTCUSDT-PERP.BINANCE"}})
        self.snapshot, self.manifest = fixture()
        self.manifest.update(run_id="native-entry", trader_id="LIVE-001", account_id="BINANCE-001")
        self.manifest["config"].update(duration_seconds=60)
        self.manifest["market"]["terms"]["BTCUSDT"].update(price_increment="0.01", min_notional="0.01")  # as the instrument below
        filters = self.snapshot["symbols"]["BTCUSDT"]["instrument"]["filters"]
        filters[0]["notional"] = filters[1]["tickSize"] = "0.01"
        path, universe = self.root / "source.py", self.root / "universe.json"
        source = getattr(getattr(self, self._testMethodName), "source", SOURCE)
        path.write_text(source)
        universe.write_text('{"membership":{"BTCUSDT":[[0,9999999999999999999]]}}')
        self.manifest.update(strategy_file=str(path), universe_file=str(universe),
            universe_sha256=hashlib.sha256(universe.read_bytes()).hexdigest(),
            source=dict(entry_class="Source", source_sha256=hashlib.sha256(source.encode()).hexdigest()))
        self.reader = DeferredAccount(self.snapshot)
        self.venue_mirrors = True
        self.addCleanup(self.reader.release.set)
        self.session = live.Session(self.manifest, self.root, "run", account_reader=self.reader)
        live_brake.arm(self.session, self.snapshot)  # the cash floor: 85 USDT of the fixture's 100
        commands.verify_connected_account(self.session, self.snapshot)
        rate = getattr(getattr(self, self._testMethodName), "submit_rate", None)
        with patch.object(live_node, "MAX_ORDER_SUBMIT_RATE", rate) if rate else contextlib.nullcontext():
            self.live_risk, risk = configured_risk(self.session)
        self.session.sources = live_source_runtime.live_source(live.source_for_run(self.manifest), self.session)
        self.source = self.session.sources["BTCUSDT"]
        self.session.node = Mock()  # Records stop request; does not replace native execution.
        self.engine = BacktestEngine(BacktestEngineConfig(risk_engine=risk,
            logging=LoggerConfig(stdout_level=LogLevel.ERROR, print_config=False)))
        self.addCleanup(self.release_native_fixture)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.engine.end)
        usdt = Currency.from_str("USDT")
        self.iid = InstrumentId.from_str("BTCUSDT-PERP.BINANCE")
        self.instrument = CryptoPerpetual(self.iid, Symbol("BTCUSDT"), Currency.from_str("BTC"),
            usdt, usdt, False, 2, 3, Price.from_str("0.01"), Quantity.from_str("0.001"), 0, 0,
            min_notional=Money.from_str("0.01 USDT"), margin_init=getattr(getattr(self, self._testMethodName), "margin_rate", Decimal(0)), margin_maint=Decimal(0))
        self.engine.add_venue(Venue("BINANCE"), OmsType.HEDGING, AccountType.MARGIN,
            [Money(10000, usdt)], base_currency=usdt, default_leverage=Decimal(1),
            book_type=BookType.L1_MBP, fee_model=MakerTakerFeeModel(Decimal(0), Decimal(0)),
            liquidity_consumption=getattr(getattr(self, self._testMethodName), "liquidity_consumption", False))
        self.engine.add_instrument(self.instrument)
        self.engine.add_strategy(self.source)
        # A distinct real native strategy provides foreign ownership fixture state.
        self.foreign = Strategy(StrategyConfig(strategy_id=StrategyId("FOREIGN-001"), oms_type=OmsType.NETTING))
        self.engine.add_strategy(self.foreign)
        # The native entry gate engine.live_node registers (engine.live_connection.deny).
        self.session.entry_gate = ExecutionAlgorithm(ExecutionAlgorithmConfig(exec_algorithm_id=live_node.ENTRY_GATE))
        self.engine.add_exec_algorithm(self.session.entry_gate)
        self.ts = time.time_ns() + 1_000_000_000
        self.advance()
        self.ts = history.STATES[str(self.source.strategy_id)]["at"]  # the runner starts the source at its T
        self.advance()

    def release_native_fixture(self):
        # After native end/dispose, release Python owners on the creating thread.
        # Mirrors Nautilus's collect_node_cycles fixture; do not defer these
        # unsendable wrappers to a later web request thread's cyclic GC.
        self.session.node = self.session.entry_gate = None
        self.session.sources = {}
        self.source = self.foreign = self.engine = None
        live.strategy_runtime.STRATEGIES.clear()
        gc.collect()

    def advance(self, bid="100.00", ask="101.00", size="100.000", step=1_000_000):
        self.ts += step
        quote = QuoteTick(self.iid, Price.from_str(bid), Price.from_str(ask),
            Quantity.from_str("100.000"), Quantity.from_str(size), self.ts, self.ts)
        self.engine.add_data([quote], None, False, True)
        self.engine.run(None, self.ts, None, True)
        self.engine.clear_data()
        if self.venue_mirrors:
            self.reader.snapshot_value["positions"] = self.venue_positions()

    def venue_positions(self):
        """Binance's rows for what the simulated venue holds: an account read shows the positions the native cache
        does, unless a test takes them away (venue_mirrors False)."""
        held = {"LONG": Decimal(0), "SHORT": Decimal(0)}
        for position in self.engine.cache.positions_open():
            held[position.side.name] += position.quantity.as_decimal()
        return [{"symbol": "BTCUSDT", "positionSide": side, "positionAmt": str(amount if side == "LONG" else -amount)}
                for side, amount in held.items()]

    def limit(self, quantity="0.500", price="100.00", **kwargs):
        return self.source.order_factory.limit(self.iid, OrderSide.BUY,
            Quantity.from_str(quantity), Price.from_str(price), **kwargs)

    def submit_pending(self, order=None):
        order = order or self.limit()
        self.source.submit_order(order)
        self.assertTrue(self.reader.started.wait(2), "real observation thread did not start")
        self.assertEqual([pending.order for pending in self.session.pending_entries], [order])
        self.assertEqual(self.reader.calls, [("BTCUSDT",)])
        self.assert_no_orders()
        return order, self.session.account_observation

    def finish_read(self, observation):
        self.reader.release.set()
        observation.result.result(timeout=2)

    def admit(self, order=None):
        order, observation = self.submit_pending(order)
        self.finish_read(observation)
        commands.dispatch_entry(self.session)
        self.advance()
        return self.engine.cache.order(order.client_order_id)

    def owned_position(self):
        order = self.admit()
        self.assertEqual(order.status, OrderStatus.ACCEPTED)
        self.advance("99.00", "100.00")
        positions = self.engine.cache.positions_open(strategy_id=self.source.strategy_id)
        self.assertEqual(len(positions), 1)
        position = positions[0]
        self.assertEqual(str(position.account_id), self.manifest["account_id"])
        self.assertEqual(position.quantity, Quantity.from_str("0.500"))
        self.session.group.clear()  # held from before: it has no stop yet, and holds no later entry back
        return position

    def reduction(self, quantity="0.200", side=OrderSide.SELL):
        return self.source.order_factory.market(self.iid, side, Quantity.from_str(quantity), reduce_only=True)

    def stop(self, quantity="0.500"):
        order = self.source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str(quantity),
                                                      Price.from_str("90.00"), reduce_only=True)
        position = self.engine.cache.positions_open(strategy_id=self.source.strategy_id)[0]
        self.source.submit_order(order, position_id=position.id)
        self.advance("99.00", "100.00")
        return self.engine.cache.order(order.client_order_id)

    def check(self, now):
        self.session.check_protection(self.engine.cache, now)

    def assert_late_after(self, start):
        # engine.protection.Gaps, as Paper: a gap that lasts exactly the allowance is not late yet.
        self.check(start + live_session.PROTECTION_NS / 1e9)
        self.assertFalse(self.session.stopping)
        self.check(start + live_session.PROTECTION_NS / 1e9 + 0.001)
        self.assertTrue(self.session.stopping)
        self.assertTrue(self.session.failed)

    def read_events(self, name):
        rows = [json.loads(line) for line in (self.root / "events.jsonl").read_text().splitlines()]
        return [row for row in rows if row["event"] == name]

    def assert_no_orders(self):
        self.assertEqual(self.engine.cache.orders(), [])
        self.assertEqual(self.engine.cache.positions(), [])
        self.assertEqual(self.source.observed, [])

    def assert_refused_unchanged(self, code, operation):
        ids = [order.client_order_id for order in self.engine.cache.orders()]
        self.assertEqual(refused(operation, error=(LiveRefusal, Refusal)).code, code)  # Refusal: engine.order_rules
        self.advance()
        self.assertEqual([order.client_order_id for order in self.engine.cache.orders()], ids)

    def assert_dispatch_refused(self, code, reason="entry_admission_failed"):
        """The dispatch refuses the waiting entry without raising: it is journaled, nothing is sent, and the run is
        failed and on the STOP path."""
        ids = [order.client_order_id for order in self.engine.cache.orders()]
        commands.dispatch_entry(self.session)
        self.assertEqual(self.read_events("entry_refused")[-1]["code"], code)
        self.assertTrue(self.session.failed and self.session.stopping)
        self.assertEqual(self.read_events("stopping")[-1]["reason"], reason)
        self.assertEqual(self.session.pending_entries, [])
        self.advance()
        self.assertEqual([order.client_order_id for order in self.engine.cache.orders()], ids)

    def equity_at(self, unrealized, now=0.0):
        """An account read with the fixture's 100 USDT wallet and this unrealized result."""
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["account"]["assets"][0]["unrealizedProfit"] = unrealized
        live_brake.observe(self.session, snapshot, now)

    def test_the_observer_receives_native_mark_prices_on_a_run_only(self):
        for mode, expected in (("run", True), ("reconcile", False)):
            with self.subTest(mode):
                self.session.mode, self.session.marks = mode, {}
                rows = len(self.read_events("minute_result"))
                engine = BacktestEngine(BacktestEngineConfig(
                    logging=LoggerConfig(stdout_level=LogLevel.ERROR, print_config=False)))
                self.addCleanup(engine.dispose)
                self.addCleanup(engine.end)
                engine.add_venue(Venue("BINANCE"), OmsType.HEDGING, AccountType.MARGIN,
                    [Money(10000, Currency.from_str("USDT"))], base_currency=Currency.from_str("USDT"),
                    default_leverage=Decimal(1), book_type=BookType.L1_MBP,
                    fee_model=MakerTakerFeeModel(Decimal(0), Decimal(0)))
                engine.add_instrument(self.instrument)
                engine.add_strategy(live_lifecycle.Observer(self.session))
                ts = self.ts + 1_000_000
                engine.add_data([MarkPriceUpdate(self.iid, Price.from_str("95.00"), ts, ts)], None, False, True)
                engine.run(None, ts, None, True)
                self.assertEqual("BTCUSDT" in self.session.marks, expected)
                if expected:
                    self.assertEqual(self.session.marks["BTCUSDT"][1], Price.from_str("95.00"))
                # The minute's first mark journals the run's result for its chart; a reconciliation has none.
                self.assertEqual(len(self.read_events("minute_result")) - rows, int(expected))

    def test_the_runs_result_is_journalled_for_the_minute_that_ended_and_at_the_stop(self):
        """A minute's first mark journals the minute before it at the marks it ended with, as a replay values a minute
        at its close; the replay's minute M is after M's close, so a row stamped with the minute just begun stood a
        minute out of step (2026-11-17)."""
        self.owned_position()  # Long 0.500 at 100.
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache, minute=None,
                                   clock=SimpleNamespace(timestamp_ns=lambda: 3 * MINUTE_NS + 5, cancel_timer=Mock()),
                                   unsubscribe_socket_state=Mock())
        mark = lambda price, ns: live_lifecycle.Observer.on_mark_price(observer, SimpleNamespace(
            instrument_id=self.iid, value=Price.from_str(price), ts_event=ns, ts_init=ns))
        mark("95.00", MINUTE_NS + 1)
        mark("90.00", MINUTE_NS + 30_000_000_000)  # the same minute: no second row
        mark("96.00", 2 * MINUTE_NS)
        live_lifecycle.Observer.on_stop(observer)
        rows = [(row["minute_ns"], row["result"]) for row in self.read_events("minute_result")]
        # The first row is what the run inherited (no earlier mark: the first one's price).
        self.assertEqual(rows, [(0, "-2.50000000"), (MINUTE_NS, "-5.00000000"), (3 * MINUTE_NS, "-2.00000000")])
        self.assertFalse(self.session.stopping)
        self.assertFalse(self.session.failed)

    def test_the_drawdown_brake_closes_natively_without_failing_the_run(self):
        self.owned_position()  # The run's highest equity is the 100 USDT it armed with; the brake is 15%.
        self.equity_at("-14.99")
        self.assertFalse(self.session.stopping)
        self.equity_at("-15.00")
        self.assertTrue(self.session.stopping)
        self.assertFalse(self.session.failed)
        brake, = self.read_events("drawdown_brake")
        self.assertEqual((brake["equity"], brake["peak"], brake["drawdown"]), ("85.00", "100", "0.1500"))
        self.assertTrue((self.root / brake["observation"]).exists())
        self.assertEqual(self.read_events("stopping")[0]["reason"], "drawdown")
        observe = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())
        live_lifecycle.Observer.observe(observe)
        self.advance("79.00", "80.00")
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [])
        live_lifecycle.Observer.observe(observe)
        self.assertTrue(self.session.native_flat)
        self.assertFalse(self.session.failed)

    def test_the_brake_counts_from_the_highest_equity_and_fees_and_funding_lower_it(self):
        self.equity_at("20")  # a new highest equity, journalled
        self.assertEqual([row["equity"] for row in self.read_events("equity_peak")], ["120"])
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["account"]["assets"][0].update(walletBalance="102.01", unrealizedProfit="0")  # fees and funding paid
        live_brake.observe(self.session, snapshot, 0.0)
        self.assertFalse(self.session.stopping)
        snapshot["account"]["assets"][0].update(walletBalance="102.00")
        live_brake.observe(self.session, snapshot, 0.0)
        self.assertTrue(self.session.stopping)

    def lost_buy_cancel_beside_a_short_stop(self):
        """A short position, its BUY reduce-only stop, and a BUY entry whose cancel is still PENDING_CANCEL."""
        Strategy.submit_order(self.source, self.source.order_factory.market(self.iid, OrderSide.SELL, Quantity.from_str("0.500")))
        self.advance()
        short, = self.engine.cache.positions_open(strategy_id=self.source.strategy_id)
        stop = self.source.order_factory.stop_market(self.iid, OrderSide.BUY, Quantity.from_str("0.500"),
                                                     Price.from_str("110.00"), reduce_only=True)
        Strategy.submit_order(self.source, stop, position_id=short.id)
        entry = self.limit(price="95.00")
        Strategy.submit_order(self.source, entry)
        self.advance()
        Strategy.cancel_order(self.source, entry.client_order_id)
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.PENDING_CANCEL)
        return stop, entry

    def assert_the_short_stays_protected(self, stop):
        self.advance()
        self.assertEqual(self.engine.cache.order(stop.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertEqual(self.read_events("cancel_resend_withheld")[0]["reduce_only"], [str(stop.client_order_id)])

    def test_a_lost_entry_cancel_on_disconnect_keeps_a_short_positions_stop(self):
        stop, entry = self.lost_buy_cancel_beside_a_short_stop()
        self.session.cancel_entries("fixture_disconnect")
        self.assert_the_short_stays_protected(stop)
        self.assertEqual(self.read_events("entry_cancel_requested"), [])

    def test_a_stop_while_an_interruption_waits_for_its_entry_cancel_closes_the_position(self):
        """#4100: the interruption leaves the position, but a STOP seen while the entry's cancel is pending supersedes
        it; once the node is stopped (no entry left) a STOP changes nothing."""
        self.owned_position()
        entry = self.limit(price="95.00")
        Strategy.submit_order(self.source, entry)
        self.advance()
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())
        self.session.interrupt_requested.set()
        self.session.observe_stop_intent()
        live_lifecycle.Observer.observe(observer)
        self.assertTrue(self.session.interrupting and self.session.awaiting_cancels)
        self.session.node.handle.return_value.stop.assert_not_called()
        (self.root / "STOP").write_text("operator stop\n")
        self.assertTrue(self.session.observe_stop_intent())
        self.assertFalse(self.session.interrupting)
        self.assertEqual([row["reason"] for row in self.read_events("stopping")], ["interrupted", "requested"])

    def test_a_stop_after_an_interruption_stopped_the_node_leaves_it_an_interruption(self):
        self.owned_position()
        self.session.interrupt_requested.set()
        self.session.observe_stop_intent()
        live_lifecycle.Observer.observe(SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0,
                                                        query_account=Mock()))
        self.session.node.handle.return_value.stop.assert_called_once()
        (self.root / "STOP").write_text("operator stop\n")
        self.session.observe_stop_intent()
        self.assertTrue(self.session.interrupting)
        self.assertEqual([row["reason"] for row in self.read_events("stopping")], ["interrupted"])

    def test_a_held_start_withdraws_its_inherited_entry_on_disconnect(self):
        """A held start has keepers and no sources (engine.live_node); its working entries are still withdrawn (#4101)."""
        entry = self.limit(price="95.00")
        Strategy.submit_order(self.source, entry)
        self.advance()
        self.session.mode, self.session.keepers, self.session.sources = "held", {"BTCUSDT": self.source}, {}
        self.addCleanup(self.session.keepers.clear)
        self.session.cancel_entries("connected_account_unverified")
        self.advance()
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.CANCELED)
        self.assertEqual([row["client_order_id"] for row in self.read_events("entry_cancel_requested")],
                         [str(entry.client_order_id)])

    def test_a_lost_entry_cancel_on_stop_keeps_a_short_positions_stop(self):
        stop, entry = self.lost_buy_cancel_beside_a_short_stop()
        self.session.begin_stop("requested")
        self.session.canceled[str(entry.client_order_id)] = 0.0  # the first cancel went out long ago
        live_lifecycle.Observer.observe(SimpleNamespace(session=self.session, cache=self.engine.cache,
                                                        last_query=0, query_account=Mock()))
        self.assert_the_short_stays_protected(stop)

    def test_no_recent_mark_with_a_position_open_stops_the_run(self):
        self.owned_position()
        self.session.marks["BTCUSDT"] = (100.0, Price.from_str("99.00"))
        self.session.check_mark(self.engine.cache, 110.0)  # Exposure is first seen now.
        self.session.check_mark(self.engine.cache, 169.0)
        self.assertFalse(self.session.stopping)
        self.session.marks["BTCUSDT"] = (169.0, Price.from_str("99.00"))
        self.session.check_mark(self.engine.cache, 228.0)
        self.assertFalse(self.session.stopping)
        self.session.check_mark(self.engine.cache, 229.0)
        self.assertTrue(self.session.stopping)
        self.assertTrue(self.session.failed)
        self.assertEqual(self.read_events("stopping")[0]["reason"], "mark_missing")

    def test_a_proven_settlement_needs_no_mark(self):
        self.owned_position()
        self.session.settlement.unbooked.add("BTCUSDT")
        self.session.check_mark(self.engine.cache, 100.0)
        self.assertTrue(self.session.check_mark(self.engine.cache, 300.0))
        self.assertFalse(self.session.stopping)

    def test_only_a_mark_of_the_positions_own_contract_prices_it(self):
        self.owned_position()
        self.session.marks["ETHUSDT"] = (100.0, Price.from_str("2500.00"))  # another contract of the run
        self.session.check_mark(self.engine.cache, 100.0)
        self.session.marks["ETHUSDT"] = (160.0, Price.from_str("2500.00"))
        self.session.check_mark(self.engine.cache, 160.0)
        self.assertTrue(self.session.stopping and self.session.failed)
        self.assertEqual(self.read_events("mark_missing")[0]["symbols"], ["BTCUSDT"])
        self.session.record_minute(self.engine.cache, MINUTE_NS, {"ETHUSDT": Price.from_str("2500.00")})
        self.assertIsNone(self.read_events("minute_result")[0]["result"])  # no price of its own: unknown

    def test_a_mark_too_old_to_use_never_prices_a_position(self):
        self.session.marks["BTCUSDT"] = (0.0, Price.from_str("70.00"))  # Too old to count as a mark.
        self.session.check_mark(self.engine.cache, 5000.0)
        self.owned_position()
        self.session.check_mark(self.engine.cache, 5001.0)
        self.assertFalse(self.session.stopping)
        self.session.check_mark(self.engine.cache, 5061.0)
        self.assertTrue(self.session.stopping)
        self.assertTrue(self.session.failed)
        self.assertEqual(self.read_events("stopping")[0]["reason"], "mark_missing")

    def test_flat_needs_no_mark(self):
        self.session.check_mark(self.engine.cache, 10_000.0)
        self.assertFalse(self.session.stopping)
        self.assertEqual(self.session.exposed_since, {})

    def test_an_exposure_check_that_cannot_run_takes_the_stop_path(self):
        cache = Mock()
        cache.positions_open.side_effect = RuntimeError("boom")
        self.session.check_mark(cache, 0.0)
        self.assertTrue(self.session.stopping)
        self.assertTrue(self.session.failed)
        self.assertEqual(self.read_events("exposure_unverified")[0]["failure_type"], "RuntimeError")

    def test_the_observer_runs_the_brake_on_a_run_only(self):
        self.owned_position()
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())
        with patch.object(live_brake, "tick") as tick:
            self.session.mode = "reconcile"
            live_lifecycle.Observer.observe(observer)
            tick.assert_not_called()
            self.session.mode = "run"
            live_lifecycle.Observer.observe(observer)
        self.assertTrue(tick.call_args.args[1])  # a position is open

    def test_a_socket_state_the_runner_fails_to_take_up_ends_the_run_but_no_stop_under_way(self):
        # #6934: a stop under way still has its closes to send, and the timer that sends them goes on.
        self.session.node, event = Mock(), SimpleNamespace(client_id="BINANCE", endpoint="market", state=SocketState.DISCONNECTED)
        observer = SimpleNamespace(session=self.session)
        observer._socket_state = partial(live_lifecycle.Observer._socket_state, observer)
        observer._failed = partial(live_lifecycle.Observer._failed, observer)
        self.session.account_verified = True
        for stopping in (True, False):
            self.session.stopping = stopping
            with patch.object(live_connection, "on_socket_state", side_effect=RuntimeError("boom")):
                live_lifecycle.Observer.on_socket_state(observer, event)
            self.assertEqual(self.session.node.handle().stop.called, not stopping)
        self.assertEqual([row["reason"] for row in self.read_events("stopping")], ["observer_failure"])

    def test_an_entry_refused_at_dispatch_with_a_position_held_closes_it_on_the_stop_path(self):
        # 20261114-22: the refusal used to reach Observer.tick's own failure path, which stops the node at once with
        # the position open (`unresolved`, `observer_failure`).
        position = self.owned_position()
        stop = self.stop()
        self.reader.release.clear()
        self.reader.started.clear()
        self.reader.failure = OSError("fixture account response unavailable")
        entry = self.limit(price="95.00")
        self.source.submit_order(entry)
        self.assertTrue(self.reader.started.wait(2))
        self.reader.release.set()
        with self.assertRaises(OSError):
            self.session.account_observation.result.result(timeout=2)
        self.session.node = Mock()
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())
        observer.observe = partial(live_lifecycle.Observer.observe, observer)
        with patch.object(live_brake, "tick"):
            live_lifecycle.Observer.tick(observer, None)
            self.assertEqual(self.read_events("stopping")[0]["reason"], "entry_admission_failed")
            self.assertEqual([(row["client_order_id"], row["code"]) for row in self.read_events("entry_refused")],
                             [(str(entry.client_order_id), "OSError")])
            self.session.node.handle().stop.assert_not_called()  # the position is still open
            self.advance("99.00", "100.00")
            self.assertTrue(self.engine.cache.position(position.id).is_closed)
            self.assertIsNone(self.engine.cache.order(entry.client_order_id))  # never sent
            live_lifecycle.Observer.tick(observer, None)  # flat, and its stop went with the position
        self.assertEqual(self.engine.cache.order(stop.client_order_id).status, OrderStatus.CANCELED)
        self.session.node.handle().stop.assert_called_once()
        self.assertTrue(self.session.native_flat and self.session.failed)
        self.assertEqual(self.read_events("unresolved"), [])

    def positions(self, count):
        """`count` open positions of the run, each from its own admitted entry."""
        self.reader.release.set()
        for _ in range(count):
            self.ts += 1_000_000_000  # entries count toward the native submit rate too
            self.source.submit_order(self.limit(quantity="0.010"))
            self.session.account_observation.result.result(timeout=2)
            commands.dispatch_entry(self.session)
            self.advance()
            self.advance("99.00", "100.00")
            self.session.group.clear()  # as in owned_position
        found = self.engine.cache.positions_open(strategy_id=self.source.strategy_id)
        self.assertEqual(len(found), count)
        return found

    def stop_ticks(self, count):
        """`count` Observer ticks a second apart after a requested stop; the closes still open after each tick."""
        (self.root / "STOP").write_text("")
        self.session.node = Mock()
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())
        left = []
        for _ in range(count):
            self.ts += 1_000_000_000
            self.advance("99.00", "100.00")
            live_lifecycle.Observer.observe(observer)
            self.advance("99.00", "100.00")
            left.append(len(self.engine.cache.positions_open(strategy_id=self.source.strategy_id)))
        return left

    def denied_closes(self):
        return [order for order in self.engine.cache.orders()
                if order.is_reduce_only and order.status == OrderStatus.DENIED]

    def test_a_stop_closes_its_positions_five_a_tick_well_under_the_submit_rate(self):
        # 20261114-31: every close went out on one tick, the native submit rate denied those past it locally, and
        # nothing sent them again: the run ended unresolved with those positions open.
        limit, window = str(self.live_risk.max_order_submit_rate).split("/")
        self.assertEqual(str(self.live_risk.max_order_submit_rate), MAX_ORDER_SUBMIT_RATE)
        seconds = sum(int(part) * unit for part, unit in zip(window.split(":"), (3600, 60, 1), strict=True))
        self.assertLessEqual(2 * live_lifecycle.CLOSES_PER_TICK * seconds, int(limit))  # two ticks in every second
        count = 2 * live_lifecycle.CLOSES_PER_TICK + 2
        self.positions(count)
        self.assertEqual(self.stop_ticks(4), [count - live_lifecycle.CLOSES_PER_TICK,
                                              count - 2 * live_lifecycle.CLOSES_PER_TICK, 0, 0])
        self.assertEqual(self.denied_closes(), [])
        self.session.node.handle().stop.assert_called_once()
        self.assertTrue(self.session.native_flat)
        self.assertFalse(self.session.failed or self.session.native_order_failure)

    def test_a_stop_that_is_still_sending_closes_has_not_run_out_of_time(self):
        """#6580: the grace counted from the stop, so positions whose turn came after it were left open."""
        self.positions(5)
        clock = Mock(side_effect=lambda: time.monotonic() + 10 * self.ts // 1_000_000_000)  # ten seconds a tick
        self.session.stopping, self.session.stop_at = True, clock()
        with patch.object(live_lifecycle, "CLOSES_PER_TICK", 1), \
                patch.object(live_lifecycle, "time", SimpleNamespace(monotonic=clock)):
            left = self.stop_ticks(7)
        self.assertEqual(left[-1], 0)
        self.assertEqual(self.read_events("unresolved"), [])
        self.assertTrue(self.session.native_flat)

    def test_a_late_answer_that_shows_unheard_fills_leaves_no_position_open(self):
        """Six positions on one leg: Binance filled five closes, its answer shows the sixth, the cache heard no fill yet."""
        [*_, last] = self.positions(6)
        answer, asked = Future(), time.monotonic() - live_lifecycle.STOP_READ_SECONDS - 1
        self.session.account_observation = live_observation.AccountObservation("stop", answer, asked, asked)
        self.session.stopping, self.session.stop_at, self.session.node = True, time.monotonic(), Mock()
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())
        self.advance("99.00", "100.00")
        live_lifecycle.Observer.observe(observer)  # five closes are on their way
        answer.set_result({"positions": [{"symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": str(last.quantity)}],
                           "orders": [{}], "algo_orders": []})
        for _ in range(4):
            live_lifecycle.Observer.observe(observer)
            self.advance("99.00", "100.00")
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [])
        self.assertEqual(self.read_events("venue_closed"), [])

    def test_a_close_without_an_answer_holds_back_no_other_and_is_not_repeated(self):
        """#6707: seven positions, five closes a tick; one close stays in flight, as after a 502."""
        first, *_ = self.positions(live_lifecycle.CLOSES_PER_TICK + 2)
        self.venue_mirrors = False
        [row, _] = self.reader.snapshot_value["positions"] = self.venue_positions()
        row["positionAmt"] = str(Decimal(row["positionAmt"]) - Decimal("0.020"))  # one closed at Binance, one by the lost close
        lost = SimpleNamespace(client_order_id="lost", strategy_id=self.source.strategy_id, is_reduce_only=True,
                               is_closed=False, order_type=OrderType.MARKET, status=OrderStatus.SUBMITTED)
        real, native = live_lifecycle.pending_orders, self.engine.cache
        cache = Mock(wraps=native, position_id=lambda cid: first.id if cid == "lost" else native.position_id(cid))
        self.session.stopping, self.session.stop_at, self.session.node = True, time.monotonic() - 6, Mock()
        observer = SimpleNamespace(session=self.session, cache=cache, last_query=0, query_account=Mock())
        with patch.object(live_lifecycle, "pending_orders", lambda *args: [*real(native, *args[1:]), lost]):
            for _ in range(4):
                self.advance("99.00", "100.00")
                live_lifecycle.Observer.observe(observer)
                if self.session.account_observation is not None:
                    self.session.account_observation.result.result(timeout=2)
        self.advance("99.00", "100.00")
        [gone] = self.read_events("venue_closed")  # Binance is still asked first, and the lost close's position not judged
        self.assertEqual({str(found.id) for found in native.positions_open()}, {str(first.id), gone["position_id"]})
        self.assertNotEqual(gone["position_id"], str(first.id))
        self.assertEqual([order for order in native.orders() if order.is_reduce_only
                          and native.position_id(order.client_order_id) == first.id], [])

    def test_what_an_entry_fills_after_the_stops_read_is_not_judged_by_it(self):
        """#6707: its answer shows less than the position holds by then, and Binance holds no less."""
        sent = Mock()
        self.session.owner = Mock(return_value=sent)
        position = SimpleNamespace(id="P", strategy_id=self.source.strategy_id, instrument_id=self.iid,
                                   side=PositionSide.LONG, quantity=Quantity.from_str("0.030"))
        answer = Future()
        answer.set_result({"positions": [{"symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": "0.010"}]})
        self.session.stop_asked, filled = {"P": Decimal("0.010")}, {"P": Decimal("0.030")}
        self.session.account_observation = live_observation.AccountObservation("stop", answer, time.monotonic())
        held = live_lifecycle.venue_held(self.session, [position], filled)
        live_lifecycle.close_held(self.session, position, held, filled)
        sent.close_position.assert_called_once_with(position, reduce_only=True)
        self.assertEqual(self.session.phantoms, {})

    def test_what_an_entry_fills_after_its_position_was_closed_is_closed_once_too(self):
        """#6707: a partly filled entry whose cancel is unanswered fills the rest once the stop has closed the position. rc7
        opens it again under the same ID, its own events begun anew."""
        for first, rest in (("0.300", "0.200"), ("0.100", "0.400")):
            with self.subTest(first=first):
                entry = self.admit()
                self.advance("99.00", "100.00", size=first)
                self.session.stopping, self.session.stop_at, self.session.node = True, time.monotonic() - 6, Mock()
                observer = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())
                with patch.object(self.session, "cancel_open", lambda *_: None):
                    self.stop_until_flat(observer)
                    self.assertEqual([str(order.quantity) for order in self.closes()], [first])
                    self.session.stop_at = before = time.monotonic() - 25
                    self.advance("99.00", "100.00")
                    self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.FILLED)
                    self.stop_until_flat(observer)
                self.assertEqual([str(order.quantity) for order in self.closes()], [first, rest])
                self.assertGreater(self.session.stop_at, before + 20)  # its close gets its own time
                self.assertEqual((self.session.phantoms, self.read_events("unresolved")), ({}, []))
            self.doCleanups()
            self.setUp()

    def expiring(self, *fills):
        """A stopped run with one position of 0.500, whose closes Binance ends as EXPIRED one after another, each with only
        its amount of `fills` done; the quantities of the closes the run sends, and its Observer."""
        position = self.owned_position()
        sent, left, submit, close = [], list(fills), Strategy.submit_order, Strategy.close_position

        def ended(quantity, whole) -> None:
            sent.append(str(quantity))
            if not left:
                whole()
                return
            order = self.source.order_factory.market(self.iid, OrderSide.SELL, Quantity.from_str(left.pop(0)), reduce_only=True)
            submit(self.source, order, position_id=position.id)
            self.advance("100.50", "101.00")
            live_source_runtime.record_native(self.session, self.source, "order", type("OrderExpired", (SimpleNamespace,), {})(
                client_order_id=order.client_order_id), stop=True)
        for name, call in (
                ("close_position", lambda found, **kwargs: ended(found.quantity, lambda: close(self.source, found, **kwargs))),
                ("submit_order", lambda order, **kwargs: ended(order.quantity, lambda: submit(self.source, order, **kwargs)))):
            self.enterContext(patch.object(self.source, name, call))
        self.session.stopping, self.session.stop_at, self.session.node = True, time.monotonic() - 6, Mock()
        return sent, SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())

    def test_a_stops_close_that_binance_expires_is_sent_again_for_what_is_left(self):
        """#6786: nothing sent the rest again, and the run ended unresolved with it open."""
        sent, observer = self.expiring("0.200", "0.100")
        self.stop_until_flat(observer)
        self.assertEqual(sent, ["0.500", "0.300", "0.200"])
        self.assertEqual([row["reason"] for row in self.read_events("close_resent")], ["EXPIRED"] * 2)
        live_lifecycle.Observer.observe(observer)
        self.assertTrue(self.session.native_flat)
        self.assertFalse(self.session.failed)

    def test_a_failed_close_is_sent_again_for_what_binance_held_less_what_it_filled(self):
        """#6786: Binance held 0.300 of the cache's 0.500 at the stop; the stop's fill of the rest may be heard late."""
        for event, filled, heard, expected in (("OrderExpired", "0.200", "0", "0.100"), ("OrderExpired", "0.200", "0.200", "0.100"),
                                               ("OrderExpired", "0", "0.200", "0.300"), ("OrderRejected", "0", "0.200", "0.300")):
            with self.subTest(event=event, filled=filled, heard=heard):
                sent, owner = [], Mock()
                owner.close_position = lambda found, sent=sent, **_: sent.append(str(found.quantity))
                owner.order_factory.market = lambda _iid, _side, quantity, sent=sent, **_: sent.append(str(quantity))
                self.session.owner = Mock(return_value=owner)
                self.session.exits, self.session.phantoms = {}, {}
                self.session.resent.clear()
                self.session.stop_asked = entered = {"P": Decimal("0.500")}
                self.session.stop_held = {"P": Decimal("0.300")}
                position = SimpleNamespace(id="P", strategy_id=self.source.strategy_id, instrument_id=self.iid,
                                           side=PositionSide.LONG, quantity=Quantity.from_str("0.500"))
                live_lifecycle.close_held(self.session, position, self.session.stop_held, entered)
                order = SimpleNamespace(order_type=OrderType.MARKET, is_reduce_only=True, filled_qty=Quantity.from_str(filled))
                cache = SimpleNamespace(order=lambda _, order=order: order, position_id=lambda _: "P")
                live_source_runtime.resend_close(self.session, cache, type(event, (SimpleNamespace,), {})(
                    client_order_id="1", reason=live_source_runtime.NOT_TAKEN + "x"))
                position.quantity = Quantity.from_decimal_dp(Decimal("0.500") - Decimal(filled) - Decimal(heard), 3)
                live_lifecycle.close_held(self.session, position, self.session.stop_held, entered)
                self.assertEqual(sent, ["0.300", expected])

    def test_a_close_that_waited_for_its_turn_is_for_what_a_stop_left_meanwhile(self):
        """#6786: more than is left is denied, and the position stayed open."""
        sent = Mock()
        self.session.owner = Mock(return_value=sent)
        position = SimpleNamespace(id="P", strategy_id=self.source.strategy_id, instrument_id=self.iid,
                                   side=PositionSide.LONG, quantity=Quantity.from_str("0.300"))
        self.session.stop_asked = filled = {"P": Decimal("0.500")}
        live_lifecycle.close_held(self.session, position, {"P": Decimal("0.500")}, filled)
        sent.close_position.assert_called_once_with(position, reduce_only=True)
        sent.submit_order.assert_not_called()

    def test_only_an_expired_close_of_the_stops_own_is_sent_again_and_a_few_times(self):
        def order(kind=OrderType.MARKET, reduce_only=True):
            return SimpleNamespace(order_type=kind, is_reduce_only=reduce_only, filled_qty=Quantity.from_str("0"))
        orders = {"close": order(), "stop": order(OrderType.STOP_MARKET), "target": order(OrderType.LIMIT),
                  "entry": order(reduce_only=False), "gone": None}
        cache = SimpleNamespace(order=orders.get, position_id=lambda _: "P")

        def expire(name):
            live_source_runtime.resend_close(self.session, cache, type("OrderExpired", (SimpleNamespace,), {})(client_order_id=name))
        expire("close")  # the run is not stopping: the source's own
        self.session.exits["P"] = Decimal(1)
        for name in ("stop", "target", "entry", "gone"):
            expire(name)
        self.assertEqual(self.session.exits, {"P": Decimal(1)})
        for _ in range(live_source_runtime.CLOSE_RESENDS):
            self.session.exits["P"] = Decimal(1)
            expire("close")
            self.assertEqual(self.session.exits, {})
        self.session.exits["P"] = Decimal(1)
        expire("close")
        self.assertEqual(self.session.exits, {"P": Decimal(1)})  # left to the timeout

    def closes(self):
        return sorted((order for order in self.engine.cache.orders() if order.is_reduce_only), key=lambda order: order.ts_init)

    def stop_until_flat(self, observer):
        """Observer ticks beside a price above the entry's, until the run holds nothing."""
        for _ in range(20):
            self.advance("100.50", "101.00")
            if not self.engine.cache.positions_open():
                return
            live_lifecycle.Observer.observe(observer)
            if self.session.account_observation is not None:
                self.session.account_observation.result.result(timeout=2)
        self.fail("the stop left a position open")

    @with_submit_rate("2/01:00:00")
    def test_closes_sent_again_do_not_extend_a_stop_without_end(self):
        self.positions(2)
        clock = Mock(side_effect=lambda: time.monotonic() + 10 * self.ts // 1_000_000_000)
        self.session.stopping, self.session.stop_at = True, clock()
        with patch.object(live_lifecycle, "time", SimpleNamespace(monotonic=clock)):
            self.assertEqual(self.stop_ticks(8)[-1], 2)  # the entries spent the rate: every close is denied and sent again
        self.assertEqual(self.read_events("unresolved")[0]["reason"], "native_exit_timeout")

    @with_submit_rate("10/00:00:01")  # a small window, so a dozen positions spend it
    def test_a_close_the_submit_rate_denied_is_submitted_again_and_the_run_stays_failed(self):
        limit = int(str(self.live_risk.max_order_submit_rate).split("/")[0])
        self.positions(limit + 2)
        with patch.object(live_lifecycle, "CLOSES_PER_TICK", limit + 2):  # the rate is spent some other way
            self.assertEqual(self.stop_ticks(3), [2, 0, 0])
        self.assertEqual([str(order.last_event.reason) for order in self.denied_closes()],
                         [live_source_runtime.RATE_LIMITED] * 2)
        self.session.node.handle().stop.assert_called_once()
        self.assertTrue(self.session.native_flat)
        self.assertTrue(self.session.failed and self.session.native_order_failure)  # a denial fails the run, as before
        initialized = [row for row in self.read_events("order") if row["native"]["type"] == "OrderInitialized"]
        self.assertEqual(len(initialized), len(self.engine.cache.orders()))  # each order's first event is journaled too
        self.assertEqual(self.read_events("unresolved"), [])

    def test_an_interruption_withdraws_entries_and_keeps_the_position_and_its_stop(self):
        position = self.owned_position()
        stop = self.stop()
        self.reader.release.clear()
        self.reader.started.clear()
        entry = self.limit(price="95.00")
        self.source.submit_order(entry)
        self.assertTrue(self.reader.started.wait(2))
        self.finish_read(self.session.account_observation)
        commands.dispatch_entry(self.session)
        self.advance("99.00", "100.00")
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.ACCEPTED)
        self.session.node = Mock()
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())
        self.session.interrupt_requested.set()
        live_lifecycle.Observer.observe(observer)
        self.assertTrue(self.session.interrupting)
        self.assertEqual(self.read_events("stopping")[0]["reason"], "interrupted")
        self.session.node.handle().stop.assert_not_called()  # until the entry is gone
        self.advance("99.00", "100.00")
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.CANCELED)
        live_lifecycle.Observer.observe(observer)
        self.session.node.handle().stop.assert_called_once()
        self.assertEqual(self.engine.cache.order(stop.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [position])
        self.assertFalse(self.session.failed)

    def test_an_interruption_that_comes_during_an_entrys_own_check_is_no_refusal_of_it(self):
        """#6752: SIGTERM comes on another thread. At its submit, and at its dispatch, the entry is discarded unsent."""
        self.owned_position()
        checked = commands.require_entry

        def check(session, order):
            session.interrupt_requested.set()
            checked(session, order)
        for dispatched in (False, True):
            with self.subTest(dispatched=dispatched):
                self.session.interrupt_requested.clear()
                self.session.interrupting = self.session.stopping = False
                entry = self.limit(price="95.00")
                if dispatched:
                    self.source.submit_order(entry)
                    self.finish_read(self.session.account_observation)
                with patch.object(commands, "require_entry", side_effect=check):
                    commands.dispatch_entry(self.session) if dispatched else self.source.submit_order(entry)
                live_lifecycle.Observer.observe(SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0,
                                                                query_account=Mock()))
                self.advance("99.00", "100.00")
                self.assertEqual((self.session.interrupting, self.session.failed, self.session.pending_entries), (True, False, []))
                self.assertIsNone(self.engine.cache.order(entry.client_order_id))
        self.assertEqual(len(self.engine.cache.positions_open()), 1)

    def test_an_entry_sent_while_the_run_is_being_interrupted_is_denied_alone(self):
        """#6752: before and after the Observer took the interruption up; what breaks a rule, a second entry from within the
        denial, failed storage and any other stop still end the run."""
        self.owned_position()
        self.session.interrupt_requested.set()
        for before in (True, False):
            entry = self.limit(price="95.00")
            self.source.submit_order(entry)
            self.advance("99.00", "100.00")
            self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.DENIED)
            if before:
                live_lifecycle.Observer.observe(SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0,
                                                                query_account=Mock()))
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], ["entry_while_interrupted"] * 2)
        self.assertEqual((self.session.interrupting, self.session.failed, self.session.pending_entries), (True, False, []))
        self.assertEqual([row["reason"] for row in self.read_events("stopping")], ["interrupted"])
        self.assertEqual(len(self.engine.cache.positions_open()), 1)
        self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.submit_order(self.limit(price="95.00", time_in_force=TimeInForce.DAY)))
        for state in ({"denying": True}, {"interrupting": False}, {"persistence_failed": True}):
            with self.subTest(state), patch.multiple(self.session, **state):
                self.assert_refused_unchanged("LIVE_ENTRY_STOPPED", lambda: self.source.submit_order(self.limit(price="95.00")))

    def test_a_missing_bar_withdraws_a_working_entry_and_a_flat_start_ends_without_closing(self):
        entry = self.admit(self.limit(price="95.00"))
        self.assertEqual(entry.status, OrderStatus.ACCEPTED)
        self.session.node = Mock()
        live_connection.close_entries(self.session, "bars_missing", bar_type="BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL",
                                      after_ns=0, received_ns=1)
        self.advance()
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.CANCELED)
        self.assertEqual([row["reason"] for row in self.read_events("entry_cancel_requested")], ["bars_missing"])
        self.assertTrue(live_connection.rewarm_pending(self.session, self.engine.cache))
        with patch.object(live_connection, "compare", return_value={}):
            for observed in (10**12, 10**12 + 31 * 10**9):
                live_connection.judge(self.session, self.engine.cache, {"observed_ns": observed, "monotonic_ns": observed, "orders": [], "positions": []})
        self.assertTrue(self.session.rewarming)
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())
        live_lifecycle.Observer.observe(observer)
        self.session.node.handle().stop.assert_called_once()  # nothing to close: this start ends as it is
        self.assertFalse(self.session.native_flat or self.session.failed)

    def bars_missing(self):
        live_connection.close_entries(self.session, "bars_missing", bar_type="BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL",
                                      after_ns=0, received_ns=1)

    def test_with_a_position_held_after_a_missing_bar_a_new_entry_is_denied_natively_and_the_run_goes_on(self):
        position = self.owned_position()
        stop = self.stop()
        self.bars_missing()
        self.source.observed.clear()
        entry = self.limit(price="95.00")
        self.source.submit_order(entry)  # no refusal reaches the source
        self.advance()
        denied = self.engine.cache.order(entry.client_order_id)
        self.assertEqual(denied.status, OrderStatus.DENIED)
        self.assertEqual(self.source.observed, ["order", "order"])  # OrderInitialized, OrderDenied: native callbacks
        self.assertEqual(self.reader.calls, [("BTCUSDT",)])  # the first entry's read only: nothing else was read
        self.assertFalse(self.session.stopping or self.session.failed or self.session.native_order_failure)
        self.assertEqual(self.session.pending_entries, [])
        # The position and its exchange stop are untouched.
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [position])
        self.assertEqual(self.engine.cache.order(stop.client_order_id).status, OrderStatus.ACCEPTED)
        [row] = self.read_events("entry_denied")
        self.assertEqual((row["client_order_id"], row["reasons"], row["detail"]),
                         (str(entry.client_order_id), ["bars_missing"], "entry_while_bars_missing"))
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertFalse(self.session.failed)  # the gate's own denial is no native failure
        self.assertEqual(self.read_events("source_findings")[-1]["denied_or_rejected_native_orders"], False)
        # The source reported the denial as its own finding (as authored candidates do); that report is journalled
        # and, made while it handled the gate's own denial, does not fail the start either (20261114-28).
        finding = f"order denied {entry.client_order_id}: bars_missing"
        self.assertEqual(self.source.findings, [finding])
        self.assertEqual(dict(self.session.gate_findings[str(self.source.strategy_id)]), {finding: 1})
        row = self.read_events("source_findings")[-1]
        self.assertEqual((row["findings"], row["finding_count"], row["entry_gate_findings"]), ([finding], 1, 1))

    def goes_on_without(self, entry, position, stop, status):
        """`entry` ended as `status` for its margin: denied alone, and neither its own report nor a later start fails the run for it."""
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, status)
        [row] = self.read_events("entry_denied")
        self.assertEqual((row["client_order_id"], row["detail"], row["reasons"]),
                         (str(entry.client_order_id), "entry_margin_insufficient", []))
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [position])
        self.assertEqual(self.engine.cache.order(stop.client_order_id).status, OrderStatus.ACCEPTED)
        for ids in (self.session.denied, set()):  # a start again knows it from the journal
            self.session.denied = ids
            live_lifecycle.source_outcome(self.session, self.engine.cache)
            self.assertFalse(self.session.stopping or self.session.failed or self.session.native_order_failure)
        return row

    @with_margin_rate(120)
    def test_an_entry_nautilus_denies_for_its_margin_is_denied_alone_and_the_next_one_goes(self):
        """#6845; the owner, 2026-12-31. The first took 6,000 of the 10,000 USDT, and no margin is kept for a position here."""
        position, stop = self.owned_position(), self.stop()
        self.reader.release.set()
        entry, following = self.limit("1.000", "95.00"), self.limit("0.500", "95.00")
        self.source.submit_order(entry)
        self.source.submit_order(following)
        for _ in range(2):
            self.session.account_observation.result.result(timeout=2)
            commands.dispatch_entry(self.session)
            self.advance()
            commands.dispatch_entry(self.session)  # it is answered: the next read begins
        row = self.goes_on_without(entry, position, stop, OrderStatus.DENIED)
        self.assertRegex(row["reason"], "^INITIAL_MARGIN_EXCEEDS_FREE_BALANCE: ")
        self.assertEqual(self.engine.cache.order(following.client_order_id).status, OrderStatus.ACCEPTED)

    def test_a_refusal_ends_the_run_unless_it_is_an_entry_binance_did_not_take_for_a_known_cause(self):
        """#6845, #6873; the owner, 2026-12-31."""
        entry, stop = self.engine.cache.order(self.owned_position().opening_order_id), self.stop()
        said = live_source_runtime.NOT_TAKEN + "Binance error {} (HTTP 400): x"
        alone = {said.format(code): detail for code, detail in (
            (-2019, "entry_margin_insufficient"), (-2021, "entry_trigger_passed"), (-4142, "entry_trigger_passed"), (-5022, "entry_would_trade"), (-4016, "entry_price_outside_band"), (-4024, "entry_price_outside_band"),
            (-4131, "entry_counterparty_outside_band"), (-2027, "entry_over_position_limit"), (-4164, "entry_under_minimum"))}
        for order, reason, ends in (*((entry, reason, False) for reason in alone), *((stop, reason, True) for reason in alone),
                                    *((entry, said.format(code), True) for code in (-2014, -2015, -1022, -4061, -2023, -20211, -41640)),
                                    (entry, "Order would immediately trigger.", True),  # not known to be Binance's answer to the submit
                                    (entry, "REJECTED", True),  # a conditional entry's end once triggered: no cause to tell
                                    (entry, "INFLIGHT_TIMEOUT", True)):  # Binance may hold it
            with self.subTest(order=order.order_type, reason=reason):
                self.session.stopping = self.session.failed = self.session.native_order_failure = False
                before = len(self.read_events("entry_denied"))
                event = type("OrderRejected", (), {"client_order_id": order.client_order_id, "reason": reason,
                                                   "to_dict": lambda self: {"type": "OrderRejected"}})()
                self.source.on_order_denied(event)  # its own handler reports it as a finding, first
                self.source.on_order_event(event)
                self.assertEqual((self.session.failed, self.session.stopping), (ends, ends))
                counted = self.session.gate_findings.get(str(self.source.strategy_id), {})
                self.assertEqual(counted.get(f"order denied {order.client_order_id}: {reason}", 0), int(reason in alone))
                self.assertEqual([row["detail"] for row in self.read_events("entry_denied")[before:]], [] if ends else [alone[reason]])

    def test_a_denial_that_is_not_the_gates_still_fails_the_start_by_the_sources_report(self):
        """A denial the native risk engine makes (here the submit rate) is not the entry gate's: the source's report
        of it counts, as before."""
        self.owned_position()
        self.bars_missing()
        entry = self.limit(price="95.00")
        self.source.submit_order(entry)
        self.advance()
        self.source.findings.append("order denied O-native: RATE_LIMIT_EXCEEDED")  # reported outside the gate's denial
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertTrue(self.session.failed)
        row = self.read_events("source_findings")[-1]
        self.assertEqual((row["finding_count"], row["entry_gate_findings"]), (2, 1))

    def entry_read(self, entry=None):
        """Submit an entry while the reader answers at once, and judge its account read."""
        entry = entry or self.limit(price="95.00")
        self.reader.release.set()
        self.source.submit_order(entry)
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        return entry

    def test_a_later_decision_on_a_contract_whose_entry_still_waits_is_denied_and_an_exit_is_not(self):
        position = self.owned_position()
        self.reader.release.clear()
        first, ladder = self.limit(price="95.00"), self.limit(price="94.00")
        self.session.deciding = SimpleNamespace(bar_type="1m", ts_event=1)
        self.source.submit_order(first)
        self.source.submit_order(ladder)
        for deciding, apart, other in ((("1m", 1), 0, False), (("1m", 2), 10**12, True), (("5m", 1), 10**12, True), (None, 10**12, False), (None, 0, True)):
            self.session.deciding = None if deciding is None else SimpleNamespace(bar_type=deciding[0], ts_event=deciding[1])
            with self.subTest(deciding=deciding, apart=apart), patch.object(commands, "DECISION_NS", apart):
                self.assertIs(commands.waiting(self.session, self.limit()), other)
        with patch.object(commands, "DECISION_NS", 0):
            again = self.limit(price="95.00")
            self.source.submit_order(again)
            self.source.submit_order(self.reduction(), position_id=position.id)
            self.advance("99.00", "100.00")
            self.assertEqual([pending.order for pending in self.session.pending_entries], [first, ladder])
            self.assertEqual(self.engine.cache.order(again.client_order_id).status, OrderStatus.DENIED)
            self.assertEqual(self.engine.cache.position(position.id).quantity, Quantity.from_str("0.300"))
            [row] = self.read_events("entry_denied")
            self.assertEqual((row["client_order_id"], row["detail"]), (str(again.client_order_id), "entry_while_another_waits"))
            self.assertFalse(self.session.stopping or self.session.failed or self.session.native_order_failure)
            for order in (first, ladder):
                self.source.cancel_order(order.client_order_id)
            self.source.submit_order(last := self.limit(price="95.00"))  # nothing waits: a new decision goes on
            self.assertEqual([pending.order for pending in self.session.pending_entries], [last])

    def test_an_entry_on_less_than_the_cache_holds_is_denied_alone_and_entries_wait_for_the_two_to_agree(self):
        """#6816; the owner, 2026-12-31: a part closed at Binance, unheard. The entry behind it is held, and goes out once they agree."""
        position = self.owned_position()
        stop = self.stop()
        mirrored = self.venue_positions()
        self.venue_mirrors = False
        self.reader.snapshot_value.update(positions=[{"symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": "0.200"}],
                                          algo_orders=[{"symbol": "BTCUSDT", "algoId": str(stop.venue_order_id)}])
        entry = self.entry_read()
        self.source.submit_order(behind := self.limit(price="94.00"))
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.advance("99.00", "100.00")
        self.assertEqual([self.engine.cache.order(order.client_order_id).status for order in (entry, stop)],
                         [OrderStatus.DENIED, OrderStatus.ACCEPTED])
        self.assertEqual(self.engine.cache.position(position.id).quantity, Quantity.from_str("0.500"))
        self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], ["entry_position_smaller"])
        self.assertEqual(set(self.session.connection.closed), {"unverified"})
        self.assertEqual([pending.order for pending in self.session.pending_entries], [behind])
        self.assertFalse(self.session.stopping or self.session.failed)

        def compared():
            now = {"clock": venue_clock(), "observed_ns": time.time_ns(), "monotonic_ns": time.monotonic_ns()}
            live_connection.judge(self.session, self.engine.cache, {**copy.deepcopy(self.reader.snapshot_value), **now})
        compared()
        compared()
        self.assertFalse(live_connection.entries_open(self.session))  # they still differ
        self.reader.snapshot_value.update(positions=mirrored)
        with patch.object(live_connection, "COMPARE_SPACING_SECONDS", 0):
            for _ in range(3):
                compared()
        self.assertTrue(live_connection.entries_open(self.session))

    def test_less_after_a_read_that_showed_an_unknown_order_still_ends_the_run(self):
        self.owned_position()
        self.venue_mirrors = False
        self.reader.snapshot_value.update(positions=[{"symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": "0.200"}],
                                          algo_orders=[{"symbol": "BTCUSDT", "algoId": 9}])
        self.entry_read()
        self.session.account_observation.result.result(timeout=2)
        self.session.account_observation = None
        self.reader.snapshot_value.update(algo_orders=[])
        live_observation.start_observation(self.session, "entry")
        self.session.account_observation.result.result(timeout=2)
        self.assert_dispatch_refused("LIVE_CONNECTION_UNVERIFIED")

    def test_what_is_not_the_runs_costs_each_entry_alone_while_the_runs_positions_match(self):
        """#6933; the owner, 2027-01-02: found by the entry's own account read, twice, or by a check before it."""
        for name, held, foreign in (("an order on another contract, with a position", True, {"orders": [{"symbol": "ETHUSDT", "orderId": 5}]}),
                                    ("an order on the run's own, with a position", True, {"algo_orders": [{"symbol": "BTCUSDT", "algoId": 5}]}),
                                    ("a position on another contract, flat", False, {"positions": [{"symbol": "ETHUSDT", "positionSide": "LONG", "positionAmt": "1"}]})):
            with self.subTest(name):
                self.doCleanups()
                self.setUp()
                stop = (self.owned_position(), self.stop())[1] if held else None
                answer = self.reader.snapshot
                self.reader.snapshot = lambda symbols, **more: (read := answer(symbols, **more)) | {key: [*read[key], *rows] for key, rows in foreign.items()}
                entry = self.entry_read()
                self.assertEqual((len(self.read_events("entry_reread")), self.read_events("entry_denied")), (1, []))
                self.session.account_observation.result.result(timeout=2)
                commands.dispatch_entry(self.session)
                self.advance("99.00", "100.00")
                self.source.submit_order(later := self.limit(price="94.00"))
                self.advance("99.00", "100.00")
                self.assertEqual([(row["client_order_id"], row["detail"]) for row in self.read_events("entry_denied")],
                                 [(str(entry.client_order_id), "foreign"), (str(later.client_order_id), "entry_while_foreign")])
                self.assertEqual([self.engine.cache.order(order.client_order_id).status for order in (entry, later)], [OrderStatus.DENIED] * 2)
                self.assertEqual(stop and self.engine.cache.order(stop.client_order_id).status, stop and OrderStatus.ACCEPTED)
                self.assertFalse(self.session.stopping or self.session.failed)
                self.session.connection.unequal = live_connection.UNEQUAL_READS  # the run's own positions differ too: as before
                with self.assertRaises(LiveRefusal):
                    self.source.submit_order(self.limit(price="93.00"))
                self.assertTrue(self.session.stopping and self.session.failed)

    def test_a_loss_of_what_is_not_the_runs_or_an_earlier_difference_does_not_end_the_run(self):
        self.session.brake.budget = Decimal("50")
        self.reader.snapshot_value.update(positions=[{"symbol": "ETHUSDT", "positionSide": "LONG", "positionAmt": "1"}])
        for asset in self.reader.snapshot_value["account"]["assets"]:
            asset.update(walletBalance="100", unrealizedProfit="-5")
        self.session.connection.unequal = live_connection.UNEQUAL_READS  # settled since: the entry's own read shows them equal
        entry = self.entry_read(self.limit(quantity="2.900"))  # 290 USDT: within 3 x 100, past 3 x 95
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.assertEqual([(row["client_order_id"], row["detail"]) for row in self.read_events("entry_denied")],
                         [(str(entry.client_order_id), "foreign")])
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_more_than_the_runs_position_beside_what_is_not_the_runs_still_ends_the_run(self):
        self.owned_position()
        self.venue_mirrors = False
        self.reader.snapshot_value.update(positions=[{"symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": "0.700"}],
                                          orders=[{"symbol": "ETHUSDT", "orderId": 5}])
        self.entry_read()
        self.session.account_observation.result.result(timeout=2)
        self.assert_dispatch_refused("LIVE_CONNECTION_UNVERIFIED")

    def test_only_less_on_every_leg_and_nothing_else_is_denied_alone(self):
        def legs(*rows, **more):
            return {"positions": [{"symbol": "BTCUSDT", "venue": {"LONG": rows[0], "SHORT": rows[1]},
                                   "native": {"LONG": rows[2], "SHORT": rows[3]}}], **more}
        for name, found, less in (
                ("less", legs("0.2", "0", "0.5", "0"), True), ("one leg gone", legs("0", "1", "0.5", "1"), True),
                ("more", legs("0.7", "0", "0.5", "0"), False), ("less and more", legs("0.2", "1", "0.5", "0"), False),
                ("less and an unknown order", legs("0.2", "0", "0.5", "0", unknown_orders={"BTCUSDT": [["5"]]}), False),
                ("less and a stale order", legs("0.2", "0", "0.5", "0", stale_orders={"BTCUSDT": [["5"]]}), False),
                ("only an order", {"stale_orders": {"BTCUSDT": [["5"]]}}, False)):
            with self.subTest(name):
                self.assertIs(commands.holds_less(found), less)

    def test_until_the_first_data_is_complete_an_entry_decided_on_no_bar_is_denied_and_one_on_a_bar_waits(self):
        # Held through the start's first minute, its source would see a flat cache at the next mark price and enter twice.
        self.reader.release.clear()
        self.session.connection.awaiting = True
        self.session.deciding = SimpleNamespace(bar_type="1m", ts_event=1)
        self.source.submit_order(held := self.limit(price="95.00"))
        self.session.deciding = None
        self.source.submit_order(denied := self.limit(price="94.00"))
        self.advance("99.00", "100.00")
        self.assertEqual([pending.order for pending in self.session.pending_entries], [held])
        self.assertEqual(self.engine.cache.order(denied.client_order_id).status, OrderStatus.DENIED)
        self.assertEqual([(row["client_order_id"], row["detail"]) for row in self.read_events("entry_denied")],
                         [(str(denied.client_order_id), "entry_before_first_data")])
        self.assertFalse(self.session.stopping or self.session.failed or self.session.native_order_failure)
        self.session.connection.awaiting = False
        self.source.cancel_order(held.client_order_id)
        self.source.submit_order(last := self.limit(price="95.00"))
        self.assertEqual([pending.order for pending in self.session.pending_entries], [last])

    def test_an_entry_is_not_sent_while_binances_positions_differ_from_the_cache(self):
        """20261114-25: the position was closed at Binance and the cache never heard. A stop the cache does not know is
        still there: the entry reads once more, is refused, and the run takes the STOP path."""
        self.owned_position()
        self.venue_mirrors = False
        self.reader.snapshot_value.update(positions=[], algo_orders=[{"symbol": "BTCUSDT", "algoId": 9}])
        entry = self.entry_read()
        [again] = self.read_events("entry_reread")
        self.assertEqual((again["client_order_id"], again["positions"]), (str(entry.client_order_id), [
            {"symbol": "BTCUSDT", "venue": {"LONG": "0", "SHORT": "0"}, "native": {"LONG": "0.500", "SHORT": "0"}}]))
        self.assertFalse(self.session.stopping)
        self.assertEqual([pending.order for pending in self.session.pending_entries], [entry])  # still waiting
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.assertIsNone(self.engine.cache.order(entry.client_order_id))  # never sent
        [refused] = self.read_events("entry_refused")
        self.assertEqual((refused["client_order_id"], refused["code"]),
                         (str(entry.client_order_id), "LIVE_CONNECTION_UNVERIFIED"))
        self.assertTrue(self.session.failed and self.session.stopping and not self.session.venue_flat)
        self.assertEqual(self.read_events("stopping")[-1]["reason"], "entry_admission_failed")

    def test_a_difference_that_moves_is_read_again_up_to_the_bound_and_one_that_stays_is_not(self):
        """#6599. What Binance holds in each read, on a contract whose position the cache has as 0.500."""
        self.owned_position()
        self.venue_mirrors = False
        cases = (("the bound", ["0.1", "0.2", "0.3", "0.4", "0.6", "0.5"], 4, False),
                 ("the same twice in a row, late", ["0.1", "0.7", "0.7", "0.5"], 2, False),
                 ("agrees in the last read", ["0.1", "0.2", "0.3", "0.4", "0.5"], 4, True))
        for name, reads, again, sent in cases:
            with self.subTest(name), patch.object(live_connection, "refuse_entries") as refuse, \
                    patch.object(commands, "require_entry_size"):
                before = len(self.read_events("entry_reread"))
                entry = self.limit(price="95.00")
                self.source.submit_order(entry)
                for held in reads:
                    self.session.account_observation = SimpleNamespace(
                        purpose="entry", failures=None, deadline=float("inf"), result=Future())
                    self.session.account_observation.result.set_result(dict(self.reader.snapshot_value, clock=venue_clock(), positions=[
                        {"symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": held}]))
                    commands.dispatch_entry(self.session)
                    if refuse.called or not self.session.pending_entries:
                        break
                self.assertEqual(len(self.read_events("entry_reread")) - before, again)
                self.assertEqual((refuse.called, self.session.pending_entries == []), (not sent, sent))
                self.session.pending_entries.clear()
                self.session.account_observation = None

    def test_only_what_a_filling_order_leaves_behind_is_read_again(self):
        def leg(venue, native):
            return {"positions": [{"symbol": "BTCUSDT", "venue": {"LONG": venue, "SHORT": "0"}, "native": {"LONG": native, "SHORT": "0"}}]}
        stale, unknown = ({kind: {"BTCUSDT": [ids]}} for kind, ids in (("stale_orders", ["9"]), ("unknown_orders", ["5"])))
        for name, before, now, lasts in (
                ("first read", {}, unknown, False), ("moved", leg("1", "2"), leg("2", "3"), False),
                ("stayed", leg("1", "2"), leg("1", "2") | stale, True), ("the same order", stale, stale, True),
                ("the same order, triggered", stale, {"stale_orders": {"BTCUSDT": [["77", "9"]]}}, True),
                ("another order", stale, {"stale_orders": {"BTCUSDT": [["10"]]}}, False),
                ("an unknown order", leg("1", "2"), unknown, True),
                ("an unknown order, then another difference", unknown, leg("1", "2"), True),
                ("what is not the run's, first read", {}, {"foreign": {"ETHUSDT": ["order"]}}, False),
                ("then it alone", leg("1", "2"), {"foreign": {"ETHUSDT": ["order"]}}, True),
                ("it went, while an order fills", {"foreign": {"ETHUSDT": ["order"]}}, leg("1", "2"), False),
                ("two unknown orders", {"unknown_orders": {"BTCUSDT": [["4"]]}}, unknown, True)):
            with self.subTest(name):
                self.assertIs(commands.lasting(before, now), lasts)

    def test_an_entry_is_not_sent_while_binance_still_works_an_order_the_cache_holds_canceled(self):
        """20261114-29: rc7 judged the stop's cancel done on its own while Binance still works the stop, which would act
        on the entry's position: the entry reads once more, is refused, and the run takes the STOP path."""
        self.owned_position()
        stop = self.stop()
        self.source.cancel_order(stop.client_order_id)
        self.advance("99.00", "100.00")
        stop = self.engine.cache.order(stop.client_order_id)
        self.assertEqual(stop.status, OrderStatus.CANCELED)
        self.reader.snapshot_value.update(algo_orders=[{"symbol": "BTCUSDT", "algoId": str(stop.venue_order_id)}])
        entry = self.entry_read()
        self.assertEqual(len(self.read_events("entry_reread")), 1)
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.assertIsNone(self.engine.cache.order(entry.client_order_id))  # never sent
        [refused] = self.read_events("entry_refused")
        self.assertEqual(refused["code"], "LIVE_CONNECTION_UNVERIFIED")
        self.assertTrue(self.session.failed and self.session.stopping and not self.session.venue_flat)

    def test_an_entry_on_a_cache_position_binance_no_longer_holds_ends_the_run_venue_flat(self):
        """Binance holds nothing at all: there is nothing to close, so nothing is sent and the run ends."""
        position = self.owned_position()
        self.venue_mirrors = False
        self.reader.snapshot_value.update(positions=[])
        entry = self.entry_read()
        self.assertEqual(len(self.read_events("entry_reread")), 1)
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.assertIsNone(self.engine.cache.order(entry.client_order_id))
        self.assertTrue(self.session.venue_flat and self.session.stopping and not self.session.failed)
        [ended] = self.read_events("venue_flat")
        self.assertTrue((self.root / ended["observation"]).exists())
        self.assertEqual(self.read_events("stopping")[-1]["reason"], "venue_flat")
        live_lifecycle.Observer.observe(SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0.0,
                                                        query_account=lambda _: None))
        self.session.node.handle.return_value.stop.assert_called_once()  # the STOP path closes nothing
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [position])
        self.assertEqual(self.session.exits, {})
        self.assertEqual(self.read_events("entry_refused")[-1]["code"], "LIVE_ENTRY_STOPPED")  # the waiting entry

    def test_an_entry_whose_second_read_agrees_with_the_cache_is_sent(self):
        """A fill between the read and its judgment disagrees for a moment; the second read agrees."""
        self.owned_position()
        self.venue_mirrors = False
        self.reader.snapshot_value.update(positions=[])  # the read began before the fill reached Binance's answer
        entry = self.entry_read(self.limit())
        self.reader.snapshot_value.update(positions=self.venue_positions())
        self.session.account_observation.result.result(timeout=2)
        self.assertEqual(len(self.read_events("entry_reread")), 1)
        # The first read's answer may already be in; a read begun after the venue showed the fill is what counts.
        self.session.account_observation = None
        live_observation.start_observation(self.session, "entry")
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertFalse(self.session.stopping or self.session.failed or self.session.venue_flat)

    def test_a_denied_entry_is_no_failure_in_a_later_start_whose_cache_still_holds_it(self):
        self.owned_position()
        self.bars_missing()
        entry = self.limit(price="95.00")
        self.source.submit_order(entry)
        self.advance()
        self.session.denied.clear()  # the next start: the reloaded native cache holds the DENIED order
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertFalse(self.session.failed)
        (self.root / "events.jsonl").write_text("")  # negative control: without the journal it is a failure
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertTrue(self.session.failed)

    def test_an_entry_the_entry_checks_refuse_is_refused_not_denied_after_a_missing_bar(self):
        self.owned_position()
        self.bars_missing()
        market = self.source.order_factory.market(self.iid, OrderSide.BUY, Quantity.from_str("100.000"))
        self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.submit_order(market))
        self.assertTrue(self.session.failed and self.session.stopping)
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_a_refused_gtd_stop_market_entry_is_journaled_with_its_own_code(self):
        # Only LimitOrder has expire_time_ns; recording this refusal once raised AttributeError over the ORDER_RULE one.
        entry = self.source.order_factory.stop_market(
            self.iid, OrderSide.BUY, Quantity.from_str("0.500"), Price.from_str("120.00"),
            time_in_force=TimeInForce.GTD, expire_time=(time.time_ns() // 10**9 + 700) * 10**9)
        self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.submit_order(entry))
        [refused] = self.read_events("entry_refused")
        self.assertEqual((refused["code"], refused["type"], refused["expire_time_ns"]),
                         ("ORDER_RULE", "STOP_MARKET", entry.expire_time))
        self.assertTrue(self.session.failed and self.session.stopping)

    def test_resubmitting_an_order_the_cache_holds_is_refused_not_denied_after_a_missing_bar(self):
        opening = self.engine.cache.orders(strategy_id=self.source.strategy_id)
        self.owned_position()
        self.bars_missing()
        [filled] = [order for order in self.engine.cache.orders(strategy_id=self.source.strategy_id)
                    if order not in opening and order.status == OrderStatus.FILLED]
        with self.assertRaises(LiveRefusal):
            self.source.submit_order(filled)
        self.assertTrue(self.session.failed and self.session.stopping)
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_a_denial_the_gate_did_not_make_still_ends_the_run(self):
        # Negative control: an OrderDenied the gate did not make is a native failure, as before.
        self.owned_position()
        entry = self.limit(price="95.00")
        self.session.entry_gate.deny_order(entry, "not the entry gate")
        self.advance()
        self.assertTrue(self.session.native_order_failure and self.session.failed and self.session.stopping)

    def replaced_stop(self, canceling=True):
        """A position of 0.500 whose stop holds 0.300 and, with `canceling`, is being canceled; and its next stop."""
        position = self.owned_position()
        small = self.stop("0.300")
        if canceling:
            Strategy.cancel_order(self.source, small.client_order_id)  # its answer comes with the next advance
            self.assertEqual(self.engine.cache.order(small.client_order_id).status, OrderStatus.PENDING_CANCEL)
        return position, lambda quantity="0.500": self.source.order_factory.stop_market(
            self.iid, OrderSide.SELL, Quantity.from_str(quantity), Price.from_str("90.00"), reduce_only=True)

    def test_a_stop_sent_while_the_one_it_replaces_is_being_canceled_is_denied_alone(self):
        position, make = self.replaced_stop()
        early = [make(), make()]
        for order in early:
            self.source.submit_order(order, position_id=position.id)
            self.assertEqual(self.engine.cache.order(order.client_order_id).status, OrderStatus.DENIED)
        self.advance("99.00", "100.00")
        self.assertEqual([(row["client_order_id"], row["quantity"], row["canceling"]) for row in self.read_events("stop_denied")],
                         [(str(order.client_order_id), "0.500", "0.300") for order in early])
        self.source.submit_order(whole := make(), position_id=position.id)
        self.advance("99.00", "100.00")
        self.assertEqual(self.engine.cache.order(whole.client_order_id).status, OrderStatus.ACCEPTED)
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.session.denied.clear()  # a later start, whose cache still holds them
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_the_position_a_denied_stop_leaves_short_ends_the_run_in_time(self):
        position, make = self.replaced_stop()
        self.source.submit_order(make(), position_id=position.id)
        self.check(0)
        self.check(live_session.PROTECTION_NS / 1e9)
        self.assertFalse(self.session.stopping)
        self.check(live_session.PROTECTION_NS / 1e9 + 1)
        self.assertEqual([row["reason"] for row in self.read_events("stopping")], ["protection_missing"])

    def test_a_stop_over_its_position_with_no_cancel_under_way_is_refused_as_before(self):
        position, make = self.replaced_stop(canceling=False)
        self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.submit_order(make(), position_id=position.id))
        self.assertEqual(self.read_events("stop_denied"), [])

    def test_a_stop_over_its_position_without_the_canceled_one_is_refused_as_before(self):
        position = self.owned_position()
        small, _ = self.stop("0.300"), self.stop("0.100")
        Strategy.cancel_order(self.source, small.client_order_id)
        for quantity, denied in (("0.500", 0), ("0.400", 1)):  # 0.100 stays
            order = self.source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str(quantity),
                                                          Price.from_str("90.00"), reduce_only=True)
            if denied:
                self.source.submit_order(order, position_id=position.id)
            else:
                self.assertEqual(refused(lambda: self.source.submit_order(order, position_id=position.id), error=Refusal).code, "ORDER_RULE")
            self.assertEqual(len(self.read_events("stop_denied")), denied)

    def kept_cancel(self):
        """A position of 0.500 and its stop of 0.300, whose cancel the source asked for before Binance answered the stop."""
        position = self.owned_position()
        small = self.source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str("0.300"), Price.from_str("90.00"), reduce_only=True)
        self.source.submit_order(small, position_id=position.id)
        for _ in range(2):
            self.source.cancel_order(small.client_order_id)
            self.assertIn(self.status(small), live_stops.UNANSWERED)  # not PENDING_CANCEL: nothing was sent
        self.assertEqual([row["client_order_id"] for row in self.read_events("stop_cancel_held")], [str(small.client_order_id)])
        return position, small

    def status(self, order):
        return self.engine.cache.order(order.client_order_id).status

    def test_a_cancel_waits_until_binance_has_answered_its_stop(self):
        _, small = self.kept_cancel()
        self.advance("99.00", "100.00")
        self.advance("99.00", "100.00")
        self.assertEqual((self.status(small), self.session.early_cancels), (OrderStatus.CANCELED, set()))
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_the_sources_own_exit_does_not_wait_for_the_kept_cancel(self):
        position, small = self.kept_cancel()
        self.source.submit_order(close := self.reduction("0.500"), position_id=position.id)
        self.advance("99.00", "100.00")
        self.assertEqual(self.status(close), OrderStatus.FILLED)
        self.assertTrue(self.engine.cache.position(position.id).is_closed)
        self.advance("99.00", "100.00")
        self.assertEqual((self.status(small), self.session.early_cancels), (OrderStatus.CANCELED, set()))
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_a_stop_that_ends_while_its_cancel_is_kept_has_none_sent(self):
        for ended in (OrderStatus.FILLED, OrderStatus.REJECTED):
            source, cid = Mock(), ClientOrderId("O-1")
            with self.subTest(ended=ended), patch.object(live_stops, "native_cache") as cache:
                cache.return_value.order.return_value = SimpleNamespace(status=ended, is_open=False)
                self.session.early_cancels.add(cid)
                live_stops.answered_stop(self.session, source, SimpleNamespace(client_order_id=cid))
                source.cancel_order.assert_not_called()
                self.assertEqual(self.session.early_cancels, set())

    def test_every_form_of_a_cancel_waits_and_none_holds_back_another_order(self):
        position = self.owned_position()
        working = self.stop("0.100")
        make = lambda: self.source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str("0.100"), Price.from_str("90.00"), reduce_only=True)
        forms = (lambda cid: self.source.cancel_order(cid, ClientId("BINANCE")), lambda cid: self.source.cancel_orders([cid]),
                 lambda cid: self.source.cancel_all_orders(self.iid, OrderSide.SELL))
        for number, form in enumerate(forms):
            with self.subTest(form=number):
                self.source.submit_order(late := make(), position_id=position.id)
                form(late.client_order_id)
                self.assertIn(self.status(late), live_stops.UNANSWERED)
                self.assertEqual(self.status(working), OrderStatus.ACCEPTED if number < 2 else OrderStatus.PENDING_CANCEL)
                self.advance("99.00", "100.00")
                self.advance("99.00", "100.00")
                self.assertEqual(self.status(late), OrderStatus.CANCELED)
        self.assertEqual((self.status(working), len(self.read_events("stop_cancel_held"))), (OrderStatus.CANCELED, 3))

    def test_a_market_exit_takes_a_kept_cancel_over(self):
        position, small = self.kept_cancel()
        self.source.market_exit()
        for _ in range(4):
            self.advance("99.00", "100.00")
        self.assertEqual(self.session.early_cancels, set())
        self.assertTrue(self.engine.cache.position(position.id).is_closed and self.engine.cache.order(small.client_order_id).is_closed)

    def test_a_stop_sent_after_a_cancel_that_still_waits_is_denied_alone(self):
        position, small = self.kept_cancel()
        make = lambda: self.source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str("0.500"), Price.from_str("90.00"), reduce_only=True)
        self.source.submit_order(early := make(), position_id=position.id)
        self.assertEqual((self.status(early), self.read_events("stop_denied")[0]["canceling"]), (OrderStatus.DENIED, "0.300"))
        self.advance("99.00", "100.00")
        self.advance("99.00", "100.00")
        self.source.submit_order(whole := make(), position_id=position.id)
        self.advance("99.00", "100.00")
        self.assertEqual((self.status(small), self.status(whole)), (OrderStatus.CANCELED, OrderStatus.ACCEPTED))

    def test_an_early_stop_is_denied_alone_while_the_run_stops_too(self):
        position, make = self.replaced_stop()
        for stop in ({}, {"interrupting": True}):
            with self.subTest(**stop), patch.multiple(self.session, stopping=True, **stop):
                self.source.submit_order(order := make(), position_id=position.id)
                self.assertEqual(self.status(order), OrderStatus.DENIED)
        self.assertFalse(self.session.failed or live.strategy_runtime.FAILURES)

    def test_any_other_wrong_stop_is_refused_as_before_while_the_run_stops(self):
        position, _ = self.replaced_stop()
        self.session.stopping = True
        wrong = self.source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str("0.500"), Price.from_str("90.00"),
                                                      reduce_only=True, trigger_type=TriggerType.MARK_PRICE)
        self.assertEqual(refused(lambda: self.source.submit_order(wrong, position_id=position.id), error=Refusal).code, "ORDER_RULE")
        self.advance("99.00", "100.00")  # the cancel is answered
        self.stop("0.300")
        over = self.source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str("0.500"), Price.from_str("90.00"), reduce_only=True)
        self.assertEqual(refused(lambda: self.source.submit_order(over, position_id=position.id), error=Refusal).code, "ORDER_RULE")
        self.assertEqual(self.read_events("stop_denied"), [])

    def test_the_closes_of_a_run_that_stops_do_not_wait_for_a_kept_cancel(self):
        position, small = self.kept_cancel()
        self.session.begin_stop("requested")
        self.source.close_position(position, reduce_only=True)  # as engine.live_lifecycle closes
        self.advance("99.00", "100.00")
        self.assertTrue(self.engine.cache.position(position.id).is_closed)
        Strategy.cancel_order(self.source, small.client_order_id)  # as the stop cancels what is left
        for _ in range(4):
            self.advance("99.00", "100.00")
        self.assertTrue(self.engine.cache.position(position.id).is_closed and self.engine.cache.order(small.client_order_id).is_closed)
        self.assertFalse(self.session.failed)

    def test_an_early_stop_with_any_other_breach_ends_the_run(self):
        position, _ = self.replaced_stop()
        def stop(side=OrderSide.SELL, **more):
            return self.source.order_factory.stop_market(self.iid, side, Quantity.from_str("0.500"), Price.from_str("90.00"), reduce_only=True, **more)
        for name, order, caps in (("trigger", stop(trigger_type=TriggerType.MARK_PRICE), {}), ("side", stop(OrderSide.BUY), {}),
                                  ("cap", stop(), {str(self.iid): Decimal("0.400")})):
            with self.subTest(breach=name), patch.dict(order_rules.MARKET_CAPS, caps):
                self.assertEqual(refused(lambda: self.source.submit_order(order, position_id=position.id), error=Refusal).code, "ORDER_RULE")
        self.assertEqual(self.read_events("stop_denied"), [])

    def test_a_stop_never_answered_with_its_cancel_kept_ends_the_run_in_time(self):
        self.kept_cancel()
        self.check(0)
        self.check(live_session.PROTECTION_NS / 1e9)
        self.assertFalse(self.session.stopping)
        self.check(live_session.PROTECTION_NS / 1e9 + 1)
        self.assertEqual([row["reason"] for row in self.read_events("stopping")], ["protection_missing"])

    def test_a_run_that_stops_sends_no_kept_cancel_of_its_own(self):
        _, small = self.kept_cancel()
        self.session.stopping = True
        self.advance("99.00", "100.00")
        self.assertEqual(self.status(small), OrderStatus.ACCEPTED)  # its protection until the run is flat
        self.assertEqual(self.session.early_cancels, set())

    def test_only_an_unanswered_stop_of_a_trading_run_keeps_its_cancel(self):
        self.owned_position()
        taken = self.stop("0.300")
        entry = self.limit(price="95.00")
        cancel = lambda order: live_stops.early_cancel(self.session, self.source, order.client_order_id)
        self.assertFalse(cancel(taken))
        self.assertFalse(cancel(entry))  # unknown to the cache
        position = self.engine.cache.positions_open()[0]
        late = self.source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str("0.200"), Price.from_str("90.00"), reduce_only=True)
        self.source.submit_order(late, position_id=position.id)
        self.session.stopping = True
        self.assertFalse(cancel(late))
        self.session.stopping = False
        self.assertTrue(cancel(late))

    def test_a_stop_sent_from_within_the_denial_is_refused(self):
        position, make = self.replaced_stop()
        self.session.denying = True
        self.assertEqual(refused(lambda: self.source.submit_order(make(), position_id=position.id), error=Refusal).code, "ORDER_RULE")
        self.session.denying = False

    def refused_close(self, order=None):
        """The source's own close (`order`, else at market) of a position that is closed by then, which Nautilus denies; and what
        judges it, given the rows of a read that began `after` ns after the refusal."""
        position = self.owned_position()
        for close in (self.reduction("0.500"), order or self.reduction("0.500")):
            Strategy.submit_order(self.source, close, position_id=position.id)  # checked before the fill came
            self.advance("99.00", "100.00")
        self.assertTrue(self.engine.cache.position(position.id).is_closed)
        self.assertEqual(self.engine.cache.order(close.client_order_id).status, OrderStatus.DENIED)

        def judge(rows, after=1):
            live_refused.settle_refused(self.session, self.engine.cache, {
                "positions": rows, "monotonic_ns": self.session.refused_closes[str(close.client_order_id)].refused_ns + after})
        return close, judge

    def test_a_close_with_nothing_left_to_close_is_no_failure_once_binance_is_read_flat(self):
        close, judge = self.refused_close()
        self.session.pending_entries.append(Mock())
        commands.dispatch_entry(self.session)  # an entry waits for the verdict
        self.assertIsNone(self.session.account_observation)
        self.session.pending_entries.clear()
        judge([], after=-1)  # a read under way at the refusal says nothing of it
        judge([{"symbol": "BTCUSDT", "positionSide": "?", "positionAmt": "1"}])  # nor one that cannot be judged
        self.assertEqual((self.read_events("close_unneeded"), self.session.stopping), ([], False))
        judge([{"symbol": "BTCUSDT", "positionSide": "SHORT", "positionAmt": "-1"}, {"symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": "0"}])
        self.assertEqual([row["client_order_id"] for row in self.read_events("close_unneeded")], [str(close.client_order_id)])
        self.session.interrupt_requested.set()
        self.session.observe_stop_intent()
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertEqual((self.session.interrupting, self.session.failed), (True, False), self.read_events("source_findings"))

    def test_a_refused_close_is_given_its_time_again_once_a_late_native_cache_answers(self):
        self.refused_close()
        began = time.monotonic_ns()

        def settle(seconds, late):
            self.session.persistence_late = late
            with patch.object(live_refused.time, "monotonic_ns", return_value=began + seconds * 10**9):
                live_refused.settle_refused(self.session, self.engine.cache)
        for seconds, late in ((1, False), (2, True), (28, True), (29, False), (42, False)):
            settle(seconds, late)
            self.assertFalse(self.session.stopping, seconds)
        settle(44, False)  # no read in the 15 seconds since the answer
        self.assertTrue(self.session.native_order_failure and self.session.stopping)

    def test_a_refused_close_not_found_flat_ends_the_run(self):
        """Negative controls: Binance still holds some, no read in time, an interruption or a stop before the verdict."""
        for case in ("held", "no read", "interrupted", "stopped"):
            with self.subTest(case):
                if case != "held":
                    self.doCleanups()
                    self.setUp()
                _, judge = self.refused_close()
                self.assertFalse(self.session.stopping)
                if case == "held":
                    judge([{"symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": "0.001"}])
                elif case == "no read":
                    with patch.object(live_refused, "REFUSED_NS", 0):
                        live_refused.settle_refused(self.session, self.engine.cache)
                elif case == "interrupted":
                    self.session.interrupt_requested.set()
                    self.session.observe_stop_intent()
                else:
                    self.session.begin_stop("requested")
                self.assertEqual((self.read_events("stopping")[0]["reason"], self.session.interrupting),
                                 ("requested" if case == "stopped" else "native_order_failure", False))
                live_lifecycle.source_outcome(self.session, self.engine.cache)
                self.assertTrue(self.session.failed)

    def test_a_close_the_stops_own_left_nothing_for_does_not_fail_a_run_that_ends(self):
        for case, failed in (("close", False), ("stop order", True), ("rewarming", True), ("interrupted", True)):
            with self.subTest(case):
                if failed:
                    self.doCleanups()
                    self.setUp()
                position = self.owned_position()
                last = self.reduction("0.500") if case != "stop order" else self.source.order_factory.stop_market(
                    self.iid, OrderSide.SELL, Quantity.from_str("0.500"), Price.from_str("90.00"), reduce_only=True)
                if case == "interrupted":
                    self.session.interrupt_requested.set()
                    self.session.observe_stop_intent()
                else:
                    self.session.begin_stop("requested")
                    self.session.rewarming = case == "rewarming"
                for order in (self.reduction("0.500"), last):
                    Strategy.submit_order(self.source, order, position_id=position.id)
                    self.advance("99.00", "100.00")
                self.assertEqual(self.engine.cache.order(last.client_order_id).status, OrderStatus.DENIED)
                live_lifecycle.source_outcome(self.session, self.engine.cache)
                self.assertEqual((self.session.failed, self.session.native_order_failure), (failed, failed), self.read_events("source_findings"))
                self.assertEqual(len(self.read_events("close_refused")), not failed)

    def test_a_refused_stop_of_a_closed_position_ends_the_run_at_once(self):
        self.refused_close(self.source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str("0.500"),
                                                                 Price.from_str("90.00"), reduce_only=True))
        self.assertTrue(self.session.native_order_failure and self.session.stopping)

    def test_a_missing_bar_with_another_lasting_reason_or_while_flat_still_refuses_and_ends_the_run(self):
        # Negative controls: only a missing bar alone, with a position held, denies and goes on.
        self.bars_missing()
        entry = self.limit(price="95.00")
        self.assert_refused_unchanged("LIVE_CONNECTION_UNVERIFIED", lambda: self.source.submit_order(entry))
        self.assertTrue(self.session.failed and self.session.stopping)
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_a_missing_bar_and_unknown_orders_refuse_an_entry_with_a_position_held(self):
        self.owned_position()
        self.bars_missing()
        self.session.connection.closed["unknown_orders"] = 0.0
        entry = self.limit(price="95.00")
        self.assert_refused_unchanged("LIVE_CONNECTION_UNVERIFIED", lambda: self.source.submit_order(entry))
        self.assertTrue(self.session.failed and self.session.stopping)

    def test_an_entry_staged_when_a_bar_goes_missing_is_denied_natively_and_the_run_goes_on(self):
        entry, observation = self.submit_pending(self.limit(price="95.00"))
        self.bars_missing()
        self.assertIsNone(self.session.account_observation)  # its account check is dropped
        self.finish_read(observation)
        commands.dispatch_entry(self.session)  # a late read sends nothing
        self.assertEqual(self.session.pending_entries, [])
        self.advance()
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.DENIED)
        self.assertFalse(self.session.stopping or self.session.failed or self.session.native_order_failure)
        self.assertEqual([row["client_order_id"] for row in self.read_events("entry_denied")], [str(entry.client_order_id)])
        self.assertEqual(self.read_events("entry_refused"), [])
        # Flat, nothing open and nothing staged: the run may warm up again (engine.live_connection.rewarm_pending).
        self.assertTrue(live_connection.rewarm_pending(self.session, self.engine.cache))

    def test_an_entry_staged_when_entries_close_for_good_still_ends_the_run(self):
        # Negative control: unknown orders at Binance refuse the staged entry and end the run, as before.
        entry, observation = self.submit_pending(self.limit(price="95.00"))
        live_connection.close_entries(self.session, "unknown_orders")
        self.assertTrue(self.session.failed and self.session.stopping)
        self.assertEqual(self.session.pending_entries, [])
        self.assertEqual(self.read_events("entry_denied"), [])
        self.assertIsNone(self.engine.cache.order(entry.client_order_id))

    # The user's decisions of 2026-11-13 ("按建议"): a clock over the limit at an entry, and a contract not TRADING.

    def skewed(self, *clocks):
        readings = iter(clocks)
        self.reader.clock = lambda: next(readings)

    def contract(self, status):
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["symbols"]["BTCUSDT"]["instrument"]["status"] = status
        return snapshot

    def ahead(self):
        now = time.time_ns()
        return [{"sent_ns": now, "server_ms": now // 1_000_000 - 10_000, "received_ns": now}]  # 10 s ahead

    def test_an_entry_over_the_clock_limit_is_denied_natively_and_the_next_one_gets_its_own_read(self):
        self.skewed(self.ahead(), venue_clock())
        first, observation = self.submit_pending(self.limit(price="95.00"))
        second = self.limit(price="96.00")
        self.source.submit_order(second)
        self.finish_read(observation)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(first.client_order_id).status, OrderStatus.DENIED)
        self.assertFalse(self.session.stopping or self.session.failed or self.session.native_order_failure)
        [row] = self.read_events("entry_denied")
        self.assertEqual((row["client_order_id"], row["detail"], row["reasons"]),
                         (str(first.client_order_id), "entry_clock_skew", []))
        self.assertTrue(live_connection.entries_open(self.session))  # nothing closes: only that entry is denied
        self.assertEqual([pending.order for pending in self.session.pending_entries], [second])
        self.session.account_observation.result.result(timeout=2)  # its own read, with a good clock
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(second.client_order_id).status, OrderStatus.ACCEPTED)
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertFalse(self.session.failed)

    def unread(self, code):
        """An entry whose own account read fails with `code`; the reads after it answer again."""
        self.reader.failure = LiveRefusal(code, "Binance GET /fapi/v1/time returned HTTP 503")
        self.reader.release.set()
        entry = self.limit(price="95.00")
        self.source.submit_order(entry)
        refused(self.session.account_observation.result.result, 2, error=LiveRefusal)
        self.reader.failure = None
        return entry

    def test_an_entry_whose_account_read_fails_is_denied_natively_and_the_next_one_gets_its_own_read(self):
        """#6652; the owner, 2026-12-28."""
        position = self.owned_position()
        stop = self.stop()
        first, second = self.unread("LIVE_ACCOUNT_UNAVAILABLE"), self.limit(price="96.00")
        self.source.submit_order(second)
        commands.dispatch_entry(self.session)
        self.assertEqual([pending.order for pending in self.session.pending_entries], [second])
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.advance("99.00", "100.00")
        self.assertEqual([self.engine.cache.order(order.client_order_id).status for order in (first, second, stop)],
                         [OrderStatus.DENIED, OrderStatus.ACCEPTED, OrderStatus.ACCEPTED])
        self.assertTrue(self.engine.cache.position(position.id).is_open)
        [row] = self.read_events("entry_denied")
        self.assertEqual((row["client_order_id"], row["detail"]), (str(first.client_order_id), "entry_account_unavailable"))
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertFalse(self.session.stopping or self.session.failed or self.session.native_order_failure)

    def test_a_held_entry_whose_limit_passes_during_its_read_is_denied_natively_and_the_next_one_is_sent(self):
        """#6605; the owner, 2026-12-30."""
        first, observation = self.submit_pending(self.limit(price="95.00"))
        second = self.limit(price="96.00")
        self.source.submit_order(second)
        self.session.pending_entries[0].deadline_ns = time.time_ns() - 1
        self.finish_read(observation)
        commands.dispatch_entry(self.session)
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.advance("99.00", "100.00")
        self.assertEqual([self.engine.cache.order(order.client_order_id).status for order in (first, second)],
                         [OrderStatus.DENIED, OrderStatus.ACCEPTED])
        self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], ["entry_hold_expired"])
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_a_gtd_entry_that_lapses_in_the_queue_is_denied_alone_during_its_read_and_behind_another(self):
        """#6750; never held. Without a native gate to deny it, it still ends the run."""
        expiry = -(-(self.ts + 606 * 10**9) // 10**9) * 10**9
        gtd = {"time_in_force": TimeInForce.GTD, "expire_time": expiry}
        first, observation = self.submit_pending(self.limit(price="95.00", **gtd))
        at = SimpleNamespace(time_ns=lambda: expiry - 600 * 10**9, monotonic=time.monotonic)  # Binance's own minimum
        behind, last = self.limit(price="94.00", **gtd), self.limit(price="96.00")
        self.source.submit_order(behind)
        self.source.submit_order(last)
        self.finish_read(observation)
        with patch.object(live_observation, "time", at):
            commands.dispatch_entry(self.session)  # its read has ended
            live_connection.tick(self.session, SimpleNamespace(cache=self.engine.cache), time.monotonic())  # no read for this one
        self.assertEqual(([row["detail"] for row in self.read_events("entry_denied")], self.read_events("entry_held")),
                         (["entry_hold_expired"] * 2, []))
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.advance("99.00", "100.00")
        self.assertEqual([self.engine.cache.order(order.client_order_id).status for order in (first, behind, last)],
                         [OrderStatus.DENIED, OrderStatus.DENIED, OrderStatus.ACCEPTED])
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertFalse(self.session.stopping or self.session.failed)
        self.session.entry_gate = None
        lapsed = self.limit(price="93.00", **gtd)
        self.source.submit_order(lapsed)
        with patch.object(live_observation, "time", at):
            live_connection.tick(self.session, SimpleNamespace(cache=self.engine.cache), time.monotonic())
        self.assertTrue(self.session.stopping and self.session.failed)

    def test_a_gtd_entry_is_sent_only_when_it_reaches_binance_in_time_by_binances_clock(self):
        for behind_ms, sent in ((0, True), (2000, False)):  # within the limit (require_clock) both times
            with self.subTest(behind_ms=behind_ms):
                self.doCleanups()
                self.setUp()
                expiry = -(-(self.ts + 606 * 10**9) // 10**9) * 10**9
                at = expiry - 602 * 10**9  # by this clock 602 seconds are left
                server_ms = at // 1_000_000 + behind_ms
                self.reader.clock = lambda ms=server_ms, now=at: [{"sent_ns": now, "server_ms": ms, "received_ns": now}]
                entry, observation = self.submit_pending(self.limit(price="95.00", time_in_force=TimeInForce.GTD, expire_time=expiry))
                self.finish_read(observation)
                with patch.object(live_observation, "time", SimpleNamespace(time_ns=lambda now=at: now, monotonic=time.monotonic)):
                    commands.dispatch_entry(self.session)
                self.advance("99.00", "100.00")
                self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.ACCEPTED if sent else OrderStatus.DENIED)
                self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], [] if sent else ["entry_hold_expired"])
                self.assertFalse(self.session.stopping or self.session.failed)

    def test_an_entry_decided_in_a_ban_is_denied_even_when_the_ban_ends_before_its_dispatch(self):
        """Neither its read nor the native balance's refresh goes out, so it is not checked against an older balance."""
        with patch.dict(binance_ban._ends, clear=True), patch.object(Strategy, "query_account") as refresh:
            binance_ban.record(VENUES["live"]["rest"], 418, "30")
            entry = self.limit(price="95.00")
            self.source.submit_order(entry)
            binance_ban._ends.clear()
            commands.dispatch_entry(self.session)
            self.advance()
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.DENIED)
        self.assertEqual((self.reader.calls, refresh.call_count), ([], 0))
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_an_entry_in_a_bans_last_seconds_reads_and_refreshes_the_native_balance_once_it_is_over(self):
        with patch.dict(binance_ban._ends, clear=True), patch.object(Strategy, "query_account") as refresh:
            binance_ban.record(VENUES["live"]["rest"], 418, "5")
            entry = self.limit(price="95.00")
            self.source.submit_order(entry)
            commands.dispatch_entry(self.session)  # a tick inside the ban
            self.assertEqual((self.reader.calls, refresh.call_count, len(self.session.pending_entries)), ([], 0, 1))
            self.assertIsNone(self.session.account_observation)
            binance_ban._ends.clear()
            commands.dispatch_entry(self.session)
            self.assertEqual(refresh.call_count, 1)
            self.finish_read(self.session.account_observation)
            commands.dispatch_entry(self.session)
            self.advance()
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertEqual((len(self.reader.calls), refresh.call_count), (1, 1))
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_an_entry_waits_unread_while_the_ips_minute_is_for_closes_unless_it_cannot_wait(self):
        """No read has begun, so nothing goes stale and a stop reads at once (#6758). A GTD entry that would expire goes as before."""
        for fits in (True, False):
            with self.subTest(fits=fits), patch.object(live_observation, "can_wait", return_value=fits) as asked:
                self.doCleanups()
                self.setUp()
                self.reader.wait = 40.0
                self.source.submit_order(self.limit(price="95.00"))
                self.session.connection.unsent_since = 1.0
                commands.dispatch_entry(self.session)
                self.assertEqual((self.session.account_observation is None, len(self.session.pending_entries)), (fits, 1))
                self.assertEqual(asked.call_args.args[1:], (45, 1))
                self.assertEqual(self.session.connection.unsent_since is None, fits)  # no late answer of the native cache
                self.reader.wait = 0.0  # Binance's next minute
                commands.dispatch_entry(self.session)
                self.finish_read(self.session.account_observation)
                self.assertFalse(self.session.stopping or self.session.failed)
        self.reader.wait, self.session.account_observation = 40.0, None
        for purpose in ("stop", "connected"):
            live_observation.start_observation(self.session, purpose)
            self.assertEqual(self.session.account_observation.purpose, purpose)
            self.session.account_observation = None

    def test_an_entry_whose_read_succeeds_after_a_failed_attempt_refreshes_the_native_balance_once_more(self):
        """Nautilus's own refresh probably met the same failure. An entry with no second to spare is sent as it is."""
        now, gtd = time.time_ns(), TimeInForce.GTD
        with patch.object(time, "time_ns", return_value=now):
            for tif, expires, held, seconds, fits in ((gtd, 604, None, 0, True), (gtd, 603, None, 0, False),
                                                      (gtd, 605, None, 4, False), (TimeInForce.GTC, 0, None, 5, True),
                                                      (TimeInForce.GTC, 0, 3, 0, True), (TimeInForce.GTC, 0, 1, 0, False)):
                with self.subTest(tif=tif, expires=expires, held=held, seconds=seconds):
                    pending = SimpleNamespace(bar=None,
                        order=SimpleNamespace(time_in_force=tif, expire_time_ns=now + expires * 10**9),
                        deadline_ns=None if held is None else now + held * 10**9)
                    self.assertEqual(live_observation.can_wait(SimpleNamespace(group=[], pending_entries=[pending]), seconds), fits)
            first, last = (SimpleNamespace(bar=None, order=SimpleNamespace(time_in_force=tif, expire_time_ns=now + 614 * 10**9), deadline_ns=None)
                           for tif in (TimeInForce.GTC, gtd))
            for queue, entries, fits in (([first, last], 1, True), ([first, last], 2, True), ([first, first, last], 3, False)):
                self.assertEqual(live_observation.can_wait(SimpleNamespace(group=[], pending_entries=queue), 0, entries), fits)
            for closes, fits in (((1,) * 4, True), ((1,) * 5, False), ((None,) * 4, False), ((1, 1, 2, 2), False)):  # 20 seconds to spare
                waiting = [SimpleNamespace(bar=close and SimpleNamespace(ts_event=close), deadline_ns=now + 20 * 10**9,
                                           order=SimpleNamespace(time_in_force=TimeInForce.GTC)) for close in closes]
                self.assertEqual(live_observation.can_wait(SimpleNamespace(group=[], pending_entries=waiting), 5, 101), fits)
        for wait, begun, refreshes in ((True, 0, 2), (False, 0, 1), (True, -29, 1)):  # begun 29 seconds ago
            with self.subTest(wait=wait, begun=begun), patch.object(Strategy, "query_account") as refresh, \
                    patch.object(live_observation, "can_wait", return_value=wait):
                self.doCleanups()
                self.setUp()
                entry, observation = self.submit_pending(self.limit(price="95.00"))
                self.reader.failures += 1  # met by this read, which then succeeds
                self.finish_read(observation)
                observation.begun += begun
                for _ in range(refreshes):
                    self.assert_no_orders()
                    commands.dispatch_entry(self.session)
                self.advance()
                self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.ACCEPTED)
                self.assertEqual((len(self.reader.calls), refresh.call_count), (1, refreshes))

    def test_an_entry_whose_account_read_fails_otherwise_or_without_a_gate_still_ends_the_run(self):
        for code, gate in (("LIVE_ACCOUNT_RESPONSE", None), ("LIVE_ACCOUNT_MODE", self.session.entry_gate),
                           ("LIVE_OBSERVATION_STALE", None), ("LIVE_ACCOUNT_UNAVAILABLE", None)):
            with self.subTest(code):
                self.session.stopping = self.session.failed = False
                self.session.entry_gate = gate
                entry = self.unread(code)
                self.assert_dispatch_refused(code)
                self.assertIsNone(self.engine.cache.order(entry.client_order_id))
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_an_incomplete_answer_to_an_entrys_account_read_denies_it_alone(self):
        """#6816; the owner, 2026-12-31: whatever part of the answer is missing, the server's time too."""
        position = self.owned_position()
        stop = self.stop()
        whole = copy.deepcopy(self.reader.snapshot_value)
        entries = []
        for name, damage in (("orders", {"orders": {"code": -1000}}), ("account", {"account": {}}), ("clock", None)):
            with self.subTest(name):
                self.reader.snapshot_value = {**copy.deepcopy(whole), **(damage or {})}
                with patch.object(self.reader, "clock", side_effect=list) if damage is None else contextlib.nullcontext():
                    entries.append(self.entry_read())
                self.advance("99.00", "100.00")
                self.assertEqual(self.read_events("entry_denied")[-1]["detail"], "entry_account_incomplete")
                self.assertFalse(self.session.stopping or self.session.failed)
        self.reader.snapshot_value = whole
        entries.append(self.entry_read())
        self.advance("99.00", "100.00")
        self.assertEqual([self.engine.cache.order(order.client_order_id).status for order in (*entries, stop)],
                         [OrderStatus.DENIED] * 3 + [OrderStatus.ACCEPTED] * 2)
        self.assertTrue(self.engine.cache.position(position.id).is_open)

    def grown(self, quantity, *, unrealized="0", wallet="100", submitted=None, equity="100"):
        """An entry beside a 50 USDT position whose account read finds this open result and wallet."""
        with patch.object(commands, "open_result", return_value=None if submitted is None else Decimal(submitted)):
            for asset in self.reader.snapshot_value["account"]["assets"]:
                asset.update(walletBalance=wallet, unrealizedProfit=unrealized)
            self.reader.release.set()
            self.source.submit_order(entry := self.limit(quantity=quantity))
            self.session.pending_entries[0].equity = Decimal(equity)
            self.session.account_observation.result.result(timeout=2)
            commands.dispatch_entry(self.session)
        self.advance("99.00", "100.00")
        return entry

    def test_an_entry_only_the_open_positions_loss_takes_past_three_times_equity_is_denied_alone(self):
        """#6816; the owner, 2026-12-31: 290 USDT, within 3 x 100 at the submit and past 3 x 96 at the read."""
        self.owned_position()
        stop = self.stop()
        entry = self.grown("2.400", unrealized="-4", submitted="0")
        self.assertEqual([self.engine.cache.order(order.client_order_id).status for order in (entry, stop)],
                         [OrderStatus.DENIED, OrderStatus.ACCEPTED])
        self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], ["entry_equity_fell"])
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_a_loss_only_the_native_portfolio_has_seen_yet_denies_the_entry_alone_too(self):
        """Its submit would end the run (engine.order_rules): 29900 USDT of exposure, equity 10000 and then 9800."""
        for asset in self.reader.snapshot_value["account"]["assets"]:
            asset.update(walletBalance="10000", availableBalance="10000")
        self.admit(self.limit(quantity="100.000"))
        self.advance("99.99", "100.00")
        self.advance("100.00", "100.01")
        self.session.group.clear()  # as in owned_position
        self.source.submit_order(entry := self.limit(quantity="199.000"))
        self.session.account_observation.result.result(timeout=2)
        self.advance("98.00", "98.01")
        commands.dispatch_entry(self.session)
        self.advance("98.00", "98.01")
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.DENIED)
        self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], ["entry_equity_fell"])
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_an_entry_past_the_limit_only_with_one_proven_absent_counted_is_denied_alone(self):
        """#6771; the owner, 2027-01-01. At its submit by the native equity, or at its read by the account's; over it without the
        lost one, or with that one not proven absent, it ends the run as before."""
        for name, wallet, sizes, proven, denied in (("at the submit", "10000", ("160.000", "160.000"), True, True),
                                                    ("at the read", "100", ("1.600", "1.600"), True, True),
                                                    ("not proven, submit", "10000", ("160.000", "160.000"), False, False),
                                                    ("not proven, read", "100", ("1.600", "1.600"), False, False),
                                                    ("without it too, submit", "10000", ("160.000", "301.000"), True, False),
                                                    ("without it too, read", "100", ("1.600", "3.010"), True, False)):
            with self.subTest(name):
                self.doCleanups()
                self.setUp()
                for asset in self.reader.snapshot_value["account"]["assets"]:
                    asset.update(walletBalance=wallet, availableBalance=wallet)
                self.admit(lost := self.limit(quantity=sizes[0], price="100.00"))
                self.enterContext(patch.object(live_absent, "silent", lambda order: True))  # the backtest venue answers at once
                self.session.group.clear()
                self.session.absent.orders = {str(lost.client_order_id)} if proven else set()
                entry = self.limit(quantity=sizes[1], price="100.00")
                with contextlib.nullcontext() if denied or wallet == "100" else self.assertRaises((LiveRefusal, Refusal)):
                    self.source.submit_order(entry)
                if wallet == "100":
                    self.session.account_observation.result.result(timeout=2)
                    commands.dispatch_entry(self.session)
                self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], ["entry_over_with_lost"] * denied)
                self.assertEqual((self.session.stopping, self.session.failed), (not denied, not denied))

    def test_a_rule_broken_besides_the_limit_still_ends_the_run(self):
        for asset in self.reader.snapshot_value["account"]["assets"]:
            asset.update(walletBalance="10000", availableBalance="10000")
        self.admit(lost := self.limit(quantity="160.000", price="100.00"))
        self.session.absent.orders = {str(lost.client_order_id)}
        self.assertFalse(live_absent.only_over_with_lost(self.session, self.engine.cache, self.limit(quantity="160.000", price="100.00"),
                                                         Decimal("10000")))  # answered since: it counts
        self.enterContext(patch.object(live_absent, "silent", lambda order: True))
        self.assertEqual(live_absent.kept(self.engine.cache, str(lost.client_order_id)), lost)  # the native cache takes no text
        with self.assertRaises((LiveRefusal, Refusal)):
            self.source.submit_order(self.limit(quantity="160.000", price="100.00"), params={"x": "y"})
        self.assertTrue(self.session.stopping and self.session.failed)

    def test_an_entry_past_three_times_equity_for_another_reason_still_ends_the_run(self):
        self.owned_position()
        for name, quantity, facts in (("no price moved", "2.600", {"submitted": "0"}),
                                      ("the loss is not all of it", "2.600", {"submitted": "0", "unrealized": "-4"}),
                                      ("a smaller wallet", "2.400", {"submitted": "0", "wallet": "96"}),
                                      ("the loss was there at the submit", "2.400", {"submitted": "-4", "unrealized": "-4"}),
                                      ("a gain realized since", "2.850", {"submitted": "10", "wallet": "110", "equity": "110"}),
                                      ("the result at the submit is not known", "2.400", {"unrealized": "-4"})):
            with self.subTest(name):
                self.session.stopping = self.session.failed = False
                entry = self.grown(quantity, **facts)
                self.assertEqual(self.read_events("entry_refused")[-1]["code"], "LIVE_BUDGET")
                self.assertTrue(self.session.stopping and self.session.failed)
                self.assertIsNone(self.engine.cache.order(entry.client_order_id))
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_an_account_too_small_for_an_entry_costs_the_entry_alone_above_the_brakes_line(self):
        """#6933; the owner, 2027-01-02. The run armed with 100 USDT: a floor of 85, and the brake's line at 85."""
        self.owned_position()
        stop = self.stop()
        instrument = self.reader.snapshot_value["symbols"]["BTCUSDT"]
        for detail, quantity, mark, facts in (("entry_wallet_low", "0.100", "100", {"wallet": "84", "unrealized": "10"}),
                                              ("entry_minimum_too_large", "0.100", "300001", {}),
                                              ("entry_minimum_too_large", "2.900", "300001", {"wallet": "86", "unrealized": "8"}),
                                              ("entry_minimum_too_large", "2.900", "300001", {"wallet": "84", "unrealized": "10"})):
            with self.subTest(detail), patch.dict(instrument["mark"], markPrice=mark):
                entry = self.grown(quantity, **facts)
                self.assertEqual([self.engine.cache.order(order.client_order_id).status for order in (entry, stop)],
                                 [OrderStatus.DENIED, OrderStatus.ACCEPTED])
                self.assertEqual(self.read_events("entry_denied")[-1]["detail"], detail)
                self.assertFalse(self.session.stopping or self.session.failed)
        with patch.dict(instrument["mark"], markPrice="100"):
            self.assertEqual(self.engine.cache.order(self.grown("0.100").client_order_id).status, OrderStatus.FILLED)  # covered again

    def test_a_small_wallet_hides_neither_the_brake_nor_another_finding(self):
        self.owned_position()
        for name, quantity, facts, reason, failed in (("at the brake's line", "0.100", {"wallet": "84", "unrealized": "1"}, "drawdown", False),
                                                      ("over 3 times equity", "2.900", {"wallet": "84", "unrealized": "10"}, "entry_admission_failed", True)):
            with self.subTest(name):
                self.session.stopping = self.session.failed = False
                entry = self.grown(quantity, **facts)
                self.assertTrue(self.session.stopping)
                self.assertEqual((self.read_events("stopping")[-1]["reason"], self.session.failed), (reason, failed))
                self.assertIsNone(self.engine.cache.order(entry.client_order_id))
                self.session.pending_entries.clear()
                live_connection.live_observation.drop_observation(self.session)
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_a_clock_entry_without_a_gate_still_ends_the_run(self):
        # Negative control: no native gate to deny with.
        self.session.entry_gate = None
        self.skewed(self.ahead())
        entry, observation = self.submit_pending(self.limit(price="95.00"))
        self.finish_read(observation)
        self.assert_dispatch_refused("LIVE_CLOCK")
        self.assertIsNone(self.engine.cache.order(entry.client_order_id))
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_a_clock_entry_that_fails_another_entry_check_still_ends_the_run(self):
        # Negative control: only the clock is denied; an entry the other checks refuse ends the run as before.
        self.skewed(self.ahead())
        entry, observation = self.submit_pending(self.limit(quantity="3.500", price="95.00"))  # over 3 x equity
        self.finish_read(observation)
        self.assert_dispatch_refused("LIVE_BUDGET")
        self.assertEqual(self.read_events("entry_denied"), [])
        self.assertIsNone(self.engine.cache.order(entry.client_order_id))

    def on_denied(self, act):
        """The source acts from within its own OrderDenied callback."""
        cls = type(self.source)
        original = cls.on_order_event

        def on_order_event(this, event):
            original(this, event)
            if type(event).__name__ == "OrderDenied":
                act(this, event)
        cls.on_order_event = on_order_event
        self.addCleanup(setattr, cls, "on_order_event", original)

    def test_an_entry_submitted_from_a_clock_denial_is_refused_and_ends_the_run(self):
        made = []
        self.on_denied(lambda source, event: made or (made.append(self.limit(price="93.00")), source.submit_order(made[0])))
        self.skewed(self.ahead(), self.ahead())
        first, observation = self.submit_pending(self.limit(price="95.00"))
        self.finish_read(observation)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(first.client_order_id).status, OrderStatus.DENIED)
        [again] = made
        self.assertTrue(self.session.failed and self.session.stopping)
        self.assertEqual(self.session.pending_entries, [])
        self.assertEqual(len(self.reader.calls), 1)  # no read for it: it never queues
        [row] = self.read_events("entry_refused")
        self.assertEqual((row["client_order_id"], row["code"]), (str(again.client_order_id), "LIVE_CONNECTION_UNVERIFIED"))

    def test_an_entry_canceled_from_its_clock_denial_is_journalled_once(self):
        self.on_denied(lambda source, event: source.cancel_order(source.cache.order(event.client_order_id)))
        self.skewed(self.ahead())
        first, observation = self.submit_pending(self.limit(price="95.00"))
        self.finish_read(observation)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(first.client_order_id).status, OrderStatus.DENIED)
        self.assertFalse(self.session.stopping or self.session.failed)
        self.assertEqual(len(self.read_events("entry_denied")), 1)
        self.assertEqual(self.read_events("entry_refused"), [])

    def test_while_the_contract_is_not_trading_a_flat_entry_is_denied_natively_and_the_run_goes_on(self):
        live_connection.contract(self.session, self.contract("SETTLING"))
        [closed] = self.read_events("entries_closed")
        self.assertEqual((closed["reason"], closed["status"]), ("contract_status", "SETTLING"))
        entry = self.limit(price="95.00")
        self.source.submit_order(entry)  # flat: denied all the same
        self.advance()
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.DENIED)
        self.assertFalse(self.session.stopping or self.session.failed)
        self.assertEqual(self.read_events("entry_denied")[0]["detail"], "entry_while_contract_not_trading")
        self.assertEqual(self.reader.calls, [])  # nothing was read for it
        # Trading again: entries wait for the account check, as after a reconnect.
        live_connection.contract(self.session, self.contract("TRADING"))
        self.assertEqual(set(self.session.connection.closed), {"unverified"})
        self.assertTrue(live_connection.holdable(self.session))

    def test_a_working_entry_and_a_position_with_its_stop_stay_when_the_contract_stops_trading(self):
        position = self.owned_position()
        stop = self.stop()
        working = self.limit(price="90.00")
        self.source.submit_order(working)
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(working.client_order_id).status, OrderStatus.ACCEPTED)
        live_connection.contract(self.session, self.contract("SETTLING"))
        self.advance()
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [position])
        self.assertEqual(self.engine.cache.order(stop.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertEqual(self.engine.cache.order(working.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_entries_staged_or_held_when_the_contract_stops_trading_are_denied_natively(self):
        staged, observation = self.submit_pending(self.limit(price="95.00"))
        live_connection.contract(self.session, self.contract("SETTLING"))
        self.assertIsNone(self.session.account_observation)
        self.finish_read(observation)
        commands.dispatch_entry(self.session)  # a late read sends nothing
        # Held across a lost connection, then the contract stops trading: denied, not held 60 s and then refused.
        self.session.connection.closed.clear()
        self.session.connection.halted.clear()
        live_connection.on_socket_state(self.session, SimpleNamespace(client_id="BINANCE", endpoint="user",
                                                                      state=SocketState.DISCONNECTED))
        held = self.limit(price="96.00")
        self.source.submit_order(held)
        self.assertEqual([pending.order for pending in self.session.pending_entries], [held])
        live_connection.contract(self.session, self.contract("SETTLING"))
        self.advance()
        for entry in (staged, held):
            self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.DENIED)
        self.assertEqual(self.session.pending_entries, [])
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_an_entry_submitted_from_a_staged_denial_refuses_the_rest_and_ends_the_run_on_the_stop_path(self):
        # The refusal empties the queue while deny_staged still goes through it (#3598).
        made = []
        self.on_denied(lambda source, event: made or (made.append(self.limit(price="93.00")), source.submit_order(made[0])))
        first, _ = self.submit_pending(self.limit(price="95.00"))
        second = self.limit(price="94.00")
        self.source.submit_order(second)
        live_connection.contract(self.session, self.contract("SETTLING"))
        self.advance()
        self.assertEqual(self.engine.cache.order(first.client_order_id).status, OrderStatus.DENIED)
        for unsent in (second, *made):
            self.assertIsNone(self.engine.cache.order(unsent.client_order_id))
        self.assertEqual({row["client_order_id"] for row in self.read_events("entry_refused")},
                         {str(second.client_order_id), str(made[0].client_order_id)})
        self.assertEqual(len(self.read_events("entry_denied")), 1)
        self.assertEqual(self.session.pending_entries, [])
        self.assertTrue(self.session.failed and self.session.stopping)
        self.assertEqual(self.read_events("stopping")[0]["reason"], "entry_admission_failed")

    def test_an_entrys_own_read_finding_the_contract_not_trading_denies_it_natively(self):
        self.reader.snapshot_value = self.contract("PRE_SETTLE")
        entry, observation = self.submit_pending(self.limit(price="95.00"))
        self.finish_read(observation)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.DENIED)
        self.assertEqual((set(self.session.connection.closed), set(self.session.connection.halted)),
                         (set(), {"BTCUSDT"}))
        self.assertFalse(self.session.stopping or self.session.failed)

    def retermed(self, filter_type, **fields):
        """The account read with the contract's terms changed at Binance."""
        snapshot = copy.deepcopy(self.snapshot)
        for row in snapshot["symbols"]["BTCUSDT"]["instrument"]["filters"]:
            if row["filterType"] == filter_type:
                row.update(fields)
        return snapshot

    def submit_read(self, order):
        self.source.submit_order(order)
        self.finish_read(self.session.account_observation)
        commands.dispatch_entry(self.session)
        self.advance()
        return order

    def test_an_entry_on_a_contract_with_finer_terms_is_lost_alone_and_told_once(self):
        """#6931; the owner, 2027-01-01."""
        self.reader.snapshot_value = self.retermed("PRICE_FILTER", tickSize="0.001")
        first, observation = self.submit_pending(self.limit(price="95.00"))
        ladder = self.limit(price="94.00")
        self.source.submit_order(ladder)
        self.finish_read(observation)
        commands.dispatch_entry(self.session)
        self.advance()
        self.reader.snapshot_value = copy.deepcopy(self.snapshot)  # as loaded again: still no entry before the next start
        later = self.submit_read(self.limit(price="93.00"))
        for order in (first, ladder, later):
            self.assertEqual(self.engine.cache.order(order.client_order_id).status, OrderStatus.DENIED)
        self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], ["entry_terms_changed"] * 3)
        [told] = self.read_events("entries_closed")
        self.assertEqual((told["symbol"], told["status"]), ("BTCUSDT", "TERMS_CHANGED"))
        self.assertEqual(told["detail"], "price_increment: loaded 0.01, exchange 0.001")
        self.assertTrue(live_connection.entries_open(self.session))
        self.assertFalse(self.session.stopping or self.session.failed)
        self.reader.snapshot_value = self.retermed("LOT_SIZE", stepSize="0.0001")  # another change, after the finer tick
        self.submit_read(self.limit(price="92.00"))
        self.assertEqual([row["code"] for row in self.read_events("entry_refused")], ["TERMS_CHANGED"])
        self.assertTrue(self.session.failed and self.session.stopping)

    def test_an_entry_on_a_contract_with_any_other_change_still_ends_the_run(self):
        for changed in ({"price_increment": "0.02"}, {"size_increment": "0.0001"}, {"size_increment": "0.002"}, {"min_notional": "0.02"},
                        {"price_increment": "0.001", "size_increment": "0.0001"}):
            with self.subTest(**changed):
                loaded = {"price_increment": "0.01", "size_increment": "0.001", "min_notional": "0.01"}
                self.assertFalse(contract_terms.still_sendable(loaded, loaded | changed))
        self.reader.snapshot_value = self.retermed("LOT_SIZE", stepSize="0.0001")
        _, observation = self.submit_pending(self.limit(price="95.00"))
        self.finish_read(observation)
        commands.dispatch_entry(self.session)
        [refused] = self.read_events("entry_refused")
        self.assertEqual((refused["code"], refused["detail"]), (
            "TERMS_CHANGED", "TERMS_CHANGED: the venue's terms of BTCUSDT differ from those this start loaded: "
                             "size_increment: loaded 0.001, exchange 0.0001"))
        self.assertTrue(self.session.failed and self.session.stopping)
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_a_start_again_trades_on_the_terms_it_loaded_and_a_first_one_on_the_markets(self):
        self.manifest["market"]["terms"]["BTCUSDT"]["price_increment"] = "0.10"  # Binance's was coarser when it was armed
        with self.assertRaises(commands.Refusal) as caught:
            commands.verify_connected_account(self.session, self.snapshot)
        self.assertEqual(caught.exception.code, "TERMS_CHANGED")
        self.session.armed_ns = time.time_ns()
        commands.verify_connected_account(self.session, self.snapshot)
        self.assertEqual(self.session.connection.changed, {})
        commands.verify_connected_account(self.session, self.retermed("PRICE_FILTER", tickSize="0.001"))  # changed since it loaded them
        self.assertEqual([*self.session.connection.changed], ["BTCUSDT"])
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_a_contract_not_trading_and_unknown_orders_still_refuse_and_end_the_run(self):
        # Negative control: a reason a check cannot clear, beside it, refuses as before.
        live_connection.contract(self.session, self.contract("SETTLING"))
        self.session.connection.closed["unknown_orders"] = 0.0
        entry = self.limit(price="95.00")
        self.assert_refused_unchanged("LIVE_CONNECTION_UNVERIFIED", lambda: self.source.submit_order(entry))
        self.assertTrue(self.session.failed and self.session.stopping)
        self.assertEqual(self.read_events("entry_denied"), [])

    def month_begun(self):
        """The run's market day is last month's: this month's membership comes only from its month file."""
        membership = self.source._runner_membership
        now = time.time_ns()
        moment = datetime.fromtimestamp(now // 10**9, UTC)
        begun = int(datetime(moment.year, moment.month, 1, tzinfo=UTC).timestamp()) * 10**9
        membership._intervals, membership.known_until_ns = [(membership[0][0], begun)], begun
        return self.root / "membership" / f"{moment:%Y-%m}.json"

    def test_the_universe_gives_membership_to_the_end_of_the_market_days_month_and_month_files_follow(self):
        membership = self.source._runner_membership
        day = datetime.fromisoformat(self.manifest["market"]["market_day"]).replace(tzinfo=UTC)
        self.assertEqual(membership.known_until_ns, month_end_ns(int(day.timestamp()) * 10**9))
        self.assertEqual(membership._months, self.root / "membership")
        # The universe file's open-ended membership is cut at that month's end, as Paper's.
        self.assertEqual(membership[-1][1], membership.known_until_ns)

    def test_an_entry_in_a_month_without_its_file_is_denied_natively_and_the_run_goes_on(self):
        self.month_begun()
        entry = self.limit(price="95.00")
        self.source.submit_order(entry)
        self.advance()
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.DENIED)
        self.assertFalse(self.session.stopping or self.session.failed)
        [denied] = self.read_events("entry_denied")
        self.assertEqual(denied["detail"], "entry_outside_membership")
        self.assertEqual(self.reader.calls, [])  # nothing was read for it
        [stale] = self.read_events("membership_stale")
        self.assertEqual((stale["code"], stale["symbol"]), ("LIVE_MEMBERSHIP_STALE", "BTCUSDT"))
        self.source.submit_order(self.limit(price="94.00"))
        self.assertEqual(len(self.read_events("membership_stale")), 1)  # once a month

    def test_a_month_file_without_the_contract_denies_its_entries(self):
        path = self.month_begun()
        path.parent.mkdir()
        path.write_text(json.dumps({"market_day": "x", "members": ["ETHUSDT"]}))
        entry = self.limit(price="95.00")
        self.source.submit_order(entry)
        self.advance()
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.DENIED)
        [month] = self.read_events("membership")
        self.assertEqual((month["symbol"], month["member"]), ("BTCUSDT", False))
        self.assertEqual(month["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_a_month_file_naming_the_contract_extends_membership_and_the_entry_goes_to_its_check(self):
        # Control for the two above: the same entry, its month's file naming the contract.
        path = self.month_begun()
        path.parent.mkdir()
        path.write_text(json.dumps({"market_day": "x", "members": ["BTCUSDT"]}))
        self.submit_pending(self.limit(price="95.00"))
        self.assertEqual(self.read_events("entry_denied"), [])
        self.assertEqual(self.source._runner_membership[-1][1], month_end_ns(time.time_ns()))
        [month] = self.read_events("membership")
        self.assertTrue(month["member"])

    def test_outside_membership_a_position_still_reduces(self):
        position = self.owned_position()
        self.month_begun()
        order = self.reduction()
        self.source.submit_order(order, position_id=position.id)
        self.advance()
        self.assertNotEqual(self.engine.cache.order(order.client_order_id).status, OrderStatus.DENIED)
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_an_entry_outside_membership_without_a_gate_to_deny_it_ends_the_run(self):
        # Negative control: no native gate, as for every other denial.
        self.month_begun()
        self.session.entry_gate = None
        entry = self.limit(price="95.00")
        self.assert_refused_unchanged("LIVE_CONNECTION_UNVERIFIED", lambda: self.source.submit_order(entry))
        self.assertTrue(self.session.failed and self.session.stopping)

    def test_position_without_a_stop_is_closed_natively_after_the_allowance(self):
        position = self.owned_position()
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())

        def observe(now):
            self.session.marks["BTCUSDT"] = (now, Price.from_str("99.00"))
            with patch.object(live.time, "monotonic", return_value=now), patch.object(live_brake, "tick"):
                live_lifecycle.Observer.observe(observer)

        start = 1000.0  # A whole number: adding and subtracting 90 from an arbitrary float can land below 90.
        observe(start)
        observe(start + 90)
        self.assertFalse(self.session.stopping)
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [position])
        observe(start + 90.5)
        self.assertTrue(self.session.stopping)
        self.assertTrue(self.session.failed)
        self.assertEqual(self.read_events("protection_missing")[0]["positions"], [str(position.id)])
        self.advance("99.00", "100.00")
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [])
        self.session.node.handle.return_value.stop.assert_not_called()
        observe(start + 91.5)
        self.session.node.handle.return_value.stop.assert_called_once()
        self.assertTrue(self.session.native_flat)
        self.assertTrue(self.session.failed)

    def test_a_position_whose_stop_is_not_at_binance_is_closed_at_once_and_only_once(self):
        """#6736: two comparisons did not list its stop. The stop turning up afterwards closes nothing a second time."""
        position = self.owned_position()
        sent = SimpleNamespace(client_order_id="O-stop", status=OrderStatus.SUBMITTED, is_reduce_only=True, is_closed=False, venue_order_id=None,
                               venue_order_ids=[], order_type=OrderType.STOP_MARKET, side=OrderSide.SELL, instrument_id=self.iid,
                               leaves_qty=position.quantity, filled_qty=Quantity.from_str("0.000"))
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0, query_account=Mock())
        real = live_session.protection.orders_of

        def observe(now):
            self.session.marks["BTCUSDT"] = (now, Price.from_str("99.00"))
            with patch.object(live.time, "monotonic", return_value=now), patch.object(live_brake, "tick"), \
                    patch.object(live_session.protection, "orders_of", side_effect=lambda cache, name: [*real(cache, name), sent, *more]):
                live_lifecycle.Observer.observe(observer)

        more = []
        observe(1000.0)
        self.session.unplaced = {"another"}
        observe(1001.0)
        self.assertFalse(self.session.stopping)
        self.session.unplaced = {"O-stop"}
        sent.status, sent.venue_order_id, sent.venue_order_ids = OrderStatus.ACCEPTED, "71", ["71"]  # listed late: it covers
        observe(1002.0)
        self.assertFalse(self.session.stopping)
        sent.status, sent.venue_order_id, sent.venue_order_ids = OrderStatus.SUBMITTED, None, []
        for number, change in enumerate(({}, {"order_type": OrderType.MARKET}, {"order_type": OrderType.MARKET, "status": OrderStatus.ACCEPTED},  # a newer stop or a close on its way, a stop closing it
                                         {"status": OrderStatus.PARTIALLY_FILLED})):
            more = [SimpleNamespace(**vars(sent) | {"client_order_id": "O-newer"} | change)]
            observe(1002.1 + number / 10)
            self.assertFalse(self.session.stopping, change)
        more = [SimpleNamespace(**vars(sent) | {"client_order_id": "O-target", "order_type": OrderType.LIMIT})]
        observe(1003.0)
        self.assertEqual((self.session.stopping, self.session.failed, self.session.absent.cause), (True, False, {"O-stop"}))  # a failure until proven
        [row] = self.read_events("protection_missing")
        self.assertEqual(row["positions"], [str(position.id)])
        sent.status, sent.venue_order_id, sent.venue_order_ids = OrderStatus.ACCEPTED, "71", ["71"]
        observe(1004.0)
        self.advance("99.00", "100.00")
        observe(1005.0)
        observe(1006.0)
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [])
        self.assertEqual(len([order for order in self.engine.cache.orders(strategy_id=self.source.strategy_id)
                              if order.order_type == OrderType.MARKET and order.is_reduce_only]), 1)
        self.assertEqual(len(self.read_events("protection_missing")), 1)

    def test_reconciliation_has_no_source_and_runs_no_protection_check(self):
        self.owned_position()
        self.session.mode, self.session.sources = "reconcile", {}
        live_lifecycle.Observer.observe(SimpleNamespace(session=self.session, cache=self.engine.cache, last_query=0,
                                              query_account=Mock()))
        self.assertFalse(self.session.failed)
        self.assertFalse(self.session.stopping)

    def test_canceling_the_stop_starts_the_allowance_then(self):
        self.owned_position()
        stop = self.stop()
        self.check(0)
        self.source.cancel_order(stop.client_order_id)
        self.advance("99.00", "100.00")
        self.check(500)
        self.assert_late_after(500)

    def test_a_triggered_stop_left_behind_by_the_market_does_not_cover(self):
        position = self.owned_position()
        stop = self.source.order_factory.stop_limit(self.iid, OrderSide.SELL, Quantity.from_str("0.500"),
            Price.from_str("95.00"), Price.from_str("90.00"), reduce_only=True)
        self.source.submit_order(stop, position_id=position.id)
        self.advance("99.00", "100.00")
        self.check(0)
        self.assertEqual(self.session.gaps.since, {})
        self.advance("50.00", "51.00")
        self.assertEqual(self.engine.cache.order(stop.client_order_id).status, OrderStatus.TRIGGERED)
        self.check(10)
        self.assert_late_after(10)

    def test_a_fill_does_not_extend_the_allowance(self):
        position = self.owned_position()
        self.check(0)
        self.source.submit_order(self.reduction(), position_id=position.id)
        self.advance("99.00", "100.00")
        self.assert_late_after(0)

    def test_a_short_needs_a_stop_on_the_buy_side(self):
        order = self.admit(self.source.order_factory.limit(self.iid, OrderSide.SELL, Quantity.from_str("0.500"),
                                                           Price.from_str("101.00")))
        self.assertEqual(order.status, OrderStatus.ACCEPTED)
        self.advance("101.00", "102.00")
        position = self.engine.cache.positions_open(strategy_id=self.source.strategy_id)[0]
        self.assertEqual(position.side, PositionSide.SHORT)
        self.check(0)
        self.assertEqual(list(self.session.gaps.since), [str(position.id)])
        stop = self.source.order_factory.stop_market(self.iid, OrderSide.BUY, Quantity.from_str("0.500"),
                                                     Price.from_str("150.00"), reduce_only=True)
        self.source.submit_order(stop, position_id=position.id)
        self.advance("101.00", "102.00")
        self.check(1)
        self.assertEqual(self.session.gaps.since, {})

    def test_the_check_reads_the_manifests_strategy_not_the_sources_attribute(self):
        position = self.owned_position()
        self.session.sources = {"BTCUSDT": SimpleNamespace(strategy_id=StrategyId("LIVE-OTHER"))}
        self.check(0)
        self.assertEqual(list(self.session.gaps.since), [str(position.id)])

    def test_a_check_that_cannot_run_takes_the_stop_path(self):
        cache = Mock()
        cache.positions_open.side_effect = RuntimeError("boom")
        self.session.check_protection(cache, 0)
        self.assertTrue(self.session.stopping)
        self.assertTrue(self.session.failed)
        self.assertEqual(self.read_events("protection_unverified")[0]["failure_type"], "RuntimeError")

    def test_every_condition_of_a_covering_stop_is_required(self):
        position = self.owned_position()
        stop = self.stop()
        fields = dict(client_order_id=stop.client_order_id, instrument_id=stop.instrument_id, is_reduce_only=True,
                      side=stop.side, status=stop.status, order_type=stop.order_type, leaves_qty=stop.leaves_qty,
                      filled_qty=stop.filled_qty, venue_order_id=stop.venue_order_id,
                      venue_order_ids=stop.venue_order_ids)
        changes = [dict(instrument_id=InstrumentId.from_str("ETHUSDT-PERP.BINANCE")), dict(is_reduce_only=False),
                   dict(side=OrderSide.BUY), dict(order_type=OrderType.LIMIT), dict(leaves_qty=Quantity.from_str("0.499")),
                   dict(venue_order_ids=["1", "2"]),
                   *(dict(status=status) for status in (OrderStatus.SUBMITTED, OrderStatus.TRIGGERED,
                                                        OrderStatus.PARTIALLY_FILLED, OrderStatus.PENDING_CANCEL,
                                                        OrderStatus.CANCELED, OrderStatus.FILLED))]
        for changed in [{}, *changes]:
            with self.subTest(changed):
                cache = Mock()
                cache.positions_open.return_value = [position]
                found = SimpleNamespace(**{**fields, **changed})
                cache.orders_for_position.return_value = [found]
                cache.orders_open.return_value = cache.orders_inflight.return_value = []
                self.session.gaps = protection.Gaps(live_session.PROTECTION_NS)
                self.session.check_protection(cache, 0)
                self.assertEqual(list(self.session.gaps.since), [str(position.id)] if changed else [])

    def test_a_stop_that_keeps_filling_does_not_stop_the_run(self):
        """#5474: Live stops only once the triggered stop has not filled for the allowance."""
        position, stop, cache = self.owned_position(), self.stop(), Mock()
        cache.orders_open.return_value = cache.orders_inflight.return_value = []
        allowance = live_session.PROTECTION_NS / 1e9

        def at(now, left):
            size = Quantity.from_str(left)
            cache.positions_open.return_value = [SimpleNamespace(
                id=position.id, instrument_id=position.instrument_id, side=position.side, quantity=size,
                strategy_id=position.strategy_id)]
            cache.orders_for_position.return_value = [SimpleNamespace(
                client_order_id=stop.client_order_id, instrument_id=stop.instrument_id, is_reduce_only=True, side=stop.side,
                status=OrderStatus.PARTIALLY_FILLED, order_type=stop.order_type, leaves_qty=size,
                filled_qty=Quantity.from_decimal_dp(Decimal("0.500") - Decimal(left), 3))]
            self.session.check_protection(cache, now)
        for step, left in enumerate(("0.400", "0.300", "0.200")):
            at(step * allowance, left)
        self.assertFalse(self.session.stopping)
        at(3 * allowance + 0.001, "0.200")
        self.assertTrue(self.session.stopping and self.session.failed)

    def test_a_stop_above_its_position_is_told_once_while_another_shares_the_side(self):
        """#6593: Binance fills a stop left at its old quantity out of the side's other position. The run goes on."""
        ether, late = InstrumentId.from_str("ETHUSDT-PERP.BINANCE"), live_session.PROTECTION_NS / 1e9 + 0.001

        def told(positions, stops):
            """What the check journals of `positions` (ID, side, quantity, contract) and `stops` (position ID, side,
            quantity, contract)."""
            cache, before = Mock(), len(self.read_events("stops_exceed_position"))
            cache.positions_open.return_value = [SimpleNamespace(
                id=identity, side=side, quantity=Quantity.from_str(quantity), instrument_id=contract)
                for identity, side, quantity, contract in positions]
            cache.orders_open.return_value = [SimpleNamespace(
                client_order_id=identity, instrument_id=contract, is_reduce_only=True, side=side,
                status=OrderStatus.ACCEPTED, order_type=OrderType.STOP_MARKET, leaves_qty=Quantity.from_str(quantity),
                filled_qty=Quantity.from_str("0.000"), venue_order_id=identity, venue_order_ids=[identity])
                for identity, side, quantity, contract in stops]
            cache.position_id.side_effect = lambda identity: identity
            self.session.excess = protection.Gaps(live_session.PROTECTION_NS)
            for now in (0, late - 0.001):
                self.session.check_excess(cache, now)
            self.assertEqual(len(self.read_events("stops_exceed_position")), before)
            for now in (late, 1000):
                self.session.check_excess(cache, now)
            return [(row["symbol"], row["position"]) for row in self.read_events("stops_exceed_position")[before:]]

        LONG, SHORT, SELL, BUY = PositionSide.LONG, PositionSide.SHORT, OrderSide.SELL, OrderSide.BUY
        a, b, full = ("a", LONG, "0.300", self.iid), ("b", LONG, "0.500", self.iid), ("a", SELL, "0.500", self.iid)
        rests = ("b", SELL, "0.500", self.iid)
        for name, positions, stops, expected in (
                ("alone: Binance closes what the side holds", [a], [full], []),
                ("fits", [a, b], [("a", SELL, "0.300", self.iid), rests], []),
                ("the other is on the other side", [a, ("b", SHORT, "0.500", self.iid)], [full, ("b", BUY, "0.500", self.iid)], []),
                ("the other is on another contract", [a, ("b", LONG, "0.500", ether)], [full, ("b", SELL, "0.500", ether)], []),
                ("left at its old quantity", [a, b], [full, rests], [("BTCUSDT", "a")]),
                ("left after its position closed", [b], [full, rests], [("BTCUSDT", "a")])):
            with self.subTest(name):
                self.assertEqual(told(positions, stops), expected)
        self.session.closed_at_venue = {"a"}  # Binance may still hold part of it (engine.live_connection.missing_orders)
        self.assertEqual(told([a, b], [full, rests]), [])
        self.session.closed_at_venue = {"b"}  # the other one may be gone: a alone holds the side
        self.assertEqual(told([a, b], [full, rests]), [])
        self.session.closed_at_venue, self.session.missing = set(), {"BTCUSDT": {"a"}}  # Binance does not list the stop
        self.assertEqual(told([a, b], [full, rests]), [])
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_first_limit_waits_for_fresh_account_then_native_accepts(self):
        order, observation = self.submit_pending()
        commands.dispatch_entry(self.session)
        self.advance()
        self.assert_no_orders()
        self.finish_read(observation)
        # Completing I/O never dispatches from the worker thread.
        self.assert_no_orders()
        commands.dispatch_entry(self.session)
        self.advance()
        native = self.engine.cache.order(order.client_order_id)
        self.assertEqual(native.status, OrderStatus.ACCEPTED)
        self.assertEqual(native.strategy_id, self.source.strategy_id)
        self.assertEqual(self.session.pending_entries, [])
        self.assertIsNone(self.session.account_observation)
        events = [json.loads(line)["event"] for line in (self.root / "events.jsonl").read_text().splitlines()]
        self.assertEqual(events.count("entry_verified"), 1)

    def test_a_second_entry_waits_for_its_own_account_check(self):
        first, observation = self.submit_pending()
        second = self.limit()
        self.source.submit_order(second)
        self.assertEqual([pending.order for pending in self.session.pending_entries], [first, second])
        self.assertIs(self.session.account_observation, observation)
        self.finish_read(observation)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(first.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertEqual([pending.order for pending in self.session.pending_entries], [second])
        commands.dispatch_entry(self.session)  # the first is answered: the second's read begins
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(second.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertEqual(len(self.reader.calls), 2)
        self.assertEqual(self.session.pending_entries, [])
        self.assertFalse(self.session.stopping)

    def batch(self, *entries, closes=None):
        """The entries queued before one account read, which has ended: decided at `closes`, else all at one close."""
        for entry in entries:
            self.source.submit_order(entry)
        for number, pending in enumerate(self.session.pending_entries):
            close = 1 if closes is None else closes[number]
            pending.bar = None if close is None else SimpleNamespace(bar_type="1m", ts_event=close)
        read = self.session.account_observation
        self.finish_read(read)
        read.begun = time.monotonic()
        return read

    def dispatched(self, *entries):
        """What a dispatch leaves: whether each entry was sent, and the account reads begun so far."""
        commands.dispatch_entry(self.session)
        self.advance("99.00", "100.00")
        self.assertFalse(self.session.stopping or self.session.failed)
        if self.session.account_observation is None:
            commands.dispatch_entry(self.session)  # the next tick: the next read begins if these are settled
        if self.session.account_observation is not None:
            self.session.account_observation.result.result(timeout=2)
        return [self.engine.cache.order(entry.client_order_id) is not None for entry in entries], len(self.reader.calls)

    def test_entries_of_one_close_go_out_on_one_account_read_and_another_closes_takes_its_own(self):
        """#6815; the owner, 2026-12-31."""
        for closes, sent in (((1, 1, 1), [True] * 3), ((1, 2, 1), [True, False, False]), ((1, None, 1), [True, False, False]),
                             ((None, None, None), [True, False, False])):
            with self.subTest(closes=closes):
                self.doCleanups()
                self.setUp()
                entries = [self.limit("0.100", f"9{number}.00") for number in range(3)]
                self.batch(*entries, closes=closes)
                self.assertEqual(self.dispatched(*entries), (sent, 1 if all(sent) else 2))
                self.assertEqual(len({row["observation"] for row in self.read_events("entry_verified")}), 1)

    def test_a_small_wallet_costs_a_batch_one_read(self):
        """#6933: each later entry is judged on the same read, which says nothing newer of the account."""
        entries = [self.limit("0.100", f"9{number}.00") for number in range(3)]
        for asset in self.reader.snapshot_value["account"]["assets"]:
            asset.update(walletBalance="84", unrealizedProfit="10")
        self.batch(*entries)
        self.assertEqual(self.dispatched(*entries)[1], 1)
        self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], ["entry_wallet_low"] * 3)

    def test_a_batchs_later_entry_too_small_an_account_for_closes_everything_at_the_brakes_line(self):
        """The first entry passes the same read, so nothing has judged it by the brake yet."""
        entries, admit, calls = [self.limit("0.100", f"9{number}.00") for number in range(2)], commands.require_admission, []
        for asset in self.reader.snapshot_value["account"]["assets"]:
            asset.update(walletBalance="85", unrealizedProfit="0")

        def admitted(snapshot, *args, **kwargs):
            calls.append(snapshot)
            if len(calls) == 2:  # as if on another contract, whose smallest order is over 3 times equity
                snapshot["symbols"]["BTCUSDT"]["mark"]["markPrice"] = "300001"
            return admit(snapshot, *args, **kwargs)
        self.batch(*entries)
        with patch.object(commands, "require_admission", admitted):
            commands.dispatch_entry(self.session)
        self.assertIs(calls[0], calls[1])
        self.assertEqual(([row["reason"] for row in self.read_events("stopping")], self.read_events("entry_denied")), (["drawdown"], []))

    def test_an_entry_queued_after_the_read_began_takes_the_next_one(self):
        first, late = self.limit("0.100", "91.00"), self.limit("0.100", "92.00")
        read = self.batch(first, late)
        self.session.pending_entries[1].queued = read.begun + 0.001
        self.assertEqual(self.dispatched(first, late), ([True, False], 2))

    def test_a_fill_the_read_does_not_show_sends_none_of_the_batch_before_another_read(self):
        entries = [self.limit("0.100", f"9{number}.00") for number in range(3)]
        self.batch(*entries)
        snapshot = self.session.account_observation.result.result()
        snapshot["positions"][0]["positionAmt"] = "0.001"
        self.assertEqual(self.dispatched(*entries), ([False] * 3, 2))
        self.assertEqual(len(self.read_events("entry_reread")), 1)
        self.session.account_observation.begun = time.monotonic()
        self.assertEqual(self.dispatched(*entries), ([True] * 3, 2))  # the new read lets all of them go

    @with_margin_rate(120)
    def test_the_entry_of_a_batch_the_margin_does_not_cover_is_lost_alone(self):
        """Orders sent and unanswered count: 5,700 and then 3,420 of 10,000 USDT leave no room for the 5,700 between them."""
        entries = [self.limit(quantity, "95.00") for quantity in ("0.500", "0.500", "0.300")]
        self.batch(*entries)
        self.assertEqual(self.dispatched(*entries), ([True] * 3, 1))
        self.assertEqual([self.engine.cache.order(entry.client_order_id).status for entry in entries],
                         [OrderStatus.ACCEPTED, OrderStatus.DENIED, OrderStatus.ACCEPTED])
        self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], ["entry_margin_insufficient"])

    def submit_stop(self, quantity):
        """A stop on its way: Binance has not answered it until the next `advance`."""
        order = self.source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str(quantity), Price.from_str("90.00"),
                                                      reduce_only=True)
        self.source.submit_order(order, position_id=self.engine.cache.positions_open()[0].id)

    def test_a_group_leaves_once_what_filled_of_the_one_before_has_its_stop(self):
        """#6815: the stops of no more than GROUP positions can be on their way when a connection goes."""
        entries = [self.limit("0.100", price) for price in ("100.00", "91.00", "92.00", "93.00")]
        self.batch(*entries)
        with patch.object(live_observation, "GROUP", 2):
            commands.dispatch_entry(self.session)
            self.session.connection.unsent_since = 1.0
            commands.dispatch_entry(self.session)  # neither is answered yet
            self.assertEqual((len(self.session.pending_entries), self.session.account_observation, self.session.connection.unsent_since),
                             (2, None, None))
            self.advance("99.00", "100.00")  # the first fills; the second rests
            self.submit_stop("0.100")
            commands.dispatch_entry(self.session)
            self.assertIsNone(self.session.account_observation)
            self.advance("99.00", "100.00")
            commands.dispatch_entry(self.session)
            self.finish_read(self.session.account_observation)
            self.session.account_observation.begun = time.monotonic()
            self.assertEqual(self.dispatched(*entries), ([True] * 4, 2))

    def test_while_a_fill_waits_for_its_source_to_submit_a_stop_entries_leave_one_by_one(self):
        """#6815: the rules give a source a minute for it; it loses no entry by that."""
        entries = [self.limit("0.100", price) for price in ("100.00", "100.00", "91.00", "92.00", "93.00")]
        read = self.batch(*entries)
        for pending in self.session.pending_entries[1:]:
            pending.queued = read.begun + 0.001
        self.assertEqual(self.dispatched(*entries), ([True] + [False] * 4, 2))
        for sent, reads in ((2, 3), (3, 4), (4, 5), (5, 5)):  # also behind the third, which rests
            self.session.account_observation.begun = time.monotonic()
            self.assertEqual(self.dispatched(*entries), ([True] * sent + [False] * (5 - sent), reads))
        self.assertEqual(self.read_events("entry_held"), [])

    def test_a_stop_on_its_way_for_an_entry_that_filled_during_the_read_holds_the_next_back(self):
        entries = [self.limit("0.100", "95.00"), self.limit("0.100", "91.00")]
        self.batch(*entries, closes=(1, 2))
        self.assertEqual(self.dispatched(*entries), ([True, False], 2))
        self.advance("94.00", "95.00")
        self.submit_stop("0.100")
        self.session.account_observation.result.result()["positions"][0]["positionAmt"] = "0.100"  # the read saw the fill
        commands.dispatch_entry(self.session)
        self.advance("94.00", "95.00")
        self.assertIsNone(self.engine.cache.order(entries[1].client_order_id))
        self.assertIsNone(self.session.account_observation)
        self.assertEqual(self.dispatched(*entries), ([True, False], 3))

    def test_entries_behind_an_order_without_an_answer_wait_and_only_the_gate_holds_them(self):
        """However long ago the last group left: a stop replaced hours later delays the next entries, and puts none at a hold's risk."""
        entries = [self.limit("0.100", "91.00"), self.limit("0.100", "92.00")]
        self.batch(*entries, closes=(1, 2))
        commands.dispatch_entry(self.session)
        with patch.object(live_connection, "hold", side_effect=AssertionError("held")), \
                patch.object(commands.time, "monotonic", return_value=time.monotonic() + 3600):
            commands.dispatch_entry(self.session)
        self.assertIsNone(self.session.account_observation)
        unanswered = Mock(orders_inflight=lambda strategy_id: [entries[0]] if strategy_id == self.source.strategy_id else [])
        with patch.object(Strategy, "query_order"):
            for seconds in (0, live_session.SUBMISSION_QUERY_SECONDS):
                self.session.follow_submissions(unanswered, seconds)
        self.assertEqual([row["client_order_id"] for row in self.read_events("entry_held")], [str(entries[1].client_order_id)])

    def test_an_entry_denied_for_its_own_equity_after_a_full_group_leaves_the_read_to_the_others(self):
        entries = [self.limit("0.100", f"9{number}.00") for number in range(4)]
        self.batch(*entries, closes=(1, 1, 2, 2))
        with patch.object(live_observation, "GROUP", 2):
            self.assertEqual(self.dispatched(*entries), ([True, True, False, False], 2))
            self.session.account_observation.begun = time.monotonic()
            with patch.object(commands, "outgrown", side_effect=lambda _, pending, *__: pending.order is entries[2]):
                self.assertEqual(self.dispatched(*entries), ([True] * 4, 2))

    def test_what_an_entry_that_was_sent_lets_leave_next(self):
        """engine.live_observation.allows, on a LONG and on a SHORT."""
        full = live_observation.GROUP
        for side, price, stop_side, trigger in ((OrderSide.BUY, "100.00", OrderSide.SELL, "90.00"), (OrderSide.SELL, "99.00", OrderSide.BUY, "110.00")):
            with self.subTest(side):
                self.doCleanups()
                self.setUp()
                entry = self.admit(self.source.order_factory.limit(self.iid, side, Quantity.from_str("0.100"), Price.from_str(price)))
                self.advance("99.00", "100.00")
                cache, settlement = self.engine.cache, self.session.settlement
                [position] = cache.positions_open()
                allows = functools.partial(live_observation.allows, self.session, cache, entry.client_order_id)
                self.assertEqual(allows(), 1)
                early = Mock(order=cache.order, position_id=lambda _: None)
                self.assertEqual(live_observation.allows(self.session, early, entry.client_order_id), 0)  # its position is not known yet
                with patch.object(settlement, "unbooked", {"BTCUSDT"}):
                    self.assertEqual(allows(), full)
                with patch.object(self.session, "closed_at_venue", {str(position.id)}):
                    self.assertEqual(allows(), full)
                with patch.object(live_observation.protection, "filling", return_value=(0, True)):  # a triggered stop is closing it
                    self.assertEqual(allows(), full)
                stop = self.source.order_factory.stop_market(self.iid, stop_side, Quantity.from_str("0.100"), Price.from_str(trigger), reduce_only=True)
                self.source.submit_order(stop, position_id=position.id)
                self.assertEqual(allows(), 0)
                self.advance("99.00", "100.00")
                self.assertEqual(allows(), full)

    def test_an_order_whose_cancel_was_asked_for_before_its_answer_is_unanswered(self):
        for venue_id, closed, expected in ((None, False, False), ("1", False, True), (None, True, True)):
            order = SimpleNamespace(is_open=not closed, is_closed=closed, venue_order_id=venue_id)
            self.assertEqual(live_observation.answered(order), expected)

    def test_a_wait_is_judged_at_the_pace_the_entries_leave_at_now(self):
        waiting = [SimpleNamespace(bar=SimpleNamespace(ts_event=1), deadline_ns=time.time_ns() + 30 * 10**9,
                                   order=SimpleNamespace(time_in_force=TimeInForce.GTC)) for _ in range(6)]
        for room, fits in ((live_observation.GROUP, True), (1, False), (0, False)):
            with patch.object(live_observation, "may_leave", return_value=room):
                self.assertEqual(live_observation.can_wait(SimpleNamespace(pending_entries=waiting), 5, 6), fits)

    def test_what_happens_while_one_of_a_batch_is_sent_holds_the_rest_back(self):
        """A stop, a closed gate or a refused close: the read is used no more."""
        extra = []

        def queue():
            extra.append(self.limit("0.100", "90.00"))
            self.source.submit_order(extra[0])
        for name, act, pending in (
                ("stop", lambda: (self.root / "STOP").touch(), 2), ("gate", lambda: live_connection.close_entries(self.session, "disconnected"), 2),
                ("close", lambda: self.session.refused_closes.update(x=Mock()), 2), ("entry", queue, 1),
                ("source", lambda: self.session.sources.update(other=Strategy()), 2),
                ("interrupt", lambda: self.session.interrupt_requested.set(), 2),
                ("settlement", lambda: self.session.settlement.unbooked.add("BTCUSDT"), 2),
                ("storage", lambda: setattr(self.session, "persistence_late", True), 2)):
            with self.subTest(name):
                self.doCleanups()
                self.setUp()
                entries = [self.limit("0.100", f"9{number}.00") for number in range(3)]
                read = self.batch(*entries)
                submit = self.session.pending_entries[0].submit
                self.session.pending_entries[0].submit = lambda *a, _submit=submit, _act=act, **k: (_submit(*a, **k), _act())
                commands.dispatch_entry(self.session)
                went = name == "entry"  # that one waits behind the batch
                self.assertEqual([self.engine.cache.order(entry.client_order_id) is not None for entry in entries], [True, went, went])
                self.assertIsNot(self.session.account_observation, read)
                self.assertEqual(self.session.failed, name == "source")
                self.assertEqual(self.session.stopping, name in ("stop", "source", "interrupt"))
                self.assertEqual(len(self.session.pending_entries), pending)

    def test_a_read_too_old_for_the_rest_of_a_batch_is_made_again(self):
        for clock in ("monotonic_ns", "observed_ns"):  # either one: the system clock may be set forward, or count a sleep
            with self.subTest(clock):
                self.doCleanups()
                self.setUp()
                entries = [self.limit("0.100", f"9{number}.00") for number in range(3)]
                self.batch(*entries)
                read = self.session.account_observation.result.result()
                read.update({**moment(), clock: moment()[clock] - 29_500_000_000})
                self.assertEqual(self.dispatched(*entries), ([True, False, False], 2))

    def test_an_entry_of_a_batch_that_lapsed_is_denied_alone(self):
        """At its hold's deadline, or as a GTD entry whose 602 seconds are 600 by Binance's clock."""
        for lapse in ("deadline", "clock"):
            with self.subTest(lapse):
                self.doCleanups()
                self.setUp()
                expiry = -(-(self.ts + 606 * 10**9) // 10**9) * 10**9
                at = expiry - 602 * 10**9
                self.reader.clock = lambda now=at: [{"sent_ns": now, "server_ms": now // 1_000_000 + 2000, "received_ns": now}]
                gtd = dict(time_in_force=TimeInForce.GTD, expire_time=expiry) if lapse == "clock" else {}
                entries = [self.limit("0.100", "90.00"), self.limit("0.100", "91.00", **gtd), self.limit("0.100", "92.00")]
                self.batch(*entries)
                if lapse == "deadline":
                    self.session.pending_entries[1].deadline_ns = at - 1
                with patch.object(live_observation, "time", SimpleNamespace(
                        time_ns=lambda now=at: now, monotonic=time.monotonic, monotonic_ns=time.monotonic_ns)):
                    self.dispatched(*entries)
                    self.session.account_observation.begun = time.monotonic()
                    self.assertEqual(self.dispatched(*entries), ([True] * 3, 2))
                self.assertEqual([self.engine.cache.order(entry.client_order_id).status for entry in entries],
                                 [OrderStatus.ACCEPTED, OrderStatus.DENIED, OrderStatus.ACCEPTED])
                self.assertEqual([row["detail"] for row in self.read_events("entry_denied")], ["entry_hold_expired"])

    def test_a_next_read_that_cannot_start_ends_the_run_through_its_stop(self):
        entries = [self.limit("0.100", f"9{number}.00") for number in range(2)]
        self.batch(*entries, closes=(1, 2))
        with patch.object(live_observation.threading.Thread, "start", side_effect=RuntimeError("can't start new thread")):
            commands.dispatch_entry(self.session)
            self.advance()
            commands.dispatch_entry(self.session)
        self.assertEqual([self.engine.cache.order(entry.client_order_id) is not None for entry in entries], [True, False])
        self.assertTrue(self.session.stopping and self.session.failed)
        self.assertEqual([row["code"] for row in self.read_events("entry_refused")], ["RuntimeError"])

    def test_an_entry_of_a_batch_denied_for_its_own_equity_leaves_the_read_to_the_others(self):
        entries = [self.limit("0.100", f"9{number}.00") for number in range(3)]
        self.batch(*entries)
        with patch.object(commands, "outgrown", side_effect=lambda _, pending, *__: pending.order is entries[0]):
            self.assertEqual(self.dispatched(*entries), ([True] * 3, 1))
        self.assertEqual([self.engine.cache.order(entry.client_order_id).status for entry in entries],
                         [OrderStatus.DENIED, OrderStatus.ACCEPTED, OrderStatus.ACCEPTED])

    def test_native_source_stop_prevents_pending_entry_dispatch(self):
        _, observation = self.submit_pending()
        self.source.stop()
        self.assertFalse(self.source.is_running())
        self.finish_read(observation)
        self.assert_dispatch_refused("LIVE_ENTRY_STOPPED")
        self.assert_no_orders()
        self.assertEqual(self.session.pending_entries, [])
        self.assertTrue(self.session.stopping)

    def test_foreign_factory_entry_cannot_escape_source_history(self):
        order = self.foreign.order_factory.limit(self.iid, OrderSide.BUY,
            Quantity.from_str("0.500"), Price.from_str("100.00"))
        self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.submit_order(order))  # another strategy's
        self.assert_no_orders()
        self.assertEqual(self.reader.calls, [])
        self.assertTrue(self.session.stopping)
        self.assert_refused_unchanged("LIVE_ENTRY_STOPPED", lambda: self.source.submit_order(self.limit()))

    def test_foreign_factory_cannot_reduce_an_owned_position(self):
        position = self.owned_position()
        order = self.foreign.order_factory.market(self.iid, OrderSide.SELL,
            position.quantity, reduce_only=True)
        self.assert_refused_unchanged("LIVE_ORDER_OWNERSHIP", lambda:
            self.source.submit_order(order, position_id=position.id))
        self.assertEqual(self.engine.cache.positions_open()[0].quantity, position.quantity)

    def assert_entry_order_rule(self, orders):
        """Each entry breaks engine.order_rules: refused as ORDER_RULE before any account read, and the run stops.
        Each gets a fresh fixture, since the first refusal stops the run."""
        for index, make in enumerate(orders):
            if index:
                self.doCleanups()
                self.setUp()
            order = make(self.source.order_factory)
            with self.subTest(order=order):
                self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.submit_order(order))
                self.assert_no_orders()
                self.assertEqual(self.reader.calls, [])
                self.assertEqual(self.session.pending_entries, [])
                self.assertTrue(self.session.stopping)

    def test_entry_for_another_instrument_is_refused_before_account_io(self):
        self.assert_entry_order_rule([
            lambda factory, name=name: factory.limit(InstrumentId.from_str(name), OrderSide.BUY,
                                                     Quantity.from_str("0.500"), Price.from_str("100.00"))
            for name in ("ETHUSDT-PERP.BINANCE", "BTCUSDT-PERP.BYBIT", "BTCUSDT.BINANCE")])

    def test_reduction_for_another_instrument_cannot_touch_the_owned_position(self):
        position = self.owned_position()
        order = self.source.order_factory.market(InstrumentId.from_str("ETHUSDT-PERP.BINANCE"), OrderSide.SELL,
            position.quantity, reduce_only=True)
        self.assert_refused_unchanged("ORDER_RULE", lambda:
            self.source.submit_order(order, position_id=position.id))
        self.assertEqual(self.engine.cache.positions_open()[0].quantity, position.quantity)

    def admit_next(self):
        """Another entry after the first: its own account read, then dispatch."""
        order = self.limit()
        self.source.submit_order(order)
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.advance()
        return self.engine.cache.order(order.client_order_id)

    def test_a_new_entry_follows_once_the_last_one_is_canceled_or_its_position_closed(self):
        order = self.admit()
        self.source.cancel_order(order.client_order_id)
        self.advance()
        self.assertEqual(self.engine.cache.order(order.client_order_id).status, OrderStatus.CANCELED)
        self.assertEqual(self.admit_next().status, OrderStatus.ACCEPTED)
        self.assertEqual(len(self.reader.calls), 2)  # each entry reads the account afresh
        self.advance("99.00", "100.00")
        [position] = self.engine.cache.positions_open(strategy_id=self.source.strategy_id)
        self.source.submit_order(self.reduction("0.500"), position_id=position.id)
        self.advance()
        self.assertEqual(self.engine.cache.positions_open(strategy_id=self.source.strategy_id), [])
        self.assertEqual(self.admit_next().status, OrderStatus.ACCEPTED)
        self.assertEqual(len(self.reader.calls), 3)
        self.assertFalse(self.session.stopping)

    def test_the_exposure_limit_counts_the_open_position(self):
        self.owned_position()  # 0.5 at 100: 50 USDT of the 300 USDT limit
        order = self.limit(quantity="2.600")
        self.source.submit_order(order)
        self.session.account_observation.result.result(timeout=2)
        self.assert_dispatch_refused("LIVE_BUDGET")
        self.assertIsNone(self.engine.cache.order(order.client_order_id))

    def end_canceled(self):
        """The Observer's tick after the source's callback; another strategy gives the commands, as the Observer does."""
        commands.end_canceled(self.session, self.foreign)
        commands.dispatch_entry(self.session)
        self.advance()

    def assert_pending_cancel(self, command):
        position = self.owned_position()
        calls = len(self.reader.calls)
        order = self.limit()
        replacement, events = self.limit(price="99.00"), []

        def on_order_event(event):
            events.append(type(event).__name__)
            if type(event).__name__ == "OrderCanceled" and event.client_order_id == order.client_order_id:
                self.assertEqual(self.source.cache.order(order.client_order_id).status, OrderStatus.CANCELED)
                self.source.submit_order(replacement)  # the source may act on the end of its order
        self.source.submit_order(order)
        observation = self.session.account_observation
        with patch.object(type(self.source), "on_order_event", lambda _, event: on_order_event(event)):
            command(order)
            self.assertEqual(self.session.pending_entries, [])
            self.assertIsNone(self.session.account_observation)
            self.assertIsNone(self.engine.cache.order(order.client_order_id))  # not within the source's callback
            command(order)  # again: nothing more
            self.finish_read(observation)
            commands.end_canceled(self.session, self.foreign)
        self.assertEqual(events[:2], ["OrderInitialized", "OrderCanceled"])
        ended = self.engine.cache.order(order.client_order_id)
        self.assertEqual((ended.status, ended.venue_order_id, ended.strategy_id, str(ended.exec_algorithm_id)),
                         (OrderStatus.CANCELED, None, self.source.strategy_id, "LIVE-GATE"))
        self.assertEqual([pending.order for pending in self.session.pending_entries], [replacement])
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(replacement.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertEqual(len(self.reader.calls), calls + 2)  # the replacement takes its own account check
        self.assertFalse(self.session.stopping or self.session.failed)
        self.assertTrue(self.engine.cache.position(position.id).is_open)
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertFalse(self.session.failed)  # a CANCELED order is no fault of the run

    def test_a_source_cancels_an_unsent_entry_and_the_run_goes_on(self):
        self.assert_pending_cancel(lambda order: self.source.cancel_order(order.client_order_id))

    def test_a_source_cancels_a_batch_with_an_unsent_entry_and_the_run_goes_on(self):
        self.assert_pending_cancel(lambda order: self.source.cancel_orders(iter([order.client_order_id])))

    def test_a_source_cancels_all_with_an_unsent_entry_and_the_run_goes_on(self):
        self.assert_pending_cancel(lambda order: self.source.cancel_all_orders(self.iid, OrderSide.NO_ORDER_SIDE))

    def test_a_market_exit_ends_the_unsent_entry_and_exits_natively_without_ending_the_run(self):
        position = self.owned_position()
        order = self.limit()
        self.source.submit_order(order)
        self.finish_read(self.session.account_observation)
        self.source.market_exit()
        self.end_canceled()
        self.assertEqual(self.engine.cache.order(order.client_order_id).status, OrderStatus.CANCELED)
        self.assertFalse(self.engine.cache.position(position.id).is_open)
        self.assertFalse(self.session.stopping or self.session.failed)

    def during_exit(self, act):
        """`act` with the source and its position, within a native callback of the source after its `market_exit()`."""
        position = self.owned_position()
        Strategy.subscribe_quotes(self.source, self.iid)
        acts = [act]

        def on_quote(source, _):
            if acts:
                source.market_exit()
                self.assertTrue(source.is_exiting())
                acts.pop()(source, position)
        self.enterContext(patch.object(type(self.source), "on_quote", on_quote, create=True))
        self.advance("99.00", "100.00")
        self.assertEqual(acts, [])
        return position

    def test_a_second_market_exit_ends_no_entry_that_waits(self):
        """#3661: natively ignored, as in a replay and Paper; only an entry with the exit's tag waits during one."""
        order = self.limit(tags=[order_rules.MARKET_EXIT_TAG])

        def act(source, _):
            source.submit_order(order)
            source.market_exit()
        self.during_exit(act)
        self.assertEqual([pending.order for pending in self.session.pending_entries], [order])
        self.assertEqual(self.session.source_canceled, [])

    def assert_denied_in_the_exit(self, *entries):
        for entry in entries:
            self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.DENIED)
        rows = self.read_events("entry_denied")
        self.assertEqual([(row["client_order_id"], row["detail"]) for row in rows],
                         [(str(entry.client_order_id), "entry_during_market_exit") for entry in entries])
        journaled = [row["native"] for row in self.read_events("order") if row["native"]["type"] == "OrderDenied"]
        self.assertEqual([(row["client_order_id"], row["reason"]) for row in journaled],
                         [(str(entry.client_order_id), "MARKET_EXIT_IN_PROGRESS") for entry in entries])
        self.assertEqual((self.session.pending_entries, self.session.account_observation), ([], None))
        self.assertFalse(self.session.stopping or self.session.failed or self.session.native_order_failure)
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertFalse(self.session.failed)

    def test_an_entry_submitted_during_a_market_exit_is_denied_at_once_and_the_run_goes_on(self):
        entry = self.limit(price="80.00")
        position = self.during_exit(lambda source, _: source.submit_order(entry))
        self.assertEqual(len(self.reader.calls), 1)  # the position's own entry: none is read for this one
        self.assert_denied_in_the_exit(entry)
        self.assertFalse(self.engine.cache.position(position.id).is_open)
        while self.source.is_exiting():  # the native exit ends on its timer
            self.ts += 1_000_000_000
            self.advance("99.00", "100.00")
        later = self.limit(price="80.00")
        self.source.submit_order(later)
        self.assertEqual([pending.order for pending in self.session.pending_entries], [later])

    def test_a_closed_gate_does_not_hold_an_entry_of_a_market_exit(self):
        entry = self.limit(price="80.00")

        def act(source, _):
            live_connection.close_entries(self.session, "disconnected", socket="x")
            source.submit_order(entry)
        self.during_exit(act)
        self.assert_denied_in_the_exit(entry)
        self.assertEqual(self.read_events("entry_held"), [])

    def test_the_replacement_of_an_entry_a_market_exit_cancels_is_denied(self):
        for sent in (False, True):
            with self.subTest(sent=sent):
                entry, replacement = self.limit(price="80.00"), self.limit(price="79.00")
                original = type(self.source).on_order_event

                def on_order_event(source, event, original=original, entry=entry, replacement=replacement):
                    original(source, event)
                    if type(event).__name__ == "OrderCanceled" and event.client_order_id == entry.client_order_id:
                        source.submit_order(replacement)
                with patch.object(type(self.source), "on_order_event", on_order_event):
                    self.reader.release.set()
                    self.owned_position()
                    self.source.submit_order(entry)
                    if sent:
                        self.session.account_observation.result.result(timeout=2)
                        commands.dispatch_entry(self.session)
                        self.advance("99.00", "100.00")
                    self.source.market_exit()
                    self.advance("99.00", "100.00")
                    self.end_canceled()
                self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.CANCELED)
                self.assert_denied_in_the_exit(replacement)
            if not sent:
                self.doCleanups()
                self.setUp()

    def test_a_market_exit_denies_nothing_that_closes_or_protects_a_position(self):
        sent = []

        def act(source, position):
            for order in (source.order_factory.stop_market(self.iid, OrderSide.SELL, Quantity.from_str("0.100"),
                                                           Price.from_str("90.00"), reduce_only=True),
                          self.reduction("0.100")):
                source.submit_order(order, position_id=position.id)
                sent.append(order)

        self.during_exit(act)
        self.assertEqual(len(sent), 2)
        for order in sent:
            # What the exit's own close leaves of it: never a denial.
            self.assertNotIn(self.engine.cache.order(order.client_order_id).status,
                             (OrderStatus.DENIED, OrderStatus.INITIALIZED))
        self.assertEqual(self.read_events("entry_denied"), [])
        self.assertEqual(self.engine.cache.positions_open(), [])

    def test_a_reduction_from_the_callback_of_a_market_exits_denial_is_sent(self):
        entry, reduction = self.limit(price="80.00"), self.reduction("0.100")
        position = self.owned_position()
        self.on_denied(lambda source, _: source.submit_order(reduction, position_id=position.id))
        with patch.object(Strategy, "is_exiting", lambda _: True):
            self.source.submit_order(entry)
        self.advance("99.00", "100.00")
        self.assert_denied_in_the_exit(entry)
        self.assertEqual(self.engine.cache.order(reduction.client_order_id).status, OrderStatus.FILLED)

    def test_an_entry_with_the_exits_tag_waits_for_its_account_check(self):
        """Nautilus does not deny one, so neither does the gate."""
        entry = self.limit(price="80.00", tags=[order_rules.MARKET_EXIT_TAG])
        self.during_exit(lambda source, _: source.submit_order(entry))
        self.assertEqual([pending.order for pending in self.session.pending_entries], [entry])
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_a_sources_own_is_exiting_is_not_the_native_flag(self):
        with patch.object(type(self.source), "is_exiting", lambda _: True):
            self.submit_pending()

    def test_an_entry_the_rules_refuse_during_a_market_exit_still_ends_the_run(self):
        entry = self.limit(quantity="400.000")
        raised = []

        def act(source, _):
            try:
                source.submit_order(entry)
            except Refusal as exc:
                raised.append(exc.code)
        self.during_exit(act)
        self.assertEqual(raised, ["ORDER_RULE"])
        self.assertTrue(self.session.stopping and self.session.failed)
        self.assertEqual(self.read_events("entry_denied"), [])

    def test_the_other_side_keeps_waiting_and_takes_its_own_account_check(self):
        first, second = self.limit(), self.source.order_factory.limit(
            self.iid, OrderSide.SELL, Quantity.from_str("0.500"), Price.from_str("200.00"))
        self.source.submit_order(first)
        self.source.submit_order(second)
        observation = self.session.account_observation
        self.source.cancel_all_orders(self.iid, OrderSide.BUY)
        self.finish_read(observation)
        commands.end_canceled(self.session, self.foreign)
        self.assertEqual([pending.order for pending in self.session.pending_entries], [second])
        self.session.account_observation.result.result(timeout=2)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(first.client_order_id).status, OrderStatus.CANCELED)
        self.assertEqual(self.engine.cache.order(second.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertEqual(len(self.reader.calls), 2)

    def test_a_stop_before_the_native_end_journals_the_cancelled_entry_and_sends_nothing(self):
        order, observation = self.submit_pending()
        self.source.cancel_order(order.client_order_id)
        self.session.begin_stop("requested")
        live_connection.discard_observation(self.session)
        self.finish_read(observation)
        self.assertEqual((self.session.pending_entries, self.session.source_canceled), ([], []))
        self.assert_no_orders()

    def test_cancelling_another_instances_unsent_entry_is_refused_as_in_replay(self):
        order, _ = self.submit_pending()
        with patch.object(live_source_runtime, "strategy_ids", lambda _: {"BTCUSDT": StrategyId("OTHER-1")}):
            self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.cancel_order(order.client_order_id))
        self.assertEqual(self.session.pending_entries, [])
        self.assertTrue(self.session.stopping and self.session.failed)

    def test_a_cancel_the_rules_refuse_still_ends_the_run_with_its_unsent_entry(self):
        for index, command in enumerate((
                lambda order: self.source.cancel_order(order.client_order_id, None, {"a": 1}),
                lambda order: self.source.cancel_orders([order.client_order_id], None, {"a": 1}),
                lambda order: self.source.cancel_all_orders(self.iid, strategy_only=False))):
            if index:
                self.doCleanups()
                self.setUp()
            with self.subTest(index):
                order, _ = self.submit_pending()
                self.assert_refused_unchanged("ORDER_RULE", lambda command=command, order=order: command(order))
                self.assertEqual(self.session.pending_entries, [])
                self.assertTrue(self.session.stopping and self.session.failed)

    def test_an_order_submitted_again_before_its_end_ends_with_it_as_in_a_replay(self):
        order, observation = self.submit_pending()
        self.source.cancel_order(order.client_order_id)
        self.source.submit_order(order)
        self.finish_read(observation)
        self.session.account_observation.result.result(timeout=2)
        self.end_canceled()
        self.assertEqual(self.engine.cache.order(order.client_order_id).status, OrderStatus.CANCELED)
        self.assertEqual((self.session.pending_entries, self.session.source_canceled), ([], []))
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_a_denials_callback_cancels_the_entry_about_to_be_sent(self):
        # dispatch_entry read the account for `order`; a denial on another contract there lets its source cancel it.
        order, observation = self.submit_pending()
        self.finish_read(observation)
        with patch.object(live_connection, "contract",
                          lambda session, snapshot: self.source.cancel_order(order.client_order_id)):
            commands.dispatch_entry(self.session)
        self.assert_no_orders()
        self.end_canceled()
        self.assertEqual(self.engine.cache.order(order.client_order_id).status, OrderStatus.CANCELED)
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_order_modifications_are_not_a_second_entry_budget_path(self):
        order = self.admit()
        self.assert_refused_unchanged("ORDER_RULE", lambda:
            self.source.modify_order(order.client_order_id, quantity=Quantity.from_str("1.000")))
        self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.modify_orders([]))

    def test_entry_limit_is_three_times_wallet_plus_unrealized_whatever_the_available_balance(self):
        # The available balance (60, below the floor of 100) is the wallet less the run's own margin: replay's equity
        # is the wallet plus its unrealized result, 180, so the limit is 540 (issue #4211).
        self.session.brake.budget = Decimal("100")
        for asset in self.reader.snapshot_value["account"]["assets"]:
            asset.update(walletBalance="200", availableBalance="60", unrealizedProfit="-20")
        _, observation = self.submit_pending(self.limit(quantity="5.401"))
        self.finish_read(observation)
        self.assert_dispatch_refused("LIVE_BUDGET")
        self.assert_no_orders()

    def test_entry_past_the_available_balance_dispatches_within_three_times_equity(self):
        self.session.brake.budget = Decimal("100")
        for asset in self.reader.snapshot_value["account"]["assets"]:
            asset.update(walletBalance="200", availableBalance="60", unrealizedProfit="-20")
        self.assertEqual(self.admit(self.limit(quantity="5.400")).status, OrderStatus.ACCEPTED)

    def stop_entry(self, quantity):
        return self.source.order_factory.stop_market(self.iid, OrderSide.BUY, Quantity.from_str(quantity),
                                                     Price.from_str("102.00"))

    def test_a_stop_entry_is_valued_at_its_trigger(self):
        self.assertEqual(self.admit(self.stop_entry("2.900")).status, OrderStatus.ACCEPTED)  # 295.80 <= 300

    def test_a_stop_entry_over_three_times_equity_at_its_trigger_never_dispatches(self):
        _, observation = self.submit_pending(self.stop_entry("2.950"))  # 300.90 at the trigger
        self.finish_read(observation)
        self.assert_dispatch_refused("LIVE_BUDGET")
        self.assert_no_orders()

    def test_an_entry_outside_the_order_rules_shape_is_refused_as_in_replay(self):
        quantity, price = Quantity.from_str("0.500"), Price.from_str("100.00")
        self.assert_entry_order_rule([
            lambda factory: factory.market(self.iid, OrderSide.BUY, quantity),
            lambda factory: factory.limit(self.iid, OrderSide.BUY, quantity, price, quote_quantity=True),
            lambda factory: factory.limit(self.iid, OrderSide.BUY, quantity, price,
                                          exec_algorithm_id=ExecAlgorithmId("TWAP"))])

    def test_stop_file_during_observation_never_dispatches(self):
        _, observation = self.submit_pending()
        (self.root / "STOP").write_text("")
        self.finish_read(observation)
        self.assert_dispatch_refused("LIVE_ENTRY_STOPPED", reason="requested")
        self.assert_no_orders()

    def test_storage_failure_during_observation_never_dispatches_entry(self):
        _, observation = self.submit_pending()
        self.session.persistence_failed = True
        self.finish_read(observation)
        self.assert_dispatch_refused("LIVE_ENTRY_STOPPED")
        self.assert_no_orders()

    def test_a_fresh_snapshot_that_is_stale_or_no_longer_admissible_cannot_dispatch(self):
        for change, code in (
                (lambda read: read.update(observed_ns=read["observed_ns"] - 60_000_000_000), "LIVE_OBSERVATION_STALE"),
                (lambda read: read["config"].update(dualSidePosition=False), "LIVE_ACCOUNT_MODE")):
            with self.subTest(code=code):
                self.doCleanups()
                self.setUp()
                change(self.reader.snapshot_value)
                _, observation = self.submit_pending()
                self.finish_read(observation)
                self.assert_dispatch_refused(code)
                self.assert_no_orders()

    def test_a_system_clock_set_back_after_the_read_still_dispatches_the_entry(self):
        self.reader.snapshot_value.update(moment())
        order, observation = self.submit_pending()
        self.finish_read(observation)
        now = time.time_ns
        with patch.object(time, "time_ns", side_effect=lambda: now() - 1_940_000_000):  # as macOS stepped it (#6693)
            commands.dispatch_entry(self.session)
        self.advance()
        self.assertEqual(self.engine.cache.order(order.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertFalse(self.session.failed or self.session.stopping)
        [kept] = self.session.output.glob("entry-account-*.json")
        self.assertNotIn("monotonic_ns", json.loads(kept.read_text()))  # it means nothing to another process

    def test_an_entry_whose_account_read_is_overdue_is_denied_alone_though_it_ended_since(self):
        """#6787; the owner, 2026-12-31. The next entry reads for itself, and the late answer counts for neither."""
        position = self.owned_position()
        stop = self.stop()
        for ended in (False, True):
            with self.subTest(ended=ended):
                self.reader.release.clear()
                first, second = self.limit(price="95.00"), self.limit(price="96.00")
                self.source.submit_order(first)
                self.source.submit_order(second)
                late = self.session.account_observation
                if ended:
                    self.finish_read(late)
                with patch.object(live.time, "monotonic", return_value=late.deadline + 1):
                    commands.dispatch_entry(self.session)
                self.assertEqual([pending.order for pending in self.session.pending_entries], [second])
                self.assertIsNot(self.session.account_observation, late)
                self.finish_read(self.session.account_observation)
                commands.dispatch_entry(self.session)
                self.advance("99.00", "100.00")
                self.assertEqual([self.engine.cache.order(order.client_order_id).status for order in (first, second, stop)],
                                 [OrderStatus.DENIED, OrderStatus.ACCEPTED, OrderStatus.ACCEPTED])
                row = self.read_events("entry_denied")[-1]
                self.assertEqual((row["client_order_id"], row["detail"]),
                                 (str(first.client_order_id), "entry_account_unavailable"))
        self.assertTrue(self.engine.cache.position(position.id).is_open)
        live_lifecycle.source_outcome(self.session, self.engine.cache)
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_account_io_failure_never_dispatches(self):
        self.reader.failure = OSError("fixture account response unavailable")
        _, observation = self.submit_pending()
        self.reader.release.set()
        with self.assertRaises(OSError):
            observation.result.result(timeout=2)
        self.assert_dispatch_refused("OSError")
        self.assert_no_orders()

    def test_disconnect_discards_late_future_and_never_rearms(self):
        _, observation = self.submit_pending()
        self.session.lose_connection("fixture_disconnect")
        self.assertFalse(self.source.is_running())
        self.assertTrue(self.session.node.handle().stop.called)
        self.finish_read(observation)
        commands.dispatch_entry(self.session)
        self.advance()
        self.assert_no_orders()
        self.assertIsNone(self.session.account_observation)
        self.assertFalse(self.session.account_verified)
        self.assert_refused_unchanged("LIVE_CONNECTION_UNVERIFIED", lambda: self.source.submit_order(self.limit()))

    def test_reduction_requires_existing_native_position(self):
        for position_id in (None, PositionId("MISSING-001")):
            with self.subTest(position_id=position_id):
                self.assert_refused_unchanged("LIVE_ORDER_OWNERSHIP", lambda: self.source.submit_order(
                    self.reduction(), position_id=position_id))
        self.assert_no_orders()

    def test_foreign_native_position_is_not_adopted(self):
        order = self.foreign.order_factory.market(self.iid, OrderSide.BUY, Quantity.from_str("0.500"))
        self.foreign.submit_order(order)
        self.advance()
        positions = self.engine.cache.positions_open(strategy_id=self.foreign.strategy_id)
        self.assertEqual(len(positions), 1)
        position = positions[0]
        self.assertNotEqual(position.strategy_id, self.source.strategy_id)
        self.assert_refused_unchanged("LIVE_ORDER_OWNERSHIP", lambda: self.source.submit_order(
            self.reduction(), position_id=position.id))
        self.assert_refused_unchanged("LIVE_ORDER_OWNERSHIP", lambda: self.source.close_position(position))
        self.assertEqual(self.engine.cache.position(position.id).quantity, Quantity.from_str("0.500"))

    def test_wrong_side_and_oversize_reductions_never_dispatch(self):
        position = self.owned_position()
        for order in (self.reduction(side=OrderSide.BUY), self.reduction(quantity="0.501")):
            with self.subTest(order=order):
                self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.submit_order(
                    order, position_id=position.id))
        self.assertEqual(self.engine.cache.position(position.id).quantity, Quantity.from_str("0.500"))

    def test_an_exit_with_parameters_is_refused_by_the_shared_order_rules(self):
        """engine.order_rules sees an exit's params, as in replay and Paper: it is refused as ORDER_RULE and not sent,
        and the position's stop stays working. As every refused exit in Live, it raises to the source's call and the
        run goes on: no stop, no failure."""
        position = self.owned_position()
        stop = self.stop()
        self.assertEqual(stop.status, OrderStatus.ACCEPTED)
        reduction = self.reduction()
        self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.submit_order(
            reduction, position_id=position.id, params={"price_match": "OPPONENT"}))
        self.assertIsNone(self.engine.cache.order(reduction.client_order_id))
        self.assertEqual(self.engine.cache.order(stop.client_order_id).status, OrderStatus.ACCEPTED)
        self.assertEqual(self.engine.cache.position(position.id).quantity, Quantity.from_str("0.500"))
        self.assertFalse(self.session.stopping)
        self.assertFalse(self.session.failed)
        self.assertTrue(self.source.is_running())
        self.source.submit_order(reduction, position_id=position.id)  # the same exit without params goes through
        self.advance()
        self.assertEqual(self.engine.cache.order(reduction.client_order_id).status, OrderStatus.FILLED)
        self.assertEqual(self.engine.cache.position(position.id).quantity, Quantity.from_str("0.300"))

    def test_close_position_cannot_disable_reduce_only(self):
        position = self.owned_position()
        self.assert_refused_unchanged("ORDER_RULE", lambda: self.source.close_position(position, reduce_only=False))
        self.assertEqual(self.engine.cache.position(position.id).quantity, Quantity.from_str("0.500"))

    def test_storage_failure_still_allows_owned_reduction_and_close(self):
        position = self.owned_position()
        self.session.persistence_failed = True
        self.session.begin_stop("persistence_failure")
        reduction = self.reduction()
        self.source.submit_order(reduction, position_id=position.id)
        self.advance()
        self.assertEqual(self.engine.cache.order(reduction.client_order_id).status, OrderStatus.FILLED)
        remaining = self.engine.cache.position(position.id)
        self.assertEqual(remaining.quantity, Quantity.from_str("0.300"))
        self.source.close_position(remaining, reduce_only=True)
        self.advance()
        self.assertTrue(self.engine.cache.position(position.id).is_closed)
        self.assertEqual(self.engine.cache.positions_open(), [])
        self.assertTrue(all(order.status == OrderStatus.FILLED for order in self.engine.cache.orders()))

    def test_unverified_connection_blocks_owned_reduction_and_close(self):
        position = self.owned_position()
        self.session.lose_connection("fixture_disconnect")
        self.assert_refused_unchanged("LIVE_CONNECTION_UNVERIFIED", lambda: self.source.submit_order(
            self.reduction(), position_id=position.id))
        self.assert_refused_unchanged("LIVE_CONNECTION_UNVERIFIED", lambda: self.source.close_position(position))
        self.assertFalse(self.engine.cache.position(position.id).is_closed)

    def test_close_above_entry_limit_fills_with_actual_build_node_risk_config(self):
        self.assertFalse(self.live_risk.bypass)
        self.assertEqual(self.live_risk.max_notional_per_order, {})
        position = self.owned_position()
        self.advance("700.00", "701.00")
        close_notional = self.instrument.notional_value(position.quantity, Price.from_str("700.00"))
        self.assertGreater(close_notional.as_decimal(), 3 * self.session.brake.budget)
        self.source.close_position(position, reduce_only=True)
        self.advance("700.00", "701.00")
        self.assertTrue(self.engine.cache.position(position.id).is_closed)
        exits = [order for order in self.engine.cache.orders() if order.is_reduce_only]
        self.assertEqual(len(exits), 1)
        self.assertEqual(exits[0].status, OrderStatus.FILLED)

    def all_events(self):
        return [json.loads(row) for row in (self.root / "events.jsonl").read_text().splitlines()]

    def venue_snapshot(self, base: dict, *, unknown: bool = False, offset: int) -> dict:
        """The REST read the native cache agrees with: open positions per side and each open order's venue ID."""
        orders = [{"symbol": "BTCUSDT", "orderId": str(order.venue_order_id)} for order in self.engine.cache.orders_open()]
        if unknown:
            orders.append({"symbol": "BTCUSDT", "orderId": "999999"})
        return {**base, "observed_ns": base["observed_ns"] + offset, "monotonic_ns": base["monotonic_ns"] + offset,
                "positions": self.venue_positions(), "orders": orders, "algo_orders": [], "clock": venue_clock()}

    def decided(self, gtd=False):
        """An entry of 0.003 at 90.00 (GTD: to a whole second 605 to 606 s ahead) that the source submits within its own
        native callback of the next mark price (DECIDING)."""
        def decide(mark):
            until = (mark.ts_event // 10**9 + 606) * 10**9
            self.source.submit_order(self.limit("0.003", "90.00", **(
                dict(time_in_force=TimeInForce.GTD, expire_time=until) if gtd else {})))
        self.source.decide = decide
        self.advance()
        self.engine.add_data([MarkPriceUpdate(self.iid, Price.from_str("100.00"), self.ts, self.ts)], None, False, True)
        self.engine.run(None, self.ts, None, True)
        self.engine.clear_data()
        [pending] = self.session.pending_entries
        self.assert_no_orders()
        return pending.order

    def assert_reopens_and_leaves_what_is_foreign(self):
        self.reader.release.set()
        base = {**self.reader.snapshot(["BTCUSDT"]), **moment()}
        now = base["observed_ns"]

        def judge(offset_ns, unknown=False):
            snapshot = self.venue_snapshot(base, unknown=unknown, offset=offset_ns)
            with patch("engine.live_venue.time.time_ns", return_value=now + offset_ns):
                live_connection.judge(self.session, self.engine.cache, snapshot)

        judge(0)  # no live bar since the reconnect: the feed's continuity is not shown yet
        self.assertEqual(set(self.session.connection.closed), {"unverified"})
        self.assertIsNone(self.session.connection.agreed)
        self.session.connection.bar_since_reconnect = True
        judge(1)
        self.assertEqual(self.session.connection.agreed, base["monotonic_ns"] + 1)
        judge(10**9)
        self.assertTrue(self.session.connection.closed)  # one second apart is not a native reconciliation cycle
        judge(31 * 10**9)
        self.assertEqual(self.session.connection.closed, {})
        # An order at the venue the cache does not know: entries close, and nothing is canceled.
        judge(32 * 10**9, unknown=True)
        self.assertEqual(set(self.session.connection.closed), {"foreign"})
        self.assertFalse(self.session.stopping)
        self.assertEqual([row["event"] for row in self.all_events() if row["event"].startswith("entries_")],
                         ["entries_closed", "entries_checking", "entries_opened", "entries_closed"])

    @with_deciding_source
    def test_an_entry_at_a_closed_gate_is_held_unsent_and_sent_once_when_it_reopens(self):
        observer = SimpleNamespace(session=self.session, cache=self.engine.cache)
        socket = SimpleNamespace(client_id="BINANCE", endpoint="binance-futures-user-streams",
                                 state=SocketState.DISCONNECTED)
        live_lifecycle.Observer._socket_state(observer, socket)
        entry = self.decided()  # the source decides while the gate is closed
        self.assertFalse(self.session.stopping or self.session.failed)
        [held] = self.session.pending_entries
        self.assertEqual(held.deadline_ns, self.ts + 60_000_000_000)
        self.assertIsNone(self.session.account_observation)
        self.assertEqual(self.reader.calls, [])
        commands.dispatch_entry(self.session)
        self.assertEqual(self.engine.cache.orders(), [])
        socket.state = SocketState.CONNECTED
        live_lifecycle.Observer._socket_state(observer, socket)
        self.session.connection.bar_since_reconnect = True
        self.reader.release.set()
        base = {**self.reader.snapshot(["BTCUSDT"]), **moment()}
        for offset in (0, 31 * 10**9):
            clock = Mock(wraps=time)  # live_venue's clock only: the observation the reopening starts reads now
            clock.time_ns.return_value = base["observed_ns"] + offset
            with patch("engine.live_venue.time", clock):
                live_connection.judge(self.session, self.engine.cache, self.venue_snapshot(base, offset=offset))
        self.assertTrue(live_connection.entries_open(self.session))
        self.finish_read(self.session.account_observation)
        commands.dispatch_entry(self.session)
        self.assertEqual(self.session.pending_entries, [])
        self.advance()
        self.assertEqual([order.client_order_id for order in self.engine.cache.orders()], [entry.client_order_id])
        self.assertEqual(self.engine.cache.order(entry.client_order_id).status, OrderStatus.ACCEPTED)
        events = self.all_events()
        names = [row["event"] for row in events]
        self.assertLess(names.index("entry_held"), names.index("entries_opened"))
        self.assertLess(names.index("entries_opened"), names.index("entry_released"))
        released = next(row for row in events if row["event"] == "entry_released")
        self.assertEqual(released["client_order_id"], str(entry.client_order_id))
        self.assertNotIn("entry_refused", names)
        self.assertEqual(live.strategy_runtime.FAILURES, [])

    @with_deciding_source
    @with_liquidity_consumption
    def test_disconnect_withdraws_the_entry_and_the_venue_expires_gtd(self):
        # cancel_reaches_venue=False: the withdrawal is lost, so only the venue's GTD expiry or a fill ends the entry.
        for disconnected, gtd, cancel_reaches_venue in (
                (False, True, True), (True, True, True), (True, False, True), (True, True, False), (True, False, False)):
            with self.subTest(disconnected=disconnected, gtd=gtd, cancel_reaches_venue=cancel_reaches_venue):
                self.doCleanups()
                self.setUp()
                entry = self.decided(gtd)
                self.assertIsInstance(self.session.account_observation.result, Future)
                self.finish_read(self.session.account_observation)
                commands.dispatch_entry(self.session)
                self.assertEqual(self.session.pending_entries, [])
                self.assertIsNone(self.session.account_observation)
                self.assertEqual(self.reader.calls, [("BTCUSDT",)])
                self.assertEqual(len(self.read_events("entry_verified")), 1)
                self.assertEqual(len(list(self.root.glob("entry-account-*.json"))), 1)

                # Only this quote crosses the entry; native L1 liquidity supplies .001.
                self.advance("89.00", "90.00", size="0.001")
                self.advance("100.00", "101.00", size="0.001", step=49_000_000)
                order = self.engine.cache.order(entry.client_order_id)
                self.assertEqual(order.status, OrderStatus.PARTIALLY_FILLED)
                self.assertEqual((order.quantity, order.filled_qty, order.leaves_qty),
                                 (Quantity.from_str("0.003"), Quantity.from_str("0.001"), Quantity.from_str("0.002")))
                self.assertEqual(len(self.engine.cache.orders()), 1)
                position = self.engine.cache.positions_open()[0]
                self.assertEqual(position.quantity, Quantity.from_str("0.001"))
                protection = self.source.order_factory.stop_market(
                    self.iid, OrderSide.SELL, position.quantity, Price.from_str("80.00"), reduce_only=True)
                self.source.submit_order(protection, position_id=position.id)
                self.advance("100.00", "101.00", size="0.001", step=10_000_000)
                self.assertEqual(self.engine.cache.order(protection.client_order_id).status, OrderStatus.ACCEPTED)
                observer = SimpleNamespace(session=self.session, cache=self.engine.cache)
                socket = SimpleNamespace(client_id="BINANCE", endpoint="binance-futures-user-streams",
                                         state=SocketState.DISCONNECTED)
                if disconnected:
                    if not cancel_reaches_venue:
                        self.session.cancel_entries = Mock()
                    live_lifecycle.Observer._socket_state(observer, socket)
                    self.assertTrue(self.source.is_running())
                    self.session.node.handle().stop.assert_not_called()
                    self.assertFalse(self.session.failed or self.session.stopping)
                    self.assertEqual(set(self.session.connection.closed), {"disconnected"})
                    self.advance("100.00", "101.00", size="0.001", step=10_000_000)
                self.advance("100.00", "101.00", size="0.001", step=606_000_000_000)
                withdrawn = disconnected and cancel_reaches_venue
                self.assertEqual(self.engine.cache.order(entry.client_order_id).status,
                                 OrderStatus.CANCELED if withdrawn else OrderStatus.EXPIRED if gtd
                                 else OrderStatus.PARTIALLY_FILLED)
                self.assertEqual(self.engine.cache.positions_open()[0].quantity, Quantity.from_str("0.001"))
                self.assertEqual(self.engine.cache.order(protection.client_order_id).status, OrderStatus.ACCEPTED)
                if disconnected:
                    if not gtd:
                        self.advance("88.00", "89.00", size="0.002", step=5_000_000)
                        self.assertEqual(self.engine.cache.order(entry.client_order_id).status,
                                         OrderStatus.CANCELED if withdrawn else OrderStatus.FILLED)
                    socket.state = SocketState.CONNECTED
                    live_lifecycle.Observer._socket_state(observer, socket)
                    self.assertTrue(self.session.account_verified)
                    self.assertEqual(set(self.session.connection.closed), {"unverified"})
                    if withdrawn and gtd:
                        self.assert_reopens_and_leaves_what_is_foreign()
                        self.advance("100.00", "101.00", size="0.001", step=10_000_000)
                        self.assertEqual(self.engine.cache.order(protection.client_order_id).status, OrderStatus.ACCEPTED)
                self.assertEqual(live.strategy_runtime.FAILURES, [])

    def test_a_source_that_stops_itself_enters_the_stop_path_and_is_closed(self):
        for action in ("stop", "fault", "degrade"):
            with self.subTest(action=action):
                self.doCleanups()
                self.setUp()
                self.owned_position()
                observer = SimpleNamespace(session=self.session, last_query=live.time.monotonic(), cache=self.engine.cache)
                live_lifecycle.Observer.observe(observer)
                self.assertFalse(self.session.stopping)
                getattr(self.source, action)()
                self.assertFalse(self.source.is_running())
                live_lifecycle.Observer.observe(observer)
                self.assertTrue(self.session.stopping and self.session.failed)
                live_lifecycle.Observer.observe(observer)  # the STOP path closes what Binance still holds
                self.advance("95.00", "96.00")
                self.assertEqual(self.engine.cache.positions_open(), [])
                self.assertEqual([row.get("reason") for row in self.read_events("stopping")], ["source_not_running"])
