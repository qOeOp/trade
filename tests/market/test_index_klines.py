"""The premium index closes market.follow keeps (market.index_klines): what a source's rows say, which source gives a day, what a
missing day does; a stand-in exchange and throwaway market directories."""

from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow as pa

from ledger import execution, lines
from market import coverage, files, follow, index_klines, schema, sources
from shared.errors import Refusal
from tests.market.directory import directory, forged, read, seed
from tests.market.exchange import Exchange, day_ms, serving, zipped


TABLE, KIND, STEP, DAY = "premium_index", "premiumIndexKlines", 300_000, 86_400_000
JAN, FEB = date(2025, 1, 1), date(2025, 2, 1)
HEAD = "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore\n"


def days_of(first: date, through: date) -> list[date]:
    """The days from `first` before `through`."""
    return [first + timedelta(days=n) for n in range((through - first).days)]


def rows(day: date, value: str = "-0.00012345", count: int = 60) -> list[tuple[str, str, str]]:
    return [(str(day_ms(day) + n * STEP), value, str(count)) for n in range(288)]


def texts(found: list[tuple]) -> pa.Table:
    return pa.table({name: pa.array([row[at] for row in found], pa.string()) for at, name in enumerate(index_klines.READ)})


def csv(found: list[tuple], head: str = HEAD) -> str:
    return head + "".join(f"{at},0,0,0,{close},0,{int(at) + STEP - 1},0,{count},0,0,0\n" for at, close, count in found)


class SoundTests(unittest.TestCase):
    def sound(self, found, **signed):
        (opens, closes), days, dropped = index_klines.sound(texts(found), day_ms(JAN), day_ms(date(2025, 1, 3)), "BTCUSDT", **signed)
        return list(zip(opens.tolist(), closes.tolist(), strict=True)), days, dropped

    def test_a_row_is_kept_exactly_unless_it_was_not_sampled_or_says_no_number(self):
        low = day_ms(JAN)
        kept, days, dropped = self.sound([
            (str(low + STEP), "2.67000000", "60"), (str(low), "-0.00000001", "1"), (str(low), "-0.00000001", "1"),  # one twice
            (str(low + 2 * STEP), "0.1", "0"),  # frozen
            (str(low + 3 * STEP), "0.123456789", "60"), (str(low + 4 * STEP), "nan", "60"), (str(low + 5 * STEP), "", "60"),
            (str(low + 6 * STEP + 1), "0.1", "60"), (str(low - STEP), "0.1", "60"),  # off the grid, of another period
            (str(low + 7 * STEP), "0.1", "60"), (str(low + 7 * STEP), "0.2", "60"),  # two closes
            (str(low + 8 * STEP), "0", "60")])
        self.assertEqual(kept, [(low, -1), (low + STEP, 267_000_000), (low + 8 * STEP, 0)])
        self.assertEqual((days, dropped), ({JAN}, 6))

    def test_a_price_not_above_zero_is_none(self):
        low = day_ms(JAN)
        found = [(str(low), "0", "60"), (str(low + STEP), "-1.5", "60"), (str(low + 2 * STEP), "88000.12345678", "60")]
        self.assertEqual(self.sound(found, signed=False), ([(low + 2 * STEP, 8_800_012_345_678)], {JAN}, 2))

    def test_a_day_of_frozen_rows_is_given_and_one_without_rows_is_not(self):
        self.assertEqual(self.sound(rows(JAN, count=0)), ([], {JAN}, 0))
        self.assertEqual(self.sound([]), ([], set(), 0))


