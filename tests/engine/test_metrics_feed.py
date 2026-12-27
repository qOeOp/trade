"""Paper and Live read metrics from Binance's public REST at a replay's stamps (engine.metrics)."""
from __future__ import annotations

import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
import urllib.parse

from nautilus_trader.model import InstrumentId

from engine import feed, klines, metrics, rest_pace, strategy as strategy_runtime
from engine.config import METRICS_RHYTHMS, MINUTE_NS
from tests.engine.helpers import open_interest

FIVE = METRICS_RHYTHMS["5-MINUTE"]
HOUR = METRICS_RHYTHMS["1-HOUR"]
IID = "BTCUSDT-PERP.BINANCE"
NOON = 1_794_657_600 * 10**9  # 2026-11-15 12:00 UTC
AHEAD = FIVE.visible_ns - metrics.PUBLISHED_NS  # a row is read this long before it is due
SHOWN = {"sum_open_interest": Decimal("97897.565"), "count_toptrader_long_short_ratio": Decimal("3.6904"),
         "sum_toptrader_long_short_ratio": Decimal("1.8441"), "count_long_short_ratio": Decimal("3.09")}


class Host(feed.Feed, strategy_runtime.Subscriptions):
    """A source's runner class around a clock the test sets."""
    strategy_id = "R1-BTCUSDT"
    clock = property(lambda self: self)

    def __init__(self, now: int, reader, rhythm: str = "5-MINUTE"):
        self.now, self.timers, self.delivered, self.warnings = now, set(), [], []
        self._replay_input_start_ns = now
        self.log = SimpleNamespace(warning=self.warnings.append)
        self._runner_feed({"Metrics": open_interest(reader, rhythm)})

    def _runner_clock(self):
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
            before = [feed.row_of(state["kind"], state["instrument_id"], state["ts_event"])["thread"] for state in self._runner_followed.values()]
            self._runner_tick()
            after = [feed.row_of(state["kind"], state["instrument_id"], state["ts_event"])["thread"] for state in self._runner_followed.values()]
            for thread in after:
                if thread is not None:
                    thread.exception()
            if after == before:
                return


