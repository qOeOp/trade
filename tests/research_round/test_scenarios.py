"""research-round's scenario runner (assets/scenarios.py) against the acceptance of a strategy-source defect check
(class R3, docs/plans/research-change-classes-20261219.zh.md): each case catches its reproducer, the source that
handles every case's defect is clean on all of them, on the calm market passed_stop.py changes no order, and on a
case's trigger the handling source closes the position and has nothing denied or rejected."""

import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from engine.tracks import FLAGS
from tests.helpers import load_script
from tests.research_round.scenario_sources import entering, handling, moving, reading, reproducer

SMALL = {"symbols": ["AAAUSDT", "BBBUSDT", "CCCUSDT"], "days": 2, "history_days": 1, "timeout": 300}
scenarios = load_script(".agents/skills/research-round/assets/scenarios.py")


def scan(root: Path, name: str, text: str, ids, **served) -> tuple[dict, Path]:
    source = root / f"{name}.py"
    source.write_text(text, encoding="utf-8")
    (root / name).mkdir()
    return scenarios.scan(source, "Holder", scenarios.cases(ids), root / name, **SMALL,
                          **served), root / name


def statuses(report) -> dict:
    return {"calm": report["calm"]["status"], **{case["id"]: case["status"] for case in report["cases"]}}


def rows(work: Path, case: str, name: str) -> list[dict]:
    with open(work / case / "run" / "reports" / name) as f:
        return list(csv.DictReader(f))


# Columns that hold an order's, event's or trade's random identity rather than what happened.
IDENTITIES = {"client_order_id", "init_id", "venue_order_id", "event_id", "causation_id", "events", "trade_id",
              "last_trade_id", "trade_ids", "venue_order_ids", "opening_order_id", "closing_order_id", "linked_order_ids",
              "parent_order_id", "adjustments"}


def comparable(table) -> list:
    return sorted(sorted((key, value) for key, value in row.items() if key not in IDENTITIES) for row in table)


class ScenarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="scenarios-test-"))
        cls.every = [case["id"] for case in scenarios.cases()]
        cls.handled, cls.handled_work = scan(cls.root, "handling", handling(), None)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_each_case_catches_its_reproducer_and_only_the_case_does(self):
        gaps = [case for case in self.every if case.startswith("gap-")]
        groups = {"gap": gaps + ["simultaneous"], "simultaneous": ["simultaneous", "gap-k3"], "denied": ["denied"]}
        self.assertEqual(set(self.every), {case for ids in groups.values() for case in ids})
        caught = {}
        for name, ids in groups.items():
            report, _ = scan(self.root, name, reproducer(ids[0]), ids)
            caught[name] = statuses(report)
            for case in report["cases"]:
                if case["status"] == "caught":
                    self.assertIn("UNPROTECTED_POSITION", case["codes"], case["id"])
                    self.assertTrue(case["locators"], case["id"])
        self.assertEqual(caught["gap"], {"calm": "clean", **dict.fromkeys(groups["gap"], "caught")})
        # One leg passed at a time is handled; several at once are not.
        self.assertEqual(caught["simultaneous"], {"calm": "clean", "simultaneous": "caught", "gap-k3": "clean"})
        self.assertEqual(caught["denied"], {"calm": "clean", "denied": "caught"})

    def test_the_source_that_handles_each_defect_is_clean_on_every_case(self):
        self.assertEqual(statuses(self.handled), {"calm": "clean", **dict.fromkeys(self.every, "clean")})
        denied = next(case for case in self.handled["cases"] if case["id"] == "denied")
        self.assertIn("ORDERS_DENIED_OR_REJECTED", denied["codes"])  # the case denied a stop: it was exercised

    def test_a_denied_stop_is_judged_apart_from_other_contracts_orders(self):
        for name, text, status in (("handled", handling(), "clean"), ("unhandled", reproducer("denied"), "caught")):
            report, work = scan(self.root, name, entering(text, {"C": 30, "A": 31, "B": 31}), ["denied"])
            self.assertEqual(statuses(report), {"calm": "clean", "denied": status}, name)
            denied = {row["instrument_id"] for row in rows(work, "denied", "orders.csv")
                      if row["status"] == "DENIED" and row["type"] == "STOP_LIMIT"}
            self.assertEqual(len(denied), 3, name)

    def test_the_denial_of_a_moved_stop_is_caught_unless_the_source_closes(self):
        close = "self.close_position(self.cache.position_for_order(event.client_order_id), tags=self.tags('exit:stop'))"
        for name, handler, status in (("moving", "pass", "caught"), ("closing", close, "clean")):
            report, _ = scan(self.root, name, moving(handler), ["denied"])
            self.assertEqual(statuses(report), {"calm": "clean", "denied": status}, name)

    def test_a_later_position_is_judged_though_the_first_closed_on_its_denial(self):
        close = "self.close_position(self.cache.position_for_order(event.client_order_id), tags=self.tags('exit:stop'))"
        source = handling()
        for old, new in (("if self.bars == 30:", "if self.bars in (30, 40):"),
                         ("self.denied = True  # DENIED", f"if self.bars < 40:\n                {close}")):
            self.assertEqual(source.count(old), 1, old)
            source = source.replace(old, new)
        report, _ = scan(self.root, "later", source, ["denied"])
        self.assertEqual(statuses(report), {"calm": "clean", "denied": "caught"})

    def test_on_the_calm_market_the_template_changes_no_order(self):
        report, work = scan(self.root, "unwired", reproducer("gap-k3"), [])
        self.assertEqual(report["calm"]["status"], "clean")
        for name in ("orders.csv", "fills.csv", "positions.csv"):
            self.assertEqual(comparable(rows(work, "calm", name)), comparable(rows(self.handled_work, "calm", name)), name)
        self.assertTrue(rows(work, "calm", "fills.csv"))

    def test_on_the_trigger_the_handling_source_closes_the_position_and_nothing_is_denied(self):
        for case in self.handled["cases"]:
            if case["id"] == "denied":
                continue
            anchor = case["anchor"]
            shocked = anchor.get("instruments") or [anchor["instrument"]]
            positions = [row for row in rows(self.handled_work, case["id"], "positions.csv")
                         if row["instrument_id"] in shocked]
            self.assertTrue(positions, case["id"])
            self.assertTrue(all(row["ts_closed"] for row in positions), case["id"])
            closes = [row for row in rows(self.handled_work, case["id"], "orders.csv")
                      if row["instrument_id"] in shocked and "passed-stop" in row["tags"]]
            self.assertTrue(closes, case["id"])  # passed_stop.py closed them, not the stop
            summary = json.loads((self.handled_work / case["id"] / "run" / "reports" / "summary.json").read_text())
            self.assertEqual((summary["denied_orders"], summary["rejected_orders"]), (0, 0), case["id"])

    def test_a_source_reading_signal_data_runs_and_its_defect_is_caught(self):
        for name, text, status in (("reads", handling(), "clean"), ("reads-unwired", reproducer("gap-k3"), "caught")):
            report, work = scan(self.root, name, reading(text, "0.5"), ["gap-k3"], tracks=tuple(FLAGS))
            self.assertEqual(statuses(report), {"calm": "clean", "gap-k3": status}, report)
            self.assertEqual(report["synthetic_signal_data"], list(FLAGS))
            summary = json.loads((work / "calm" / "run" / "reports" / "summary.json").read_text())
            # Three contracts' two days: every 15 minutes' kline, and each 5 minutes' row delivered 10 minutes on.
            came = {"BinanceBar": 3 * 192, **dict.fromkeys(("Metrics", "PremiumIndex", "IndexPrice"), 3 * 574)}
            self.assertEqual([row["came"] for row in summary["per_coin"]], [came] * 3)
            self.assertFalse([text for text in summary["limitations"] if "got none" in text or "without their" in text])

    def test_a_signal_that_never_triggers_is_not_a_pass(self):
        report, _ = scan(self.root, "quiet", reading(handling(), "1"), ["gap-k3", "denied"], tracks=tuple(FLAGS))
        self.assertEqual(statuses(report), dict.fromkeys(("calm", "gap-k3", "denied"), "not_exercised"), report)
        self.assertIn("--window-days", report["calm"]["reason"])

    def test_signal_data_not_asked_for_names_its_flag(self):
        report, _ = scan(self.root, "unserved", reading(handling(), "0.5"), [],
                         tracks=("metrics", "premium_index", "index_price"))
        self.assertEqual(report["calm"]["status"], "error")
        self.assertIn("Replay with --kline-flow", report["calm"]["reason"])

    def test_a_source_reading_trades_is_not_covered(self):
        text = "from nautilus_trader.model import DataType\n" + handling().replace(
            "        self.subscribe_bars(self.bar_type)\n", """        self.subscribe_bars(self.bar_type)
        self.subscribe_data(DataType("TradeTick", metadata={"instrument_id": str(self.instrument_id)}))
""")
        report, _ = scan(self.root, "trades", text, ["denied"])
        self.assertEqual(statuses(report), dict.fromkeys(("calm", "denied"), "not_covered"))
        self.assertIn("TradeTick", report["calm"]["reason"])

    def test_a_longer_warm_up_names_the_argument_that_serves_it(self):
        text = handling().replace("class Holder(PassedStop, Strategy):\n", """class Holder(PassedStop, Strategy):
    WARMUP = {"1-MINUTE": 8000, "FUNDING": 17}
""")
        for name, window, status in (("short", {}, "error"), ("long", {"window_days": 6}, "clean")):
            report, _ = scan(self.root, name, text, [], **window)
            self.assertEqual(report["calm"]["status"], status, report["calm"])
            self.assertEqual("--window-days" in (report["calm"]["reason"] or ""), status == "error")

    def test_an_unknown_case_id_is_refused(self):
        with self.assertRaises(SystemExit):
            scenarios.cases(["gap-k2"])

    def test_every_case_names_its_origin_defect_generator_and_counted_codes(self):
        every = [json.loads(path.read_text()) for path in sorted(scenarios.CASES.glob("*.json"))]
        self.assertEqual(len({case["id"] for case in every}), len(every))
        for case in every:
            self.assertEqual(set(case), {"id", "origin", "defect", "generator", "params", "anchor", "counted",
                                         "applies_if", "retired"}, case["id"])
            self.assertTrue(set(case["counted"]) <= {"UNPROTECTED_POSITION", "INTEGRITY_REPORTED_FAILED",
                                                     "DENIED_REJECTED_COUNT_MISMATCH"}, case["id"])


if __name__ == "__main__":
    unittest.main()
