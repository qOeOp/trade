"""Entries on 13 contracts while Binance's REST answers nothing for a while, on the loopback venue (#6652)."""

from contextlib import ExitStack, contextmanager, nullcontext
import threading
import time
import unittest

from engine import rest_pace
from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE, one_by_one

# Command 2 as an IOC limit, on the contracts named S… a short with its stop 1% above.
BOTH_SIDES = SOURCE.replace("OrderSide.BUY", "self.sides[0]").replace("OrderSide.SELL", "self.sides[1]").replace(
    "        self.limited = False\n", """        self.limited = False
        self.short = str(instrument_id).startswith("S")
        self.sides = (OrderSide.SELL, OrderSide.BUY) if self.short else (OrderSide.BUY, OrderSide.SELL)
""", 1).replace('Decimal("1.001")', 'Decimal("0.999" if self.short else "1.001")').replace(
    "expire = {}", "expire = dict(time_in_force=TimeInForce.IOC)").replace(
    "position.avg_px_open * 0.99)", "position.avg_px_open * (1.01 if self.short else 0.99))")
ONE_BY_ONE = one_by_one(BOTH_SIDES)
SIDES = {f"L{number:02d}USDT": "LONG" for number in range(3)} | {f"S{number:02d}USDT": "SHORT" for number in range(10)}


@contextmanager
def unanswered(venue, *methods, status=503, headers=None, begins=lambda method: True):
    """REST answers every request of `methods` with `status` and handles none, once `begins(method)`."""
    whole = venue._fault
    fault = {"status": status, "headers": headers or {}, "body": {"code": -1001, "msg": "Internal error."}}

    def refused(method, path):
        found = whole(method, path)  # asked for a refused request too: UnreadEntryTests weighs each there
        return fault if method in methods and begins(method) else found

    venue._fault = refused
    try:
        yield
    finally:
        venue._fault = whole


@contextmanager
def hanging(venue, begins):
    """REST takes every GET, once `begins(method)`, and answers none until the end, a read's 15 seconds and its repeats included."""
    whole, ended = venue._fault, threading.Event()
    venue._fault = lambda method, path: whole(method, path) or ({"hang": ended} if method == "GET" and begins(method) else None)
    try:
        yield
    finally:
        venue._fault = whole
        ended.set()


