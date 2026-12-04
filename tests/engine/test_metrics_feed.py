"""Paper and Live read metrics from Binance's public REST at a replay's stamps (engine.metrics)."""
from __future__ import annotations

import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
import urllib.parse

from nautilus_trader.model import InstrumentId

from engine import klines, metrics, rest_pace, strategy as strategy_runtime
from engine.config import MINUTE_NS

IID = "BTCUSDT-PERP.BINANCE"
NOON = 1_794_657_600 * 10**9  # 2026-11-15 12:00 UTC
SHOWN = {"sum_open_interest": Decimal("97897.565"), "count_toptrader_long_short_ratio": Decimal("3.6904"),
         "sum_toptrader_long_short_ratio": Decimal("1.8441"), "count_long_short_ratio": Decimal("3.09")}


class Host(metrics.Feed, strategy_runtime.Subscriptions):
    """A source's runner class around a clock the test sets."""
    strategy_id = "R1-BTCUSDT"

    def __init__(self, now: int, reader):
        self.now, self.timers, self.delivered, self.warnings = now, set(), [], []
        self._replay_input_start_ns = now
        self.log = SimpleNamespace(warning=self.warnings.append)
        self._metrics_setup(reader)

    def _metrics_clock(self):
        return self

    def timestamp_ns(self):
        return self.now

    def timer_names(self):
        return sorted(self.timers)

    def set_timer(self, name, interval, callback=None):
        self.timers.add(name)

    def cancel_timer(self, name):
        self.timers.discard(name)

    def on_data(self, data):
        self.delivered.append(data)

    def at(self, now: int) -> None:
        """Ticks at `now`, each read finished before the next tick, until a tick changes nothing."""
        self.now = now
        while True:
            before = [state["thread"] for state in self._metrics_followed.values()]
            self._metrics_tick()
            after = [state["thread"] for state in self._metrics_followed.values()]
            for thread in after:
                if thread is not None:
                    thread.exception()
            if after == before:
                return


