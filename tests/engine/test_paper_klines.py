"""engine.paper_klines: if this fails, a Paper run enters on a longer kline that never came, or says nothing of it, or keeps
its entries back when there is nothing to wait for (#6704)."""
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import mock

from nautilus_trader.trading import Strategy

from engine import boundary, paper_journal, paper_klines, strategy as strategy_runtime
from engine.paper_source import paper_callbacks
from tests.engine.helpers import subscribe
from tests.engine.test_boundary import AAA, BBB, CLOSE, HOUR, MINUTE, kline

HOURLY = f"{AAA}-1-HOUR-LAST-EXTERNAL"
MS = 1_000_000


class Source:
    """A Paper source's runner side: what engine.paper_source gives engine.boundary, without the queue for fills."""

    def __init__(self, case, *kinds: str, awaits: bool = True):
        self.case, self.seen = case, []
        for kind in kinds:
            subscribe(self, kind, CLOSE - 1)
        if awaits:
            self._runner_awaits = lambda iid, since: paper_klines.awaited(self, iid, since)

    def _runner_boundary(self, calls, _trigger):
        paper_klines.note(self)
        for call, _ in calls:
            call()

    def bar(self, period: str, close: int, iid: str = AAA) -> None:
        value = kline(period, close, iid)
        if period == "1-MINUTE":
            self.case.minutes[iid] = close
        paper_klines.arrived(self, value)
        boundary.bar(self, value, lambda _, bar: (paper_klines.handed(self, bar), self.seen.append((period, close))))


class FirstDataTests(unittest.TestCase):
    """#7040: if this fails, Paper enters though a contract's stream never came, or keeps entries back on a healthy start."""

    def setUp(self):
        self.recorder = SimpleNamespace(awaited={AAA, BBB}, awaited_told=False, last_bar={}, marks={})
        self.session = SimpleNamespace(warm_at=CLOSE, ended=frozenset(), trading=None)
        self.enterContext(mock.patch.object(paper_journal, "SESSION", self.session))

    def heard(self, *iids: str, minute: bool = True, mark: bool = True) -> None:
        self.recorder.last_bar |= dict.fromkeys(iids if minute else (), CLOSE + MINUTE - MS)
        self.recorder.marks |= dict.fromkeys(iids if mark else (), (CLOSE + 1, None))

    def at(self, seconds: int):
        return paper_klines.first_data(self.recorder, CLOSE + seconds * 10**9)

    def test_entries_wait_from_the_first_minutes_close_until_every_contracts_data_came(self):
        self.recorder.last_bar, self.recorder.marks = {BBB: CLOSE - MS}, {BBB: (CLOSE - 1, None)}  # a checkpoint's
        self.assertEqual(self.at(59), (False, None))  # an on_start entry fills in the first minute, as in a replay
        self.heard(AAA)
        self.assertEqual(self.at(61), (True, None))
        self.heard(BBB, mark=False)
        self.assertEqual(self.at(62), (True, None))
        self.heard(BBB)
        self.assertEqual(self.at(63), (False, None))
        self.recorder.marks.clear()
        self.assertEqual(self.at(1000), (False, None))  # once complete, it is over

    def test_what_still_misses_at_the_limit_is_told_once_and_ends_entries_until_it_comes(self):
        self.heard(AAA)
        self.assertEqual(self.at(114), (True, None))
        with mock.patch("builtins.print") as told:
            for seconds in (115, 116):
                self.assertEqual(self.at(seconds), (False, f"no first data since the start: {BBB}"))
        told.assert_called_once()
        self.heard(BBB)
        self.assertEqual(self.at(117), (False, None))

    def test_a_contract_that_does_not_trade_is_not_waited_for(self):
        self.heard(AAA)
        self.session.trading = frozenset({AAA.split("-")[0]})
        self.assertEqual(self.at(61), (False, None))


