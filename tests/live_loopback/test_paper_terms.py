"""The Paper runner on the loopback venue when Binance makes a contract's tick finer (#6933; the owner, 2027-01-02): while the run
holds a position, its stop and a resting entry on it, and as it resumes with them on the new tick."""
from __future__ import annotations

from decimal import Decimal
import time
import unittest

from tests.live_loopback.harness import TERMS, needs_redis
from tests.live_loopback.test_paper_settlement import HELD, IID, OTHER, OTHER_IID, PaperRun


@needs_redis
class PaperTermsTests(unittest.TestCase):
    def test_a_finer_tick_costs_that_contracts_entries_alone_until_a_resume(self):
        with PaperRun() as run:
            def refused(number: int) -> None:
                run.wait(lambda: len(run.lines("entry_not_sent")) == number, f"refused entry {number}", 100)
                last = run.lines("entry_not_sent")[-1]
                self.assertEqual((last["code"], last["instrument_id"]), ("TERMS_CHANGED", IID))
                self.assertIn("price_increment: loaded 0.10, exchange 0.01", last["reason"])

            def fills(iid: str) -> list[str]:
                return [line["last_px"] for line in run.lines("order", type="OrderFilled", instrument_id=iid)]

            def closed(iid: str) -> int:
                return len(run.lines("position", type="PositionClosed", instrument_id=iid))
            run.start()
            run.hold()
            with run.venue.lock:
                run.venue.terms[HELD].update(tick="0.01")
            run.venue.bar(HELD, TERMS["price"], volume=2)
            run.venue.bar(OTHER, TERMS["price"], volume=2)
            refused(1)
            run.wait(lambda: len(fills(OTHER_IID)) == 2, "the other contract's entry", 30)
            with run.venue.lock:
                run.venue.terms[OTHER].update(tick="0.001")
            run.venue.bar(OTHER, "75600.372", volume=3)  # a close at a price of the new tick, with no start between
            run.wait(lambda: closed(OTHER_IID) and fills(OTHER_IID)[-1] == "75600.37", "the other contract's close", 100)
            entered = len(fills(OTHER_IID))

            run.wait(lambda: 5 < time.time() % 60 < 35, "a minute's middle", 60)
            run.pause()
            run.resume()
            run.venue.bar(HELD, "75600.37", volume=2)  # a price of the new tick, which this start loaded
            run.wait(lambda: len(fills(IID)) == 2, "an entry on the new tick", 100)
            self.assertEqual((fills(IID)[1], closed(IID)), ("75600.37", 0))
            run.venue.bar(HELD, Decimal(TERMS["price"]) * Decimal("0.97"), volume=1)  # through the stop and the resting entry
            run.venue.bar(OTHER, TERMS["price"], volume=2)
            run.wait(lambda: closed(IID) and len(fills(IID)) >= 4, "the first stop's and the resting entry's fills", 100)
            run.wait(lambda: len(fills(OTHER_IID)) > entered, "the other contract's entry after the resume", 30)
            run.wait(lambda: 5 < time.time() % 60 < 35, "a minute's middle", 60)
            run.pause()
            self.assertEqual((run.lines("refusal"), len(run.lines("entry_not_sent"))), ([], 1))


if __name__ == "__main__":
    unittest.main()
