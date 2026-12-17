"""engine.protection: one stop-coverage judgment, and Paper and Live apply it to the native cache; Live's source sees
MARK and funding at the replay's cadence and is refused at once outside the contract."""

import gc
import hashlib
from decimal import Decimal
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
from unittest.mock import Mock

from nautilus_trader.backtest import BacktestEngine, BacktestEngineConfig
from nautilus_trader.common import LoggerConfig, LogLevel
from nautilus_trader.model import (ClientOrderId, FundingRateUpdate, InstrumentId, MarkPriceUpdate, OrderSide,
                                   OrderStatus, OrderType, PositionId, Price, Quantity, TraderId)

from engine import live, live_source as live_source_runtime, paper_journal, paper_recorder, strategy as strategy_runtime
from engine.order_rules import stops_held
from engine.protection import ALLOWANCE_NS, LIVE_DETECTION_NS, Gaps, Order, filling, of_position, stop_quantity
from engine.run import ACCOUNT_CONTRACT, add_venue
from tests.engine import test_fill_model as fixture
from tests.engine.test_order_rules import Probe
from tests.engine.test_live_venue import MARKET_DAY

MINUTE_NS = 60_000_000_000
NONE = (Decimal(0), False)  # engine.protection.filling of a position no stop is closing


def stop(side="SELL", kind="STOP_MARKET", reduce_only=True, status="ACCEPTED", leaves="1", filled="0"):
    return Order(side, kind, reduce_only, status, Decimal(leaves), Decimal(filled))


class RestoredCacheTests(unittest.TestCase):
    """A cache loaded from its database (Paper's recovery, Live's restart) lists only a position's filled orders in
    orders_for_position (rc7 Cache.build_index; native probe 2026-11-17,
    docs/plans/paper-recovery-open-orders-20261117.zh.md): its unfilled stop is linked by Cache.position_id alone."""

    @staticmethod
    def restored():
        iid = InstrumentId.from_str("BTCUSDT-PERP.BINANCE")
        position = SimpleNamespace(id=PositionId("P-1"), instrument_id=iid)
        entry = SimpleNamespace(client_order_id=ClientOrderId("entry"), instrument_id=iid, side=OrderSide.BUY,
                                order_type=OrderType.LIMIT, is_reduce_only=False, status=OrderStatus.FILLED,
                                leaves_qty=Quantity.from_str("0"), filled_qty=Quantity.from_str("1"), is_closed=True)
        stop_order = SimpleNamespace(client_order_id=ClientOrderId("stop"), instrument_id=iid, side=OrderSide.SELL,
                                     order_type=OrderType.STOP_MARKET, is_reduce_only=True,
                                     status=OrderStatus.ACCEPTED, leaves_qty=Quantity.from_str("1"),
                                     filled_qty=Quantity.from_str("0"), is_closed=False, venue_order_id="1",
                                     venue_order_ids=["1"])
        other = SimpleNamespace(client_order_id=ClientOrderId("other"))
        links = {"entry": position.id, "stop": position.id, "other": PositionId("P-2")}
        cache = Mock()
        cache.orders_for_position.return_value = [entry]
        cache.orders_open.return_value = [stop_order, other]
        cache.orders_inflight.return_value = []
        cache.position_id.side_effect = lambda client_order_id: links.get(str(client_order_id))
        return cache, position

    def test_an_unfilled_stop_linked_to_its_position_covers_it(self):
        cache, position = self.restored()
        self.assertEqual(stop_quantity(Decimal(1), of_position(cache, position)), Decimal(1))

    def test_an_accepted_stop_whose_venue_order_was_replaced_has_triggered(self):
        """#5482: all rc7's Binance adapter shows of a trigger is the matching order's ID after the conditional's."""
        for name, ids, matching in (("replaced", ["1", "2"], ()), ("its acceptance never heard", ["2"], {"2"})):
            with self.subTest(name=name):
                cache, position = self.restored()
                stop_order = cache.orders_open.return_value[0]
                stop_order.venue_order_ids, stop_order.venue_order_id = ids, ids[-1]
                orders = of_position(cache, position, matching)
                self.assertEqual(stop_quantity(Decimal(1), orders), 0)
                self.assertEqual(filling(Decimal(1), orders), (Decimal(0), True))

    def test_order_rule_3_counts_the_restored_stop(self):
        cache, position = self.restored()
        self.assertEqual(stops_held(cache, position.id), Decimal(1))