class UnreadEntryTests(unittest.TestCase):
    @contextmanager
    def entering(self, outage=lambda venue, begins: nullcontext(), source=ONE_BY_ONE, first=13):
        """A run whose `first` of 13 contracts enter on one bar, once five are held with their stops, and what ends its `outage`; it
        must end flat, and every request it sent, a failed one too, must fit Binance's minute, past which stops and closes are
        refused (#6677). The venue begins the outage: a read is refused from the fifth entry's request on, so none releases a
        sixth, and any other request from the fifth stop on. An entry's own request that is refused would end the run (#6855)."""
        asked: list[tuple[float, int]] = []  # (when, Binance's weight)
        entered, stopped = list[float](), threading.Event()
        with Loopback(wallet="5000", symbols=tuple(SIDES), source=source) as run:
            fault = run.venue._fault

            def weighed(method, path):
                if method == "GET":  # an order weighs 0; by path alone, so a read of one contract weighs as one of all
                    asked.append((time.monotonic(), rest_pace.kline_weight(500) if path in rest_pace.KLINE_PATHS
                                  else rest_pace.weight(path, False)))
                if (method, path) == ("POST", "/fapi/v1/order"):
                    entered.append(time.monotonic())
                return fault(method, path)

            def begins(method):
                if len(run.venue.open_algos()) == 5:
                    stopped.set()
                return len(entered) >= 5 if method == "GET" else stopped.is_set()

            run.venue._fault = weighed
            run.start()
            run.ready()
            with ExitStack() as cut:
                cut.enter_context(outage(run.venue, begins))
                for symbol in [*SIDES][:first]:
                    run.venue.bar(symbol, TERMS["price"], volume=2)
                run.wait(lambda: len(run.venue.open_algos()) == 5, timeout=120, what="five entries with their stops")
                yield run, cut.close
            self.assertEqual((self.held(run), run.venue.open_algos()), ([], []))
            for row in run.named("entry_denied"):
                self.assertEqual(row["detail"], "entry_account_unavailable")
                self.assertEqual(run.log().count(f"probe denied {row['client_order_id']} "), 1)
                self.assertNotIn(row["client_order_id"], run.venue.submitted)
        self.assertLessEqual(max(sum(weight for at, weight in asked if begin <= at < begin + 60) for begin, _ in asked), 2400)

    def held(self, run) -> list[str]:
        return [symbol for symbol, side in SIDES.items() if run.venue.position(symbol, side)]

    def decided(self, run) -> None:
        run.wait(lambda: run.named("stopping") or len(run.venue.open_algos()) + len(run.named("entry_denied")) == len(SIDES),
                 timeout=180, what="every entry held with its stop, or denied")
        self.assertEqual(run.named("stopping"), [])

    def denied(self, run) -> None:
        """A read repeats for some 5 s before it fails, so an outage of about that length may end first and deny none."""
        run.wait(lambda: run.named("entry_denied") or run.named("stopping"), timeout=50, what="the first entry whose read failed")

    def outage(self, seconds: float, denials: int) -> None:
        with self.entering(lambda venue, begins: unanswered(venue, "GET", "POST", "PUT", "DELETE", begins=begins)) as (run, answer):
            stops = {algo.algo_id for algo in run.venue.open_algos()}
            time.sleep(seconds)
            self.denied(run)
            answer()
            self.decided(run)
            self.assertLessEqual(stops, {algo.algo_id for algo in run.venue.open_algos()})
            self.assertEqual({algo.symbol for algo in run.venue.open_algos()}, set(self.held(run)))
            self.assertIn(len(run.named("entry_denied")), range(1, denials + 1))
            run.stop()
            self.assertEqual(run.wait_exit(200), 0)

    def test_six_seconds_without_an_account_read_deny_only_the_entries_that_met_them(self):
        self.outage(6, 2)

    def test_twenty_seconds_without_an_account_read_deny_only_the_entries_that_met_them(self):
        self.outage(20, 6)

    def test_entries_of_one_close_that_meet_an_outage_lose_only_those_whose_own_read_met_it(self):
        """#6815: eight wait. A read that fails loses the first of them; the others share the next ones that succeed."""
        with self.entering(source=BOTH_SIDES, first=5) as (run, _):
            stops, planned = {algo.algo_id for algo in run.venue.open_algos()}, run.venue.planned
            for symbol in [*SIDES][5:]:
                run.venue.bar(symbol, TERMS["price"], volume=2)

            def closed(method=None):
                return not all(planned[symbol] for symbol in [*SIDES][5:])
            with unanswered(run.venue, "GET", "POST", "PUT", "DELETE", begins=closed):
                run.wait(closed, timeout=70, what="the bars' close")
                self.denied(run)
            self.decided(run)
            self.assertLessEqual(stops, {algo.algo_id for algo in run.venue.open_algos()})
            self.assertEqual({algo.symbol for algo in run.venue.open_algos()}, set(self.held(run)))
            self.assertIn(len(run.named("entry_denied")), range(1, 3))
            run.stop()
            self.assertEqual(run.wait_exit(200), 0)

    def test_a_read_that_never_ends_denies_only_its_entry_and_the_ones_behind_it_are_sent(self):
        """#6787."""
        with self.entering(hanging) as (run, answer):
            stops = {algo.algo_id for algo in run.venue.open_algos()}
            self.denied(run)
            answer()
            self.decided(run)
            [row] = run.named("entry_denied")
            self.assertIn(f"probe denied {row['client_order_id']} LIVE_OBSERVATION_STALE", run.log())
            self.assertLessEqual(stops, {algo.algo_id for algo in run.venue.open_algos()})
            self.assertEqual(({algo.symbol for algo in run.venue.open_algos()}, len(self.held(run))),
                             (set(self.held(run)), len(SIDES) - 1))
            run.stop()
            self.assertEqual(run.wait_exit(200), 0)

    def unread(self, stop: bool, reason: str, code: int) -> None:
        """Every read fails until the run has closed what it held."""
        with self.entering(lambda venue, begins: unanswered(venue, "GET", begins=begins)) as (run, answer):
            self.decided(run)
            self.assertEqual((len(run.named("entry_denied")), len(self.held(run))), (8, 5))
            if stop:
                run.stop()
            run.wait(lambda: not self.held(run), timeout=120, what="the closes")
            answer()
            self.assertEqual(run.wait_exit(200), code)
            self.assertEqual([row["reason"] for row in run.named("stopping")], [reason])

    def test_reads_that_keep_failing_send_no_entry_and_a_stop_still_ends_flat(self):
        self.unread(True, "requested", 0)

    def test_reads_that_keep_failing_send_no_entry_and_the_brake_still_ends_flat(self):
        self.unread(False, "drawdown_unverified", 1)  # a minute without the account's equity counts as the brake reached

    def test_a_ban_denies_the_waiting_entries_without_asking_for_each_and_reads_resume_after_it(self):
        with self.entering(lambda venue, begins: unanswered(venue, "GET", "POST", "PUT", "DELETE", status=418,
                                                            headers={"Retry-After": "25"}, begins=begins)) as (run, answer):
            self.decided(run)
            answer()
            banned = [path for _, path, status in run.venue.requests if status == 418]
            self.assertEqual((len(run.named("entry_denied")), len(self.held(run))), (8, 5))
            # Nautilus's account refresh of the entry that met the ban, and its own of each minute.
            self.assertLessEqual(banned.count("/fapi/v2/account"), 2, banned)
            time.sleep(25)
            again = next(symbol for symbol in SIDES if symbol not in self.held(run))
            run.venue.bar(again, TERMS["price"], volume=2)
            run.wait(lambda: len(run.venue.open_algos()) == 6, timeout=120, what="a later entry, read and sent")
            self.assertEqual(run.named("stopping"), [])
            run.stop()
            self.assertEqual(run.wait_exit(200), 0)


if __name__ == "__main__":
    unittest.main()
