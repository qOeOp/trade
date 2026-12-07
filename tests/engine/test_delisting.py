"""Paper and Live hand a source the PRE_CLOSE of a perpetual Binance has scheduled for delisting, which the pinned
Nautilus's Binance adapter never sends and a replay's lifecycle bundle gives (engine.delisting, #4093)."""
from __future__ import annotations

from concurrent.futures import Future
import unittest
from unittest import mock

from engine import delisting

IID = "AUDIOUSDT-PERP.BINANCE"
DELISTING_MS = 1_715_846_400_000  # 2024-05-16 08:00 UTC


def row(symbol: str = "AUDIOUSDT", **fields) -> dict:
    return {"symbol": symbol, "contractType": "PERPETUAL", "status": "TRADING", "deliveryDate": DELISTING_MS, **fields}


class Source:
    def __init__(self, *followed: str):
        self._runner_status_followed = set(followed)


class ScheduledTests(unittest.TestCase):
    def test_a_trading_perpetual_with_a_delivery_date_before_the_placeholder_is_scheduled(self):
        """rc10's futures_symbol_status: [1, 2100-12-25 08:00 UTC) on a TRADING perpetual, nothing else."""
        cases = {"scheduled": (row(), DELISTING_MS),
                 "tradifi perpetual": (row(contractType="TRADIFI_PERPETUAL"), DELISTING_MS),
                 "last instant before the placeholder": (row(deliveryDate=delisting.UNSCHEDULED_MS - 1),
                                                         delisting.UNSCHEDULED_MS - 1),
                 "placeholder": (row(deliveryDate=delisting.UNSCHEDULED_MS), None),
                 "zero": (row(deliveryDate=0), None),
                 "settling": (row(status="SETTLING"), None),
                 "pre-settle (rc7 maps it itself)": (row(status="PRE_SETTLE"), None),
                 "quarterly future": (row(contractType="CURRENT_QUARTER"), None),
                 "not a number": (row(deliveryDate="1715846400000"), None),
                 "no row": (None, None)}
        for name, (found, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(delisting.scheduled_ms(found), expected)


class AnnounceTests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(delisting.strategy_runtime.STRATEGIES, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_each_following_source_gets_one_native_pre_close_per_process(self):
        following, other, silent = Source(IID), Source("BTCUSDT-PERP.BINANCE"), Source()
        delisting.strategy_runtime.STRATEGIES.update(A=following, B=other, C=silent)
        handed = []
        row_of = delisting.rows_by_instrument([row(), row("BTCUSDT", deliveryDate=delisting.UNSCHEDULED_MS)])
        for now in (5, 6):  # a later read hands nothing again
            delisting.announce(row_of, now, lambda source, status: handed.append((source, status)))
        [(source, status)] = handed
        self.assertIs(source, following)
        self.assertEqual((str(status.instrument_id), status.action.name, status.is_trading, status.ts_event,
                          status.ts_init, status.reason),
                         (IID, "PRE_CLOSE", None, 5, 5, "Binance deliveryDate 2024-05-16T08:00:00+00:00"))

    def test_a_source_that_raises_does_not_stop_the_others(self):
        first, second = Source(IID), Source(IID)
        delisting.strategy_runtime.STRATEGIES.update(A=first, B=second)
        handed = []

        def deliver(source, status):
            handed.append(source)
            if source is first:
                raise ValueError("recorded by its guard")
        delisting.announce(delisting.rows_by_instrument([row()]), 5, deliver)
        self.assertEqual(handed, [first, second])

    def test_follows_records_subscriptions_and_unsubscriptions_on_the_way_to_the_native_call(self):
        class Native:
            def subscribe_instrument_status(self, instrument_id):
                calls.append(("subscribe", str(instrument_id)))

            def unsubscribe_instrument_status(self, instrument_id):
                calls.append(("unsubscribe", str(instrument_id)))
        calls: list = []
        source = type("Followed", (delisting.Follows, Native), {})()
        source.subscribe_instrument_status(IID)
        self.assertEqual(source._runner_status_followed, {IID})
        source.unsubscribe_instrument_status(IID)
        self.assertEqual((source._runner_status_followed, calls), (set(), [("subscribe", IID), ("unsubscribe", IID)]))


class PollTests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(delisting.strategy_runtime.STRATEGIES, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.now = [0.0]
        self.reads: list[Future] = []

        def submit(read):
            future: Future = Future()
            self.reads.append(future)
            return future
        patch = mock.patch.object(delisting.warmup_venue.POOL, "submit", submit)
        patch.start()
        self.addCleanup(patch.stop)

    def test_it_reads_only_while_a_source_follows_a_status_and_at_most_every_poll(self):
        handed = []
        poll = delisting.Poll(list, clock=lambda: self.now[0])
        poll.tick(lambda source, status: handed.append(status))
        self.assertEqual(self.reads, [])
        delisting.strategy_runtime.STRATEGIES["A"] = Source(IID)
        poll.tick(lambda source, status: handed.append(status))
        self.assertEqual(len(self.reads), 1)
        self.reads[0].set_exception(OSError("dropped"))
        poll.tick(lambda source, status: handed.append(status))  # the failed read is dropped
        self.now[0] = delisting.POLL_SECONDS - 1
        poll.tick(lambda source, status: handed.append(status))
        self.assertEqual(len(self.reads), 1)
        self.now[0] = delisting.POLL_SECONDS
        poll.tick(lambda source, status: handed.append(status))
        self.assertEqual(len(self.reads), 2)
        poll.tick(lambda source, status: handed.append(status))  # still reading
        self.reads[1].set_result([row()])
        poll.tick(lambda source, status: handed.append(status))
        self.assertEqual([status.action.name for status in handed], ["PRE_CLOSE"])


if __name__ == "__main__":
    unittest.main()
