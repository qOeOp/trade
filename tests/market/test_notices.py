"""What market.notice_episodes takes from Binance notices and what it leaves uncovered: the caller names notices, the
rules set every clock."""

from datetime import UTC, datetime
import http.client
import http.server
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from market import lifecycle, notices, sources
from shared.refusals import refuse
from tests.helpers import assert_refused


def ms(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp()) * 1000


def notice(code: str, published: str, title: str, text: str) -> notices.Notice:
    return notices.Notice(code * 32, ms(published), title, text, "f" * 64)


DELIST = notice("a", "2024-12-06 03:00", "Binance Futures Will Delist RAYUSDT and SRMUSDT",
                "Binance Futures will settle the RAYUSDT and SRMUSDT Perpetual Contracts at 2024-12-20 04:00 and "
                "2024-12-20 04:30 (UTC) respectively. Users cannot open new positions.")
POSTPONED = notice("b", "2024-12-14 08:00", "Notice on OMG", "The delisting of OMGUSDT has been revised to "
                   "2025-01-31 09:00 (UTC). Please refer to the earlier notice.")
FIRST_OMG = notice("c", "2024-12-06 04:00", "Binance Futures Will Delist OMGUSDT",
                   "Binance Futures will settle OMGUSDT at 2024-12-17 09:00 (UTC).")
SPOT_OMG = notice("g", "2024-06-03 03:00", "Binance Will Delist OMG, WAVES on 2024-06-17",  # not this delisting
                  "Users may continue trading OMGUSDT Perpetual Contracts. Binance Margin will delist the OMG pairs "
                  "at 2024-06-12 06:00 (UTC).")
LAUNCH = notice("d", "2025-01-20 06:00", "Binance Futures Will Launch USDⓈ-M SRMUSDT Perpetual Contract",
                "Binance Futures will launch SRMUSDT at 2025-02-01 08:00 (UTC+0).")


class ClockTests(unittest.TestCase):
    def test_utc_marks_a_list_and_nothing_in_another_zone(self):
        self.assertEqual([at for _, _, at in notices.clocks(DELIST.text)], [ms("2024-12-20 04:00"),
                                                                            ms("2024-12-20 04:30")])
        self.assertEqual(notices.clocks("at 2024-12-20 04:00 (UTC+8) and 2024-12-20 05:00 PM (UTC)"),
                         [(32, 51, ms("2024-12-20 17:00"))])
        serial = "at 2024-12-20 04:00, 2024-12-20 04:30, and 2024-12-20 05:00 (UTC)"
        self.assertEqual([at for _, _, at in notices.clocks(serial)],
                         [ms("2024-12-20 04:00"), ms("2024-12-20 04:30"), ms("2024-12-20 05:00")])

    def test_a_response_of_another_announcement_is_refused(self):
        raw = json.dumps({"success": True, "data": {"code": "e" * 32, "publishDate": 1, "title": "t",
                                                    "body": "<p>x</p>"}}).encode()
        assert_refused(self, "LIFECYCLE_INPUT", lambda: notices.parse_notice("a" * 32, raw))
        self.assertEqual(notices.parse_notice("e" * 32, raw).text, "x")
        later = json.loads(raw)
        later["data"]["relatedArticles"] = [{"code": "f" * 32}]  # the catalog's newest announcements change daily
        self.assertEqual(notices.parse_notice("e" * 32, json.dumps(later).encode()).sha256,
                         notices.parse_notice("e" * 32, raw).sha256)


