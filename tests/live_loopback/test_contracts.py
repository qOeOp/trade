"""Live on the loopback venue with six contracts at once, as production runs them (issue #3786): each contract's
instance trades and protects its own leg, a user stream drop and a stop filled meanwhile touch only their own
contract, a stop ends every contract flat, and a start again holds all six legs until their own stops have
filled."""

from decimal import Decimal
import time
import unittest

from engine import rest_pace
from tests.live_loopback.harness import TERMS, Loopback, needs_redis

SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT")
TWELVE = (*SYMBOLS, "ADAUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT", "LTCUSDT", "TRXUSDT")


class ContractsTests(unittest.TestCase):
    def entered(self, run) -> None:
        """Warm up, then one entry on every contract in the same minute; returns once each has its stop."""
        run.start()
        run.ready()
        for symbol in SYMBOLS:
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == len(SYMBOLS), what="a stop on every contract")
        self.assertEqual(self.legs(run), {symbol: Decimal("0.002") for symbol in SYMBOLS})
        self.assertEqual(sorted(algo.symbol for algo in run.venue.open_algos()), sorted(SYMBOLS))

    def legs(self, run) -> dict[str, Decimal]:
        return {symbol: run.venue.position(symbol, "LONG") for symbol in SYMBOLS}

    def stopped_flat(self, run) -> None:
        run.stop()
        self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
        self.assertEqual(run.events()[-1]["event"], "clean_stop")
        self.assertEqual((self.legs(run), run.venue.open_algos(), run.venue.open_orders()),
                         ({symbol: Decimal(0) for symbol in SYMBOLS}, [], []))
        self.assertEqual((run.named("unresolved"), run.named("entry_refused"), run.venue.errors), ([], [], []))

    def test_a_stream_drop_and_a_stop_filled_meanwhile_touch_only_their_own_contract(self):
        with Loopback(wallet="1000", symbols=SYMBOLS) as run:
            self.entered(run)
            run.venue.drop_user_streams()
            run.wait(lambda: run.named("entries_closed"), what="entries closed")
            run.venue.bar("ETHUSDT", "75000", low="74000")  # ETH's stop triggers at the venue, unheard
            for symbol in SYMBOLS:
                if symbol != "ETHUSDT":
                    run.venue.bar(symbol, TERMS["price"])
            run.wait(lambda: run.named("entries_opened"), what="entries opened again")
            run.wait(lambda: run.native("PositionClosed"), what="ETH's stop fill in the native cache")
            self.assertEqual(self.legs(run), {symbol: Decimal(0 if symbol == "ETHUSDT" else "0.002")
                                              for symbol in SYMBOLS})
            self.assertEqual(sorted(algo.symbol for algo in run.venue.open_algos()),
                             sorted(symbol for symbol in SYMBOLS if symbol != "ETHUSDT"))
            self.stopped_flat(run)

    def test_a_stop_closes_every_contract_while_binance_answers_account_reads_slowly(self):
        """#6580: the read before the first close outlasted the whole STOP path, and every position stayed open."""
        with Loopback(wallet="1000", symbols=SYMBOLS) as run:
            self.entered(run)
            for path in ("/fapi/v1/time", "/fapi/v1/accountConfig", "/fapi/v1/openAlgoOrders", "/fapi/v1/openOrders"):
                run.venue.hang("GET", path, 5, times=1000)
            run.stop()
            run.wait(lambda: not any(self.legs(run).values()), what="every contract closed")
            with run.venue.lock:
                run.venue.faults.clear()
            self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
            self.assertEqual((run.events()[-1]["event"], run.named("unresolved")), ("clean_stop", []))

    @needs_redis
    def test_a_start_again_holds_every_contract_until_the_last_stop_has_filled(self):
        with Loopback(wallet="1000", symbols=SYMBOLS) as run:
            self.entered(run)
            stops = sorted(algo.algo_id for algo in run.venue.open_algos())
            warmed = len(run.named("warmup"))  # one per contract
            run.interrupt()
            self.assertEqual(run.wait_exit(), 3)  # interrupted
            posted = (run.venue.requested("POST", "/fapi/v1/order"), run.venue.requested("POST", "/fapi/v1/algoOrder"))
            run.start()  # six open legs: the start holds, with no source
            run.wait_event("held_covered", holding=len(SYMBOLS))
            self.assertEqual(sorted(algo.algo_id for algo in run.venue.open_algos()), stops)
            last = SYMBOLS[-1]
            for symbol in SYMBOLS[:-1]:
                run.venue.trade_at(symbol, "74000")  # five stops fill at the venue
            run.wait_event("held_covered", holding=1)
            self.assertEqual(self.legs(run), {symbol: Decimal("0.002" if symbol == last else 0) for symbol in SYMBOLS})
            self.assertEqual([algo.symbol for algo in run.venue.open_algos()], [last])
            run.venue.trade_at(last, "74000")
            self.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
            self.assertEqual((len(run.named("venue_flat_while_held")), run.events()[-1]["event"]), (1, "held_flat"))
            self.assertEqual((run.venue.requested("POST", "/fapi/v1/order"),
                              run.venue.requested("POST", "/fapi/v1/algoOrder")), posted)  # the hold sent nothing
            self.assertEqual((len(run.named("warmup")), run.named("unresolved"), run.venue.errors), (warmed, [], []))

    def test_twelve_entries_beside_a_spent_warm_up_wait_for_room_and_are_all_sent(self):
        """An entry on each of twelve contracts in the minute a warm-up spent its half of Binance's minute: their
        account reads pass their share of it, so the later ones wait for room, and their 30 s count from their first read
        (#4682, #4713). With Nautilus's own reads, which no budget counts, they stay within the minute (#6596)."""
        asked: list[tuple[float, int]] = []  # (when, Binance's weight)
        with Loopback(wallet="2000", symbols=TWELVE) as run:
            answer = run.venue.answer

            def weighed(method, path, params):
                if method == "GET":
                    asked.append((time.monotonic(), rest_pace.kline_weight(int(params.get("limit", 500)))
                                  if path in rest_pace.KLINE_PATHS else rest_pace.weight(path, "symbol" in params)))
                return answer(method, path, params)

            run.venue.answer = weighed
            run.start()
            run.ready()
            run.spend_warm_up()
            asked.append((time.monotonic(), rest_pace.WEIGHT_PER_MINUTE))  # the warm-up's, which sent nothing
            for symbol in TWELVE:
                run.venue.bar(symbol, TERMS["price"], volume=2)
            run.wait(lambda: len(run.venue.open_algos()) == len(TWELVE) or run.named("entry_refused"), timeout=240,
                     what="a stop on every contract")
            self.assertEqual([row["code"] for row in run.named("entry_refused")], [])  # was LIVE_OBSERVATION_STALE
            self.assertEqual(len(run.named("entry_verified")), len(TWELVE))
            self.assertEqual((run.named("unresolved"), run.venue.errors), ([], []))
            run.stop()
            self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
            self.assertEqual(run.events()[-1]["event"], "clean_stop")
        self.assertLessEqual(max(sum(weight for at, weight in asked if begin <= at < begin + 60) for begin, _ in asked), 2400)


if __name__ == "__main__":
    unittest.main()