class RestRowsTests(unittest.TestCase):
    """If this fails, a preliminary comparison asks Binance for index klines it does not need, or holds other rows than
    the days' own requests gave."""

    def asking(self, ends: int | None = None):
        """A stand-in for Binance's endpoint: a kline every 5 minutes up to `ends`, none sampled in the day's first hour."""
        self.asked = []

        def rest(path, query, patient):
            self.asked.append((query["startTime"], query["endTime"], query["limit"]))
            last = query["endTime"] if ends is None else min(query["endTime"], ends)
            return [[at, "0", "0", "0", f"0.{at // STEP % 9000 + 1000:08d}", "0", at + STEP - 1, "0", 0 if at % DAY < 12 * STEP else 60, "0", "0", "0"]
                    for at in range(-(-query["startTime"] // STEP) * STEP, last + 1, STEP)][:query["limit"]]
        return patch.object(sources, "_rest", side_effect=rest)

    def by_day(self, low: int, high: int):
        """What asking a UTC day at a time gave: each day's own request, its rows in [low, high)."""
        found = [index_klines.sound(index_klines._rest(index_klines.SERIES[TABLE], "BTCUSDT", day, day + DAY), low, high, "BTCUSDT")[0]
                 for day in range(low - low % DAY, high, DAY)]
        return tuple(np.concatenate([np.empty(0, np.int64), *(part[at] for part in found)]) for at in (0, 1))

    def test_rows_are_asked_from_the_last_stored_on_in_pages_and_are_the_days_own(self):
        first = day_ms(JAN)
        for label, low, high, requests in (
                ("a day and ten minutes lacking", first, first + DAY + 2 * STEP, [(first, first + DAY + 2 * STEP - 1, 290)]),
                ("23 hours from just before midnight", first + DAY - STEP, first + 2 * DAY - 13 * STEP, [(first + DAY - STEP, first + 2 * DAY - 13 * STEP - 1, 276)]),
                ("47 hours", first, first + 47 * 12 * STEP, [(first, first + 47 * 12 * STEP - 1, 499), (first + 499 * STEP, first + 47 * 12 * STEP - 1, 65)]),
                ("an end off the grid", first + 7 * STEP, first + 9 * STEP + 1, [(first + 7 * STEP, first + 9 * STEP, 3)]),
                ("nothing lacking", first + STEP, first + STEP, [])):
            with self.subTest(label), self.asking():
                opens, closes = index_klines.rest_rows(TABLE, "BTCUSDT", low, high)
                self.assertEqual(self.asked, requests)
                days = range(low - low % DAY, high, DAY)
                self.assertLessEqual(len(requests), len(days))
                expected = self.by_day(low, high)
                self.assertEqual((opens.tolist(), closes.tolist(), opens.dtype, closes.dtype),
                                 (expected[0].tolist(), expected[1].tolist(), expected[0].dtype, expected[1].dtype))
                self.assertEqual(len(opens), sum(1 for at in range(low, high, STEP) if at % DAY >= 12 * STEP))

    def test_an_answer_shorter_than_asked_for_is_the_last_and_a_day_is_one_request_as_before(self):
        first = day_ms(JAN)
        with self.asking(ends=first + 600 * STEP):  # a contract whose klines end there
            opens, _ = index_klines.rest_rows(TABLE, "BTCUSDT", first, first + 3 * DAY)
            self.assertEqual(self.asked, [(first, first + 3 * DAY - 1, 499), (first + 499 * STEP, first + 3 * DAY - 1, 365)])
            self.assertEqual(opens.tolist(), self.by_day(first, first + 3 * DAY)[0].tolist())
        with self.asking():
            index_klines._rest(index_klines.SERIES[TABLE], "BTCUSDT", first, first + DAY)
            self.assertEqual(self.asked, [(first, first + DAY - 1, 288)])
        stuck = [[first - STEP, "0", "0", "0", "1", "0", 0, "0", 60]] * 499  # a full page that ends before what was asked
        with patch.object(sources, "_rest", return_value=stuck) as rest:
            with self.assertRaises(Refusal) as refused:
                index_klines.rest_rows(TABLE, "BTCUSDT", first, first + 3 * DAY)
            self.assertEqual((refused.exception.code, rest.call_count), ("SOURCE_SHAPE", 1))


class KeepTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cache, self.profile = Path(folder.name), directory(self.addCleanup)
        self.exchange, self.rest, self.asked = Exchange(day_ms(FEB)), {}, []
        self.memory = follow.Memory()

    def archive(self, frequency: str, symbol: str, period: str, found: list[tuple], head: str = HEAD, kind: str = KIND) -> str:
        key = sources.kline_key(frequency, kind, symbol, "5m", period)
        self.exchange.put(key, zipped("one.csv", csv(found, head)))
        return key

    def days(self, symbol: str, days: list[date], **kw) -> None:
        for day in days:
            self.archive("daily", symbol, day.isoformat(), rows(day, **kw))

    @contextmanager
    def served(self):
        def rest(kind, parameter, symbol, interval, at, end, patient):
            self.assertTrue(patient)
            self.asked.append((symbol, at))
            self.assertEqual((kind, parameter, interval, end), (KIND, "symbol", "5m", at + DAY))
            if isinstance(answer := self.rest.get((symbol, at), []), Exception):
                raise answer
            return answer
        with serving(self.exchange), patch.object(sources, "rest_index_klines", side_effect=rest):
            yield

    def keep(self, members, today: date) -> dict:
        entry = {"rows": 0}
        with self.served():
            index_klines.keep(self.profile, TABLE, members, today, self.cache, self.memory.absent, self.memory.skipped,
                              lambda _: None, entry, follow._backfill_failed(TABLE, self.memory), lambda: False)
        self.assertEqual([path for path in self.cache.rglob("*") if path.is_file()], [], "the cache keeps nothing")
        return entry

    def held(self, symbol: str, month: date = JAN) -> list[date] | None:
        """The days the contract's file of `month` holds; None without a file."""
        market = files.open_market(self.profile, "reader")
        if not files.entries(market, TABLE, [symbol], day_ms(month), day_ms(month) + 1):
            return None
        return sorted(index_klines.metrics.stored_days(market, [symbol], table=TABLE)[symbol][month])

    def test_the_monthly_archive_then_the_daily_then_rest_give_a_months_days(self):
        whole = days_of(JAN, FEB)
        self.archive("monthly", "BTCUSDT", "2025-01", [row for day in whole[:29] for row in rows(day)], head="")
        self.archive("daily", "BTCUSDT", "2025-01-30", rows(whole[29], "0.5"))
        self.archive("daily", "BTCUSDT", "2025-01-01", rows(JAN, "0.5"))  # the month's archive gave it
        self.rest["BTCUSDT", day_ms(whole[30])] = rows(whole[30], "0.25")
        entry = self.keep({JAN: ["BTCUSDT"]}, date(2025, 2, 20))
        self.assertEqual((entry, self.held("BTCUSDT")), ({"rows": 31 * 288, "left": 0}, whole))
        closes = read(self.profile, TABLE)["close"].to_numpy().reshape(31, 288)
        self.assertEqual([*np.unique(closes, axis=1)[:, 0]], [-12_345] * 29 + [50_000_000, 25_000_000])
        requests = len(self.exchange.requests)
        self.assertEqual(self.keep({JAN: ["BTCUSDT"]}, date(2025, 2, 20)), {"rows": 0, "left": 0})
        self.assertEqual((len(self.exchange.requests), len(self.asked)), (requests, 1), "a whole month is not asked for again")

    def test_an_unusable_archive_counts_as_absent(self):
        self.archive("monthly", "BTCUSDT", "2025-01", rows(JAN))
        self.exchange.put(sources.kline_key("monthly", KIND, "BTCUSDT", "5m", "2025-01"), b"no zip")
        self.exchange.put(sources.kline_key("daily", KIND, "BTCUSDT", "5m", "2025-01-01"), zipped("one.csv", "a,b\n1,2\n"))
        self.rest["BTCUSDT", day_ms(JAN)] = rows(JAN)
        self.days("BTCUSDT", days_of(date(2025, 1, 2), FEB))
        self.keep({JAN: ["BTCUSDT"]}, date(2025, 2, 20))
        self.assertEqual((self.held("BTCUSDT"), self.asked), (days_of(JAN, FEB), [("BTCUSDT", day_ms(JAN))]))

    def test_a_late_day_keeps_the_later_ones_out_until_it_settles_and_is_then_given_up(self):
        late, whole = date(2025, 1, 10), days_of(JAN, FEB)
        self.days("ETHUSDT", whole)
        self.days("BTCUSDT", [day for day in whole if day != late])
        for today, through, left in ((date(2025, 1, 11), late, 1), (date(2025, 1, 13), late, 1), (date(2025, 1, 14), date(2025, 1, 14), 0)):
            with self.subTest(today=today):
                self.asked.clear()
                entry = self.keep({JAN: ["BTCUSDT", "ETHUSDT"]}, today)
                self.assertEqual((self.held("BTCUSDT"), entry["left"]), ([day for day in days_of(JAN, through) if day != late], left))
                self.assertEqual(self.held("ETHUSDT"), days_of(JAN, today))
                self.assertEqual(self.asked, [("BTCUSDT", day_ms(late))] if today.day > 11 else [], "its archive has a day to come")
        self.asked.clear()
        self.keep({JAN: ["BTCUSDT", "ETHUSDT"]}, date(2025, 1, 15))
        self.assertEqual((self.held("BTCUSDT")[-1], self.asked), (date(2025, 1, 14), []))
        self.memory = follow.Memory()  # a restart asks once more
        self.rest["BTCUSDT", day_ms(late)] = rows(late)
        self.keep({JAN: ["BTCUSDT", "ETHUSDT"]}, date(2025, 1, 15))
        self.assertEqual(self.held("BTCUSDT"), days_of(JAN, date(2025, 1, 15)))

    def test_a_delisted_contracts_frozen_days_are_given_up_at_once(self):
        self.archive("monthly", "BTCUSDT", "2025-01", [row for day in days_of(JAN, FEB) for row in rows(day, count=60 * (day.day < 20))])
        self.days("ETHUSDT", days_of(JAN, date(2025, 2, 2)))
        entry = self.keep({JAN: ["BTCUSDT", "ETHUSDT"]}, date(2025, 2, 2))
        self.assertEqual((self.held("BTCUSDT"), entry["left"], self.asked), (days_of(JAN, date(2025, 1, 20)), 0, []))

    def test_a_contract_whose_rows_end_with_its_trading_is_waited_for_no_longer_than_its_bars_show_trades(self):
        end, today = date(2025, 1, 10), date(2025, 1, 12)

        def traded(volume):  # one bar a day through the 11th, `volume` after the last traded day
            at = days_of(JAN, today)
            one = [1] * len(at)
            return {"ts_open": [day_ms(day) for day in at], "open": one, "high": one, "low": one, "close": one,
                    "volume": [1 if day < end else volume for day in at]}
        self.days("ETHUSDT", days_of(JAN, today))
        self.days("BTCUSDT", days_of(JAN, end))
        for volume, left in ((1, 1), (0, 0)):
            with self.subTest(volume=volume):
                profile, self.memory = self.profile, follow.Memory()
                self.profile = directory(self.addCleanup)
                self.addCleanup(setattr, self, "profile", profile)
                seed(self.profile, month="2025-01", through="2025-01-12", terms=[], members=[(JAN, "BTCUSDT"), (JAN, "ETHUSDT")],
                     bars={("BTCUSDT", "LAST"): traded(volume), ("ETHUSDT", "LAST"): traded(1)})
                self.assertEqual(self.keep({JAN: ["BTCUSDT", "ETHUSDT"]}, today)["left"], left)
                self.assertEqual(self.held("BTCUSDT"), days_of(JAN, end))
                self.assertEqual(files.latest_day(files.open_market(self.profile, "reader")), date(2025, 1, 9 if volume else 11))

    def test_a_late_day_at_a_months_end_keeps_the_next_month_out(self):
        for late in (date(2025, 1, 30), date(2025, 1, 31)):
            with self.subTest(late=late):
                profile, self.memory, self.exchange = self.profile, follow.Memory(), Exchange(day_ms(FEB))
                self.profile = directory(self.addCleanup)
                self.addCleanup(setattr, self, "profile", profile)
                self.days("ETHUSDT", days_of(JAN, date(2025, 2, 2)))
                self.days("BTCUSDT", [day for day in days_of(JAN, date(2025, 2, 2)) if day != late])
                members = {JAN: ["BTCUSDT", "ETHUSDT"], FEB: ["BTCUSDT", "ETHUSDT"]}
                self.assertEqual(self.keep(members, date(2025, 2, 2))["left"], 2)
                self.assertEqual((self.held("BTCUSDT"), self.held("BTCUSDT", FEB), self.held("ETHUSDT", FEB)), (days_of(JAN, late), None, [FEB]))
                self.days("BTCUSDT", [late])
                self.assertEqual(self.keep(members, date(2025, 2, 2))["left"], 0)
                self.assertEqual((self.held("BTCUSDT"), self.held("BTCUSDT", FEB)), (days_of(JAN, FEB), [FEB]))

    def test_a_run_of_missing_days_holds_the_later_ones_from_its_first_day_and_is_still_filled(self):
        gap = [date(2025, 1, 9), date(2025, 1, 10)]
        self.days("BTCUSDT", [day for day in days_of(JAN, date(2025, 1, 14)) if day not in gap])
        for today, held in ((date(2025, 1, 12), days_of(JAN, gap[0])),
                            (date(2025, 1, 13), [day for day in days_of(JAN, date(2025, 1, 13)) if day not in gap])):
            with self.subTest(today=today):
                self.assertEqual((self.keep({JAN: ["BTCUSDT"]}, today)["left"], self.held("BTCUSDT")), (1, held))
        self.days("BTCUSDT", gap[1:])
        self.assertEqual(self.keep({JAN: ["BTCUSDT"]}, date(2025, 1, 13))["left"], 0)
        self.assertEqual(self.held("BTCUSDT"), [day for day in days_of(JAN, date(2025, 1, 13)) if day != gap[0]])

    def test_a_day_nobody_has_stays_missing_until_a_later_one_shows_the_source_works(self):
        """#7001: the month's earlier rows are no sign that the source or this code can read the day."""
        names, held, gone = ["BTCUSDT", "ETHUSDT"], days_of(JAN, date(2025, 1, 11)), days_of(date(2025, 1, 11), date(2025, 1, 16))
        for symbol in names:
            self.days(symbol, held)
        for _ in range(2):  # asked for again, and said to be left
            self.assertEqual(self.keep({JAN: names}, date(2025, 1, 20))["left"], 2)
            self.assertEqual(self.memory.absent, set())
        self.assertEqual(self.held("BTCUSDT"), held)
        self.days("ETHUSDT", [date(2025, 1, 18)])
        self.keep({JAN: names}, date(2025, 1, 20))
        self.assertEqual(self.memory.absent, {(TABLE, symbol, day) for symbol in names for day in [*gone, date(2025, 1, 16)]})

    def test_a_day_nobody_has_is_counted_as_left_past_the_days_still_waited_for(self):
        self.days("BTCUSDT", days_of(JAN, date(2025, 1, 31)))
        self.assertEqual((self.keep({JAN: ["BTCUSDT"]}, date(2025, 2, 20))["left"], self.memory.absent), (1, set()))

    def test_a_contract_alone_in_the_range_that_its_bars_show_delisted_is_not_asked_for_for_ever(self):
        end, today = date(2025, 1, 10), date(2025, 1, 20)
        at, one = days_of(JAN, today), [1] * 19
        self.days("BTCUSDT", days_of(JAN, end))
        for volume, left, given_up in ((1, 1, []), (0, 0, days_of(end, today))):
            with self.subTest(volume=volume):
                self.profile, self.memory = directory(self.addCleanup), follow.Memory()
                seed(self.profile, month="2025-01", through="2025-01-20", terms=[], members=[(JAN, "BTCUSDT")], bars={
                    ("BTCUSDT", "LAST"): {"ts_open": [day_ms(day) for day in at], "open": one, "high": one, "low": one,
                                          "close": one, "volume": [1 if day < end else volume for day in at]}})
                self.assertEqual(self.keep({JAN: ["BTCUSDT"]}, today)["left"], left)
                self.assertEqual(sorted(day for _, _, day in self.memory.absent), given_up)

    def test_a_day_the_bars_have_not_reached_is_never_given_up(self):
        quiet = days_of(JAN, date(2025, 1, 11))  # traded through the 8th, no bar yet of the 11th
        one = [1] * len(quiet)
        seed(self.profile, month="2025-01", through="2025-01-11", terms=[], members=[(JAN, "BTCUSDT")],
             bars={("BTCUSDT", "LAST"): {"ts_open": [day_ms(day) for day in quiet], "open": one, "high": one, "low": one, "close": one,
                                         "volume": [int(day.day < 9) for day in quiet]}})
        self.days("BTCUSDT", days_of(JAN, date(2025, 1, 9)))
        self.assertEqual(self.keep({JAN: ["BTCUSDT"]}, date(2025, 1, 12))["left"], 1)
        self.assertEqual(self.memory.absent, set())

    def test_an_unreachable_source_is_asked_by_no_more_contracts_than_there_are_workers(self):
        asked, symbols = [], [f"C{n:02d}USDT" for n in range(60)]

        def gather(table, cache, symbol, *rest):
            asked.append(symbol)
            raise Refusal("SOURCE_UNREACHABLE", "down", ())
        with patch.object(index_klines, "gather", side_effect=gather):
            entry = self.keep({JAN: symbols}, date(2025, 2, 20))
        self.assertLessEqual(len(asked), index_klines.WORKERS)
        self.assertEqual((entry["left"], self.held("C00USDT")), (60, None))

    def test_a_month_no_source_has_of_a_contract_is_a_file_without_rows_once_others_hold_it(self):
        self.assertEqual(self.keep({JAN: ["BTCUSDT", "ETHUSDT"]}, date(2025, 2, 20))["left"], 2)
        self.assertEqual((self.held("BTCUSDT"), self.memory.absent), (None, set()), "nobody has it: not imported, asked again")
        self.days("ETHUSDT", days_of(JAN, FEB))
        self.assertEqual(self.keep({JAN: ["BTCUSDT", "ETHUSDT"]}, date(2025, 2, 20))["left"], 0)
        self.assertEqual((self.held("BTCUSDT"), len(self.memory.absent)), ([], 31))
        # A new month's first day still to come: the month reads, the contract goes on from there.
        self.days("ETHUSDT", [FEB])
        self.assertEqual(self.keep({FEB: ["BTCUSDT", "ETHUSDT"]}, date(2025, 2, 2))["left"], 1)
        self.assertEqual(self.held("BTCUSDT", FEB), [])
        self.days("BTCUSDT", [FEB])
        self.keep({FEB: ["BTCUSDT", "ETHUSDT"]}, date(2025, 2, 2))
        self.assertEqual(self.held("BTCUSDT", FEB), [FEB])

    def test_a_contracts_failure_costs_that_contract_and_no_file_says_its_month_is_empty(self):
        self.days("ETHUSDT", days_of(JAN, FEB))
        for code, left, skipped in (("MARKET_UNREACHABLE", 1, {}), ("SOURCE_SHAPE", 0, {(TABLE, "BTCUSDT"): [JAN]})):
            with self.subTest(code=code):
                self.rest = {("BTCUSDT", day_ms(day)): Refusal(code, code, ()) for day in days_of(JAN, FEB)}
                entry = self.keep({JAN: ["BTCUSDT", "ETHUSDT"]}, date(2025, 2, 20))
                self.assertEqual((entry["left"], self.memory.skipped, self.held("BTCUSDT")), (left, skipped, None))
        self.assertEqual(self.held("ETHUSDT"), days_of(JAN, FEB))

    def test_a_contract_is_kept_in_every_month_its_klines_hold_member_or_not(self):
        """A replay trades a contract from its listing, before it is a member, and after it is none."""
        for month in (JAN, FEB):
            forged(self.profile, "kline", month, "NEWUSDT", dict.fromkeys(schema.KLINE.schema.names, ()))
        today = date(2025, 2, 20)
        self.assertEqual([index_klines.due(self.profile, {JAN: ["BTCUSDT"], FEB: ["NEWUSDT", "BTCUSDT"]}, today, newest)
                          for newest in (True, False)], [{FEB: ["BTCUSDT", "NEWUSDT"]}, {JAN: ["BTCUSDT", "NEWUSDT"]}])

    def test_a_lines_history_starts_after_the_last_month_a_run_that_read_it_misses(self):
        months = [date(2025, month, 1) for month in range(1, 7)]
        for table in index_klines.SERIES:
            for month in months:
                for symbol, missing in (("BTCUSDT", ()), ("ETHUSDT", (1, 3))):
                    if month.month not in missing:
                        forged(self.profile, table, month, symbol, {"symbol": [symbol], "ts_open": [day_ms(month)], "close": [1]})
            market = files.open_market(self.profile, "reader")
            members = [(f"{month:%Y-%m}", symbol) for month in months for symbol in ("BTCUSDT", "ETHUSDT")]
            held = {"members": members, "tracks": lambda table: files.track_months(market, "2025-06-30", table),
                    "listed": lambda symbol: JAN}
            for symbols, counts, listed, first in (
                    (["BTCUSDT"], {table: 9}, False, JAN), (["ETHUSDT"], {table: 9}, False, date(2025, 4, 1)),
                    (["BTCUSDT", "ETHUSDT"], {table: 0}, True, date(2025, 4, 1)), (None, {table: 9}, False, date(2025, 4, 1)),
                    (["ETHUSDT"], {"last": 9}, False, JAN)):
                with self.subTest(table=table, symbols=symbols, counts=counts):
                    given = execution.recorded_inputs({
                        "input_identity": {"selection": {"universe": True} if symbols is None else {"symbols": symbols}},
                        "export_receipts": {"one": {"pieces": [{"counts": counts}]}}})
                    self.assertEqual(lines.inputs_covered(given, held, listed=listed), first)
            shown = coverage._held(market, "2025-06-30", table, ["ETHUSDT"], day_ms(JAN), day_ms(date(2025, 5, 1)))["ETHUSDT"]
            self.assertEqual([part["month"] for part in shown["months"]], ["2025-02", "2025-04"])
            self.assertEqual(shown["uncovered_intervals_ms"], [[day_ms(JAN), day_ms(FEB)], [day_ms(date(2025, 3, 1)), day_ms(date(2025, 4, 1))]])

    def test_a_round_keeps_the_newest_month_before_the_trades_and_the_history_last(self):
        seed(self.profile, month="2025-02", through="2025-02-20", terms=[], bars={}, members=[(JAN, "BTCUSDT"), (FEB, "BTCUSDT")])
        self.days("BTCUSDT", days_of(JAN, date(2025, 2, 20)))
        for day in days_of(JAN, date(2025, 2, 20)):
            self.archive("daily", "BTCUSDT", day.isoformat(), rows(day, "0.5"), kind="indexPriceKlines")
        order, kept = [], index_klines.keep

        def keep(profile, table, members, *rest):
            order.append((table, sorted(members)))
            return kept(profile, table, members, *rest)
        with self.served(), patch.object(follow, "_round_bars"), patch.object(follow, "_round_klines"), \
                patch.object(follow, "_round_trades", side_effect=lambda *_: order.append("trades")), \
                patch.object(index_klines, "keep", side_effect=keep):
            status = follow.run_round(self.profile, follow.Scope([], JAN, None, JAN), self.cache, self.memory,
                                      follow.datetime(2025, 2, 20, 12, tzinfo=follow.UTC), lambda _: None)
        both = ("premium_index", "index_price")
        self.assertEqual(order, [*((table, [FEB]) for table in both), "trades", *((table, [JAN]) for table in both)])
        self.assertEqual((status["kinds"]["index_price"]["*"]["rows"], status["kinds"]["index_price"]["*"]["state"]), (50 * 288, "caught_up"))
        self.assertEqual(set(read(self.profile, "index_price")["close"].to_pylist()), {50_000_000})
        self.assertEqual({key: status["kinds"][TABLE]["*"][key] for key in ("rows", "left", "state", "skipped")},
                         {"rows": 50 * 288, "left": 0, "state": "caught_up", "skipped": []})

    def test_no_time_asks_for_nothing_and_counts_what_is_left(self):
        """#6549: a history put off still reads as waiting; #6547: a month cut short logs the contracts it asked for."""
        said: list[str] = []
        def keep(**more):
            entry = {"rows": 0}
            with self.served():
                index_klines.keep(self.profile, TABLE, {FEB: ["BTCUSDT", "ETHUSDT"], JAN: ["BTCUSDT"]}, date(2025, 2, 20), self.cache, set(), {},
                                  said.append, entry, follow._backfill_failed(TABLE, self.memory), lambda: False, **more)
            return entry
        self.assertEqual((keep(seconds=0), self.asked, self.exchange.requests, said), ({"rows": 0, "left": 3}, [], [], []))
        for symbol in ("BTCUSDT", "ETHUSDT"):
            self.days(symbol, days_of(FEB, date(2025, 2, 20)))
        ticks = iter([0, 0, 0, 2])  # the start, two groups in time, and the hour is over
        with patch.object(index_klines, "GROUP", 1), patch.object(index_klines.time, "monotonic", side_effect=lambda: next(ticks, 2)):
            self.assertEqual(keep(seconds=1)["left"], 1)
        self.assertEqual([line.split(",")[0] for line in said if "asked for" in line], [f"{TABLE} 2025-02: 2 of 2 contracts asked for"])

    def test_a_series_no_contract_holds_for_days_is_lagging_and_one_contracts_failure_is_not(self):
        """#6354: a source refused every round, or one that answers with nothing, read `waiting` for good and health stayed 0."""
        held, down = days_of(JAN, date(2025, 2, 13)), Refusal("SOURCE_UNREACHABLE", "down", ())

        def follow_(*today, source=None):
            """The entry after a round on each of `today`, and the last round's status."""
            with self.served(), patch.object(follow, "_round_bars"), patch.object(follow, "_round_klines"), \
                    patch.object(follow, "_round_trades"), patch.object(index_klines, "SERIES", {TABLE: index_klines.SERIES[TABLE]}):
                for day in today:
                    self.rest = {(symbol, day_ms(at)): source for symbol in ("BTCUSDT", "NEWUSDT") for at in days_of(JAN, day)} if source else {}
                    status = follow.run_round(self.profile, follow.Scope([], JAN, None, JAN), self.cache, self.memory,
                                              follow.datetime(2025, 2, day.day, 12, tzinfo=follow.UTC), lambda _: None)
            entry = status["kinds"][TABLE]["*"]
            return entry["state"], entry.get("missing_from"), status["next_round"]
        feb = lambda day: date(2025, 2, day)  # noqa: E731
        hourly = lambda day: f"2025-02-{day}T13:00:00+00:00"  # noqa: E731
        bars = {"ts_open": [day_ms(day) for day in days_of(JAN, feb(20))], **{
            name: [1] * 50 for name in ("open", "high", "low", "close", "volume")}}
        seed(self.profile, month="2025-02", through="2025-02-20", terms=[], bars={("BTCUSDT", "LAST"): bars},
             members=[(JAN, "BTCUSDT"), (FEB, "BTCUSDT")])
        self.assertEqual(follow_(feb(16), source=down), ("lagging", "2025-01-01", hourly(16)), "before its first import")
        self.days("BTCUSDT", held)
        self.assertEqual(follow_(feb(13)), ("caught_up", None, "2025-02-14T00:30:00+00:00"))
        self.assertEqual(follow_(feb(16), source=down), ("waiting", None, hourly(16)), "three days")
        self.assertEqual(follow_(feb(17), source=down), ("lagging", "2025-02-13", hourly(17)))
        self.assertEqual(follow_(*map(feb, range(14, 18))), ("lagging", "2025-02-13", hourly(17)), "it answers with nothing")
        with patch.object(index_klines, "gather", side_effect=Refusal("SOURCE_SHAPE", "no", ())):
            self.memory = follow.Memory()
            self.assertEqual(follow_(feb(17)), ("lagging", "2025-02-13", hourly(17)), "every contract skipped")
        self.days("BTCUSDT", days_of(feb(13), feb(20)))
        self.memory = follow.Memory()
        self.assertEqual(follow_(feb(20))[0], "caught_up")
        seed(self.profile, month="2025-02", through="2025-02-20", terms=[], bars={}, members=[(FEB, "BTCUSDT"), (FEB, "NEWUSDT")])
        self.assertEqual(follow_(feb(20), source=down), ("waiting", None, hourly(20)), "one contract's failure")
        with patch.object(files, "pool_latest", side_effect=OSError("torn")):
            self.assertEqual(follow_(feb(20))[0], "unknown", "a file it cannot read is a round's refusal, not its end")
