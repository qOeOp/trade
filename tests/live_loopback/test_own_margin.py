"""A Live run at leverage 3 adds to its own position on the loopback venue: the venue's available balance, which
subtracts that position's initial margin, falls below the cash floor, and the entry is still admitted as replay's
rule 2 admits it (issue #4211)."""

from decimal import Decimal
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback


class OwnMarginTests(unittest.TestCase):
    def test_a_second_entry_past_the_runs_own_margin_is_admitted(self):
        # Wallet 200, floor 170: the first entry's 152 USDT position takes 50.67 of margin at leverage 3, so the venue
        # reports 149.33 available; exposure with the second entry is 304, within 3 times the equity of 200.
        with Loopback(wallet="200", leverage=3) as run:
            run.start()
            run.enter()
            self.assertLess(Decimal(run.venue._balance()["availableBalance"]), Decimal("170"))
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait(lambda: run.venue.position(SYMBOL, "LONG") == Decimal("0.004") and len(run.venue.open_algos()) == 2,
                     what="the second entry filled with its own stop")
            run.stop()
            self.assertEqual(run.wait_exit(), 0, run.log()[-3000:])
            self.assertEqual((run.named("entry_refused"), run.events()[-1]["event"]), ([], "clean_stop"))
            self.assertEqual((run.venue.position(SYMBOL, "LONG"), run.venue.errors), (Decimal(0), []))


if __name__ == "__main__":
    unittest.main()