class EpisodeTests(unittest.TestCase):
    def build(self, halts, *read, deliveries=None):
        return notices.notice_episodes(halts, {item.code: item for item in read}, deliveries or {}, "2025-03-01")

    def test_each_clock_comes_from_the_rules(self):
        found = self.build({"RAYUSDT": [(ms("2024-12-20 04:01"), None)],
                            "SRMUSDT": [(ms("2024-12-20 04:31"), ms("2025-02-01 08:00"))],
                            "OMGUSDT": [(ms("2025-01-31 09:01"), None)]}, DELIST, POSTPONED, FIRST_OMG, LAUNCH,
                           SPOT_OMG)
        events = {item["instrument_id"]: (item["start_ns"], [(e["action"], e["ts_event"] // 10**6)
                                                            for e in item["events"]], item["sources"])
                  for item in found["manifest"]["episodes"]}
        closing = [("PRE_CLOSE", ms("2024-12-06 03:00"))]
        self.assertEqual(events, {
            "RAYUSDT-E1-PERP.BINANCE": (0, closing + [("CLOSE", ms("2024-12-20 04:00"))], ["binance-" + "a" * 32 + ".json"]),
            "SRMUSDT-E1-PERP.BINANCE": (0, closing + [("CLOSE", ms("2024-12-20 04:30"))], ["binance-" + "a" * 32 + ".json"]),
            "SRMUSDT-E2-PERP.BINANCE": (ms("2025-02-01 08:00") * 10**6, [], ["binance-" + "d" * 32 + ".json"]),
            # postponed: the first notice of the delisting, the final clock
            "OMGUSDT-E1-PERP.BINANCE": (0, [("PRE_CLOSE", ms("2024-12-06 04:00")), ("CLOSE", ms("2025-01-31 09:00"))],
                                        ["binance-" + "b" * 32 + ".json", "binance-" + "c" * 32 + ".json"])})
        self.assertEqual((found["uncovered"], found["unused"]), ({}, ["g" * 32]))
        files = {name: json.loads(data) for name, data in found["files"].items()}
        self.assertEqual(files["binance-" + "a" * 32 + ".json"]["excerpts"], [DELIST.text.split(" Users")[0]])
        self.assertEqual(files["binance-" + "c" * 32 + ".json"]["excerpts"], [FIRST_OMG.text])
        # an uncited notice is kept too: the next market day's bundle reads it again
        unrelated = notice("f", "2024-01-01 00:00", "Binance Will Delist XYZ", "XYZ goes at 2024-01-05 09:00 (UTC).")
        self.assertEqual(json.loads(self.build({}, unrelated)["files"]["binance-" + "f" * 32 + ".json"])["excerpts"],
                         [unrelated.text])
        lifecycle.validate_lifecycle(found["manifest"], "2025-03-01", found["files"])

    def test_a_contract_without_one_clock_in_the_rules_is_uncovered(self):
        found = self.build({"RAYUSDT": [(ms("2024-12-20 04:11"), None)],  # 11 minutes after the stated clock
                            "SRMUSDT": [(ms("2024-12-20 04:31"), ms("2025-02-01 08:30"))],  # no launch clock
                            "OMGUSDT": [(ms("2024-12-17 09:01"), None)]},  # stated only by a notice published after it
                           DELIST, LAUNCH, notice("e", "2024-12-18 00:00", "Binance Futures Will Delist OMGUSDT",
                                                  "OMGUSDT was settled at 2024-12-17 09:00 (UTC)."))
        self.assertEqual([item["instrument_id"] for item in found["manifest"]["episodes"]], ["SRMUSDT-E1-PERP.BINANCE"],
                         "the span before SRMUSDT's relaunch is noticed; the one after it is left to the exporter")
        self.assertEqual({symbol: [item["reason"][:22] for item in items] for symbol, items in found["uncovered"].items()},
                         {"RAYUSDT": ["no notice states a set"], "SRMUSDT": ["no notice states a lau"],
                          "OMGUSDT": ["no notice states a set"]})

    def test_a_noticed_halt_is_listed_whatever_another_halt_of_the_contract_lacks(self):
        """#4550: AERGOUSDT's 2025-03-27 delisting is noticed, its relaunch and its 2026-07-24 halt are not; the
        contract was dropped whole, so every replay met an unannounced CLOSE on the noticed halt too."""
        delist = notice("h", "2025-03-21 05:50", "Binance Will Delist AERGO, AST on 2025-03-28",
                        "Binance Futures will close all positions and conduct an automatic settlement on the "
                        "AERGOUSDT Perpetual Contract at 2025-03-27 09:00 (UTC).")
        launch = notice("i", "2025-04-15 08:00", "Binance Futures Will Launch USDⓈ-M AERGOUSDT Perpetual Contract",
                        "Binance Futures will launch the USDⓈ-M AERGOUSDT perpetual contract at 2025-04-16 11:00 (UTC).")
        first = (ms("2025-03-27 09:01"), ms("2025-04-16 11:30"))  # relaunched with no launch clock before it
        second = (ms("2026-07-24 00:00"), None)
        found = self.build({"AERGOUSDT": [first, second]}, delist, launch)
        (episode,) = found["manifest"]["episodes"]
        self.assertEqual((episode["instrument_id"], [(e["action"], e["ts_event"] // 10**6) for e in episode["events"]]),
                         ("AERGOUSDT-E1-PERP.BINANCE", [("PRE_CLOSE", ms("2025-03-21 05:50")),
                                                        ("CLOSE", ms("2025-03-27 09:00"))]))
        self.assertEqual([item["reason"][:22] for item in found["uncovered"]["AERGOUSDT"]],
                         ["no notice states a lau", "no notice states a set"])
        lifecycle.validate_lifecycle(found["manifest"], "2025-03-01", found["files"])
        # with its launch clock the relaunched span starts there, and its own uncovered end still leaves it out
        relaunched = self.build({"AERGOUSDT": [(first[0], ms("2025-04-16 11:00")), second]}, delist, launch)
        self.assertEqual([item["instrument_id"] for item in relaunched["manifest"]["episodes"]],
                         ["AERGOUSDT-E1-PERP.BINANCE"])
        self.assertEqual(relaunched["unused"], ["i" * 32], "a launch clock no listed span starts at is cited by none")
        # trading on after a noticed relaunch, that span is listed from its launch clock
        trading = self.build({"AERGOUSDT": [(first[0], ms("2025-04-16 11:00"))]}, delist, launch)
        self.assertEqual([(item["instrument_id"], item["start_ns"] // 10**6, item["sources"])
                          for item in trading["manifest"]["episodes"]][1:],
                         [("AERGOUSDT-E2-PERP.BINANCE", ms("2025-04-16 11:00"), ["binance-" + "i" * 32 + ".json"])])

    def test_a_settlement_after_the_data_end_keeps_its_notice_and_closes_at_the_data_end(self):
        """#4677: AERGOUSDT's 2026-07-24 notice settles at 06:30, but the stored trades end at 00:00; the notice gives
        the PRE_CLOSE and the CLOSE stays at the data end. Every neighbouring case stays uncovered."""
        launch = notice("i", "2025-04-16 07:47", "Binance Futures Will Launch USDⓈ-Margined AERGOUSDT Perpetual Contract",
                        "Binance Futures will launch the following perpetual contract as below: 2025-04-16 11:00 (UTC): "
                        "AERGOUSDT Perpetual Contract with up to 15x leverage.")
        delist = notice("j", "2026-07-21 14:15", "Binance Futures Will Delist USDⓈ-M AERGOUSDT Perpetual Contract",
                        "Binance Futures will close all positions and conduct an automatic settlement the following "
                        "perpetual contract(s) as below: 2026-07-24 06:30 (UTC): USDⓈ-M AERGOUSDT Perpetual Contract. "
                        "Users are not allowed to open new non-reduce only orders as below: 2026-07-24 06:00 (UTC): "
                        "USDⓈ-M AERGOUSDT Perpetual Contract.")
        first, end = (ms("2025-03-01 09:01"), ms("2025-04-16 11:00")), ms("2026-07-24 00:00")
        found = self.build({"AERGOUSDT": [first, (end, None)]}, launch, delist)
        self.assertIsNotNone(found["manifest"], found["uncovered"])
        (episode,) = found["manifest"]["episodes"]
        self.assertEqual((episode["instrument_id"], episode["start_ns"] // 10**6, episode["sources"],
                          [(e["action"], e["ts_event"] // 10**6, e["reason"]) for e in episode["events"]]),
                         ("AERGOUSDT-E2-PERP.BINANCE", ms("2025-04-16 11:00"),
                          ["binance-" + "i" * 32 + ".json", "binance-" + "j" * 32 + ".json"],
                          [("PRE_CLOSE", ms("2026-07-21 14:15"), "delisting announced"),
                           ("CLOSE", end, "data end before the delisting settlement")]))
        self.assertEqual([item["reason"][:22] for item in found["uncovered"]["AERGOUSDT"]], ["no notice states a set"])
        self.assertEqual(len(json.loads(found["files"]["binance-" + "j" * 32 + ".json"])["excerpts"]), 2)
        lifecycle.validate_lifecycle(found["manifest"], "2025-03-01", found["files"])
        # unchanged: trades after the stop, a clock over a day after it, a notice published after it, a notice
        # stating a clock before the stop or over a day after it too (another contract's settlement, as RAYUSDT's)
        before = notice("k", "2026-07-21 14:15", delist.title, delist.text + " At 2026-07-23 "
                        "09:00 (UTC) Binance Futures will settle another contract.")
        for halts, read in (([first, (end, ms("2026-08-10 00:00"))], (launch, delist)),
                            ([first, (end - 2 * 86_400_000, None)], (launch, delist)),
                            ([first, (end, None)], (launch, notice("k", "2026-07-24 01:00", delist.title, delist.text))),
                            ([first, (end, None)], (launch, before)),
                            ([first, (end, None)], (launch, notice("l", "2026-07-21 14:15", delist.title, delist.text
                                                                   + " At 2026-07-30 09:00 (UTC) another contract.")))):
            again = self.build({"AERGOUSDT": halts}, *read)
            self.assertEqual(again["manifest"], None, halts)
            self.assertIn("no notice states a set", [item["reason"][:22] for item in again["uncovered"]["AERGOUSDT"]],
                          halts)

    def test_a_contract_exchange_info_shows_delisted_needs_a_notice_of_that_halt(self):
        """MOVRUSDT, 2026-12-14: its notice was not read, so a held position met a CLOSE without PRE_CLOSE."""
        halt, at = (ms("2024-12-20 04:01"), None), ms("2024-12-20 04:00")

        def missing(halts, delivery, *read):
            return self.build({"RAYUSDT": halts}, *read, deliveries={"RAYUSDT": delivery})["unnoticed"]
        self.assertEqual(missing([halt], at), {"RAYUSDT": "2024-12-20T04:00:00+00:00"})
        self.assertEqual(missing([halt], at, DELIST), {})
        # Not this halt's delisting, or a halt the contract traded again after: nothing says a notice is missing.
        self.assertEqual(missing([halt], ms("2024-12-20 03:50")), {})
        self.assertEqual(missing([halt], ms("2024-12-21 04:02")), {})
        self.assertEqual(missing([(halt[0], ms("2025-02-01 08:00"))], at), {})
        # Noticed, but its relaunch states no clock: uncovered as before, since no notice of the delisting is missing.
        relaunched = self.build({"RAYUSDT": [(ms("2023-01-01 00:00"), ms("2023-02-01 00:00")), halt]}, DELIST,
                                deliveries={"RAYUSDT": at})
        self.assertEqual((relaunched["unnoticed"], len(relaunched["uncovered"]["RAYUSDT"])), ({}, 3))
        # Its notice was read and states no usable clock: no other may exist, so it is uncovered and stops nothing. An
        # older delisting notice of the coin is not this one's.
        zone = "Binance Futures will settle RAYUSDT at 2024-12-20 12:00 (UTC+8)."
        self.assertEqual(missing([halt], at, notice("n", "2024-12-06 03:00", DELIST.title, zone)), {})
        self.assertEqual(missing([halt], at, notice("n", "2024-12-20 05:00", DELIST.title, DELIST.text)), {})
        margin = "Binance Margin will delist RAY at 2024-12-19 06:00 (UTC)."  # another product's
        for other in (notice("n", "2024-11-01 03:00", DELIST.title, zone), notice("n", "2025-06-01 03:00", DELIST.title, zone),
                      notice("n", "2024-12-16 03:00", "Binance Margin Will Delist RAY", margin)):
            self.assertEqual(list(missing([halt], at, other)), ["RAYUSDT"], other)

    def test_exchange_info_says_which_of_several_stated_clocks_is_the_delisting(self):
        two = notice("m", "2024-12-06 03:00", "Binance Futures Will Delist RAYUSDT", "Orders on RAYUSDT end at 2024-12-20 "
                     "03:55 (UTC). It is settled at 2024-12-20 04:00 (UTC). Withdrawals end at 2025-02-20 04:00 (UTC).")

        def closing(stop, deliveries):
            found = self.build({"RAYUSDT": [(ms(stop), None)]}, two, deliveries=deliveries)["manifest"]
            return found and [(e["action"], e["ts_event"] // 10**6) for e in found["episodes"][0]["events"]]
        at, announced = {"RAYUSDT": ms("2024-12-20 04:00")}, ("PRE_CLOSE", ms("2024-12-06 03:00"))
        self.assertIsNone(closing("2024-12-20 04:01", {}))
        self.assertEqual(closing("2024-12-20 04:01", at), [announced, ("CLOSE", ms("2024-12-20 04:00"))])
        self.assertIsNone(closing("2024-12-20 00:00", {}))  # the stored data ends before the settlement
        self.assertEqual(closing("2024-12-20 00:00", at), [announced, ("CLOSE", ms("2024-12-20 00:00"))])
        self.assertEqual(closing("2024-12-20 03:58", at), [announced, ("CLOSE", ms("2024-12-20 03:58"))])

    def test_a_postponed_delisting_the_data_ends_before_keeps_its_first_notice(self):
        first = notice("n", "2024-12-06 03:00", DELIST.title, "RAYUSDT is settled at 2024-12-20 09:00 (UTC).")
        later = notice("o", "2024-12-18 03:00", DELIST.title, "RAYUSDT is settled at 2024-12-20 12:00 (UTC).")
        delisted = {"RAYUSDT": ms("2024-12-20 12:00")}
        for stop, deliveries in (("00:00", {}), ("00:00", delisted), ("09:05", delisted), ("09:30", delisted)):
            found = self.build({"RAYUSDT": [(ms(f"2024-12-20 {stop}"), None)]}, first, later, deliveries=deliveries)
            self.assertEqual([e["ts_event"] // 10**6 for e in found["manifest"]["episodes"][0]["events"]],
                             [first.published_ms, ms(f"2024-12-20 {stop}")], (stop, deliveries))

    def test_delisting_times_are_the_perpetuals_scheduled_or_past_ones(self):
        def row(symbol, at, kind="PERPETUAL"):
            return {"symbol": symbol, "contractType": kind, "deliveryDate": at}
        rows = [row("AUSDT", 5), row("BUSDT", 4133404800000), row("CUSDT_270326", 7, "CURRENT_QUARTER")]
        self.assertEqual(notices.parse_deliveries(json.dumps({"symbols": rows}).encode()), {"AUSDT": 5})
        for raw in (b"no", b"[]", b'{"symbols": []}', json.dumps({"symbols": [row("AUSDT", None)]}).encode()):
            assert_refused(self, "SOURCE_SHAPE", lambda raw=raw: notices.parse_deliveries(raw))


def answer(code: str) -> bytes:
    return json.dumps({"success": True, "data": {"code": code, "publishDate": 1, "title": "t",
                                                 "body": "<p>x</p>"}}).encode()


class RequestTests(unittest.TestCase):
    """A service without internet reads the notices market-import fetched for it from the CMS API, and nothing else."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.requests, self.cache = self.root / "requests.json", self.root / "notices"
        self.cache.mkdir()
        env = mock.patch.dict(os.environ, {notices.CACHE: str(self.cache), notices.REQUESTS: str(self.requests)})
        env.start()
        self.addCleanup(env.stop)

    def serve(self, fetch):
        polls = iter([False, True])
        with mock.patch.object(notices, "fetch_notice", fetch):
            notices.serve(self.requests, self.cache, stopped=lambda: next(polls), sleep=lambda _: None, log=lambda _: None)

    def test_a_missing_notice_is_requested_then_read_and_a_refusal_is_reported_once_then_asked_again(self):
        good, bad, late = "a" * 32, "b" * 32, "c" * 32
        assert_refused(self, "NOTICE_PENDING", lambda: notices.read_notices([good, bad]))
        assert_refused(self, "NOTICE_PENDING", lambda: notices.read_notices([good, bad]))  # still the first attempt
        self.assertEqual(json.loads(self.requests.read_text()), {good: 0, bad: 0})

        def down(code):
            if code == bad:
                raise refuse("SOURCE_UNREACHABLE", "down", missing=(code,))
            return answer(code)
        self.serve(down)
        self.assertEqual(notices.read_notices([good])[good].text, "x")
        assert_refused(self, "SOURCE_UNREACHABLE", lambda: notices.read_notices([good, bad, late]))
        self.assertEqual(json.loads(self.requests.read_text()), {good: 0, bad: 1, late: 0})  # asked again, with late
        assert_refused(self, "NOTICE_PENDING", lambda: notices.read_notices([bad]))
        self.serve(answer)
        self.assertEqual(sorted(notices.read_notices([good, bad, late])), [good, bad, late])
        self.assertEqual(sorted(path.name for path in self.cache.glob(f"binance-{bad}-*")), [f"binance-{bad}-1.json"])

        stale = self.cache / f"binance-{good}-0.json"
        os.utime(stale, (1, 1))  # a day old: fetched again, as the CMS API is read for each bundle
        assert_refused(self, "NOTICE_PENDING", lambda: notices.read_notices([good]))
        self.assertEqual(json.loads(self.requests.read_text())[good], 1)

    def test_the_delisting_times_come_through_the_same_requests(self):
        assert_refused(self, "NOTICE_PENDING", lambda: notices.read_notices(["a" * 32, notices.DELIVERIES]))
        raw = json.dumps({"symbols": [{"symbol": "AUSDT", "contractType": "PERPETUAL", "deliveryDate": 5}]}).encode()
        with mock.patch.object(notices, "fetch_deliveries", lambda: raw):
            self.serve(answer)
        self.assertEqual(notices.read_notices(["a" * 32, notices.DELIVERIES])[notices.DELIVERIES], {"AUSDT": 5})

    def test_what_a_fetch_raises_does_not_stop_the_fetching(self):
        assert_refused(self, "NOTICE_PENDING", lambda: notices.read_notices(["a" * 32]))

        def broken(code):
            raise http.client.IncompleteRead(b"")
        self.serve(broken)
        self.serve(answer)
        self.assertEqual(notices.read_notices(["a" * 32])["a" * 32].text, "x")

    def test_a_cached_response_of_another_announcement_is_refused(self):
        self.requests.write_text(json.dumps({"a" * 32: 0}))
        (self.cache / f"binance-{'a' * 32}-0.json").write_bytes(answer("e" * 32))
        assert_refused(self, "LIFECYCLE_INPUT", lambda: notices.read_notices(["a" * 32]))


class RateLimitTests(unittest.TestCase):
    """#6616: Binance's CMS API answers 429 while notices are read; a loopback server stands in for it."""

    def setUp(self):
        self.asked: list[str] = []
        self.limits: dict[str, list[str | None]] = {}  # code -> the Retry-After of each refusal before its answer
        self.status = 429
        case = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                code = self.path.rpartition("=")[2]
                case.asked.append(code)
                limits = case.limits.get(code)
                stated, body = (limits.pop(0), b"") if limits else (None, answer(code))
                self.send_response(200 if body else case.status)
                if stated is not None:
                    self.send_header("Retry-After", stated)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        sources._close()
        self.addCleanup(sources._close)

        class Loopback(http.client.HTTPConnection):
            def __init__(self, host, **_):
                super().__init__("127.0.0.1", server.server_port, timeout=10)
        self.enterContext(mock.patch.object(http.client, "HTTPSConnection", Loopback))
        self.waited: list[float] = []
        self.enterContext(mock.patch.object(notices.time, "sleep", self.waited.append))

    def test_a_limited_read_waits_as_asked_and_asks_for_no_notice_twice(self):
        a, b, c = "a" * 32, "b" * 32, "c" * 32
        self.limits = {b: ["90", None]}
        self.assertEqual(list(notices.read_notices([a, b, c])), [a, b, c])
        self.assertEqual((self.asked, self.waited), ([a, b, b, b, c], [3, 90, 120, 3]))

    def test_a_limit_past_the_longest_wait_is_refused_naming_the_notice(self):
        a, b, c = "a" * 32, "b" * 32, "c" * 32
        for status, limits, waited in ((429, ["86400"], []), (429, [None] * 9, [60, 120, 240, 480]),
                                       (503, ["86400"], []), (403, [None], [])):  # a 403 may be for good
            self.status = status
            self.asked.clear()
            self.waited.clear()
            self.limits = {b: limits}
            found = assert_refused(self, "SOURCE_UNREACHABLE", lambda: notices.read_notices([a, b, c]))
            self.assertEqual((found.missing, self.waited, self.asked[-1]), ((b,), [3, *waited], b))

    def test_market_import_waits_too_and_leaves_no_refusal(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        a, b = "a" * 32, "b" * 32
        (root / "requests.json").write_text(json.dumps({a: 0, b: 0}))
        self.limits = {a: ["90"]}
        polls = iter([False, True])
        notices.serve(root / "requests.json", root, stopped=lambda: next(polls), sleep=lambda _: None)
        self.assertEqual((self.asked, self.waited), ([a, a, b], [90]))
        self.assertEqual(sorted(path.name for path in root.glob("binance-*")), [f"binance-{a}-0.json", f"binance-{b}-0.json"])


if __name__ == "__main__":
    unittest.main()
