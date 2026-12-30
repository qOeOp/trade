"""A connection lost while an entry waits for its account read, on the loopback venue (#6605)."""

import time
import unittest

from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.test_waiting_entries import SYMBOLS, slow


class DroppedEntryTests(unittest.TestCase):
    def test_an_entry_held_by_a_dropped_socket_is_denied_alone_and_the_next_is_sent(self):
        """#6605: reopening takes longer than an entry is held, so the drop used to end the run and close every position."""
        with Loopback(wallet="1000", symbols=SYMBOLS[:2]) as run:
            entering = slow(run, 2)
            run.start()
            run.ready()
            run.venue.bar(SYMBOLS[0], TERMS["price"], volume=2)
            run.wait(lambda: run.venue.position(SYMBOLS[0], "LONG") and run.venue.open_algos(), what="a position and its stop")
            time.sleep((70 - time.time() % 60) % 60)
            close = (time.time() // 60 + 1) * 60
            entering.append(True)
            run.venue.bar(SYMBOLS[1], TERMS["price"], volume=2)
            time.sleep(close + 3 - time.time())
            for socket in list(run.venue.user_sockets):
                socket.close()
            entering.clear()
            run.wait(lambda: run.named("entry_denied"), timeout=90, what="the held entry's denial")
            self.assertIn(run.named("entry_denied")[0]["detail"], ("entry_hold_bar", "entry_hold_expired"))
            run.wait(lambda: run.named("entries_opened"), timeout=150, what="the gate")
            self.assertEqual((run.venue.position(SYMBOLS[1], "LONG"), run.named("stopping")), (0, []))
            self.assertTrue(run.venue.position(SYMBOLS[0], "LONG"))
            run.venue.bar(SYMBOLS[1], TERMS["price"], volume=2)
            run.wait(lambda: run.venue.position(SYMBOLS[1], "LONG"), timeout=150, what="the next entry")
            run.stop()
            self.assertEqual(run.wait_exit(120), 0)


if __name__ == "__main__":
    unittest.main()
