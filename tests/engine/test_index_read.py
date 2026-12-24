"""Paper and Live read the premium index's closes from Binance's public REST at a replay's stamps (engine.index_read)."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.parse

from engine import feed, index_klines, index_read, klines, rest_pace, strategy as strategy_runtime
from engine.config import MINUTE_NS
from tests.engine.helpers import open_interest
from tests.engine.test_metrics_feed import IID, NOON, Host

SECOND = 10**9
SERIES = index_klines.SERIES["premium_index"]


def subscription(instrument_id: str = IID):
    return index_klines.data_type(SERIES, instrument_id)


def kline(open_ms: int, close: str = "-0.00012345", count: int = 60) -> list:
    return [open_ms, "0", "0", "0", close, "0", open_ms + 299_999, "0", count, "0", "0", "0"]


class IndexFeedTests(unittest.TestCase):
    def setUp(self):
        for value in (strategy_runtime.BREACHES, strategy_runtime.SERVED["PremiumIndex"], strategy_runtime.SERVED["Metrics"],
                      strategy_runtime.METRICS_FOLLOWED, strategy_runtime.STRATEGIES, feed.ROWS, feed.UNREAD):
            value.clear()
            self.addCleanup(value.clear)
        rest_pace.clear()
        self.addCleanup(rest_pace.clear)
        self.sent: list[tuple[int, dict]] = []

    def host(self, contracts: list[str], answer=None, start: int = NOON) -> Host:
        """A source following `contracts`, every request it sends kept with the runner's clock, which paces it too."""
        def get(url, proxy_url, paced):
            self.assertFalse(paced)
            parts = urllib.parse.urlsplit(url)
            self.assertEqual(parts.path, "/fapi/v1/premiumIndexKlines")
            query = {name: value[0] for name, value in urllib.parse.parse_qs(parts.query).items()}
            self.sent.append((host.now, query))
            return [kline(int(query["startTime"]))] if answer is None else answer(query)
        host = Host(start, None)
        host._runner_feed({"Metrics": open_interest(), "PremiumIndex": index_read.IndexCloses(SERIES, None, get)})
        paced = patch("engine.rest_pace.time", SimpleNamespace(monotonic=lambda: host.now / 1e9))
        paced.start()
        self.addCleanup(paced.stop)
        for contract in contracts:
            strategy_runtime.SERVED["PremiumIndex"].add(contract)
            host.subscribe_data(subscription(contract))
        return host

    def test_a_close_is_read_a_minute_after_it_and_handed_over_at_its_replay_stamps(self):
        host = self.host([IID])  # started at a close: that one lies before the run
        close = NOON + 5 * MINUTE_NS
        host.at(close + MINUTE_NS - 1)
        self.assertEqual(self.sent, [])
        host.at(close + MINUTE_NS)
        self.assertEqual([query for _, query in self.sent], [{
            "symbol": "BTCUSDT", "interval": "5m", "startTime": str(NOON // 10**6), "endTime": str(close // 10**6 - 1), "limit": "1"}])
        host.at(close + 5 * MINUTE_NS - 1)
        self.assertEqual(host.delivered, [])
        host.at(close + 5 * MINUTE_NS)
        row, = host.delivered
        self.assertEqual((row.data_type.type_name, row.data_type.metadata), ("PremiumIndex", {"instrument_id": IID}))
        self.assertEqual((row.data.ts_event, row.data.ts_init, str(row.data.close)), (close, close + 5 * MINUTE_NS, "-0.00012345"))
        self.assertEqual(strategy_runtime.fed(row), "premium_index")

    def test_a_kline_without_a_sample_or_a_number_is_left_out_as_the_import_leaves_it(self):
        for name, answer in (("no sample", kline(NOON // 10**6, count=0)), ("no number", kline(NOON // 10**6, "nan")),
                             ("too fine", kline(NOON // 10**6, "0.123456789"))):
            with self.subTest(name):
                self.sent.clear()
                feed.ROWS.clear()
                rest_pace.clear()
                host = self.host([IID], lambda query, answer=answer: [answer] if int(query["startTime"]) == answer[0] else [])
                host.at(NOON + 7 * MINUTE_NS)
                host.at(NOON + 10 * MINUTE_NS)
                self.assertEqual((host.delivered, host.warnings, len(self.sent)), ([], [], 1), "read once, nothing missing")

    def test_the_index_price_is_read_by_pair_and_only_above_zero(self):
        asked, answer = [], {}
        price = index_read.kinds("5-MINUTE", None)["IndexPrice"]
        price.get = lambda url: asked.append(urllib.parse.urlsplit(url)) or [kline(NOON // 10**6, **answer)]
        for text, close in (("88000.10", Decimal("88000.10000000")), ("0", None), ("-1", None)):
            answer["close"] = text
            self.assertEqual(price.read(IID, NOON + 5 * MINUTE_NS, ("close",)), {"close": close})
        self.assertEqual(asked[0].path, "/fapi/v1/indexPriceKlines")
        self.assertEqual(urllib.parse.parse_qs(asked[0].query)["pair"], ["BTCUSDT"])
        self.assertEqual(rest_pace.cost(asked[0].geturl()), rest_pace.cost(f"{klines.REST_BASE}/fapi/v1/klines?limit=1"))

    def test_a_pools_closes_are_each_read_once_in_time_at_most_ten_a_second(self):
        contracts = [f"S{index}USDT-PERP.BINANCE" for index in range(518)]
        host = self.host(contracts)
        close = NOON + 5 * MINUTE_NS
        for second in range(60, 301):
            host.at(close + second * SECOND)
        self.assertEqual((len(host.delivered), host.warnings), (518, []))
        self.assertEqual(len({query["symbol"] for _, query in self.sent}), len(self.sent), 518)
        by_second: dict[int, int] = {}
        for at, _ in self.sent:
            by_second[at // SECOND] = by_second.get(at // SECOND, 0) + 1
        self.assertEqual(max(by_second.values()), rest_pace.STARTS)
        self.assertLess(self.sent[-1][0], close + 113 * SECOND)

    def test_a_read_that_hangs_or_a_spent_budget_costs_the_row_and_never_its_time(self):
        """The row is skipped at its due time with one warning; the next one comes as always."""
        close = NOON + 5 * MINUTE_NS
        host = self.host([IID])
        host.at(close + MINUTE_NS)
        feed.row_of(host._runner_kinds["PremiumIndex"], IID, close).update(
            found={}, thread=SimpleNamespace(done=lambda: False, cancel=lambda: False))
        for host.now, warned in ((close + 5 * MINUTE_NS - 1, 0), (close + 5 * MINUTE_NS, 1)):
            host._runner_tick()
            self.assertEqual((host.delivered, len(host.warnings)), ([], warned))
        # A warm-up holds all of the process's weight through the next row's whole time.
        due = close + 10 * MINUTE_NS
        for host.now in range(due - 4 * MINUTE_NS, due + 1, SECOND):
            while rest_pace.reserve(f"{klines.REST_BASE}/fapi/v1/klines?limit=99", clock=lambda: host.now / 1e9 - 0.5):
                pass
            host._runner_tick()
        self.assertEqual((host.delivered, len(host.warnings)), ([], 2))
        self.assertIn("request weight", host.warnings[1])
        rest_pace.clear()
        host.at(due + MINUTE_NS)
        host.at(due + 5 * MINUTE_NS)
        self.assertEqual([row.data.ts_init for row in host.delivered], [due + 5 * MINUTE_NS])

    def test_rows_due_at_once_come_by_contract_then_kind_whatever_the_order_of_the_subscriptions(self):
        other = "ETHUSDT-PERP.BINANCE"
        for iid in (IID, other):
            strategy_runtime.STRATEGIES[iid] = None  # type: ignore[assignment]  # the run's order of contracts
            strategy_runtime.SERVED["Metrics"].add(iid)
        host = self.host([other, IID])
        host._runner_kinds["Metrics"].read = lambda iid, ts, wanted: dict.fromkeys(wanted, Decimal(1))
        for iid in (other, IID):
            host.subscribe_data(strategy_runtime.metrics_data_type(iid))
        due = NOON + 10 * MINUTE_NS
        host.at(due - MINUTE_NS)
        host.now = due
        host._runner_tick()
        self.assertEqual([(str(row.data.instrument_id), row.data_type.type_name) for row in host.delivered],
                         [(iid, kind) for iid in (IID, other) for kind in ("Metrics", "PremiumIndex")])

    def test_a_source_may_stop_and_follow_again_and_another_contract_of_the_run_mid_run(self):
        host = self.host([IID])
        host.at(NOON + 7 * MINUTE_NS)
        host.unsubscribe_data(subscription())
        host.at(NOON + 12 * MINUTE_NS)
        self.assertEqual((host.delivered, host.timer_names()), ([], []))
        host.subscribe_data(subscription())
        other = "ETHUSDT-PERP.BINANCE"
        host.subscribe_data(subscription(other))  # outside the run
        self.assertEqual(strategy_runtime.breaches()[0], "PREMIUM_INDEX_NOT_SERVED")
        for minute in range(12, 21):
            host.at(NOON + minute * MINUTE_NS)
        self.assertEqual([row.data.ts_init for row in host.delivered], [NOON + 15 * MINUTE_NS, NOON + 20 * MINUTE_NS])

    def test_a_recovery_reads_a_contracts_owed_rows_in_one_request_without_an_unsettled_one(self):
        now = NOON + 3 * 60 * MINUTE_NS + 30 * SECOND  # the close of 15:00 is half a minute old
        host = self.host([], lambda query: [kline(at) for at in range(int(query["startTime"]), int(query["endTime"]), 300_000)], now)
        kind = host._runner_kinds["PremiumIndex"]
        self.assertEqual(feed.preread(kind, [IID], NOON, clock=lambda: now), 1)
        query, = [query for _, query in self.sent]
        self.assertEqual((query["startTime"], query["limit"]), (str((NOON - 5 * MINUTE_NS) // 10**6), "36"))
        self.assertEqual(sorted(ts for _, _, ts in feed.ROWS), [NOON + minute * MINUTE_NS for minute in range(0, 180, 5)])
        self.assertTrue(all(row["final"] and row["found"] for row in feed.ROWS.values()))


if __name__ == "__main__":
    unittest.main()
