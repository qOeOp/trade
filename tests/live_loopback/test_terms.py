"""Live on the loopback venue when Binance changes contracts' terms mid-run (#6931; the owner, 2027-01-01): an entry on one whose
tick became finer is lost alone; after any other change the run's orders could be refused, or fill in sizes it cannot book, so it ends."""

from decimal import Decimal
import re
import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback, needs_redis

OTHER = "ETHUSDT"
SYMBOLS = tuple(f"C{number:02d}USDT" for number in range(13))


def closed(run: Loopback) -> list[tuple]:
    return [(row["symbol"], row["status"], row["detail"]) for row in run.named("entries_closed")]


def held(run: Loopback) -> list[str]:
    return [symbol for symbol in run.symbols if run.venue.position(symbol, "LONG")]


def protected(run: Loopback, *symbols: str) -> bool:
    return held(run) == sorted(symbols) == sorted(algo.symbol for algo in run.venue.open_algos())


class TermsTests(unittest.TestCase):
    def test_one_of_13_entries_of_a_close_is_lost_alone_and_the_positions_go_on(self):
        finer, smaller, both, *rest = SYMBOLS
        with Loopback(wallet="5000", symbols=SYMBOLS) as run:
            run.start()
            run.ready()

            def act(volume, *symbols, price=TERMS["price"]):
                for symbol in symbols:
                    run.venue.bar(symbol, price, volume=volume)

            def until(condition, what):
                run.wait(lambda: run.named("stopping") or condition(), 180, what)
                self.assertEqual(run.named("stopping"), [])

            run.venue.set_symbol(finer, tick="0.01")  # 0.10 -> 0.01: the new tick has another decimal
            act(2, *SYMBOLS)
            until(lambda: protected(run, smaller, both, *rest), "twelve entries with their stops")
            self.assertEqual(closed(run), [(finer, "TERMS_CHANGED", "price_increment: loaded 0.10, exchange 0.01")])
            self.assertEqual([row["detail"] for row in run.named("entry_denied")], ["entry_terms_changed"])
            # Positions whose contract changes: one is stopped out at a price of the new tick, one is closed by its source.
            stopped, sold, *rest = rest
            for symbol in (stopped, sold):
                run.venue.set_symbol(symbol, tick="0.01")
            act(1, stopped, price="75000.03")
            act(3, sold, price="76000.07")
            until(lambda: protected(run, smaller, both, *rest), "one position stopped out and one closed")
            # The other terms, and the first contract again: none is read for it, and nothing is said twice.
            act(3, smaller, both)
            until(lambda: protected(run, *rest), "two more closed")
            run.venue.set_symbol(smaller, min_notional="5")
            run.venue.set_symbol(both, tick="0.01", min_notional="5")
            act(2, finer, smaller, both)
            until(lambda: len(run.named("entry_denied")) == 4, "three more denied")
            self.assertEqual(sorted(closed(run)), [
                (finer, "TERMS_CHANGED", "price_increment: loaded 0.10, exchange 0.01"),
                (smaller, "TERMS_CHANGED", "min_notional: loaded 50, exchange 5"),
                (both, "TERMS_CHANGED", "price_increment: loaded 0.10, exchange 0.01; min_notional: loaded 50, exchange 5")])
            denied = [row["client_order_id"] for row in run.named("entry_denied")]
            self.assertEqual({row["detail"] for row in run.named("entry_denied")}, {"entry_terms_changed"})
            self.assertEqual([run.log().count(f"probe denied {order} ") for order in denied], [1] * 4)
            self.assertTrue(protected(run, *rest))
            self.assertEqual({Decimal(tick) for tick in re.findall(r"^probe bar \d+ 2 \S+ (\S+)$", run.log(), re.MULTILINE)},
                             {Decimal("0.10")})  # the instruments Nautilus loaded at the start, never reloaded
            run.stop()
            self.assertEqual(run.wait_exit(200), 0, run.log()[-3000:])
            self.assertEqual((run.events()[-1]["event"], held(run), run.venue.open_algos()), ("clean_stop", [], []))

    def test_any_other_change_ends_the_run_at_the_next_entry_with_nothing_left(self):
        for first, change, said in ((None, {"tick": "1"}, "price_increment: loaded 0.10, exchange 1"),
                                    ("0.01", {"step": "0.0001"}, "size_increment: loaded 0.001, exchange 0.0001")):
            with self.subTest(**change), Loopback(wallet="1000", symbols=(SYMBOL, OTHER)) as run:
                run.start()
                run.enter()
                if first:  # a finer tick before it, which the run goes on after
                    run.venue.set_symbol(OTHER, tick=first)
                    run.venue.bar(OTHER, TERMS["price"], volume=2)
                    run.wait(lambda: run.named("entry_denied"), what="the entry denied")
                run.venue.set_symbol(OTHER, **change)
                run.venue.bar(OTHER, TERMS["price"], volume=2)
                run.wait(lambda: run.named("stopping"), what="the run stopping")
                self.assertEqual(run.wait_exit(200), 1)
                [refused] = run.named("entry_refused")
                self.assertEqual(refused["code"], "TERMS_CHANGED")
                self.assertIn(said, refused["detail"])
                self.assertEqual((held(run), run.venue.open_algos()), ([], []))

    @needs_redis
    def test_a_start_again_loads_the_new_terms_and_enters(self):
        with Loopback(wallet="1000", symbols=(SYMBOL, OTHER)) as run:
            run.start()
            run.ready()
            run.venue.set_symbol(SYMBOL, tick="0.01")
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait(lambda: run.named("entry_denied"), what="the entry denied")
            run.interrupt()
            self.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
            run.start()
            run.wait(lambda: len(run.named("warmup")) == 4, 150, "both contracts warm again")
            at = run.named("warmup")[-1]["at_ns"]
            run.wait(lambda: time.time_ns() > at + 10**9, what="T gone by")
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait(lambda: run.venue.open_algos(), what="the entry's stop at the venue")
            self.assertEqual(re.findall(r"^probe bar \d+ 2 \S+ (\S+)$", run.log(), re.MULTILINE), ["0.01"])
            self.assertEqual((len(run.named("entry_denied")), len(closed(run))), (1, 1))
            run.stop()
            self.assertEqual(run.wait_exit(200), 0, run.log()[-3000:])


if __name__ == "__main__":
    unittest.main()
