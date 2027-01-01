"""The Live evidence pack records the market rows the source receives (engine.realtime.MarketRows) and the native reports in the replay's own form; a
failed write never changes the run. Live warms its source at T from Binance's klines as replay and Paper do
(engine.history), offline here: a BacktestEngine drives the Live wrapper and synthetic klines stand in for
Binance's."""

from decimal import Decimal
import gc
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from nautilus_trader.backtest import BacktestEngine, BacktestEngineConfig
from nautilus_trader.common import LoggerConfig, LogLevel
from nautilus_trader.model import (
    Bar, BarType, CustomData, MarkPriceUpdate, Price, Quantity, Venue,
)
from nautilus_trader.persistence import DataCatalogConfig

from engine import flow, history, live, live_lifecycle, live_source as live_source_runtime, realtime, warmup, warmup_read, warmup_venue
from engine.config import Refusal
from engine.live_evidence import EVIDENCE, MARKET, Evidence
from engine.report import ORDER_EVENTS, write_order_events, write_reports
from engine.run import add_venue
from engine.strategy import Metrics, metrics_data_type
from live import compare
from tests.engine import test_fill_model as fixture
from tests.engine.test_live import SOURCE
from tests.engine.test_live_venue import MARKET_DAY
from tests.engine.helpers import READ_WAIT_S

MINUTE_NS = 60_000_000_000
HOUR_NS = 3600 * 10**9


def rows(output: Path) -> list[dict]:
    path = output / EVIDENCE / MARKET
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def bar(ts: int, close="100.00") -> Bar:
    prices = [Price.from_str(value) for value in ("100.00", "101.00", "99.00", close)]
    return Bar(fixture.BAR_TYPE, *prices, Quantity.from_str("40.000"), ts, ts)


class Twice(fixture.Orders):
    """Two bracket cycles, each its own HEDGING position."""

    def on_bar(self, bar):
        self.count += 1
        if self.count in (2, 6):
            self.count, kept = 1, self.count
            super().on_bar(bar)
            self.count = kept


class LiveEvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name)

    def session(self, extra=""):
        path, universe = self.output / "source.py", self.output / "universe.json"
        text = SOURCE + '''    def on_start(self):
        from nautilus_trader.model import BarType
        self.observed.append("start")
        self.subscribe_bars(BarType.from_str("AAAUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"))
''' + extra
        path.write_text(text)
        universe.write_text('{"membership":{"AAAUSDT":[[0,9999999999999999999]]}}')
        manifest = dict(run_id="evidence", symbols=["AAAUSDT"], strategy_file=str(path), account_id="BINANCE-001",
                        universe_file=str(universe), universe_sha256=hashlib.sha256(universe.read_bytes()).hexdigest(),
                        source=dict(entry_class="Source", source_sha256=hashlib.sha256(text.encode()).hexdigest()),
                        config=dict(environment="live", duration_seconds=3600, drawdown_brake="0.15"), market=dict(market_day=MARKET_DAY))
        session = live.Session(manifest, self.output, "run", account_verified=True)
        session.node = Mock()
        return session, live.source_for_run(manifest)

    def test_the_bars_the_source_receives_are_recorded_as_paper_journals_them(self):
        live.strategy_runtime.begin_run(self.output, {"Metrics": {"AAAUSDT-PERP.BINANCE"}})
        session, loaded = self.session()
        session.sources = live_source_runtime.live_source(loaded, session)
        [source] = session.sources.values()
        engine = BacktestEngine(BacktestEngineConfig(logging=LoggerConfig(stdout_level=LogLevel.ERROR)))
        try:
            add_venue(engine, fixture.fees())
            engine.add_instrument(fixture.INSTRUMENT)
            engine.add_strategy(source)
            # The source starts at T and hears the minutes after it (engine.history).
            first = history.STATES[str(source.strategy_id)]["at"] + MINUTE_NS - 1_000_000
            engine.add_data([bar(first), bar(first + MINUTE_NS, close="100.50")])
            engine.run()
            self.assertEqual(source.observed, ["start", "bar", "bar"])
            session.evidence.flush()
            recorded = rows(self.output)
            self.assertEqual([(row["kind"], row["ts_event"], row["close"]) for row in recorded],
                             [("bar", first, "100.00"), ("bar", first + MINUTE_NS, "100.50")])
            self.assertEqual({key: value for key, value in recorded[0].items() if key != "wall_ns"}, {
                "kind": "bar", "instrument_id": str(fixture.INSTRUMENT_ID),
                "ts_event": first, "ts_init": first, "open": "100.00", "high": "101.00", "low": "99.00",
                "close": "100.00", "volume": "40.000"})
            # A metrics row the source receives (engine.metrics), though it defines no on_data, a missing ratio null.
            iid = str(fixture.INSTRUMENT_ID)
            metered = Metrics(fixture.INSTRUMENT_ID, Decimal("97897.5650000000000000"), Decimal("3.6904000000000000"),
                              None, Decimal("3.0900000000000000"), first, first + 5 * MINUTE_NS)
            source.on_data(CustomData(metrics_data_type(iid), metered))
            session.evidence.flush()
            self.assertEqual({key: value for key, value in rows(self.output)[-1].items() if key != "wall_ns"}, {
                "kind": "metrics", "instrument_id": iid, "ts_event": first,
                "sum_open_interest": "97897.5650000000000000", "count_toptrader_long_short_ratio": "3.6904000000000000",
                "sum_toptrader_long_short_ratio": None, "count_long_short_ratio": "3.0900000000000000"})
            # An unsubscribe of metrics the source followed is recorded: live compare expects no row after it.
            source.subscribe_data(metrics_data_type(iid))
            source.unsubscribe_data(metrics_data_type(iid))
            source.unsubscribe_data(metrics_data_type(iid))  # no longer followed: nothing to record
            session.evidence.flush()
            self.assertEqual([{key: value for key, value in row.items() if key != "wall_ns"}
                              for row in rows(self.output)[3:]],
                             [{"kind": "metrics_unsubscribed", "instrument_id": iid}])
            # After a stop request the source hears no further bar or row, and none is recorded as received.
            (self.output / "STOP").write_text("")
            source.on_bar(bar(first + 2 * MINUTE_NS))
            source.on_data(CustomData(metrics_data_type(iid), metered))
            self.assertEqual(len(rows(self.output)), 4)
            self.assertEqual(source.observed, ["start", "bar", "bar"])
        finally:
            engine.dispose()
            session.node, session.sources = None, {}
            source = engine = None
            live.strategy_runtime.STRATEGIES.clear()
            gc.collect()
            live.strategy_runtime.clear_failures()

    def test_a_klines_trades_follow_it_and_decide_as_it(self):
        """engine.flow in Live: served for the run's contracts, handed right after its kline whatever came between, on a
        source without on_bar too, and what the source submits on it is decided on that kline's type."""
        iid, kind = str(fixture.INSTRUMENT_ID), f"{fixture.INSTRUMENT_ID}-5-MINUTE-LAST-EXTERNAL"
        for handles_bars in (True, False):
            text = SOURCE if handles_bars else SOURCE.replace("def on_bar(", "def other(")
            with self.subTest(handles_bars=handles_bars), patch(f"{__name__}.SOURCE", text):
                live.strategy_runtime.begin_run(self.output, dict.fromkeys(("Metrics", flow.KIND), {iid}))
                session, loaded = self.session(f'''        from nautilus_trader.model import DataType
        self.subscribe_bars(BarType.from_str("{kind}"))
        self.subscribe_data(DataType("BinanceBar", metadata={{"bar_type": "{kind}"}}))
    WARMUP = {{"5-MINUTE": 0}}
    def on_data(self, data):
        self.observed.append(("flow", data.data.ts_event, str(self.decided())))
''')
                with unittest.mock.patch.object(warmup_read, "preread_source"):
                    session.sources = live_source_runtime.live_source(loaded, session)
                [source] = session.sources.values()
                engine = BacktestEngine(BacktestEngineConfig(logging=LoggerConfig(stdout_level=LogLevel.ERROR)))
                try:
                    add_venue(engine, fixture.fees())
                    engine.add_instrument(fixture.INSTRUMENT)
                    engine.add_strategy(source)
                    source.decided = lambda session=session: session.deciding.bar_type
                    start = history.STATES[str(source.strategy_id)]["at"]
                    close = -(-(start + 1) // (5 * MINUTE_NS)) * 5 * MINUTE_NS
                    at = close - 1_000_000
                    five = bar(at)
                    five = Bar(BarType.from_str(kind), five.open, five.high, five.low, five.close, five.volume, at, at)
                    data = flow.of_kline(five, [0] * 7 + ["4000.0", 12, "10.000", "1000.0"])
                    minutes = [bar(stamp) for stamp in range(start + MINUTE_NS - 1_000_000, close, MINUTE_NS)]
                    engine.add_data([*minutes[:-1], five, data, minutes[-1]])
                    engine.run()
                    self.assertEqual(source.observed, ["start", *["bar"] * (len(minutes) + 1) * handles_bars,
                                                       ("flow", at, kind)])
                    session.evidence.flush()
                    self.assertEqual({row["kind"] for row in rows(self.output)} - {"warmup"}, {"bar"})  # not evidence
                finally:
                    engine.dispose()
                    session.node, session.sources = None, {}
                    source = engine = None
                    live.strategy_runtime.STRATEGIES.clear()
                    gc.collect()
                    live.strategy_runtime.clear_failures()

    def warm(self, klines, minutes):
        """Run the Live wrapper of a source declaring three minutes and two quarters of history through its T,
        Binance's klines replaced by `klines`, then feed live minute bars closing `minutes` after T."""
        live.strategy_runtime.begin_run(self.output, {"Metrics": {"AAAUSDT-PERP.BINANCE"}})
        session, loaded = self.session('''    WARMUP = {"1-MINUTE": 3, "15-MINUTE": 2}
    def on_historical_bars(self, bars):
        self.observed.append((str(bars[0].bar_type).split("-", 2)[2], [bar.ts_event for bar in bars]))
''')
        with unittest.mock.patch.object(warmup_read, "preread_source"):  # Binance is `klines` here, at T
            session.sources = live_source_runtime.live_source(loaded, session)
        [source] = session.sources.values()
        engine = BacktestEngine(BacktestEngineConfig(logging=LoggerConfig(stdout_level=LogLevel.ERROR),
                                                     catalogs=[DataCatalogConfig(path=str(session.catalog()))]))
        state = history.STATES[str(source.strategy_id)]
        at = state["at"]

        def feed(data, until):
            engine.add_data(data, None, False, True)
            engine.run(None, until, None, True)
            engine.clear_data()

        try:
            add_venue(engine, fixture.fees())
            engine.add_instrument(fixture.INSTRUMENT)
            engine.add_actor(warmup_venue.WarmupActor())
            engine.add_strategy(source)
            # Binance is `klines` alone: the prime's row reads fail, so the first live minute subscribes at T + 3 s
            with unittest.mock.patch.object(warmup_read.klines, "bars", klines), \
                    unittest.mock.patch.object(warmup_read.klines, "rows", side_effect=OSError("no network in tests")):
                settled = at + warmup_venue.SETTLE_NS  # the backtest clock fires timers up to its last data
                feed([MarkPriceUpdate(fixture.INSTRUMENT_ID, Price.from_str("100.00"), ts, ts) for ts in (at, settled)],
                     settled)
                if state["thread"]:
                    state["thread"].exception(READ_WAIT_S)
            for second in range(1, 30):
                ts = at + warmup_venue.SETTLE_NS + second * 200_000_000
                feed([MarkPriceUpdate(fixture.INSTRUMENT_ID, Price.from_str("100.00"), ts, ts)], ts)
            for offset in minutes:
                feed([bar(at + offset - 1_000_000)], at + offset - 1_000_000)
            events = [json.loads(line) for line in (self.output / "events.jsonl").read_text().splitlines()]
            return at, list(source.observed), session, events
        finally:
            engine.dispose()
            session.node, session.sources = None, {}
            source = engine = None
            live.strategy_runtime.STRATEGIES.clear()
            gc.collect()
            live.strategy_runtime.clear_failures()

    def test_binances_time_for_each_closed_kline_goes_to_the_pack_each_observer_tick(self):
        """The side connection's events (engine.kline_events) reach market.jsonl on the node's thread, as Paper
        journals them, so `live compare` reads late bars by the same rule."""
        session, _ = self.session()
        session.kline_events = SimpleNamespace(drain=Mock(side_effect=[[("AAAUSDT-PERP.BINANCE", 59_999_000_000,
                                                                         60_005_000_000)], []]),
                                               drain_states=Mock(side_effect=[[("up", 58_000_000_000, None)],
                                                                              [("down", 61_000_000_000, "closed")]]))
        observer = live_lifecycle.Observer(session)
        observer.observe = Mock()
        observer.tick(None)
        observer.tick(None)
        self.assertEqual([{key: value for key, value in row.items() if key != "wall_ns"} for row in rows(self.output)],
                         [{"kind": "kline_socket", "state": "up", "at_ns": 58_000_000_000},
                          {"kind": "kline_events", "ts_event": 59_999_000_000, "sent_ms": [["AAAUSDT", 6]]},
                          {"kind": "kline_socket", "state": "down", "at_ns": 61_000_000_000, "reason": "closed"}])
        self.assertEqual(observer.observe.call_count, 2)

    def test_an_exception_out_of_the_observers_start_or_a_socket_event_ends_the_run(self):
        """#6934: Nautilus logs it and goes on."""
        for name, broken in (("on_start", "engine.live_lifecycle.record_missed"),
                             ("on_socket_state", "engine.live_connection.on_socket_state")):
            session, _ = self.session()
            session.node, session.account_verified = Mock(), True
            observer = live_lifecycle.Observer(session)
            args = () if name == "on_start" else (SimpleNamespace(client_id="BINANCE", endpoint="e", state="s"),)
            with self.subTest(name), patch(broken, side_effect=RuntimeError("broken")), \
                    patch.object(session, "cancel_entries") as cancelled, patch.object(session, "begin_stop") as stopped:
                getattr(observer, name)(*args)
                stopped.assert_called_once_with("observer_failure")
                cancelled.assert_called_once_with("observer_failure")
                session.node.handle().stop.assert_called_once()

    def test_live_warms_its_source_at_t_from_binance_klines_before_on_start(self):
        def klines(instrument_id, period, first_open, end, precisions, proxy_url, get=None, base=None):
            step = warmup.period_ns(period)
            kind = warmup.bar_type(instrument_id, period)
            prices = [Price.from_str(value) for value in ("100.00", "101.00", "99.00", "100.00")]
            return [Bar(kind, *prices, Quantity.from_str("40.000"), opened + step - 1_000_000, opened + step - 1_000_000)
                    for opened in range(first_open, end - step + 2_000_000, step)]

        at, observed, session, events = self.warm(klines, (MINUTE_NS, 2 * MINUTE_NS))
        quarter = 15 * MINUTE_NS
        floor = at // quarter * quarter
        self.assertEqual(observed, [
            ("1-MINUTE-LAST-EXTERNAL", [at - 3 * MINUTE_NS + MINUTE_NS * index - 1_000_000 for index in (1, 2, 3)]),
            ("15-MINUTE-LAST-EXTERNAL", [floor - quarter - 1_000_000, floor - 1_000_000]),
            "start", "bar", "bar"])
        self.assertFalse(session.failed or session.stopping)
        self.assertEqual([event["at_ns"] for event in events if event["event"] == "warmup"], [at])
        # Each history the source received goes to the pack as Paper journals it: one digest per period.
        session.evidence.flush()
        recorded = rows(self.output)
        self.assertEqual([row["kind"] for row in recorded], ["warmup"] * 2 + ["bar"] * 2)
        self.assertEqual([(row["period"], row["bars"], row["first_ts_event"], row["last_ts_event"])
                          for row in recorded[:2]],
                         [("1-MINUTE", 3, at - 2 * MINUTE_NS - 1_000_000, at - 1_000_000),
                          ("15-MINUTE", 2, floor - quarter - 1_000_000, floor - 1_000_000)])

    def test_live_refuses_a_start_whose_history_or_first_minute_does_not_hold(self):
        def short(instrument_id, period, first_open, end, precisions, proxy_url, get=None, base=None):
            raise Refusal("WARMUP_INSUFFICIENT", "Binance holds fewer bars")

        def whole(instrument_id, period, first_open, end, precisions, proxy_url, get=None, base=None):
            step = warmup.period_ns(period)
            prices = [Price.from_str(value) for value in ("100.00", "101.00", "99.00", "100.00")]
            return [Bar(warmup.bar_type(instrument_id, period), *prices, Quantity.from_str("40.000"),
                        opened + step - 1_000_000, opened + step - 1_000_000)
                    for opened in range(first_open, end - step + 2_000_000, step)]

        for klines, minutes, code in ((short, (), "WARMUP_INSUFFICIENT"),
                                      (whole, (2 * MINUTE_NS,), "WARMUP_NOT_ADJACENT")):
            with self.subTest(code=code):
                _, observed, session, events = self.warm(klines, minutes)
                refused = [event for event in events if event["event"] == "warmup_refused"]
                self.assertEqual([event["code"] for event in refused], [code])
                self.assertTrue(session.failed and session.stopping)
                self.assertEqual("start" in observed, code == "WARMUP_NOT_ADJACENT")
                (self.output / "events.jsonl").unlink()
                (self.output / "evidence").exists() and __import__("shutil").rmtree(self.output / "evidence")

    def test_reports_from_the_live_cache_equal_the_replays_own(self):
        with fixture.native_engine(Twice("long")) as engine:
            engine.add_data([item for index, ts in enumerate(fixture.closes(16))
                             for item in fixture.minute(ts, fixture.FLAT if index < 2 else fixture.LOW_NEARER)])
            engine.run()
            self.assertEqual(len(engine.cache.positions_closed()), 2)
            replay = self.output / "replay"
            replay.mkdir()
            write_reports(replay, engine.cache, engine.generate_orders_report(), engine.generate_fills_report(),
                          engine.generate_positions_report(), engine.generate_account_report(venue=Venue("BINANCE")))
            write_order_events(engine.cache.orders(), replay / ORDER_EVENTS)
            failures = Mock()
            Evidence(self.output, failures).reports(engine.cache, Venue("BINANCE"))
            failures.assert_not_called()
            [written] = list((self.output / EVIDENCE).iterdir())
            self.assertTrue(written.name.startswith("reports-"))
            for name in ("orders.csv", "fills.csv", "positions.csv", "account.csv", ORDER_EVENTS):
                self.assertEqual((written / name).read_bytes(), (replay / name).read_bytes(), name)
            self.assertEqual(len((written / "fills.csv").read_text().splitlines()), 5)

    def test_a_kline_received_late_is_recorded_while_entries_are_already_closed(self):
        """Re-judge C-142 (user 2026-11-21, 「批准」): a kline longer than a minute received more than AGGREGATE_LATE_NS
        after its close is a late_aggregate row (its OHLCV is not), so `live compare` can attribute what the source
        decided on it, even when a missing bar closed entries before."""
        session, _ = self.session()
        session.connection.closed["bars_missing"] = 0.0
        kind = BarType.from_str(f"{fixture.INSTRUMENT_ID}-1-HOUR-LAST-EXTERNAL")
        stamped = HOUR_NS - 1_000_000  # Binance's kline, 1 ms before its close
        hour = Bar(kind, *[Price.from_str("100.00")] * 4, Quantity.from_str("40.000"), stamped, stamped)
        source = SimpleNamespace(_live=session, _live_symbol="BTCUSDT")
        with patch.object(live_source_runtime.live_bars, "flat_after_gap", return_value=False):
            for late in (0, 1):  # not yet late, then late
                with patch.object(realtime.time, "time_ns", return_value=HOUR_NS + realtime.AGGREGATE_LATE_NS + late):
                    live_source_runtime._gated("on_bar", None)(source, hour)
            live_source_runtime._gated("on_bar", None)(source, bar(HOUR_NS))
        session.evidence.flush()
        self.assertEqual([{key: value for key, value in row.items() if key not in ("wall_ns", "open", "high", "low",
                                                                                    "close", "volume", "ts_init")}
                          for row in rows(self.output)],
                         [{"kind": "late_aggregate", "bar_type": str(kind), "ts_event": stamped},
                          {"kind": "bar", "instrument_id": str(fixture.INSTRUMENT_ID), "ts_event": HOUR_NS}])

    def test_market_rows_are_on_the_disk_before_the_runs_next_journal_line(self):
        """#6874: they wait for the observer's tick, so a slow disk holds no bar or order; a crash after an order's line
        still leaves the bar that caused it. A close's first bar does not wait: it ends the window a killed run is compared
        in (live.compare.window), and what differs in the window's last minute is its end's."""
        session, _ = self.session()
        for close, there in ((MINUTE_NS, 1), (MINUTE_NS, 1), (2 * MINUTE_NS, 3), (2 * MINUTE_NS, 3), (MINUTE_NS, 5), (2 * MINUTE_NS, 5)):
            session.evidence.market("bar", bar(close))
            self.assertEqual(len(rows(self.output)), there)
        session.event("order_intent")
        self.assertEqual([row["ts_event"] for row in rows(self.output)], [MINUTE_NS] * 2 + [2 * MINUTE_NS] * 2 + [MINUTE_NS, 2 * MINUTE_NS])

    def test_a_row_a_killed_process_cut_short_takes_no_other_with_it(self):
        session, _ = self.session()
        (self.output / EVIDENCE).mkdir()
        (self.output / EVIDENCE / MARKET).write_text('{"kind": "bar"}\n{"kind": "ba')
        session.evidence.market("bar", bar(MINUTE_NS))
        session.evidence.flush()
        self.assertEqual([row["kind"] for row in compare._rows(self.output / EVIDENCE / MARKET)], ["bar", "bar"])

    def test_a_failed_write_is_journaled_once_and_never_fails_the_run(self):
        session, _ = self.session()
        (self.output / EVIDENCE).write_text("not a directory")
        session.evidence.market("bar", bar(MINUTE_NS))
        session.evidence.flush()
        session.evidence.market("bar", bar(2 * MINUTE_NS))
        session.evidence.flush()
        session.evidence.reports(SimpleNamespace(), Venue("BINANCE"))
        events = [json.loads(line) for line in (self.output / "events.jsonl").read_text().splitlines()]
        self.assertEqual([(row["event"], row["part"]) for row in events],
                         [("evidence_unavailable", "market"), ("evidence_unavailable", "reports")])
        self.assertFalse(session.failed or session.journal_failed or session.stopping)
