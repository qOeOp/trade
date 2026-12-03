"""engine.rest_pace: a read waits until it fits half of Binance's per-IP budgets, per host."""
from __future__ import annotations

import unittest

from engine import rest_pace

FAPI = "https://fapi.binance.com"


class PaceTests(unittest.TestCase):
    def setUp(self):
        rest_pace.clear()
        self.addCleanup(rest_pace.clear)
        self.now = [0.0]
        self.slept: list[float] = []

    def take(self, url: str) -> None:
        def sleep(seconds):
            self.slept.append(seconds)
            self.now[0] += seconds
        rest_pace.take(url, clock=lambda: self.now[0], sleep=sleep)

    def test_reads_wait_for_the_minute_window_and_weigh_as_binance_counts_them(self):
        self.assertEqual([rest_pace.kline_weight(limit) for limit in (1, 99, 100, 499, 500, 1000, 1001, 1500)],
                         [1, 1, 2, 2, 5, 5, 10, 10])
        for _ in range(rest_pace.WEIGHT_PER_MINUTE // 2):  # 2 each: the minute's budget
            self.take(f"{FAPI}/fapi/v1/klines?symbol=AAAUSDT&interval=1m&limit=499")
        self.assertEqual(self.slept, [])
        self.now[0] = 30.0
        self.take(f"{FAPI}/fapi/v1/klines?symbol=AAAUSDT&interval=1m&limit=10")
        self.assertEqual(self.slept, [30.0])  # until the first reads leave the window
        # another host, and futures/data (engine.metrics), have budgets of their own or none
        self.take("https://demo-fapi.binance.com/fapi/v1/klines?symbol=AAAUSDT&interval=1m&limit=499")
        self.take(f"{FAPI}/futures/data/openInterestHist?symbol=AAAUSDT&period=5m&limit=1")
        self.assertEqual(self.slept, [30.0])

    def test_funding_reads_share_their_own_five_minute_budget(self):
        for index in range(rest_pace.FUNDING_PER_5_MINUTES):
            self.take(f"{FAPI}/fapi/v1/fundingRate?startTime={index}" if index % 2 else f"{FAPI}/fapi/v1/fundingInfo")
        self.take(f"{FAPI}/fapi/v1/klines?symbol=AAAUSDT&interval=1d&limit=10")
        self.assertEqual(self.slept, [])
        self.take(f"{FAPI}/fapi/v1/fundingRate?startTime=0")
        self.assertEqual(self.slept, [300.0])


if __name__ == "__main__":
    unittest.main()
