"""What market.notice_episodes takes from Binance notices and what it leaves uncovered: the caller names notices, the
rules set every clock."""

from datetime import UTC, datetime
import json
import unittest

from market import lifecycle, notices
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

    def test_utc_marks_a_list_joined_by_a_serial_comma(self):
        text = "at 2024-12-20 04:00, 2024-12-20 04:30, and 2024-12-20 05:00 (UTC)"
        self.assertEqual([at for _, _, at in notices.clocks(text)],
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
    def build(self, halts, *read):
        return notices.notice_episodes(halts, {item.code: item for item in read}, "2025-03-01")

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


if __name__ == "__main__":
    unittest.main()
