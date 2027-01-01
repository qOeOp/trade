"""Live on the loopback venue when a run whose source reported a finding of its own is interrupted (#6788): it starts again, its
position keeps its stop, and the finding fails the run when a STOP ends it."""

import unittest

from tests.live_loopback.harness import SYMBOL, Loopback, needs_redis
from tests.live_loopback.probe_source import SOURCE

REPORTS = '''
    def on_order_filled(self, event):
        self.findings.append("a fault the source only reports")
'''


@needs_redis
class FindingsRestartTests(unittest.TestCase):
    def test_an_interrupted_run_with_a_finding_starts_again_and_fails_when_it_ends(self):
        with Loopback(wallet="1000", source=SOURCE + REPORTS) as run:
            run.start()
            run.enter()
            run.interrupt()
            self.assertEqual(run.wait_exit(), 3, run.log()[-3000:])
            self.assertEqual((run.events()[-1]["event"], run.named("source_findings")[-1]["finding_count"]), ("interrupted", 1))
            self.assertEqual((str(run.venue.position(SYMBOL, "LONG")), len(run.venue.open_algos())), ("0.002", 1))
            run.start()
            self.assertEqual(run.wait_event("held_covered")["holding"], 1)
            run.venue.trade_at(SYMBOL, "75200.0")  # the stop fills at Binance: the hold ends flat and the next start trades
            self.assertEqual(run.wait_exit(), 3, run.log()[-3000:])
            run.start()
            run.wait(lambda: len(run.named("warmup")) == 2, what="the next start's warm-up")
            run.stop()
            self.assertEqual(run.wait_exit(), 1, run.log()[-3000:])
            self.assertEqual((run.events()[-1]["event"], run.events()[-1]["source_failed"]), ("clean_stop", True))


if __name__ == "__main__":
    unittest.main()