class FeedTests(unittest.TestCase):
    def setUp(self):
        for value in (strategy_runtime.SERVED["Metrics"], strategy_runtime.BREACHES, strategy_runtime.METRICS_FOLLOWED,
                      feed.ROWS, feed.UNREAD):
            value.clear()
            self.addCleanup(value.clear)
        strategy_runtime.SERVED["Metrics"].add(IID)
        rest_pace.clear()
        self.addCleanup(rest_pace.clear)

    def test_a_served_row_reaches_on_data_at_its_replay_stamps_with_exact_values(self):
        asked = []
        host = Host(NOON + 30 * 10**9, lambda iid, ts, wanted: asked.append((ts, list(wanted))) or
                    {name: value.quantize(metrics.EXACT) for name, value in SHOWN.items() if name in wanted})
        host.subscribe_data(metrics.metrics_data_type(IID))
        self.assertEqual(host.timer_names(), ["runner-feed"])
        host.at(NOON + 15 * MINUTE_NS - 1)  # the first row stamped after the start, 12:05, is due at 12:15
        self.assertEqual(host.delivered, [])
        host.at(NOON + 15 * MINUTE_NS)
        data, = host.delivered
        self.assertEqual((data.data_type.type_name, data.data_type.metadata), ("Metrics", {"instrument_id": IID}))
        # The replay's row: decimal128(38, 16) values, ts_event REST's timestamp, ts_init 10 minutes later.
        self.assertEqual(data.data, strategy_runtime.Metrics(InstrumentId.from_str(IID), Decimal("97897.5650000000000000"),
                                                    Decimal("3.6904000000000000"), Decimal("1.8441000000000000"),
                                                    Decimal("3.0900000000000000"), NOON + 5 * MINUTE_NS,
                                                    NOON + 15 * MINUTE_NS))
        self.assertEqual(asked, [(NOON + n * MINUTE_NS, list(metrics.ENDPOINTS)) for n in (5, 10)])  # and the next row, 5 minutes on
        host.unsubscribe_data(metrics.metrics_data_type(IID))
        self.assertEqual(host.timer_names(), [])

    def follow(self, contracts: int, rhythm: str, empty=(), start: int = NOON + 30 * 10**9) -> tuple[Host, list[tuple[int, str]]]:
        """A Host following `contracts` contracts' metrics through metrics.read, every request sent (runner clock ns,
        symbol) on a pace clock that is the runner's; Binance leaves the last ratio of `empty` out."""
        sent: list[tuple[int, str]] = []

        def get(url, proxy_url=None):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            symbol = query["symbol"][0]
            sent.append((host.now, symbol))
            return [] if symbol in empty and "globalLongShort" in url else [
                {"timestamp": int(query["startTime"][0]), "sumOpenInterest": "1", "longShortRatio": "1"}]

        host = Host(start, lambda iid, ts, wanted: metrics.read(iid, ts, wanted, get), rhythm)
        paced = patch("engine.rest_pace.time", SimpleNamespace(monotonic=lambda: host.now / 1e9))
        paced.start()
        self.addCleanup(paced.stop)
        for index in range(contracts):
            served = f"S{index}USDT-PERP.BINANCE"
            strategy_runtime.SERVED["Metrics"].add(served)
            host.subscribe_data(metrics.metrics_data_type(served))
        return host, sent

    def test_every_contract_a_rhythm_allows_gets_every_row_within_binances_limit(self):
        """#4226: 4 requests a row and contract; Binance allows an IP 1 000 in 5 minutes. Contracts Binance leaves a ratio
        out for are read again only after every contract's first read."""
        for rhythm, name, count in ((FIVE, "5-MINUTE", 10), (HOUR, "1-HOUR", 100)):  # 250 contracts and those 10 lost rows (#6515)
            empty = {f"S{index}USDT" for index in range(count)}
            with self.subTest(name):
                rest_pace.clear()
                strategy_runtime.METRICS_FOLLOWED.clear()
                host, sent = self.follow(rhythm.contracts, name, empty)
                first = feed.next_row(host.now, rhythm)
                for period in range(2):
                    at = first + period * rhythm.period_ns
                    for second in range(metrics.PUBLISHED_NS // 10**9, rhythm.visible_ns // 10**9 + 1, 5):
                        host.at(at + second * 10**9)
                heaviest = max(sum(begin <= at < begin + 300 * 10**9 for at, _ in sent) for begin in {at for at, _ in sent})
                self.assertLessEqual(heaviest, 1000)
                self.assertEqual((len(host.delivered), host.warnings), (2 * rhythm.contracts, []))
                self.assertEqual({(data.data.ts_event, data.data.ts_init) for data in host.delivered},
                                 {(first + n * rhythm.period_ns, first + n * rhythm.period_ns + rhythm.visible_ns) for n in range(2)})
                self.assertEqual({str(data.data.instrument_id).split("-")[0] for data in host.delivered
                                  if data.data.count_long_short_ratio is None}, empty)

    def test_an_hourly_source_gets_minute_35_at_minute_55_and_a_row_without_open_interest_is_skipped_then(self):
        host = Host(NOON, lambda iid, ts, wanted: asked.append(ts) or {}, "1-HOUR")
        asked: list[int] = []
        host.subscribe_data(metrics.metrics_data_type(IID))
        row = NOON + 35 * MINUTE_NS
        host.at(row + metrics.PUBLISHED_NS - 1)
        self.assertEqual(asked, [])
        host.at(row + metrics.PUBLISHED_NS)
        self.assertEqual(asked, [row])
        host.at(row + HOUR.visible_ns - 1)
        self.assertEqual(host.warnings, [])
        host.at(row + HOUR.visible_ns)
        self.assertEqual((host.delivered, len(host.warnings)), ([], 1))
        self.assertEqual(host._runner_followed["metrics", IID]["ts_event"], row + HOUR.period_ns)

    def test_the_contract_past_the_limit_is_refused_and_one_followed_by_two_sources_counts_and_reads_once(self):
        host, sent = self.follow(FIVE.contracts, "5-MINUTE")
        other = Host(host.now, host._runner_kinds["Metrics"].read)
        other.strategy_id = "R1-ETHUSDT"
        other.subscribe_data(metrics.metrics_data_type("S0USDT-PERP.BINANCE"))
        self.assertIsNone(strategy_runtime.breaches())
        for second in (0, AHEAD // 10**9):
            for source in (host, other):
                source.at(feed.next_row(NOON + MINUTE_NS, FIVE) + metrics.PUBLISHED_NS + second * 10**9)
        # The row, and as it is handed over the next one.
        self.assertEqual((len(sent), len(host.delivered), len(other.delivered)), (2 * 4 * FIVE.contracts, FIVE.contracts, 1))
        strategy_runtime.SERVED["Metrics"].add(IID)
        other.subscribe_data(metrics.metrics_data_type(IID))
        self.assertEqual(strategy_runtime.breaches(), ("METRICS_OVER_LIMIT", [
            f"R1-ETHUSDT: subscribe_data Metrics for {IID}, contract 201 of at most 200"]))
        self.assertNotIn(("metrics", IID), other._runner_followed)
        host.unsubscribe_data(metrics.metrics_data_type("S1USDT-PERP.BINANCE"))
        other.subscribe_data(metrics.metrics_data_type(IID))
        self.assertIn(("metrics", IID), other._runner_followed)

    def test_a_row_skipped_after_its_reads_were_sent_does_not_blame_the_limit(self):
        """The limit held the first read back a tick; REST then answered without the row."""
        host = Host(NOON, lambda iid, ts, wanted: {})
        host.subscribe_data(metrics.metrics_data_type(IID))  # the row stamped 12:00 is due 12:10
        due = NOON + 10 * MINUTE_NS
        with patch("engine.rest_pace.time", SimpleNamespace(monotonic=lambda: host.now / 1e9)):
            host.now = due - AHEAD
            self.assertTrue(rest_pace.reserve(klines.REST_BASE, rest_pace.FUTURES_DATA_PER_5_MINUTES))
            host.at(due - AHEAD)
            self.assertEqual(feed.row_of(host._runner_kinds["Metrics"], IID, NOON)["thread"], None)
            rest_pace.clear()
            for second in range(1, AHEAD // 10**9 + 1):
                host.at(due - AHEAD + second * 10**9)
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
        due = NOON + 15 * MINUTE_NS  # the row stamped 12:05
        host.at(due - AHEAD - 1)
        self.assertEqual(asked, [])
        host.at(due - AHEAD)
        self.assertEqual((asked, host.delivered), ([NOON + 5 * MINUTE_NS], []))
        host.at(due - 1)
        self.assertEqual((len(asked), host.delivered), (1, []), "kept, not read again, not handed over before due")
        host.now = due + 400_000_000
        host._runner_tick()  # the Feed's first tick at or after due, alone
        row, = [data.data for data in host.delivered]
        self.assertEqual((row.ts_event, row.ts_init, row.sum_open_interest), (NOON + 5 * MINUTE_NS, due,
                                                                              SHOWN["sum_open_interest"]))
        self.assertEqual(asked.count(NOON + 5 * MINUTE_NS), 1)

    def test_a_row_not_yet_published_when_read_ahead_is_read_again_until_due(self):
        published, asked = set(), []

        def reader(iid, ts, wanted):
            asked.append(list(wanted))
            return {name: SHOWN[name] for name in wanted if name in published}
        host = Host(NOON, reader)
        host.subscribe_data(metrics.metrics_data_type(IID))  # the row stamped 12:00 is due 12:10
        due = NOON + 10 * MINUTE_NS
        host.at(due - AHEAD)
        host.at(due - AHEAD + feed.RETRY_NS)
        self.assertEqual((len(asked), host.delivered), (2, []))
        published.update(SHOWN)
        host.at(due - 1)
        self.assertEqual((len(asked), host.delivered), (3, []))
        host.now = due
        host._runner_tick()
        self.assertEqual([data.data.ts_init for data in host.delivered], [due])

    def test_a_row_read_ahead_never_reaches_a_source_that_unsubscribed_before_it_was_due(self):
        host = Host(NOON, lambda iid, ts, wanted: {name: SHOWN[name] for name in wanted})
        host.subscribe_data(metrics.metrics_data_type(IID))
        due = NOON + 10 * MINUTE_NS
        host.at(due - AHEAD)  # read and kept
        host.unsubscribe_data(metrics.metrics_data_type(IID))
        host.at(due)
        self.assertEqual((host.delivered, host.timer_names()), ([], []))
        host.now = due + 1
        host.subscribe_data(metrics.metrics_data_type(IID))  # again: from the next row due after now
        self.assertEqual(host._runner_followed["metrics", IID]["ts_event"], NOON + 5 * MINUTE_NS)

    def test_a_row_still_incomplete_when_due_is_handed_over_then_without_what_is_missing(self):
        """Replay hands every row over at its due time: Paper and Live wait for a missing value until then and no longer."""
        published, asked = {"sum_open_interest", "sum_toptrader_long_short_ratio"}, []

        def reader(iid, ts, wanted):
            asked.append(list(wanted))
            return {name: SHOWN[name] for name in wanted if name in published}
        host = Host(NOON, reader)
        host.subscribe_data(metrics.metrics_data_type(IID))
        due = NOON + 10 * MINUTE_NS
        host.at(due - AHEAD)
        published.add("count_long_short_ratio")
        host.at(due - AHEAD + feed.RETRY_NS - 1)
        self.assertEqual(len(asked), 1)
        host.at(due - AHEAD + feed.RETRY_NS)
        self.assertEqual(asked[1], ["count_toptrader_long_short_ratio", "count_long_short_ratio"])
        host.at(due - 1)
        self.assertEqual(host.delivered, [])
        host.now = due
        host._runner_tick()
        row, = [data.data for data in host.delivered]
        self.assertEqual((row.count_toptrader_long_short_ratio, row.count_long_short_ratio, row.ts_event),
                         (None, SHOWN["count_long_short_ratio"], NOON))

    def test_a_read_still_running_when_a_row_is_due_does_not_delay_it(self):
        host = Host(NOON, lambda iid, ts, wanted: {name: SHOWN[name] for name in wanted if name != "count_long_short_ratio"})
        host.subscribe_data(metrics.metrics_data_type(IID))
        due = NOON + 10 * MINUTE_NS
        host.at(due - AHEAD)
        feed.row_of(host._runner_kinds["Metrics"], IID, NOON)["thread"] = SimpleNamespace(done=lambda: False, cancel=lambda: False)  # its second read hangs
        for host.now, handed in ((due - 1, 0), (due, 1)):
            host._runner_tick()
            self.assertEqual(len(host.delivered), handed)
        self.assertIsNone(host.delivered[0].data.count_long_short_ratio)

    def test_a_failing_endpoint_loses_its_own_field_only(self):
        def get(url, _proxy, failing):
            if failing in url:
                raise OSError("503")
            return [{"timestamp": NOON // 10**6, "sumOpenInterest": "5", "longShortRatio": "1.5"}]
        read = lambda failing, wanted=metrics.ENDPOINTS: metrics.read(  # noqa: E731
            "BTCUSDT-PERP.BINANCE", NOON, list(wanted), lambda url: get(url, None, failing))
        self.assertEqual(sorted(read("globalLongShort")), sorted(set(metrics.ENDPOINTS) - {"count_long_short_ratio"}))
        self.assertEqual(read("globalLongShort", ["count_long_short_ratio"]), {})
        with self.assertRaises(OSError):
            read("openInterestHist")
        asked = []
        with self.assertRaises(TimeoutError):
            metrics.read("BTCUSDT-PERP.BINANCE", NOON, list(metrics.ENDPOINTS),
                         lambda url: (asked.append(url), (_ for _ in ()).throw(TimeoutError()))[0])
        self.assertEqual(len(asked), 2)

    def test_a_row_without_open_interest_when_due_is_skipped(self):
        host = Host(NOON, lambda iid, ts, wanted: {})
        host.subscribe_data(metrics.metrics_data_type(IID))
        host.at(NOON + 10 * MINUTE_NS - 1)
        self.assertEqual(host.warnings, [])
        host.at(NOON + 10 * MINUTE_NS)
        self.assertEqual((host.delivered, len(host.warnings)), ([], 1))
        self.assertEqual(host._runner_followed["metrics", IID]["ts_event"], NOON + 5 * MINUTE_NS)

    def test_no_row_reaches_the_source_once_it_unsubscribed_even_from_a_rows_on_data(self):
        other = "ETHUSDT-PERP.BINANCE"
        strategy_runtime.SERVED["Metrics"].add(other)
        host = Host(NOON, lambda iid, ts, wanted: {name: SHOWN[name] for name in wanted})
        host.on_data = lambda data: (host.delivered.append(data),
                                     host.unsubscribe_data(metrics.metrics_data_type(other)))
        host.subscribe_data(metrics.metrics_data_type(IID))
        host.subscribe_data(metrics.metrics_data_type(other))
        host.at(NOON + 10 * MINUTE_NS)  # both rows are read; the first delivered unsubscribes the other
        self.assertEqual([str(data.data.instrument_id) for data in host.delivered], [IID])

    def test_a_replay_counts_no_contract_that_has_ended(self):
        """A pool changes over the years: Paper and Live follow only its live contracts."""
        self.addCleanup(strategy_runtime.METRICS_ENDS.clear)
        strategy_runtime.METRICS_PEAK[0] = 0
        self.follow(1, "5-MINUTE")
        # One without an end of its own is never past it: a held replay goes on after its first cut's window.
        strategy_runtime.metrics_ends([
            {"instrument_id": "S0USDT-PERP.BINANCE", "episode": {"events": [{"ts_event": NOON, "type": "InstrumentClose"}]}},
            {"instrument_id": IID, "episode": {"events": []}}])
        Host(NOON, None).subscribe_data(metrics.metrics_data_type(IID))
        self.assertEqual((strategy_runtime.METRICS_PEAK[0], list(strategy_runtime.METRICS_ENDS)), (1, ["S0USDT-PERP.BINANCE"]))

    def test_metrics_of_a_contract_outside_the_run_are_refused(self):
        host = Host(NOON, lambda iid, ts, wanted: {})
        host.subscribe_data(metrics.metrics_data_type("ETHUSDT-PERP.BINANCE"))
        self.assertEqual(strategy_runtime.breaches(), ("METRICS_NOT_SERVED", [
            "R1-BTCUSDT: subscribe_data Metrics for ETHUSDT-PERP.BINANCE, which this run does not stream"]))
        self.assertEqual((host._runner_followed, host.timer_names()), ({}, []))


class ReadTests(unittest.TestCase):
    def test_a_recoverys_pre_read_takes_each_contracts_owed_rows_in_one_request_an_endpoint(self):
        for value in (feed.ROWS, rest_pace._spent):
            value.clear()
            self.addCleanup(value.clear)
        urls, now = [], NOON + 3 * HOUR.period_ns + 45 * MINUTE_NS

        def get(url, proxy_url=None):
            urls.append(url)
            query = {key: int(value[0]) for key, value in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items() if key.endswith("Time")}
            return [] if "globalLongShort" in url else [{"timestamp": at, "sumOpenInterest": "2", "longShortRatio": "3"}
                                                        for at in range(query["startTime"], query["endTime"] + 1, 300_000)]
        self.assertEqual(feed.preread(metrics.OpenInterest("1-HOUR", None, get), [IID], NOON, clock=lambda: now), 1)
        self.assertEqual(len(urls), 4)
        rows = {ts: row for (_, iid, ts), row in feed.ROWS.items()}
        self.assertEqual(sorted(rows), [NOON + 35 * MINUTE_NS + n * HOUR.period_ns for n in range(4)])  # the last due only later
        self.assertTrue(all(row["final"] and len(row["found"]) == 3 for row in rows.values()))
        feed.ROWS.clear()
        # A row without open interest may still come, until an hour on; a stop ends the wait for the limit.
        self.assertEqual(feed.preread(metrics.OpenInterest("1-HOUR", None, lambda url, proxy_url: []), [IID], NOON, clock=lambda: now), 1)
        self.assertEqual([row["final"] for _, row in sorted(feed.ROWS.items())], [True, True, True, False])
        self.assertTrue(rest_pace.reserve(klines.REST_BASE, rest_pace.FUTURES_DATA_PER_5_MINUTES - 8))
        asked: list[int] = []
        self.assertEqual(feed.preread(metrics.OpenInterest("1-HOUR", None, get), [IID], NOON, stopped=lambda: asked.append(1) or True,
                                      clock=lambda: now), 0)

    def test_only_the_row_stamped_ts_event_counts(self):
        stamp = NOON // 10**6
        answers = {"openInterestHist": [{"timestamp": stamp, "sumOpenInterest": "97897.56500000"}],
                   "topLongShortAccountRatio": [{"timestamp": stamp + 300_000, "longShortRatio": "3.6904"}],
                   "topLongShortPositionRatio": [],
                   "globalLongShortAccountRatio": [{"timestamp": stamp, "longShortRatio": "3.0900"}]}
        urls = []

        def get(url, proxy_url=None):
            urls.append(url)
            return answers[url.split("/futures/data/")[1].split("?")[0]]
        found = metrics.read(IID, NOON, list(metrics.ENDPOINTS), get)
        self.assertEqual(found, {"sum_open_interest": Decimal("97897.5650000000000000"),
                                 "count_long_short_ratio": Decimal("3.0900000000000000")})
        self.assertIn(f"symbol=BTCUSDT&period=5m&startTime={stamp}&endTime={stamp}&limit=1", urls[0])


if __name__ == "__main__":
    unittest.main()
