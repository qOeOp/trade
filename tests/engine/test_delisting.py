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

    def test_a_delisted_contract_gives_one_close_beside_its_pre_close(self):
        """#6390: Paper hands the CLOSE itself, as a replay's, once Binance no longer trades the contract."""
        source, handed = Source(IID), []
        closed = lambda found: delisting.delisted_ms(found, DELISTING_MS * 10**6)  # noqa: E731
        delisting.strategy_runtime.STRATEGIES.update(A=source)
        for status in ("TRADING", "SETTLING", "CLOSE"):
            row_of = delisting.rows_by_instrument([row(status=status)])
            for action, when_of in ((delisting.MarketStatusAction.PRE_CLOSE, delisting.scheduled_ms),
                                    (delisting.MarketStatusAction.CLOSE, closed)):
                delisting.announce(row_of, 5, lambda _, found: handed.append(found.action.name), action, when_of)
        self.assertEqual(handed, ["PRE_CLOSE", "CLOSE"])
        for found in (row(status="SETTLING", deliveryDate=delisting.UNSCHEDULED_MS), row(status=None), None,
                      row(status="SETTLING", contractType="CURRENT_QUARTER")):
            self.assertIsNone(closed(found))
        self.assertIsNone(delisting.delisted_ms(row(status="PRE_SETTLE"), DELISTING_MS * 10**6 - 1), "not before its time")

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

    def test_live_leaves_the_close_to_the_adapter(self):
        for closes, expected in ((True, ["CLOSE"]), (False, [])):
            handed: list = []
            delisting.strategy_runtime.STRATEGIES["A"] = Source(IID)
            poll = delisting.Poll(list, clock=lambda: self.now[0], closes=closes)
            poll.tick(lambda source, status: handed.append(status.action.name))
            self.reads[-1].set_result([row(status="SETTLING")])
            poll.tick(lambda source, status: handed.append(status.action.name))
            self.assertEqual(handed, expected)

    def test_reads_that_fail_for_ten_minutes_are_told_once_and_their_end(self):
        """#6916: no delisting is seen meanwhile."""
        told: list = []
        poll = delisting.Poll(list, clock=lambda: self.now[0], journal=lambda kind, **fields: told.append((self.now[0], kind, fields)))
        for failed in [True] * 25 + [False] * 2 + [True] * 2:
            poll.tick(lambda *_: None)
            self.reads[-1].set_exception(OSError("down")) if failed else self.reads[-1].set_result([row()])
            poll.tick(lambda *_: None)
            self.now[0] += delisting.POLL_SECONDS
        self.assertEqual(told, [(600, "contracts_unread", {"failure_type": "OSError"}), (750, "contracts_read", {})])

    def test_it_reads_at_most_every_poll_and_gives_the_rows_of_each_read_once(self):
        handed = []
        poll = delisting.Poll(list, clock=lambda: self.now[0])
        delisting.strategy_runtime.STRATEGIES["A"] = Source(IID)
        poll.tick(lambda source, status: handed.append(status))
        self.assertEqual(len(self.reads), 1)
        self.reads[0].set_exception(OSError("dropped"))
        self.assertIsNone(poll.tick(lambda source, status: handed.append(status)))  # the failed read is dropped
        self.now[0] = delisting.POLL_SECONDS - 1
        poll.tick(lambda source, status: handed.append(status))
        self.assertEqual(len(self.reads), 1)
        self.now[0] = delisting.POLL_SECONDS
        poll.tick(lambda source, status: handed.append(status))
        self.assertEqual(len(self.reads), 2)
        poll.tick(lambda source, status: handed.append(status))  # still reading
        self.reads[1].set_result([row()])
        self.assertEqual(poll.tick(lambda source, status: handed.append(status)), [row()])
        self.assertEqual([status.action.name for status in handed], ["PRE_CLOSE"])
        self.now[0] += 10
        self.assertIsNone(poll.tick(lambda source, status: handed.append(status)))
        self.assertEqual(len(self.reads), 2)
        poll.tick(lambda source, status: handed.append(status), 10)  # sooner, once a delisting is due
        self.assertEqual(len(self.reads), 3)


if __name__ == "__main__":
    unittest.main()