class PaperKlineTests(unittest.TestCase):
    def setUp(self):
        self.now, self.alerts, self.rows = CLOSE, {}, []
        self.minutes = {AAA: CLOSE, BBB: CLOSE}  # each contract's latest minute in the native cache
        self.session = SimpleNamespace(ended=frozenset(), trading=None, halts={}, missed_klines=set())
        clock = SimpleNamespace(timestamp_ns=lambda: self.now, cancel_timer=lambda name: self.alerts.pop(int(name.removeprefix("boundary-"))),
                                set_time_alert_ns=lambda name, at, callback: self.alerts.setdefault(at, callback))
        cache = SimpleNamespace(bar=lambda kind: SimpleNamespace(ts_event=self.minutes[str(kind.instrument_id)] - MS))
        # The ranking instance follows the kline; the other, whose entries it ranks, does not.
        self.ranker = Source(self, f"{AAA}-1-MINUTE-LAST-EXTERNAL", HOURLY)
        self.other = Source(self, f"{BBB}-1-MINUTE-LAST-EXTERNAL")
        for patch in (mock.patch.dict(strategy_runtime.STRATEGIES, {AAA: self.ranker, BBB: self.other}, clear=True),
                      mock.patch.object(Strategy, "clock", SimpleNamespace(__get__=lambda *_: clock)),
                      mock.patch.object(boundary, "native_cache", lambda _: cache), mock.patch.object(paper_klines, "native_cache", lambda _: cache),
                      mock.patch.object(paper_journal, "SESSION", self.session),
                      mock.patch.object(paper_journal, "journal", lambda kind, **fields: self.rows.append((kind, fields)))):
            self.enterContext(patch)

    def fire(self, at: int) -> None:
        self.now = max(self.now, at)
        self.alerts.pop(at)(None)

    def missing(self, at: int) -> list[str]:
        self.now = at
        return paper_klines.missing(at)

    def recorded(self) -> list[int]:
        self.assertEqual({(kind, fields["bar_type"]) for kind, fields in self.rows} - {("kline_missing", HOURLY)}, set())
        return [fields["missing_ns"] + MS for _, fields in self.rows]

    def lose(self) -> None:
        self.ranker.bar("1-MINUTE", CLOSE)
        self.assertEqual((self.ranker.seen, self.missing(CLOSE + MINUTE - 1)), ([], []))  # its minute is not over
        self.fire(CLOSE + MINUTE)
        self.assertEqual(self.ranker.seen, [("1-MINUTE", CLOSE)])

    def test_it_is_recorded_once_a_run_and_holds_every_instances_entries_until_it_comes(self):
        twin = Source(self, f"{BBB}-1-MINUTE-LAST-EXTERNAL", HOURLY)
        strategy_runtime.STRATEGIES["CCCUSDT-PERP.BINANCE"] = twin
        self.lose()
        twin.bar("1-MINUTE", CLOSE, BBB)
        self.fire(CLOSE + MINUTE)
        self.assertEqual(self.rows, [("kline_missing", {"bar_type": HOURLY, "missing_ns": CLOSE - MS})])
        for minute in (1, 2, 5):
            self.assertEqual(self.missing(CLOSE + minute * MINUTE), [HOURLY])
        self.ranker.bar("1-HOUR", CLOSE)
        self.assertEqual(self.missing(self.now), [HOURLY])  # the twin still lacks it
        twin.bar("1-HOUR", CLOSE)
        self.assertEqual((self.missing(self.now), self.recorded()), ([], [CLOSE]))

    def test_the_other_instance_first_or_second_enters_on_nothing(self):
        """A minute after the close the ranker's clock alert and the other's own minute come together, in either order."""
        for ranker_first in (True, False):
            with self.subTest(ranker_first=ranker_first):
                self.doCleanups()
                self.setUp()
                self.ranker.bar("1-MINUTE", CLOSE)
                self.now = CLOSE + MINUTE
                if ranker_first:
                    self.fire(CLOSE + MINUTE)
                self.other.bar("1-MINUTE", CLOSE + MINUTE, BBB)
                self.assertEqual(self.missing(CLOSE + MINUTE), [HOURLY])
                self.assertEqual(self.recorded(), [CLOSE])

    def test_the_next_of_its_type_opens_entries_again_and_goes_on_time(self):
        self.lose()
        self.ranker.bar("1-MINUTE", CLOSE + HOUR - MINUTE)
        self.ranker.bar("1-HOUR", CLOSE + HOUR)
        self.assertEqual(self.missing(CLOSE + HOUR), [HOURLY])  # it waits for the close's own minute, the source has not had it
        self.ranker.bar("1-MINUTE", CLOSE + HOUR)
        self.assertEqual(self.ranker.seen[2:], [("1-MINUTE", CLOSE + HOUR), ("1-HOUR", CLOSE + HOUR)])
        self.assertEqual((self.missing(CLOSE + HOUR), self.recorded()), ([], [CLOSE]))

    def test_the_next_close_waits_its_full_minute_again_whichever_comes_first(self):
        self.lose()
        self.ranker.bar("1-MINUTE", CLOSE + HOUR)
        self.assertEqual(len(self.ranker.seen), 1)
        self.ranker.bar("1-HOUR", CLOSE + HOUR)
        self.assertEqual(self.ranker.seen[1:], [("1-MINUTE", CLOSE + HOUR), ("1-HOUR", CLOSE + HOUR)])
        self.ranker.bar("1-MINUTE", CLOSE + HOUR + MINUTE)  # no close of the hour: waits for nothing
        self.assertEqual(self.ranker.seen[-1], ("1-MINUTE", CLOSE + HOUR + MINUTE))

    def test_a_source_without_the_wait_again_as_lives_does_not_wait(self):
        source = Source(self, f"{AAA}-1-MINUTE-LAST-EXTERNAL", HOURLY, awaits=False)
        source.bar("1-MINUTE", CLOSE)
        self.fire(CLOSE + MINUTE)
        source.bar("1-MINUTE", CLOSE + HOUR)
        self.assertEqual(source.seen, [("1-MINUTE", CLOSE), ("1-MINUTE", CLOSE + HOUR)])

    def test_the_next_close_of_a_contract_that_stopped_is_not_waited_for(self):
        for name, change in (("delisted", {"ended": frozenset({AAA})}), ("not TRADING", {"trading": frozenset({"BBBUSDT"})})):
            with self.subTest(name):
                self.doCleanups()
                self.setUp()
                self.lose()
                vars(self.session).update(change)
                self.assertEqual(self.missing(CLOSE + 2 * MINUTE), [])  # and its entries are not held back for good
                self.ranker.bar("1-MINUTE", CLOSE + HOUR)
                self.assertEqual((len(self.ranker.seen), self.recorded()), (2, [CLOSE]))

    def test_what_binance_does_not_send_is_not_missing(self):
        for name, change in (("delisted", {"ended": frozenset({AAA})}), ("not TRADING", {"trading": frozenset({"BBBUSDT"})}), ("minutes stopped", {})):
            with self.subTest(name):
                self.doCleanups()
                self.setUp()
                vars(self.session).update(change)
                self.minutes[AAA] = CLOSE if change else CLOSE - MINUTE
                self.assertEqual((self.missing(CLOSE + MINUTE), self.rows), ([], []))
        self.minutes[AAA] = CLOSE + 2 * MINUTE  # the minutes go on, after an outage or a halt: it is missing
        self.assertEqual((self.missing(CLOSE + 2 * MINUTE), self.recorded()), ([HOURLY], [CLOSE]))

    def test_a_source_that_handles_no_bar_has_what_came_all_the_same(self):
        """It acts on a timer and reads the cache: its klines were all counted as lost."""
        found = paper_callbacks(type("Timed", (Strategy,), {}))
        self.ranker._runner_boundary = lambda calls, _: [call() for call, _ in calls]
        with mock.patch.object(paper_journal, "MARKET", mock.Mock()), mock.patch.object(paper_journal.SESSION, "callback", nullcontext, create=True):
            for period in ("1-HOUR", "1-MINUTE"):
                found["on_bar"](self.ranker, kline(period, CLOSE))
        self.assertEqual((self.missing(CLOSE + MINUTE), self.rows), ([], []))

    def test_one_the_source_no_longer_follows_holds_nothing_back(self):
        self.lose()
        strategy_runtime.klines_of(self.ranker)["bars"].discard(HOURLY)
        self.assertEqual(self.missing(CLOSE + 2 * MINUTE), [])

    def test_an_outage_over_two_closes_leaves_a_row_for_each_but_those_of_a_halt(self):
        self.ranker.bar("1-HOUR", CLOSE)
        for at, trading in ((1.5, "BBBUSDT"), (2.5, "BBBUSDT"), (2.6, "AAAUSDT")):
            paper_klines.listed([{"symbol": trading, "status": "TRADING"}, {"symbol": "OLD", "status": "SETTLING"}], CLOSE + int(at * HOUR))
        self.assertEqual(self.session.halts, {"AAAUSDT": [[CLOSE + int(1.5 * HOUR), CLOSE + int(2.5 * HOUR)]],
                                              "BBBUSDT": [[CLOSE + int(2.6 * HOUR)] * 2]})
        self.ranker.bar("1-HOUR", CLOSE + 4 * HOUR)
        self.assertEqual(self.recorded(), [CLOSE + HOUR, CLOSE + 3 * HOUR])


if __name__ == "__main__":
    unittest.main()
