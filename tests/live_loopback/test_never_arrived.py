"""Live on the loopback venue when an order never reached Binance (#6771): an entry is lost alone once two checks a minute apart
prove it absent, also for the starts after; a stop still closes its position and ends the run, whose account is then free."""

import threading
import unittest

from engine import live_session
from tests.live_loopback.harness import SYMBOL, TERMS, Loopback, needs_redis
from tests.live_loopback.probe_source import SOURCE
from tests.live_loopback.test_unknown_submit import UNKNOWN

BOUND = live_session.SUBMISSION_UNRESOLVED_SECONDS + 60


def lost_beside_a_position(run) -> threading.Event:
    """One position with its stop, then an entry Binance takes only once the returned event is set; it is lost alone."""
    run.start()
    run.enter()
    arrives = threading.Event()
    run.venue.late("POST", "/fapi/v1/order", arrives, 503)
    run.venue.bar(SYMBOL, TERMS["price"], volume=2)
    run.wait_event("entries_closed", reason="unverified")
    run.wait_event("entry_denied", timeout=BOUND, detail="entry_never_arrived")
    run.wait_event("entries_opened", timeout=60)
    return arrives


def gets_its_stop(case, run, arrives) -> None:
    before, stops = len(run.venue.open_algos()), run.named("stopping")  # an earlier start's
    arrives.set()
    run.wait(lambda: len(run.venue.open_algos()) == before + 1, 60, "the late fill's stop")
    case.assertEqual((run.named("stopping"), run.venue.errors), (stops, []))


class NeverArrivedTests(unittest.TestCase):
    def test_an_entry_is_lost_alone_then_one_more_leaves_and_a_late_fill_gets_its_stop(self):
        with Loopback(wallet="1000") as run:
            arrives = lost_beside_a_position(run)
            self.assertEqual((str(run.venue.position(SYMBOL, "LONG")), len(run.venue.open_algos())), ("0.002", 1))
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait(lambda: len(run.venue.open_algos()) == 2, 120, "the next entry with its stop")
            gets_its_stop(self, run, arrives)
            run.stop()
            self.assertEqual((run.wait_exit(), run.events()[-1]["event"], run.venue.position(SYMBOL, "LONG")), (0, "clean_stop", 0))

    def test_a_stop_after_a_lost_entry_checks_once_more_and_ends_clean(self):
        with Loopback(wallet="1000") as run:
            lost_beside_a_position(run)
            run.stop()
            self.assertEqual(run.wait_exit(), 0, run.log()[-3000:])
            end = run.events()[-1]
            self.assertEqual((end["event"], end["source_failed"], len(run.named("entry_denied"))), ("clean_stop", False, 1))

    def test_a_later_entry_over_the_limit_only_with_the_lost_one_is_refused_alone_and_one_over_it_by_itself_ends_the_run(self):
        """152 USDT each, the limit 300; then one of 380."""
        with Loopback(source=SOURCE.replace('BUY, Quantity.from_str("0.002"),\n                                             Price',
                                            'BUY, Quantity.from_str("0.005" if code == 8 else "0.002"),\n                                             Price')) as run:
            run.start()
            run.ready()
            run.venue.fail("POST", "/fapi/v1/order", 503, UNKNOWN)
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait_event("entry_denied", timeout=BOUND + 60, detail="entry_never_arrived")
            run.wait_event("entries_opened", timeout=60)
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait_event("entry_denied", timeout=90, detail="entry_over_with_lost")
            self.assertEqual((run.named("stopping"), run.venue.orders), ([], {}))
            run.venue.bar(SYMBOL, TERMS["price"], volume=8)
            run.wait_event("stopping", timeout=90, reason="entry_admission_failed")
            self.assertEqual(run.wait_exit(), 1, run.log()[-3000:])

    def test_a_lost_stop_closes_its_position_and_the_run_ends_with_the_account_free(self):
        with Loopback() as run:
            run.start()
            run.ready()
            run.venue.fail("POST", "/fapi/v1/algoOrder", 503, UNKNOWN)
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait_event("stopping", timeout=150, reason="protection_missing")
            self.assertEqual(run.wait_exit(timeout=150), 0, run.log()[-3000:])
            end = run.events()[-1]
            self.assertEqual((end["event"], end["source_failed"], run.venue.position(SYMBOL, "LONG")), ("clean_stop", True, 0))


@needs_redis
class NeverArrivedRestartTests(unittest.TestCase):
    def test_the_next_start_trades_on_and_a_late_fill_still_gets_its_stop(self):
        with Loopback(wallet="1000") as run:
            arrives = lost_beside_a_position(run)
            run.venue.trade_at(SYMBOL, "75200.0")  # the position's stop fills: a flat account
            run.wait(lambda: not run.venue.position(SYMBOL, "LONG"), 30, "the position closed")
            run.venue.trade_at(SYMBOL, TERMS["price"])  # back above the trigger of the late fill's stop
            run.interrupt()
            self.assertEqual(run.wait_exit(), 3, run.log()[-3000:])
            run.start()
            self.assertIs(run.wait_event("resuming")["held"], False)
            run.wait(lambda: len(run.named("warmup")) == 2, what="the next start's warm-up")
            gets_its_stop(self, run, arrives)
            self.assertEqual(len(run.named("entry_denied")), 1)


if __name__ == "__main__":
    unittest.main()
