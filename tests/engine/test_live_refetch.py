"""The klines Binance did not push, read once from its REST (engine.live_refetch); on a node: tests.live_loopback.test_fetched_kline."""

from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from nautilus_trader.indicators import SimpleMovingAverage
from nautilus_trader.model import Bar, BarType, Price, Quantity, StrategyId
from nautilus_trader.trading import Strategy, StrategyConfig

from engine import binance_ban, boundary, live_connection, live_refetch, live_venue, rest_pace
from engine.config import MINUTE_NS
from engine.live_refetch import SETTLE_NS

KIND = "BTCUSDT-PERP.BINANCE-5-MINUTE-LAST-EXTERNAL"
STEP = 5 * MINUTE_NS
CLOSE = 1000 * STEP
BASE = "https://fapi.binance.com"


def bar(close, kind=KIND):
    price = Price.from_str("1.0")
    return Bar(BarType.from_str(kind), price, price, price, price, Quantity.from_str("1"), close - 1_000_000, close)


def answer(found):
    """As Nautilus answers a request: ts_init is when it came."""
    return Bar(found.bar_type, found.open, found.high, found.low, found.close, found.volume, found.ts_event, found.ts_init + 17 * 10**9)


class RefetchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        rest_pace.clear()
        self.addCleanup(rest_pace.clear)
        source = SimpleNamespace(_runner_klines={"bars": {KIND}, "flows": set()}, _live_symbol="BTCUSDT",
                                 _runner_closes={"came": {KIND: CLOSE - STEP}, "handed": -1})
        self.came = source._runner_closes["came"]
        self.session = SimpleNamespace(refetch=live_refetch.Refetch(), sources={"BTCUSDT": source}, event=mock.Mock(),
                                       connection=live_connection.Connection(), settlement=SimpleNamespace(ended=set()),
                                       manifest={"config": {"environment": "live"}}, any_source=lambda: source,
                                       catalog=lambda: self.root)
        source._live, source.on_bar, source.on_data = self.session, mock.Mock(), mock.Mock()
        source.registered_indicators = []
        self.source = source
        self.rows: list = []  # what each read answers
        self.asked: list = []
        self.cancelled: list = []

        def submit(_, kind, close, *rest):
            self.asked.append((kind, close))
            rest[-1].start()
            return self.read(self.rows.pop(0), kind)
        self.enterContext(mock.patch.object(live_refetch.POOL, "submit", submit))
        self.enterContext(mock.patch.object(live_refetch, "native_cache", return_value=SimpleNamespace(
            instrument=lambda _: SimpleNamespace(price_precision=1, size_precision=3))))
        self.now = CLOSE
        self.enterContext(mock.patch.object(live_refetch, "time", SimpleNamespace(time_ns=lambda: self.now)))
        self.requested = self.enterContext(mock.patch.object(live_refetch.Strategy, "request_bars"))

    def read(self, found, kind=KIND):
        return SimpleNamespace(done=lambda: found != "running", exception=lambda: found if isinstance(found, OSError) else None,
                               result=lambda: found, cancel=lambda: self.cancelled.append(kind) or True)

    def kline(self, close=CLOSE):
        return bar(close), []

    def files(self):
        return len(list(self.root.rglob("*.parquet")))

    def tick(self, seconds, close=CLOSE):
        self.now = close + seconds * 10**9
        live_refetch.tick(self.session, close + seconds * 10**9)

    def test_a_missing_kline_is_read_once_at_its_time_and_never_two_closes_in_a_row(self):
        self.rows = [self.kline()]
        self.tick(SETTLE_NS // 10**9 - 1)
        self.assertEqual(self.asked, [])
        self.tick(16)
        self.tick(17)
        self.assertEqual((self.asked, self.requested.call_count), ([(KIND, CLOSE)], 1))
        self.assertTrue(live_refetch.answered(self.source, [answer(bar(CLOSE))]))
        self.tick(18)
        self.session.event.assert_called_once_with("klines_fetched", strict=False, close_ns=CLOSE, bar_types=[KIND], unread=[])
        self.came[KIND] = CLOSE
        self.tick(16, CLOSE + STEP)  # the stream stays silent: this one is missing
        self.assertEqual(len(self.asked), 1)
        self.came[KIND] = CLOSE + STEP  # pushed again
        self.rows = [self.kline(CLOSE + 2 * STEP)]
        self.tick(16, CLOSE + 2 * STEP)
        self.assertEqual(self.asked[1:], [(KIND, CLOSE + 2 * STEP)])

    def test_each_instance_gets_its_own_answer_once_and_the_last_takes_the_file_away(self):
        other = SimpleNamespace(**{**vars(self.source), "on_bar": mock.Mock()})
        self.session.sources["ETHUSDT"] = other
        self.source._runner_klines = {"bars": {KIND}, "flows": {KIND}}
        self.rows = [kline := self.kline()]
        self.tick(16)
        self.assertFalse(live_refetch.answered(self.source, [answer(bar(CLOSE - STEP))]))  # another request's
        with mock.patch.object(live_refetch.flow, "of_kline", return_value="flow"):
            self.assertTrue(live_refetch.answered(self.source, [answer(kline[0])]))
        self.assertTrue(live_refetch.answered(self.source, [answer(kline[0])]))  # and nothing more
        self.assertEqual(self.files(), 1)
        self.assertTrue(live_refetch.answered(other, [answer(kline[0])]))
        self.assertEqual(self.files(), 0)
        self.assertEqual([one.on_bar.call_args.args[0].ts_event for one in (self.source, other)], [kline[0].ts_event] * 2)
        self.source.on_data.assert_called_once_with("flow")

    def test_nothing_is_handed_from_a_failed_or_late_read_nor_when_the_push_came_first(self):
        for rows, late in (([OSError()], False), (["running"], True)):
            with self.subTest(rows=rows):
                self.session.refetch, self.rows = live_refetch.Refetch(), rows
                self.tick(16)
                self.tick(61 if late else 17)
        self.session.refetch, self.rows = live_refetch.Refetch(), ["running"]
        self.tick(16)
        self.came[KIND] = CLOSE
        self.session.refetch.reading[KIND] = self.read(self.kline()), [self.source]
        self.tick(17)
        self.assertEqual((self.session.refetch.fetched, self.files()), ({}, 0))
        self.assertEqual([call.kwargs["unread"] for call in self.session.event.call_args_list], [[KIND]] * 2)
        self.assertEqual(self.cancelled, [KIND])
        self.requested.assert_not_called()

    def test_a_few_files_at_a_time_and_each_answer_calls_for_the_next(self):
        """rc7 lists the whole Catalog for every request: hundreds of files would take the minute."""
        kinds = {KIND.replace("BTC", f"C{number}") for number in range(live_refetch.HANDED + 2)}
        self.source._runner_klines["bars"], self.came = kinds, self.source._runner_closes["came"]
        self.came.update(dict.fromkeys(kinds, CLOSE - STEP))
        with mock.patch.object(live_refetch.POOL, "submit",
                               lambda _, kind, *rest: rest[-1].start() or self.read((bar(CLOSE, kind), []))):
            self.tick(16)
        for left in range(len(kinds), 0, -1):
            self.assertEqual(self.files(), min(left, live_refetch.HANDED))
            self.assertTrue(live_refetch.answered(self.source, [answer(next(iter(self.session.refetch.asked.values())).bar)]))
        self.assertEqual((self.files(), self.source.on_bar.call_count), (0, len(kinds)))
        self.assertEqual(list(self.root.rglob("*MINUTE*")), [])  # an empty directory costs as much as a file
        self.tick(17)
        self.assertEqual(sorted(kind for call in self.session.event.call_args_list for kind in call.kwargs["bar_types"]), sorted(kinds))

    def test_what_needs_no_hand_over_takes_no_place_of_what_does(self):
        kinds = [KIND.replace("BTC", f"C{number:02}") for number in range(40)]
        self.source._runner_klines["bars"] = set(kinds)
        self.came.update(dict.fromkeys(kinds, CLOSE - STEP))
        with mock.patch.object(live_refetch.POOL, "submit", lambda _, kind, *rest: rest[-1].start() or self.read("running")):
            self.tick(16)
        for kind in kinds:
            self.session.refetch.reading[kind] = self.read(OSError() if kind < kinds[20] else (bar(CLOSE, kind), [])), [self.source]
        self.came.update(dict.fromkeys(kinds[20:-1], CLOSE))  # pushed meanwhile
        self.tick(17)
        self.assertEqual([str(call.args[1]) for call in self.requested.call_args_list], kinds[-1:])
        self.assertEqual(self.session.event.call_args.kwargs["unread"], kinds[:20])  # not those that were pushed

    def test_nothing_is_handed_once_the_contract_no_longer_trades_or_the_minute_is_over(self):
        for name in ("halted", "ended", "untraded", "late"):
            with self.subTest(name):
                self.session.refetch, self.rows = live_refetch.Refetch(), ["running"]
                self.session.connection = connection = live_connection.Connection()
                self.session.settlement.ended = set()
                self.tick(16)
                self.session.refetch.reading[KIND] = self.read(self.kline()), [self.source]
                if name == "halted":
                    connection.halted["BTCUSDT"] = 0.0
                elif name == "ended":
                    self.session.settlement.ended.add("BTCUSDT")
                elif name == "untraded":
                    connection.trading = {"ETHUSDT"}
                self.now = CLOSE + (MINUTE_NS if name == "late" else 17 * 10**9)
                live_refetch._hand(self.session)
                self.requested.assert_not_called()

    def test_a_read_asks_the_runs_venue_for_the_one_kline_that_closed_and_counts_it_once(self):
        opened, asked = (CLOSE - STEP) // 10**6, []

        def get(url, *args, **kwargs):
            self.assertEqual(asked, [])  # one page
            asked.append(url)
            return [[opened, "1.0", "2.0", "0.5", "1.5", "7.000", opened + STEP // 10**6 - 1, "10.5", 3, "4.000", "6.0", "0"]]
        pace = live_refetch.Pace(1)
        found, row = live_refetch._kline(KIND, CLOSE, (1, 3), None, get, "https://venue", pace)
        self.assertEqual(found.ts_event, CLOSE - 10**6)
        self.assertEqual([str(value) for value in (found.open, found.high, found.low, found.close, found.volume)],
                         ["1.0", "2.0", "0.5", "1.5", "7.000"])
        [url] = asked
        self.assertTrue(url.startswith("https://venue/fapi/v1/klines?"), url)
        self.assertIn(f"startTime={opened}", url)
        self.assertEqual((pace.left, row[0]), (0, opened))
        with mock.patch.object(live_refetch.POOL, "submit", side_effect=lambda *args: args) as submit:
            self.tick(16)
        *_, precisions, _, get, base, _ = submit.call_args.args
        self.assertEqual((precisions, get.func, get.keywords["paced"], base), ((1, 3), live_refetch.klines.get_json, False, BASE))

    def test_only_reads_that_are_sent_are_counted(self):
        """What is counted and not sent would hide another run on the IP in the weight Binance reports (#6758)."""
        def counted():
            return sum(units for _, units in rest_pace._spent.get("fapi.binance.com weight", ()))
        kinds = {KIND.replace("BTC", f"C{number}") for number in range(5)}
        for name in ("reported", "ban", "minute over"):
            with self.subTest(name):
                rest_pace.clear()
                self.source._runner_klines["bars"], paces = kinds, []
                self.came.update(dict.fromkeys(kinds, CLOSE - STEP))
                self.session.refetch = live_refetch.Refetch()
                with mock.patch.object(live_refetch.POOL, "submit", lambda *args: paces.append(args[-1]) or self.read("running")):
                    self.tick(16)
                self.assertEqual((len(paces), counted()), (5, 0))
                paces[0].start()
                paces[1].start()
                if name == "minute over":
                    self.tick(1, CLOSE + MINUTE_NS)  # the other three are cancelled
                    self.assertEqual(counted(), 2)
                    continue
                if name == "reported":
                    paces[0].heard({live_refetch.USED_HEADER: str(live_refetch.USED)})
                before = counted()
                with mock.patch.object(binance_ban, "left", return_value=5.0 if name == "ban" else 0.0):
                    self.assertRaises(OSError, paces[2].start)
                self.assertRaises(OSError, paces[3].start)  # all or none: the rest is not sent either
                self.assertEqual(counted(), before)
                self.tick(17)
                self.assertEqual(self.session.event.call_args.kwargs["unread"], sorted(kinds))

    def test_none_is_sent_when_only_some_of_them_fit(self):
        kinds = {KIND.replace("BTC", f"C{number}") for number in range(5)}
        self.source._runner_klines["bars"] = kinds
        self.came.update(dict.fromkeys(kinds, CLOSE - STEP))
        for room, sent in ((4, 0), (5, 5)):
            with self.subTest(room=room), mock.patch.object(rest_pace, "WEIGHT_PER_MINUTE", room), \
                    mock.patch.object(live_refetch.POOL, "submit", side_effect=lambda *_: self.read("running")) as submit:
                self.session.refetch = live_refetch.Refetch()
                self.tick(16)
                self.assertEqual(submit.call_count, sent)

    def test_account_reads_meanwhile_do_not_stop_the_reads(self):
        """They all fitted at the start; what the IP has left is Binance's to say."""
        pace = live_refetch.Pace(2, BASE)
        pace.start()
        for _ in range(rest_pace.ACCOUNT_WEIGHT_PER_MINUTE // 40):
            rest_pace.sent(BASE + "/fapi/v1/openOrders")
        pace.start()
        self.assertEqual(pace.left, 0)

    def test_klines_not_read_do_not_hide_another_run_on_the_ip(self):
        """An entry's read judges by the weight Binance reports beside what this process counts whether the run is alone (#6758)."""
        clock = SimpleNamespace(monotonic=lambda: self.now)
        for sent in (0, 40, 200):
            with self.subTest(sent=sent), mock.patch.object(live_venue, "time", clock), mock.patch.object(rest_pace, "time", clock):
                rest_pace.clear()
                self.now = 1015.0
                reader = live_venue.BinanceReadOnly(live_venue.Credentials("k", "s"))
                reader.resets, reader.alone = 1060.0, True
                pace = live_refetch.Pace(1030, BASE)
                for _ in range(sent):
                    pace.start()
                pace.heard({live_refetch.USED_HEADER: str(live_refetch.USED)})
                self.assertRaises(OSError, pace.start)
                self.now = 1045.0
                reader.heard(sent + 2 * (3 * 80 + 15))  # the checks of two idle runs
                self.assertFalse(reader.alone)

    def test_the_weight_heard_never_falls(self):
        """Answers come in any order."""
        pace = live_refetch.Pace(2)
        pace.heard({live_refetch.USED_HEADER: str(live_refetch.USED - 1)})
        pace.heard({live_refetch.USED_HEADER: "5"})
        self.assertRaises(OSError, pace.start)

    def test_a_catalog_that_cannot_be_written_leaves_the_kline_missing(self):
        self.rows = [self.kline()]
        with mock.patch.object(live_refetch, "ParquetDataCatalog", side_effect=OSError("disk full")):
            self.tick(16)
        self.session.event.assert_called_once_with("klines_fetched", strict=False, close_ns=CLOSE, bar_types=[], unread=[KIND])
        self.requested.assert_not_called()

    def test_only_a_minute_reaches_the_check_of_the_first_live_minute(self):
        actor = mock.Mock()
        with mock.patch.object(live_refetch.history, "ACTORS", [actor]):
            for period, calls in (("5-MINUTE", 0), ("1-MINUTE", 1)):
                kline = bar(CLOSE, KIND.replace("5-MINUTE", period))
                self.source._runner_klines["bars"].add(str(kline.bar_type))
                self.came[str(kline.bar_type)] = CLOSE - live_refetch.warmup.period_ns(period)
                self.session.refetch.close = self.session.refetch.fetched[str(kline.bar_type)] = CLOSE
                self.session.refetch.asked[str(kline.bar_type)] = live_refetch.Asked(kline, [], self.root / "none" / "none", [self.source])
                self.assertTrue(live_refetch.answered(self.source, [answer(kline)]))
                self.assertEqual(actor.on_bar.call_count, calls)

    def test_nothing_is_read_for_a_source_with_a_native_indicator(self):
        """A push after the read would count in it twice."""
        source = Strategy(StrategyConfig(strategy_id=StrategyId("INDICATOR-1")))
        source.register_indicator_for_bars(BarType.from_str(KIND), SimpleMovingAverage(2))
        self.source.registered_indicators = source.registered_indicators
        self.assertTrue(source.registered_indicators)
        self.tick(16)
        self.assertEqual(self.asked, [])

    def test_an_answer_after_its_minute_reaches_no_source_and_the_kline_is_missing(self):
        for ticked in (False, True):  # the loop may be late with the tick too
            with self.subTest(ticked=ticked):
                self.session.refetch, self.rows = live_refetch.Refetch(), [kline := self.kline()]
                self.session.event.reset_mock()
                self.tick(16)
                if ticked:
                    self.tick(61)
                self.now = CLOSE + MINUTE_NS
                self.assertTrue(live_refetch.answered(self.source, [answer(kline[0])]))
                self.tick(62)
                self.assertEqual(self.files(), 0)
                self.session.event.assert_called_once_with("klines_fetched", strict=False, close_ns=CLOSE, bar_types=[], unread=[KIND])
        self.source.on_bar.assert_not_called()

    def test_the_reads_stop_where_binance_reports_too_little_left_and_a_part_is_never_handed_over(self):
        kinds = {KIND.replace("BTC", f"C{number}") for number in range(4)}
        for used, sent in (({}, 1), ({live_refetch.USED_HEADER: str(live_refetch.USED - 3)}, 4),
                           ({live_refetch.USED_HEADER: str(live_refetch.USED - 2)}, 1)):
            with self.subTest(used=used):
                self.source._runner_klines["bars"] = kinds
                self.came.update(dict.fromkeys(kinds, CLOSE - STEP))
                self.session.refetch, jobs = live_refetch.Refetch(), []
                self.session.event.reset_mock()
                self.requested.reset_mock()
                with mock.patch.object(live_refetch.POOL, "submit", lambda _, kind, *rest: jobs.append((kind, rest[-1])) or self.read("running")):
                    self.tick(16)
                done = 0
                for kind, pace in jobs:
                    self.tick(17)
                    self.requested.assert_not_called()  # some are not sent yet
                    try:
                        pace.start()
                    except OSError:
                        break
                    done += 1
                    pace.heard(used)
                    self.session.refetch.reading[kind] = self.read((bar(CLOSE, kind), [])), [self.source]
                self.tick(18)
                self.assertEqual((done, self.requested.call_count), (sent, 4 if sent == 4 else 0))
                if sent == 1:
                    self.session.event.assert_called_once_with("klines_fetched", strict=False, close_ns=CLOSE, bar_types=[], unread=sorted(kinds))

    def test_nothing_is_read_past_the_budget_during_a_ban_while_entries_are_closed_or_on_a_halted_contract(self):
        self.assertFalse(rest_pace.fits(BASE, rest_pace.WEIGHT_PER_MINUTE + 1))
        self.assertTrue(rest_pace.fits(BASE, rest_pace.WEIGHT_PER_MINUTE))
        for _ in range(rest_pace.WEIGHT_PER_MINUTE // 40):
            rest_pace.sent(BASE + "/fapi/v1/openOrders")
        self.tick(16)
        self.assertEqual(self.session.event.call_args.kwargs["unread"], [KIND])
        rest_pace.clear()
        for name, where in (("ban", None), ("bars_missing", "closed"), ("disconnected", "closed"), ("BTCUSDT", "halted")):
            with self.subTest(name):
                self.session.refetch, self.session.connection = live_refetch.Refetch(), live_connection.Connection()
                if where:
                    getattr(self.session.connection, where)[name] = 0.0
                with mock.patch.object(binance_ban, "left", return_value=0.0 if where else 5.0):
                    self.tick(16)
        self.assertEqual(self.asked, [])

    def test_a_kline_the_source_went_on_without_or_that_comes_once_entries_closed_reaches_no_source(self):
        for name in ("handed", "disconnected"):  # handed: the system clock was set back after the minute
            with self.subTest(name):
                self.session.refetch, self.rows = live_refetch.Refetch(), [kline := self.kline()]
                self.session.event.reset_mock()
                self.source._runner_closes["handed"] = -1
                self.tick(16)
                if name == "handed":
                    self.source._runner_closes["handed"] = CLOSE + MINUTE_NS
                else:
                    self.session.connection.closed[name] = 0.0
                self.assertTrue(live_refetch.answered(self.source, [answer(kline[0])]))
                self.tick(17)
                self.assertEqual(self.files(), 0)
                self.session.event.assert_called_once_with("klines_fetched", strict=False, close_ns=CLOSE, bar_types=[], unread=[KIND])
        self.source.on_bar.assert_not_called()

    def test_the_weight_comes_from_the_answers_header(self):
        opener = mock.MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.read.return_value, response.headers = b"[]", {live_refetch.USED_HEADER: "77"}
        pace = live_refetch.Pace(1)
        with mock.patch.object(live_refetch.klines, "_opener", return_value=opener):
            self.assertEqual(live_refetch.klines.get_json(BASE, None, paced=False, heard=pace.heard), [])
        self.assertEqual(pace.used, 77)

    def test_a_longer_kline_read_in_time_is_not_lost_and_one_not_read_is(self):
        """As the source decides on its close, what counts as lost (engine.boundary.lost, Paper's rule too) is what Live closes
        entries for (engine.live_bars.kline_lost)."""
        minute = KIND.replace("5-MINUTE", "1-MINUTE")
        alerts: dict[int, object] = {}
        clock = SimpleNamespace(timestamp_ns=lambda: self.now, set_time_alert_ns=lambda _, at, call: alerts.update({at: call}),
                                cancel_timer=mock.Mock())
        self.source._runner_klines["bars"].add(minute)
        self.enterContext(mock.patch.object(Strategy, "clock", SimpleNamespace(__get__=lambda *_: clock)))
        self.enterContext(mock.patch.object(boundary, "native_cache", return_value=SimpleNamespace(
            bar=lambda _: bar(CLOSE, minute))))
        for name, found, lost in (("read", self.kline(), []), ("not read", OSError("refused"), [KIND])):
            with self.subTest(name):
                self.now, self.rows = CLOSE, [found]
                self.source.__dict__["_runner_closes"] = {"came": {KIND: CLOSE - STEP, minute: CLOSE - MINUTE_NS}, "bars": {}, "events": [],
                    "alerts": set(), "handed": CLOSE - MINUTE_NS, "seen": -1, "flows": {}, "paired": {}, "until": {}, "lost": {}}
                self.session.refetch, seen, missing = live_refetch.Refetch(), [], []

                def decide(calls, _, missing=missing):
                    missing += [row[0] for row in boundary.lost(self.source, lambda _: True)]
                    for call, _ in calls:
                        call()
                self.source._runner_boundary = decide
                self.source.on_bar = lambda value, seen=seen: boundary.bar(
                    self.source, value, lambda _, value: seen.append(str(value.bar_type)))
                self.source.on_bar(bar(CLOSE, minute))
                self.tick(16)
                self.tick(17)
                self.assertEqual(seen, [])  # it waits
                if name == "read":
                    self.assertTrue(live_refetch.answered(self.source, [answer(bar(CLOSE))]))
                else:
                    self.now = CLOSE + MINUTE_NS
                    alerts[CLOSE + MINUTE_NS](None)
                self.assertEqual((seen, missing), ([minute] if lost else [minute, KIND], lost))

    def test_what_is_expected_at_a_close_is_what_the_source_waits_for(self):
        source = self.session.sources["BTCUSDT"]
        self.assertEqual(boundary.expected(source, CLOSE), {KIND})
        self.assertEqual(boundary.expected(source, CLOSE + MINUTE_NS), set())
        source._runner_closes["handed"] = CLOSE
        self.assertEqual(boundary.expected(source, CLOSE), set())


if __name__ == "__main__":
    unittest.main()