class JudgmentTests(unittest.TestCase):
    def test_only_resting_reduce_only_stops_on_the_closing_side_count(self):
        self.assertEqual(stop_quantity(Decimal(1), [stop(), stop(kind="TRAILING_STOP_LIMIT")]), Decimal(2))
        for name, order in {"triggered": stop(status="TRIGGERED"), "partly filled": stop(status="PARTIALLY_FILLED"),
                            "pending cancel": stop(status="PENDING_CANCEL"), "opening side": stop(side="BUY"),
                            "not reduce-only": stop(reduce_only=False), "limit": stop(kind="LIMIT")}.items():
            with self.subTest(name=name):
                self.assertEqual(stop_quantity(Decimal(1), [order]), 0)
        self.assertEqual(stop_quantity(Decimal(-1), [stop(side="BUY", leaves="0.4")]), Decimal("0.4"))
        self.assertEqual(stop_quantity(Decimal(0), [stop()]), 0)

    def test_a_gap_is_reported_once_after_the_allowance(self):
        gaps = Gaps()
        self.assertEqual(gaps.update(0, {"P": NONE}), [])
        self.assertEqual(gaps.update(ALLOWANCE_NS, {"P": NONE}), [])
        self.assertEqual(gaps.update(ALLOWANCE_NS + 1, {"P": NONE}), ["P"])
        self.assertEqual(gaps.update(2 * ALLOWANCE_NS, {"P": NONE}), [])
        self.assertEqual(gaps.update(3 * ALLOWANCE_NS, {}), [])  # covered: the next gap starts afresh
        self.assertEqual(gaps.update(4 * ALLOWANCE_NS, {"P": NONE}), [])
        self.assertEqual(gaps.update(5 * ALLOWANCE_NS + 1, {"P": NONE}), ["P"])

    def test_what_the_stops_have_filled_and_whether_they_are_closing_the_whole_position(self):
        closing, done = (stop(kind="STOP_LIMIT", status="PARTIALLY_FILLED", leaves="3", filled="2"),
                         stop(status="FILLED", leaves="0", filled="5"))
        self.assertEqual(filling(Decimal(3), [closing]), (Decimal(2), True))
        self.assertEqual(filling(Decimal(4), [closing, stop(), done]), (Decimal(7), True), "with a resting and a finished one")
        self.assertEqual(filling(Decimal(3), [stop(status="TRIGGERED", leaves="3")]), (Decimal(0), True))
        for name, held, order, filled in (
                ("too small", 4, closing, 2), ("other side", -3, closing, 0), ("resting", 2, stop(), 0),
                ("finished", 1, done, 5), ("pending cancel", 1, stop(status="PENDING_CANCEL", filled="1"), 1),
                ("target", 1, stop(kind="LIMIT", status="PARTIALLY_FILLED", filled="1"), 0)):
            with self.subTest(name=name):
                self.assertEqual(filling(Decimal(held), [order]), (Decimal(filled), False))

    def test_each_stop_fill_of_a_closing_position_starts_the_gap_again(self):
        """#5474: closing over several minutes is no gap; one minute without a fill is."""
        gaps, minute = Gaps(), ALLOWANCE_NS
        for at in range(4):
            self.assertEqual(gaps.update(at * minute, {"P": (Decimal(at), True)}), [])
        self.assertEqual(gaps.update(4 * minute, {"P": (Decimal(3), True)}), [])
        self.assertEqual(gaps.update(4 * minute + 1, {"P": (Decimal(3), True)}), ["P"])
        self.assertEqual(gaps.update(5 * minute, {"P": (Decimal(4), True)}), [], "a new fill, a new gap")
        self.assertEqual(gaps.update(6 * minute + 1, {"P": (Decimal(4), True)}), ["P"])

    def test_only_a_new_fill_starts_the_gap_again(self):
        late = ALLOWANCE_NS + 1
        for name, since, first in (("restored from disk", {"P": 0}, None), ("before the stops held it all", {}, False)):
            with self.subTest(name=name):
                gaps = Gaps()
                gaps.since = since
                if first is not None:
                    self.assertEqual(gaps.update(0, {"P": (Decimal(2), first)}), [])
                self.assertEqual(gaps.update(late, {"P": (Decimal(2), True)}), ["P"])

    def test_only_a_closing_stop_waits_for_the_next_bar_to_arrive(self):
        late = ALLOWANCE_NS + LIVE_DETECTION_NS
        for found, reported in ((NONE, ALLOWANCE_NS + 1), ((Decimal(1), False), ALLOWANCE_NS + 1),
                                ((Decimal(0), True), late + 1), ((Decimal(1), True), late + 1)):
            with self.subTest(found=found):
                gaps = Gaps(bar_delay_ns=LIVE_DETECTION_NS)
                self.assertEqual(gaps.update(0, {"P": found}), [])
                self.assertEqual(gaps.update(reported - 1, {"P": found}), [])
                self.assertEqual(gaps.update(reported, {"P": found}), ["P"])


