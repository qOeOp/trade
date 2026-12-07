"""Live's mark prices for the pages (live/marks.py): read only while a page asks, per environment, never stale."""

import unittest
from unittest.mock import patch

from engine.live_errors import LiveRefusal
from live import marks, serve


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
        found = listing(("live", "running", ["BTCUSDT"]))
        with patch("live.control.listing", lambda config, binding=None: dict(found)):
            self.assertEqual(serve.read(None, "/api/live")["marks"], {}, "no serving control: no marks")
            serve.read(None, "/api/live", prices=self.marks)
            self.marks.refresh()
            self.assertEqual(serve.read(None, "/api/live", prices=self.marks)["marks"],
                             {"live": {"BTCUSDT": {"mark": "75000.1", "observed_ns": "7"}}})


if __name__ == "__main__":
    unittest.main()
