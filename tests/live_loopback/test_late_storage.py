"""The run's own Redis pauses, as while a stalled disk holds an fsync, on the loopback venue (#6709)."""

import os
from pathlib import Path
import signal
import time
import unittest

from engine.live_cache import STALL_SECONDS
from tests.live_loopback.harness import SYMBOL, TERMS, Loopback, needs_redis
from tests.live_loopback.test_waiting_entries import slow

SYMBOLS = (SYMBOL, "ETHUSDT", "SOLUSDT")
ORDER = ("POST", "/fapi/v1/order")


def redis(run) -> int:
    """The process ID of the runner's Redis child."""
    for path in Path("/proc").glob("[0-9]*/status"):
        try:
            child = f"\nPPid:\t{run.process.pid}\n" in path.read_text() and b"redis-server" in (path.parent / "cmdline").read_bytes()
        except OSError:
            continue
        if child:
            return int(path.parent.name)
    raise AssertionError("the runner has no Redis child")


@needs_redis
class LateStorageTests(unittest.TestCase):
    def test_a_pause_while_an_entry_is_sent_holds_the_others_past_the_next_bar_and_the_stop_goes_out(self):
        with Loopback(wallet="1000", symbols=SYMBOLS) as run:
            entering = slow(run, 4)  # 20 seconds for each entry's account read: the others wait past the next bar
            run.start()
            run.ready()
            entering.append(True)
            child, answer, paused = redis(run), run.venue.answer, []

            def pausing(method, path, params):
                if (method, path) == ORDER and not paused:
                    paused.append(time.monotonic())
                    os.kill(child, signal.SIGSTOP)
                return answer(method, path, params)
            run.venue.answer = pausing
            for symbol in SYMBOLS:
                run.venue.bar(symbol, TERMS["price"], volume=2)
            run.wait(lambda: run.venue.open_algos(), what="the first entry's stop at the venue")
            self.assertLess(time.monotonic() - paused[0], 10)  # while Redis is paused
            run.wait_event("entries_closed", reason="persistence_late")
            while time.monotonic() - paused[0] < 25:
                self.assertEqual(run.venue.requested(*ORDER), 1)
                time.sleep(0.5)
            os.kill(child, signal.SIGCONT)
            run.wait(lambda: len(run.venue.open_algos()) == len(SYMBOLS), timeout=90, what="every entry and its stop")
            entering.clear()
            decided, released = run.named("entry_held"), run.named("entry_released")
            self.assertEqual([row["client_order_id"] for row in released], [row["client_order_id"] for row in decided])
            self.assertGreater(released[-1]["held_ns"], 60 * 10**9)
            self.assertEqual([row["reasons"] for row in run.named("entries_opened")], [["persistence_late"]])
            self.assertEqual(run.named("stopping"), [])
            run.stop()
            self.assertEqual(run.wait_exit(120), 0)
            self.assertEqual(run.events()[-1]["event"], "clean_stop")

    def test_a_stop_during_a_pause_closes_and_ends_clean_only_once_redis_answers(self):
        with Loopback() as run:
            run.start()
            run.enter()
            child = redis(run)
            os.kill(child, signal.SIGSTOP)
            run.stop()
            run.wait(lambda: not run.venue.position(SYMBOL, "LONG"), timeout=20, what="the position closed")
            time.sleep(8)
            self.assertIsNone(run.process.poll())
            self.assertEqual(run.named("clean_stop"), [])
            os.kill(child, signal.SIGCONT)
            self.assertEqual(run.wait_exit(60), 0)
            self.assertEqual(run.events()[-1]["event"], "clean_stop")

    def test_a_pause_without_end_and_a_killed_child_end_the_run(self):
        for sent, soonest, latest in ((signal.SIGSTOP, STALL_SECONDS - 1, STALL_SECONDS + 5), (signal.SIGKILL, 0, 5)):
            with self.subTest(sent.name), Loopback() as run:
                run.start()
                run.ready()
                child, began = redis(run), time.monotonic()
                os.kill(child, sent)
                try:
                    self.assertEqual(run.wait_event("stopping", timeout=latest)["reason"], "persistence_failure")
                    self.assertGreaterEqual(time.monotonic() - began, soonest)
                finally:
                    if sent == signal.SIGSTOP:
                        os.kill(child, signal.SIGCONT)
                self.assertNotEqual(run.wait_exit(120), 0)
                self.assertEqual(run.named("clean_stop"), [])


if __name__ == "__main__":
    unittest.main()
