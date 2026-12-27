"""Live on the loopback venue when Binance schedules the delisting of a contract mid-run (#4093): the contract stays
TRADING and its deliveryDate becomes the delisting time. The rc7 adapter sends no status for it; the runner hands the
source one PRE_CLOSE, as a replay's lifecycle bundle gives it, and the contract leaves the pool: no entry goes out on it, whether
or not the source follows its status, until Binance withdraws the delisting."""

import re
import time
import unittest

from live import compare
from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE

STATUS_SOURCE = SOURCE.replace("        self.subscribe_bars(self.bar_type)\n", """        self.subscribe_bars(self.bar_type)
        self.subscribe_instrument_status(self.iid)

    def on_instrument_status(self, status):
        print(f"probe status {status.instrument_id} {status.action.name} {status.is_trading}", flush=True)
""", 1)


class DelistingTests(unittest.TestCase):
    def test_a_scheduled_delisting_reaches_the_source_once_as_pre_close(self):
        assert STATUS_SOURCE != SOURCE
        with Loopback(wallet="1000", source=STATUS_SOURCE) as run:
            run.start()
            run.enter()  # its entry's read shows the placeholder deliveryDate: no status
            statuses = lambda: re.findall(r"^probe status (.+)$", run.log(), re.MULTILINE)  # noqa: E731
            self.assertEqual(statuses(), [])
            run.venue.set_symbol(SYMBOL, delivery=(time.time_ns() // 1_000_000) + 7 * 86_400_000)
            # Within a poll (30 s), with no entry's read and long before the periodic account read (300 s).
            run.wait(statuses, 50, what="the PRE_CLOSE of the scheduled delisting")
            denied = lambda: [row["detail"] for row in run.events() if row["event"] == "entry_denied"]  # noqa: E731
            for count in (1, 2):  # denied natively, and no second PRE_CLOSE
                run.venue.bar(SYMBOL, TERMS["price"], volume=2)
                run.wait(lambda count=count: len(denied()) == count, what=f"denial {count}")
            self.assertEqual((set(denied()), len(run.venue.open_algos())), ({"entry_outside_membership"}, 1))
            run.venue.bar(SYMBOL, TERMS["price"], volume=3)  # the position still closes
            run.wait(lambda: not run.venue.open_algos(), what="the position closed")
            # Withdrawn: the next read, within a poll, brings it back.
            run.venue.set_symbol(SYMBOL, delivery=4_133_404_800_000)
            run.wait(lambda: [row for row in run.events() if row["event"] == "delisting_scheduled"
                              and row["scheduled_ms"] is None], 50, what="the withdrawal")
            run.enter()
            # Scheduled again before the poll reads it: the waiting entry's own read denies it.
            run.venue.set_symbol(SYMBOL, delivery=(time.time_ns() // 1_000_000) + 7 * 86_400_000)
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait(lambda: len(denied()) == 3, what="the waiting entry's denial")
            self.assertIn(denied()[-1], ("not_a_member", "entry_outside_membership"))
            self.assertEqual(len(run.venue.open_algos()), 1)
            self.assertEqual(statuses(), [f"{SYMBOL}-PERP.BINANCE PRE_CLOSE None"])
            noticed = compare.noticed(run.events())  # what `live compare` gives its replay
            self.assertEqual(list(noticed), [SYMBOL])
            self.assertLess(abs(time.time_ns() - noticed[SYMBOL]), 600 * 10**9)
            run.stop()
            self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
            self.assertEqual(run.events()[-1]["event"], "clean_stop")
            self.assertEqual(run.venue.errors, [])


if __name__ == "__main__":
    unittest.main()