class FeedTests(unittest.TestCase):
    def setUp(self):
        for value in (strategy_runtime.SERVED["Metrics"], strategy_runtime.BREACHES):
            self.addCleanup(value.clear)
        strategy_runtime.SERVED["Metrics"].add(IID)
        rest_pace.clear()
        self.addCleanup(rest_pace.clear)

    def test_a_served_row_reaches_on_data_at_its_replay_stamps_with_exact_values(self):
        asked = []
        host = Host(NOON + 30 * 10**9, lambda iid, ts, wanted: asked.append((ts, list(wanted))) or
                    {name: value.quantize(metrics.EXACT) for name, value in SHOWN.items() if name in wanted})
        host.subscribe_data(metrics.metrics_data_type(IID))
        self.assertEqual(host.timer_names(), ["runner-metrics"])
        host.at(NOON + 10 * MINUTE_NS - 1)  # the first row stamped after the start, 12:05, is due at 12:10
        self.assertEqual(host.delivered, [])
        host.at(NOON + 10 * MINUTE_NS)
        data, = host.delivered
        self.assertEqual((data.data_type.type_name, data.data_type.metadata), ("Metrics", {"instrument_id": IID}))
        # The replay's row: decimal128(38, 16) values, ts_event REST's timestamp, ts_init 5 minutes later.
        self.assertEqual(data.data, strategy_runtime.Metrics(InstrumentId.from_str(IID), Decimal("97897.5650000000000000"),
                                                    Decimal("3.6904000000000000"), Decimal("1.8441000000000000"),
                                                    Decimal("3.0900000000000000"), NOON + 5 * MINUTE_NS,
                                                    NOON + 10 * MINUTE_NS))
        self.assertEqual(asked, [(NOON + 5 * MINUTE_NS, list(metrics.ENDPOINTS))])
        host.unsubscribe_data(metrics.metrics_data_type(IID))
        self.assertEqual(host.timer_names(), [])

    def follow(self, contracts: int) -> tuple[Host, list[tuple[int, str]]]:
        """A Host following `contracts` contracts' metrics through metrics.read, every request sent (runner clock ns,
        symbol) on a pace clock that is the runner's."""
        sent: list[tuple[int, str]] = []

        def get(url, proxy_url):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            sent.append((host.now, query["symbol"][0]))
            return [{"timestamp": int(query["startTime"][0]), "sumOpenInterest": "1", "longShortRatio": "1"}]

        host = Host(NOON + 30 * 10**9, lambda iid, ts, wanted: metrics.read(iid, ts, wanted, None, get=get))
        paced = patch("engine.rest_pace.time", SimpleNamespace(monotonic=lambda: host.now / 1e9))
        paced.start()
        self.addCleanup(paced.stop)
        for index in range(contracts):
            served = f"S{index}USDT-PERP.BINANCE"
            strategy_runtime.SERVED["Metrics"].add(served)
            host.subscribe_data(metrics.metrics_data_type(served))
        return host, sent

    def test_a_pool_reads_within_half_of_binances_futures_data_limit_and_a_small_run_as_before(self):
        """#4226: 4 requests a row and contract; Binance allows an IP 1 000 in 5 minutes."""
        host, sent = self.follow(300)
        first_due = NOON + 10 * MINUTE_NS
        for second in range(3 * 300):  # three periods of one-second ticks from the first read ahead
            host.at(first_due - metrics.READ_AHEAD_NS + second * 10**9)
        heaviest = max(sum(begin <= at < begin + 300 * 10**9 for at, _ in sent) for begin, _ in sent)
        self.assertLessEqual(heaviest, 1000)  # Binance's per IP
        self.assertGreater(len(host.delivered), 0)
        # past it, the contracts read last lose their rows, each skipped once due and said so, never handed late
        self.assertEqual(len(host.delivered), len(sent) // len(metrics.ENDPOINTS))
        self.assertTrue(all(data.data.ts_init <= host.now for data in host.delivered))
        self.assertIn("1 000 futures/data requests", host.warnings[0])
        # none is left behind on a row whose next is due: its row was skipped by then
        self.assertGreaterEqual(min(state["ts_event"] for state in host._metrics_followed.values()),
                                first_due + 2 * metrics.PERIOD_NS - metrics.VISIBLE_NS)
        rest_pace.clear()
        small, sent = self.follow(250)  # within it: every row read ahead once and handed over at due
        for period in range(3):
            due = first_due + period * metrics.PERIOD_NS
            small.at(due - metrics.READ_AHEAD_NS)
            small.at(due)
        self.assertEqual(len(sent), 3 * 250 * len(metrics.ENDPOINTS))
        self.assertEqual(sorted({data.data.ts_init for data in small.delivered}),
                         [first_due + period * metrics.PERIOD_NS for period in range(3)])
        self.assertEqual(len(small.delivered), 750)
        self.assertEqual(small.warnings, [])

    def test_a_row_skipped_after_its_reads_were_sent_does_not_blame_the_limit(self):
        """The limit held the first read back a tick; REST then answered without the row."""
        host = Host(NOON, lambda iid, ts, wanted: {})
        host.subscribe_data(metrics.metrics_data_type(IID))  # the row stamped 12:00 is due 12:05
        due = NOON + 5 * MINUTE_NS
        with patch("engine.rest_pace.time", SimpleNamespace(monotonic=lambda: host.now / 1e9)):
            host.now = due - metrics.READ_AHEAD_NS
            self.assertTrue(rest_pace.reserve(klines.REST_BASE, rest_pace.FUTURES_DATA_PER_5_MINUTES))
            host.at(due - metrics.READ_AHEAD_NS)
            self.assertEqual(host._metrics_followed[IID]["thread"], None)
            rest_pace.clear()
            for second in range(1, metrics.PERIOD_NS // 10**9 + 61):
                host.at(due - metrics.READ_AHEAD_NS + second * 10**9)
        warning, = host.warnings
        self.assertNotIn("1 000", warning)
        self.assertIn("skipped", warning)

    def test_a_row_read_ahead_is_handed_over_on_the_first_tick_at_or_after_its_due_time(self):
        """REST has the row long before it is due: read ahead, it reaches on_data at the tick that reaches due, not a
        read and a tick later (2026-11-15 Paper trial: 1.0 to 2.0 s late), and never before."""
        asked = []
        host = Host(NOON + 30 * 10**9, lambda iid, ts, wanted: asked.append(ts) or
                    {name: SHOWN[name] for name in wanted})
        host.subscribe_data(metrics.metrics_data_type(IID))
        due = NOON + 10 * MINUTE_NS  # the row stamped 12:05
        host.at(due - metrics.READ_AHEAD_NS - 1)
        self.assertEqual(asked, [])
        host.at(due - metrics.READ_AHEAD_NS)
        self.assertEqual((asked, host.delivered), ([NOON + 5 * MINUTE_NS], []))
        host.at(due - 1)
        self.assertEqual((len(asked), host.delivered), (1, []), "kept, not read again, not handed over before due")
        host.now = due + 400_000_000
        host._metrics_tick()  # the Feed's first tick at or after due, alone
        row, = [data.data for data in host.delivered]
        self.assertEqual((row.ts_event, row.ts_init, row.sum_open_interest), (NOON + 5 * MINUTE_NS, due,
                                                                              SHOWN["sum_open_interest"]))
        self.assertEqual(len(asked), 1)

    def test_a_row_not_yet_published_when_read_ahead_is_read_again_until_due_then_as_before(self):
        published, asked = set(), []

        def reader(iid, ts, wanted):
            asked.append(list(wanted))
            return {name: SHOWN[name] for name in wanted if name in published}
        host = Host(NOON, reader)
        host.subscribe_data(metrics.metrics_data_type(IID))  # the row stamped 12:00 is due 12:05
        due = NOON + 5 * MINUTE_NS
        host.at(due - metrics.READ_AHEAD_NS)
        host.at(due - metrics.READ_AHEAD_NS + metrics.RETRY_NS)
        self.assertEqual((len(asked), host.delivered), (2, []))
        published.update(SHOWN)
        host.at(due - 1)
        self.assertEqual((len(asked), host.delivered), (2, []), "the next read is at due")
        host.at(due)
        self.assertEqual(len(asked), 3)
        self.assertEqual([data.data.ts_init for data in host.delivered], [due])

    def test_a_row_read_ahead_never_reaches_a_source_that_unsubscribed_before_it_was_due(self):
        host = Host(NOON, lambda iid, ts, wanted: {name: SHOWN[name] for name in wanted})
        host.subscribe_data(metrics.metrics_data_type(IID))
        due = NOON + 5 * MINUTE_NS
        host.at(due - metrics.READ_AHEAD_NS)  # read and kept
        host.unsubscribe_data(metrics.metrics_data_type(IID))
        host.at(due)
        self.assertEqual((host.delivered, host.timer_names()), ([], []))
        host.now = due + 1
        host.subscribe_data(metrics.metrics_data_type(IID))  # again: from the next row due after now
        self.assertEqual(host._metrics_followed[IID]["found"], {})
        self.assertEqual(host._metrics_followed[IID]["ts_event"], NOON + 5 * MINUTE_NS)

    def test_a_late_row_is_read_again_for_what_is_missing_until_the_next_is_due(self):
        published, asked = {"sum_open_interest", "sum_toptrader_long_short_ratio"}, []

        def reader(iid, ts, wanted):
            asked.append(list(wanted))
            return {name: SHOWN[name] for name in wanted if name in published}
        host = Host(NOON, reader)
        host.subscribe_data(metrics.metrics_data_type(IID))  # 12:00 is the input start: its row is due 12:05
        host.at(NOON + 5 * MINUTE_NS)
        published.add("count_long_short_ratio")
        host.at(NOON + 5 * MINUTE_NS + metrics.RETRY_NS - 1)
        host.at(NOON + 5 * MINUTE_NS + metrics.RETRY_NS)
        self.assertEqual(asked[1], ["count_toptrader_long_short_ratio", "count_long_short_ratio"])
        self.assertEqual(host.delivered, [])
        host.at(NOON + 10 * MINUTE_NS - metrics.RETRY_NS)  # the last read before the next row is due
        row = host.delivered[0].data
        self.assertEqual((row.count_toptrader_long_short_ratio, row.count_long_short_ratio, row.ts_event),
                         (None, SHOWN["count_long_short_ratio"], NOON))

    def test_a_row_without_open_interest_by_the_next_due_time_is_skipped(self):
        host = Host(NOON, lambda iid, ts, wanted: {})
        host.subscribe_data(metrics.metrics_data_type(IID))
        host.at(NOON + 5 * MINUTE_NS)
        host.at(NOON + 10 * MINUTE_NS - metrics.RETRY_NS)
        self.assertEqual(host.delivered, [])
        self.assertEqual(len(host.warnings), 1)
        self.assertEqual(host._metrics_followed[IID]["ts_event"], NOON + 5 * MINUTE_NS)

    def test_no_row_reaches_the_source_once_it_unsubscribed_even_from_a_rows_on_data(self):
        other = "ETHUSDT-PERP.BINANCE"
        strategy_runtime.SERVED["Metrics"].add(other)
        host = Host(NOON, lambda iid, ts, wanted: {name: SHOWN[name] for name in wanted})
        host.on_data = lambda data: (host.delivered.append(data),
                                     host.unsubscribe_data(metrics.metrics_data_type(other)))
        host.subscribe_data(metrics.metrics_data_type(IID))
        host.subscribe_data(metrics.metrics_data_type(other))
        host.at(NOON + 5 * MINUTE_NS)  # both rows are read; the first delivered unsubscribes the other
        self.assertEqual([str(data.data.instrument_id) for data in host.delivered], [IID])

    def test_metrics_of_a_contract_outside_the_run_are_refused(self):
        host = Host(NOON, lambda iid, ts, wanted: {})
        host.subscribe_data(metrics.metrics_data_type("ETHUSDT-PERP.BINANCE"))
        self.assertEqual(strategy_runtime.breaches(), ("METRICS_NOT_SERVED", [
            "R1-BTCUSDT: subscribe_data Metrics for ETHUSDT-PERP.BINANCE, which this run does not stream"]))
        self.assertEqual((host._metrics_followed, host.timer_names()), ({}, []))


class ReadTests(unittest.TestCase):
    def test_only_the_row_stamped_ts_event_counts(self):
        stamp = NOON // 10**6
        answers = {"openInterestHist": [{"timestamp": stamp, "sumOpenInterest": "97897.56500000"}],
                   "topLongShortAccountRatio": [{"timestamp": stamp + 300_000, "longShortRatio": "3.6904"}],
                   "topLongShortPositionRatio": [],
                   "globalLongShortAccountRatio": [{"timestamp": stamp, "longShortRatio": "3.0900"}]}
        urls = []

        def get(url, proxy_url):
            urls.append(url)
            return answers[url.split("/futures/data/")[1].split("?")[0]]
        found = metrics.read(IID, NOON, list(metrics.ENDPOINTS), "http://proxy", get)
        self.assertEqual(found, {"sum_open_interest": Decimal("97897.5650000000000000"),
                                 "count_long_short_ratio": Decimal("3.0900000000000000")})
        self.assertIn(f"symbol=BTCUSDT&period=5m&startTime={stamp}&endTime={stamp}&limit=1", urls[0])


if __name__ == "__main__":
    unittest.main()
