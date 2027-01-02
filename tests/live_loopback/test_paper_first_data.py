"""The Paper runner on the loopback venue: a contract whose mark price does not come at the start, as when the connection for its
stream fails (#7040)."""
from __future__ import annotations

import time
import unittest

from engine.paper_klines import FIRST_DATA_NS
from tests.live_loopback.harness import TERMS, needs_redis
from tests.live_loopback.test_paper_settlement import HELD, IID, OTHER, OTHER_IID, PaperRun

SECOND = 10**9


@needs_redis
class PaperFirstDataTests(unittest.TestCase):
    def begin(self) -> tuple[PaperRun, int]:
        """A run that hears no mark price of OTHER, and enters HELD on its first minute; with its T."""
        run, self.lost = self.enterContext(PaperRun()), True
        send = run.venue._mark
        run.venue._mark = lambda symbol, *rest: None if self.lost and symbol == OTHER else send(symbol, *rest)
        run.start()
        start = run.wait(lambda: run.lines("waiting"), "input start")[0]["until_ns"]
        run.wait(lambda: time.time_ns() > start + SECOND, "warm-up")
        run.venue.bar(HELD, TERMS["price"], volume=2)
        run.wait(lambda: run.lines("order", type="OrderInitialized", instrument_id=IID), "the entry", 90)
        return run, start

    @staticmethod
    def opened(run: PaperRun) -> list[dict]:
        return run.lines("position", type="PositionOpened", instrument_id=IID)

    def test_an_entry_waits_for_it_and_goes_out(self):
        run, start = self.begin()
        run.wait(lambda: time.time_ns() > start + 75 * SECOND, "some seconds of waiting", 60)
        self.assertEqual([event["type"] for event in run.lines("order", instrument_id=IID)], ["OrderInitialized"])
        self.lost = False
        run.wait(lambda: self.opened(run), "the entry that waited", 90)
        self.assertEqual(run.lines("entry_not_sent"), [])

    def test_while_it_does_not_come_no_contract_is_entered_and_the_run_says_why(self):
        run, start = self.begin()
        [line] = run.wait(lambda: run.lines("entry_not_sent"), "the entry not sent", 90)
        why = f"no first data since the start: {OTHER_IID}"
        self.assertEqual((line["code"], line["reason"], line["instrument_id"]), ("PAPER_FIRST_DATA_MISSING", why, IID))
        self.assertGreaterEqual(line["wall_ns"], start + FIRST_DATA_NS)
        self.assertEqual([event["type"] for event in run.lines("order", client_order_id=line["client_order_id"])],
                         ["OrderInitialized", "OrderCanceled"])
        self.assertEqual(run.said().count(f"Paper: no entry goes out: {why}"), 1)
        self.assertEqual(self.opened(run), [])
        self.lost = False
        run.venue.bar(HELD, TERMS["price"], volume=2)
        run.wait(lambda: self.opened(run), "an entry once it has come", 150)
        self.assertEqual(len(run.lines("entry_not_sent")), 1)


if __name__ == "__main__":
    unittest.main()
