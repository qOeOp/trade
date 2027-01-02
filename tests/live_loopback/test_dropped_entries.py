"""A connection lost while an entry waits for its account read, on the loopback venue (#6605, #6704)."""

import time
import unittest

from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.test_waiting_entries import SYMBOLS, slow


class DroppedEntryTests(unittest.TestCase):
    def drop(self, run, entering) -> None:
        """One contract holds a position with its stop; the other's entry waits when the user stream drops, 3 s after
        the close it was decided on."""
        run.start()
        run.opens()
        run.venue.bar(SYMBOLS[0], TERMS["price"], volume=2)
        run.wait(lambda: run.venue.position(SYMBOLS[0], "LONG") and run.venue.open_algos(), what="a position and its stop")
        time.sleep((70 - time.time() % 60) % 60)
        close = (time.time() // 60 + 1) * 60
        entering.append(True)
        run.venue.bar(SYMBOLS[1], TERMS["price"], volume=2)
        time.sleep(close + 3 - time.time())
        run.venue.drop_user_streams()
        entering.clear()

    def end(self, run) -> None:
        self.assertEqual(run.named("stopping"), [])
        run.stop()
        self.assertEqual(run.wait_exit(120), 0)

    def test_an_entry_held_by_a_dropped_socket_is_sent_once_when_every_contracts_price_comes_again(self):
        with Loopback(wallet="1000", symbols=SYMBOLS[:2]) as run:
            self.drop(run, slow(run, 2))
            run.wait(lambda: run.venue.position(SYMBOLS[1], "LONG") and len(run.venue.open_algos()) == 2, timeout=60,
                     what="the held entry and its stop")
            time.sleep(70)  # a second one would have been sent
            self.assertEqual(str(run.venue.position(SYMBOLS[1], "LONG")), "0.002")
            self.assertEqual((len(run.named("entry_released")), run.named("entry_denied")), (1, []))
            self.end(run)

    def test_while_one_contracts_price_does_not_come_it_is_denied_alone_and_the_next_is_sent(self):
        """#6605: the drop used to end the run and close every position."""
        with Loopback(wallet="1000", symbols=SYMBOLS[:2]) as run:
            entering, mark = slow(run, 2), run.venue._mark
            # None of the entry's contract at all: a position without prices for a minute would end the run.
            run.venue._mark = lambda symbol: None if symbol == SYMBOLS[1] and run.venue.position(SYMBOLS[0], "LONG") and not run.named("entry_denied") else mark(symbol)
            self.drop(run, entering)
            run.wait(lambda: run.named("entry_denied"), timeout=90, what="the held entry's denial")
            self.assertIn(run.named("entry_denied")[0]["detail"], ("entry_hold_bar", "entry_hold_expired"))
            run.wait(lambda: run.named("entries_opened"), timeout=150, what="the gate")
            self.assertEqual(run.venue.position(SYMBOLS[1], "LONG"), 0)
            self.assertTrue(run.venue.position(SYMBOLS[0], "LONG"))
            run.venue.bar(SYMBOLS[1], TERMS["price"], volume=2)
            run.wait(lambda: run.venue.position(SYMBOLS[1], "LONG"), timeout=150, what="the next entry")
            self.end(run)


if __name__ == "__main__":
    unittest.main()