class PaperProtectionTests(unittest.TestCase):
    def test_paper_journals_an_unprotected_position_once_by_event_time(self):
        engine = BacktestEngine(BacktestEngineConfig(trader_id=TraderId(ACCOUNT_CONTRACT["trader_id"]),
                                                     logging=LoggerConfig(stdout_level=LogLevel.ERROR)))
        try:
            add_venue(engine, fixture.fees())
            engine.add_instrument(fixture.INSTRUMENT)
            engine.add_strategy(Probe({2: lambda s: s.submit_order(s.limit(price="99.50"))}))
            ts = [fixture.START + (index + 1) * MINUTE_NS - 1_000_000 for index in range(4)]
            engine.add_data([fixture.Bar(fixture.BAR_TYPE, *[Price.from_str(v) for v in fixture.FLAT],
                                         fixture.Quantity.from_str("40.000"), at, at) for at in ts])
            engine.run()
            now = [0]
            recorder = SimpleNamespace(cache=engine.cache, gaps=Gaps(),
                                       clock=SimpleNamespace(timestamp_ns=lambda: now[0]))
            journalled = []
            with mock.patch.object(paper_journal, "journal", lambda kind, **fields: journalled.append((kind, fields))):
                for now[0] in (0, ALLOWANCE_NS, ALLOWANCE_NS + 1, 3 * ALLOWANCE_NS):
                    paper_recorder.Recorder._protection(recorder)
            self.assertEqual([(kind, fields["position"], fields["stop_quantity"], fields["since_ns"])
                              for kind, fields in journalled], [("protection_gap", "0.500", "0", 0)])
        finally:
            engine.dispose()


class LiveContractTests(unittest.TestCase):
    SOURCE = '''from nautilus_trader.trading import Strategy
class Source(Strategy):
    def __init__(self, instrument_id, bar_type, **kwargs):
        super().__init__()
        self.observed = []
    def on_mark_price(self, update):
        self.observed.append(("mark", update.ts_event))
    def on_funding_rate(self, update):
        self.observed.append(("funding", update.ts_event))
    def replay_diagnostics(self):
        return {}
    def replay_integrity_findings(self, orders_denied_or_rejected=False):
        return []
'''

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name)
        live.strategy_runtime.begin_run(self.output, {"Metrics": {"AAAUSDT-PERP.BINANCE"}})
        path, universe = self.output / "source.py", self.output / "universe.json"
        path.write_text(self.SOURCE)
        universe.write_text('{"membership":{"AAAUSDT":[[0,9999999999999999999]]}}')
        manifest = dict(run_id="contract", symbols=["AAAUSDT"], strategy_file=str(path), account_id="BINANCE-001",
                        universe_file=str(universe), universe_sha256=hashlib.sha256(universe.read_bytes()).hexdigest(),
                        source=dict(entry_class="Source", source_sha256=hashlib.sha256(self.SOURCE.encode()).hexdigest()),
                        config=dict(environment="live", duration_seconds=3600, drawdown_brake="0.15"), market=dict(market_day=MARKET_DAY))
        self.session = live.Session(manifest, self.output, "run", account_verified=True)
        self.session.node = Mock()
        self.session.sources = live_source_runtime.live_source(live.source_for_run(manifest), self.session)
        self.source = self.session.sources["AAAUSDT"]

    def tearDown(self):
        self.session.node = self.source = None
        self.session.sources = {}
        live.strategy_runtime.STRATEGIES.clear()
        gc.collect()
        live.strategy_runtime.clear_failures()

    def test_the_source_sees_the_first_mark_of_each_minute_and_one_update_per_settlement(self):
        iid, minute = fixture.INSTRUMENT_ID, (live.time.time_ns() // MINUTE_NS + 2) * MINUTE_NS
        for at in (minute, minute + 1, minute + MINUTE_NS):
            self.source.on_mark_price(MarkPriceUpdate(iid, Price.from_str("100.00"), at, at))
        settlement = minute + 8 * 60 * MINUTE_NS
        for at, following in ((minute, settlement), (minute + 1, settlement),
                              (settlement + 1, settlement + 8 * 60 * MINUTE_NS)):
            self.source.on_funding_rate(FundingRateUpdate(iid, Decimal("0.0001"), at, at, None, following))
        self.assertEqual(self.source.observed, [("mark", minute), ("mark", minute + MINUTE_NS),
                                                ("funding", settlement)])

    def test_a_subscription_outside_the_contract_raises_at_once(self):
        with self.assertRaisesRegex(Exception, "SUBSCRIPTION_OUTSIDE_CONTRACT"):
            self.source.subscribe_quotes(fixture.INSTRUMENT_ID)
        self.assertEqual(strategy_runtime.BREACHES, [])
