"""Live's public prices for the pages (live/prices.py): read only while a page asks, per environment, never stale."""

import unittest
from unittest.mock import patch

from engine.live_errors import LiveRefusal
from live import prices as marks, serve
from tests.helpers import Answer, refused


def listing(*runs):
    return {"runs": [{"config": {"environment": environment}, "host": {"state": state}, "symbols": symbols}
                     for environment, state, symbols in runs]}


class MarksTests(unittest.TestCase):
    def setUp(self):
        self.now, self.reads, self.answers = 0.0, [], {"live": {"BTCUSDT": "75000.1", "ETHUSDT": "2000"},
                                                       "demo": {"BTCUSDT": "74000"}}

        def read(environment):
            self.reads.append(environment)
            answer = self.answers[environment]
            if isinstance(answer, Exception):
                raise answer
            return answer

        self.marks = marks.Marks(read, clock=lambda: self.now, now_ns=lambda: 7)

    def test_runs_not_ended_are_marked_each_at_its_own_venue(self):
        wanted = marks.wanted(listing(("live", "running", ["BTCUSDT"]), ("demo", "interrupted", ["BTCUSDT"]),
                                      ("live", None, ["SOLUSDT"]), ("live", "clean_stopped", ["ETHUSDT"]),
                                      ("demo", "preflight_complete", ["XRPUSDT"])))
        self.assertEqual(wanted, {"live": {"BTCUSDT", "SOLUSDT"}, "demo": {"BTCUSDT"}},
                         "an interrupted run or one of unknown state may hold a position")
        self.assertEqual(self.marks.view(wanted), {"live": {}, "demo": {}}, "nothing read before a page asked")
        self.marks.refresh()
        self.assertEqual(self.marks.view(wanted), {"live": {"BTCUSDT": {"mark": "75000.1", "observed_ns": "7"}},
                                                   "demo": {"BTCUSDT": {"mark": "74000", "observed_ns": "7"}}})

    def test_no_page_no_read_and_a_failed_read_leaves_no_old_price(self):
        self.marks.refresh()
        self.assertEqual(self.reads, [], "no page asked: Binance is not read")
        wanted = {"live": frozenset({"BTCUSDT"})}
        self.marks.view(wanted)
        self.marks.refresh()
        self.answers["live"] = LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "HTTP 503")
        self.now = marks.SHOWN_SECONDS - 1
        self.marks.refresh()
        self.assertIn("BTCUSDT", self.marks.view(wanted)["live"])
        self.now = marks.SHOWN_SECONDS + 1
        self.marks.refresh()
        self.assertEqual(self.marks.view(wanted), {"live": {}}, "an old mark is not shown")
        self.now += marks.IDLE_SECONDS
        reads = len(self.reads)
        self.marks.refresh()
        self.assertEqual(len(self.reads), reads, "the page stopped asking: reads stop")

    def test_the_listing_carries_the_marks_of_its_runs(self):
        found, held = listing(("live", "running", ["BTCUSDT"])), serve.Background(prices=self.marks)
        with patch("live.control.listing", lambda config, binding=None: dict(found)):
            serve.read(None, "/api/live", held)
            self.marks.refresh()
            self.assertEqual(serve.read(None, "/api/live", held)["marks"],
                             {"live": {"BTCUSDT": {"mark": "75000.1", "observed_ns": "7"}}})

    def test_a_chart_window_is_read_page_by_page_at_its_own_venue_and_bounded(self):
        asked = []

        class Read:
            def __init__(self, origin):
                self.origin = origin

            def get(self, path, **params):
                asked.append((self.origin, params["startTime"], params["limit"]))
                first = params["startTime"]
                return [[first + i * 60_000, "1", "2", "0.5", "1.5", "10"] for i in range(params["limit"])][:1500]

        with patch("live.prices._PublicRead", Read):
            found = marks.minutes("demo", "ETHUSDT", 0, 2000 * 60_000, now_ms=lambda: 0)
            with self.assertRaises(LiveRefusal):
                marks.minutes("live", "ETHUSDT", 0, (marks.MAX_MINUTES + 1) * 60_000)
        self.assertEqual(len(found), 2000)
        self.assertEqual(found[1], [60_000, 1.0, 2.0, 0.5, 1.5, 10.0])
        self.assertEqual(asked, [("https://demo-fapi.binance.com", 0, 1500), ("https://demo-fapi.binance.com", 90_000_000, 500)])

    def test_a_kline_that_cannot_be_read_is_refused_and_never_kept(self):
        """#6953"""
        whole = [60_000, "1", "1", "1", "1", "1"]
        for page in ([[60_000, "x", "1", "1", "1", "1"]], [[60_000, "NaN", "1", "1", "1", "1"]], [[float("inf"), *whole[1:]]], [whole[:3]], [None], [{}], [[0, *whole[1:]]]):
            with self.subTest(page=page), patch.object(marks._PublicRead, "get", return_value=page) as read:
                for _ in range(2):
                    self.assertEqual(refused(marks.minutes, "live", "BTCUSDT", 60_000, 120_000,
                                             error=LiveRefusal).code, "LIVE_ACCOUNT_RESPONSE")
                self.assertEqual(read.call_count, 2)

    def test_an_answer_that_reports_the_ips_weight_is_read_too(self):
        """Binance's all do; the page's reader has its own constructor (#6758)."""
        rows = {"symbols": [{"symbol": "MOVRUSDT", "status": "SETTLING"}]}
        with patch("urllib.request.OpenerDirector.open", return_value=Answer(rows, used=12)):
            self.assertEqual(marks.not_trading(["MOVRUSDT"]), {"MOVRUSDT": "SETTLING"})

    def test_a_read_whose_connection_drops_is_sent_again_and_then_refused(self):
        """Any other error would end the thread that keeps the pages' marks (live.serve)."""
        with patch("urllib.request.OpenerDirector.open", side_effect=ConnectionResetError) as sent, patch("time.sleep"):
            self.assertRaises(LiveRefusal, marks.premium_index, "live")
        self.assertEqual(sent.call_count, 3)

    def test_a_contract_binance_is_delisting_is_not_trading_and_no_answer_says_nothing(self):
        rows = {"symbols": [{"symbol": "BTCUSDT", "status": "TRADING"}, {"symbol": "MOVRUSDT", "status": "SETTLING"}]}
        with patch("live.prices._PublicRead._get_once", side_effect=[rows, marks._Passing("failed"), []]) as asked:
            self.assertEqual(marks.not_trading(["BTCUSDT", "MOVRUSDT"]), {"MOVRUSDT": "SETTLING"})
            self.assertIsNone(marks.not_trading(["MOVRUSDT"]))
            self.assertIsNone(marks.not_trading(["MOVRUSDT"]), "an answer of another shape")
            self.assertEqual(asked.call_count, 3, "one attempt a read: the page waits for it")
            with patch("engine.binance_ban.left", return_value=5):
                self.assertIsNone(marks.not_trading(["MOVRUSDT"]), "nothing is asked during a ban")


if __name__ == "__main__":
    unittest.main()
