"""Live on the loopback venue when its streams misbehave (the user stream drops, a closed kline arrives twice) and when
the price runs past a stop's limit."""

import time
import unittest
from pathlib import Path

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE

TEMPLATE = Path(__file__).resolve().parents[2] / ".agents/skills/research-round/templates/passed_stop.py"


def closing_source() -> str:
    """The probe with research-round's passed_stop.py in it, as a strategy source copies it."""
    source = TEMPLATE.read_text(encoding="utf-8") + "\n\n" + SOURCE
    for old, new in (("class Probe(Strategy):", "class Probe(PassedStop, Strategy):"),
                     ("        self.iid = instrument_id\n", "        self.iid = self.instrument_id = instrument_id\n"),
                     ("    def on_bar(self, bar):\n", "    def on_order_canceled(self, event):\n"
                      "        self.passed_stop_ended(event)\n\n    on_order_expired = on_order_canceled\n\n"
                      "    def on_bar(self, bar):\n        self.close_passed_stops(bar)\n")):
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    return source


class UserStreamTests(unittest.TestCase):
    def test_a_dropped_user_stream_closes_entries_and_a_stop_filled_meanwhile_is_taken_up(self):
        with Loopback() as run:
            run.start()
            run.enter()
            run.venue.drop_user_streams()
            run.wait(lambda: run.named("entries_closed"), what="entries closed")
            run.venue.bar(SYMBOL, "75000", low="74000")  # the stop triggers at the venue
            run.wait(lambda: run.named("entries_opened"), what="entries opened again")
            run.wait(lambda: run.native("PositionClosed"), what="the stop's fill in the native cache")
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)
            run.stop()
            self.assertEqual(run.wait_exit(), 0)
            self.assertEqual(run.events()[-1]["event"], "clean_stop")


class PassedStopTests(unittest.TestCase):
    def test_a_triggered_stop_the_price_ran_past_leaves_the_position_uncovered_and_ends_the_run_flat(self):
        """#5482: rc7's adapter keeps the order ACCEPTED; only its venue ID changes."""
        with Loopback() as run:
            run.start()
            run.ready()
            run.venue.bar(SYMBOL, TERMS["price"], volume=8)
            run.wait(lambda: run.venue.open_algos(), what="the entry's limited stop")
            run.venue.bar(SYMBOL, "70000", high="70000", low="70000", open="70000", volume=1)
            run.wait(lambda: run.named("stopping"), timeout=240, what="the run stopping")
            self.assertEqual(run.named("stopping")[0]["reason"], "protection_missing")
            self.assertEqual(run.native("OrderTriggered"), [])
            run.wait_exit()
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)
            self.assertEqual(run.venue.errors, [])

    def test_a_source_with_the_template_closes_it_and_replaces_the_stop_when_a_close_misses(self):
        with Loopback(source=closing_source()) as run:
            run.start()
            run.ready()
            run.venue.bar(SYMBOL, TERMS["price"], volume=8)
            run.wait(lambda: run.venue.open_algos(), what="the entry's limited stop")
            run.venue.miss_next_ioc()
            run.venue.bar(SYMBOL, "70000", high="70000", low="70000", open="70000", volume=1)
            run.wait(lambda: run.native("OrderExpired"), what="the closing order's expiry")
            run.wait(lambda: [algo for algo in run.venue.open_algos() if algo.trigger < 70000], what="the new stop")
            run.venue.bar(SYMBOL, "69000", high="69000", low="69000", open="69000", volume=1)
            run.wait(lambda: run.native("PositionClosed"), what="the position closed")
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)
            self.assertEqual(run.named("stopping"), [])
            self.assertEqual([run.native(kind) for kind in ("OrderDenied", "OrderRejected")], [[], []])
            self.assertEqual(run.venue.errors, [])


class DuplicateKlineTests(unittest.TestCase):
    def test_a_closed_kline_pushed_twice_reaches_the_source_once(self):
        with Loopback() as run:
            run.start()
            run.ready()
            run.venue.repeat_next_kline()
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait(lambda: run.venue.open_algos(), what="the entry's stop")
            settled = time.monotonic() + 20  # a second entry from the repeated kline would follow within seconds
            run.wait(lambda: run.named("entry_refused") or len(run.named("entry_verified")) > 1
                     or time.monotonic() > settled, what="a second entry or none")
            self.assertEqual(run.named("entry_refused"), [])
            self.assertEqual(len(run.named("entry_verified")), 1)


if __name__ == "__main__":
    unittest.main()
