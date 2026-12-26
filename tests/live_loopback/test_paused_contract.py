"""Live on the loopback venue: a missing bar in a run with a contract that only paused (test_ended_contract; #6402). The
run waits for it, and then starts again with every contract."""

import time
import unittest

from tests.live_loopback.harness import SYMBOL
from tests.live_loopback.test_ended_contract import halted, warms_up_again


class PausedContractTests(unittest.TestCase):
    def test_it_waits_for_a_contract_that_comes_back(self):
        run = halted(self, status="SETTLING")  # no delisting time: it may trade again
        time.sleep(100)
        self.assertEqual(run.named("stopping"), [])
        run.venue.set_symbol(SYMBOL, status="TRADING")
        warms_up_again(self, run)
        run.wait(lambda: len(run.named("warmup")) == 4, 150, "the warm-up of both contracts")
        self.assertEqual((run.named("warmup_refused"), run.venue.errors), ([], []))


if __name__ == "__main__":
    unittest.main()
