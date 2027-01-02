"""engine.rest_pace: a read waits until it fits half of Binance's per-IP budgets, per host."""
from __future__ import annotations

import unittest
from unittest import mock

from engine import rest_pace, warmup_read

FAPI = "https://fapi.binance.com"


class PaceTests(unittest.TestCase):
    def setUp(self):
        rest_pace.clear()
        self.addCleanup(rest_pace.clear)
        self.now = [0.0]
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now[0] += seconds

    def take(self, url: str) -> None:
        rest_pace.take(url, clock=lambda: self.now[0], sleep=self.sleep)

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

    def test_a_starts_t_waits_until_its_contracts_one_minute_reads_fit(self):
        """513 contracts' pre-read spent the minute, so their primes were read after T (WARMUP_NOT_ADJACENT)."""
        contracts = [f"C{index}USDT" for index in range(513)]
        with mock.patch.object(rest_pace.time, "monotonic", lambda: self.now[0]), \
                mock.patch.object(rest_pace.time, "sleep", self.sleep), \
                mock.patch.object(warmup_read.time, "time_ns", lambda: int(self.now[0] * 10**9)):
            self.assertEqual(warmup_read.start(contracts), 60 * 10**9)
            for _ in range(2 * len(contracts)):
                self.take(f"{FAPI}/fapi/v1/klines?symbol=AAAUSDT&interval=1m&limit=61")
            self.assertEqual(self.slept, [])
            self.assertEqual(warmup_read.start(contracts), 120 * 10**9)
            self.assertEqual(sum(self.slept), 60.0)
            for _ in contracts:
                self.take(f"{FAPI}/fapi/v1/klines?symbol=AAAUSDT&interval=1m&limit=3")
            self.assertEqual(sum(self.slept), 60.0)
            warmup_read.start(contracts, stopped=lambda: True)  # the budget is spent; a stopped run waits no longer
            self.assertEqual(sum(self.slept), 60.0)

    def test_funding_reads_share_their_own_five_minute_budget(self):
        for index in range(rest_pace.FUNDING_PER_5_MINUTES):
            self.take(f"{FAPI}/fapi/v1/fundingRate?startTime={index}&limit=200" if index % 2 else f"{FAPI}/fapi/v1/fundingInfo")
        self.take(f"{FAPI}/fapi/v1/klines?symbol=AAAUSDT&interval=1d&limit=10")
        self.assertEqual(self.slept, [])
        self.take(f"{FAPI}/fapi/v1/fundingRate?startTime=0")
        self.assertEqual(self.slept, [300.0])

    def test_funding_pages_of_more_than_200_rows_have_a_smaller_budget_and_a_start_leaves_room_for_those_at_t(self):
        """#7029: Binance allows 100 of them in 5 minutes, and 500 of the others."""
        with mock.patch.object(rest_pace.time, "monotonic", lambda: self.now[0]), \
                mock.patch.object(rest_pace.time, "sleep", self.sleep), \
                mock.patch.object(warmup_read.time, "time_ns", lambda: int(self.now[0] * 10**9)):
            for _ in range(rest_pace.FUNDING_PAGES_PER_5_MINUTES - warmup_read.FUNDING_PAGES_AT_T):
                self.take(f"{FAPI}/fapi/v1/fundingRate?limit=1000")
            warmup_read.start(["AAAUSDT"])
            self.assertEqual(self.slept, [])
            self.take(f"{FAPI}/fapi/v1/fundingRate?limit=201")
            warmup_read.start(["AAAUSDT"])
            self.assertEqual(sum(self.slept), 300.0)
            for _ in range(rest_pace.FUNDING_PAGES_PER_5_MINUTES + 1):
                self.take(f"{FAPI}/fapi/v1/fundingRate?limit=1000")
            self.assertEqual(sum(self.slept), 600.0)
            for _ in range(rest_pace.FUNDING_PER_5_MINUTES - 2):  # a pre-read of each contract's own history
                self.take(f"{FAPI}/fapi/v1/fundingRate?symbol=AAAUSDT&limit=200")
            self.assertEqual(sum(self.slept), 600.0)
            self.now[0] += 300  # the pages' window is over
            self.take(f"{FAPI}/fapi/v1/fundingInfo")
            for _ in range(rest_pace.FUNDING_PER_5_MINUTES - 3):
                self.take(f"{FAPI}/fapi/v1/fundingRate?symbol=AAAUSDT&limit=200")
            for owed, waited in ((2, 600.0), (3, 900.0)):  # fundingInfo and contracts with a short history at T
                with mock.patch.object(warmup_read.TABLE, "owed", owed):
                    warmup_read.start(["AAAUSDT"])
                self.assertEqual(sum(self.slept), waited, owed)


if __name__ == "__main__":
    unittest.main()
