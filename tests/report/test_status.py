"""The trial counts of `research status` (user decision 2026-10-20): reproductions and trials the
product stopped before the strategy ran are listed apart and left out of the multiple-testing
counts; the multiple-testing reading of a line (trials on its contracts over overlapping windows,
their mean squared correlation and effective number); its comparison table, split by execution identity. A throwaway ledger
with the stand-in runtime; never the active ledger."""

from __future__ import annotations

from datetime import date, datetime
import json
import math
from pathlib import Path
import statistics
import tempfile
import unittest
from unittest import mock

import numpy as np

from deploy import generation
from shared import clock, refusals
from shared.errors import Refusal
from shared.version import product_version
from ledger import db, evidence, judgments, lines, metrics, problems, sealed_runs, strategies
from registration import register, reproduction
from registration import availability, precheck, seams as registration_seams
from replay import entry, reproduce
from report import candidates as report_candidates, correlation, iteration, measures, seams, single, splits, status, testing
from tests.ledger.dolt import (BINARY, IDENTITY, MARKET_DAY, RUNTIME, SKIP, SOURCE, close_line, duty_line,
                               market, pinned, prechecked, source)
from tests.registration.world import RUNNER_ARGV, World, capture as capture_fixture, config
from tests.replay.world import ReplayWorld, registered_grid
from tests.report.test_reports import CANDIDATE_RETURNS, FINGERPRINT
from tests.helpers import refused


def capture(native_exit=1, outcome="completed", summary="missing", failures="missing") -> dict:
    return {"stages": {"native": {"state": "exited", "exit_code": native_exit}}, "outcome": {"kind": outcome},
            "statuses": {"reports/summary.json": summary, "reports/runtime_failures.jsonl": failures}}


@unittest.skipUnless(BINARY, SKIP)
class OpenLinesStateTests(unittest.TestCase):
    def test_without_a_line_named_the_state_reads_the_only_open_line_and_reports_several(self):
        world = World("state-lines")
        self.addCleanup(world.close)
        mine = world.line["line"]
        state = status.research_state(world.profile)
        self.assertEqual((state["line"]["name"], [item["name"] for item in state["open_lines"]]), (mine, [mine]))
        with pinned(date(2026, 1, 1), date(2026, 3, 1)):
            other = lines.select_line(world.conn, MARKET_DAY, "rsi@1", slug="rsi-wider", market=market(),
                                      precheck=prechecked(source("root")))["line"]
        state, named = status.research_state(world.profile), status.research_state(world.profile, other)
        self.assertIsNone(state["line"])
        self.assertEqual([(gate["code"], gate["missing"]) for gate in state["gates"]],
                         [("LINE_AMBIGUOUS", [mine, other])])
        self.assertIsNone(state["facts"], "candidate list and research status are their own commands")
        self.assertEqual(state["open_lines"][1], {"name": other, "start": "rsi@1", "dev_start": "2026-01-01",
                                                  "dev_end": "2026-03-01", "market_day": MARKET_DAY})
        self.assertEqual(named["line"]["name"], other)
        self.assertIsNone(status.research_status(world.profile)["comparison"])
        close_line(world.profile, mine, b"rsi root summary")
        self.assertEqual(status.research_state(world.profile)["line"]["name"], other)
        ended = status.research_state(world.profile, mine)
        self.assertEqual(([gate["code"] for gate in ended["gates"]], ended["next_actions"][:1]),
                         (["LINE_ENDED"], [refusals.CATALOGUE["LINE_ENDED"][0]]),
                         "#4062: the refusal registration meets first, not the line's record gates")


class StoppedBeforeStrategyTests(unittest.TestCase):
    def test_only_a_completed_nonzero_exit_without_summary_or_strategy_failures_is_stopped(self):
        load = json.dumps({"stage": "load", "exception_type": "Refusal", "code": "BINDING_MISMATCH", "count": 1})
        bar = json.dumps({"stage": "on_bar", "exception_type": "AttributeError"})
        warmup = json.dumps({"stage": "replay", "exception_type": "Refusal", "code": "WARMUP_INSUFFICIENT"})
        replayed = json.dumps({"stage": "replay", "exception_type": "KeyError", "code": None})
        cases = [(capture(), None, True), (capture(), load.encode(), True), (capture(), warmup.encode(), True),
                 (capture(), replayed.encode(), False), (capture(), (warmup + "\n" + bar).encode(), False),
                 (capture(), (load + "\n" + bar).encode(), False), (capture(), b"not json", False),
                 (capture(summary="captured"), None, False), (capture(native_exit=0), None, False),
                 (capture(outcome="interrupted"), None, False), (None, None, False)]
        for found, failures, expected in cases:
            with self.subTest(capture=found, failures=failures):
                self.assertIs(testing.stopped_before_strategy(found, failures), expected)


class UnresolvedMarketTests(unittest.TestCase):
    """The gate for a line whose pinned market day the active market no longer holds."""

    LINE = {"market_day": "a" * 32}

    def test_only_a_market_day_the_active_market_does_not_hold_is_gated(self):
        cases = [(None, []), ({"database": "market", "market_day": "a" * 32}, [])]
        for found, expected in cases:
            with self.subTest(found=found), seams.use(market_day=lambda ref: found):
                self.assertEqual(status._unresolved_market(self.LINE), expected)
        with seams.use(market_day=lambda ref: {"database": "market", "market_day": None}):
            gate, = status._unresolved_market(self.LINE)
        self.assertEqual((gate["code"], gate["missing"]), ("MARKET_DAY_UNRESOLVED", ["a" * 32]))

    def test_a_run_reads_the_market_profile_its_market_name_names_else_the_active_one(self):
        local = {"name": "market", "holds": "market", "kind": "active", "root": "/srv/market"}
        copy = {"name": "market-copy", "holds": "market", "root": "/srv/copy"}
        with tempfile.TemporaryDirectory() as home, mock.patch.dict("os.environ", {"TRADE_LEDGER_HOME": home}):
            for profile in (local, copy):
                Path(home, f"{profile['name']}.json").write_text(json.dumps(profile), encoding="utf-8")
            self.assertEqual(seams._market_profile("market"), local, "market-copy.json sorts first")
            self.assertEqual(seams._market_profile("market-copy"), copy)
            self.assertEqual(seams._market_profile(None), local)
            Path(home, "market.json").write_text(json.dumps({**local, "kind": "isolated"}), encoding="utf-8")
            for name in (None, "absent"):
                with self.subTest(name=name):
                    caught = refused(seams._market_profile, name)
                self.assertEqual(caught.code, "MARKET_RETURNS_UNAVAILABLE")

    def test_the_default_seam_tells_an_unknown_market_day_from_an_unreadable_market(self):
        from datetime import date
        from tests.market.directory import directory, forged
        profile = {**directory(self.addCleanup), "name": "market", "holds": "market", "kind": "active"}
        forged(profile, "bar", date(2025, 1, 1), rows=dict(zip(
            ("symbol", "price_type", "ts_open", "open", "high", "low", "close", "volume"),
            (["BTCUSDT"], ["LAST"], [1735689600000], [1], [1], [1], [1], [1]), strict=True)))
        commit = date(2025, 1, 1).isoformat()
        with mock.patch.object(seams, "_market_profile", return_value=profile):
            self.assertEqual(seams._market_day("a" * 32), {"database": "market", "market_day": None})
            self.assertEqual(seams._market_day(commit), {"database": "market", "market_day": commit})
            self.assertEqual(seams._market_day(date(2025, 1, 2).isoformat()), {"database": "market", "market_day": None})
        with mock.patch.object(seams, "_market_profile", return_value={**profile, "root": profile["root"] + "-absent"}):
            self.assertIsNone(seams._market_day("a" * 32))
        with mock.patch.object(seams, "_market_profile",
                               side_effect=Refusal("MARKET_RETURNS_UNAVAILABLE", "no profile", write_status="not_written")):
            self.assertIsNone(seams._market_day("a" * 32))


@unittest.skipUnless(BINARY, SKIP)
class TrialCountTests(unittest.TestCase):
    def setUp(self):
        self.world = world = ReplayWorld("status")
        self.addCleanup(world.close)
        world.fingerprint = {"fills": {"rows": 2, "sha256": "1" * 64}}

    def replay(self, ref: str, registration: int) -> dict:
        return entry.run(self.world.profile, self.world.market, MARKET_DAY, ref, None, RUNNER_ARGV,
                         registration=registration)

    def test_history_keeps_replaced_text_subjects_and_pinned_pages_without_changing_gates(self):
        world = self.world
        first = judgments.add_judgment(world.profile, "interpretation", world.line["line"],
                                       db.head_commit(world.conn), "original conclusion",
                                       subjects=[{"role": "about", "candidate": "rsi@1"}])
        for _ in range(20):
            world.judge("priority")
        last = judgments.add_judgment(world.profile, "interpretation", world.line["line"],
                                      db.head_commit(world.conn), "corrected conclusion",
                                      subjects=[{"role": "about", "candidate": "rsi@1"}],
                                      supersedes=first["judgment_id"])
        default = status.research_state(world.profile)
        first_page = status.research_state(world.profile, history=True)
        self.assertEqual(default["judgment_history"], {"total": 22, "superseded": 1,
                                                       "entries": [], "next_before": None})
        self.assertEqual(default["gates"], first_page["gates"])
        self.assertEqual(default["interpretations"], first_page["interpretations"])
        history = first_page["judgment_history"]
        self.assertEqual(len(history["entries"]), 20)
        self.assertEqual(history["entries"][0]["supersedes"], first["judgment_id"])
        older = status.research_state(world.profile, at=first_page["ledger_commit"], history_before=history["next_before"])
        tail = older["judgment_history"]
        self.assertEqual(len(tail["entries"]), 2)
        original = tail["entries"][-1]
        self.assertEqual((original["body"], original["superseded_by"]),
                         ("original conclusion", last["judgment_id"]))
        self.assertEqual(original["subjects"][0]["strategy_id"], "rsi")
        self.assertIsNone(tail["next_before"])
        pinned = status.research_state(world.profile, at=first["ledger_commit"], history=True)
        self.assertEqual(pinned["judgment_history"]["total"], 1)
        self.assertIsNone(pinned["judgment_history"]["entries"][0]["superseded_by"])
        judgments.add_judgment(world.profile, "search_exposure", world.line["line"], db.head_commit(world.conn),
                               "a stop grid", variants=3)
        judgments.add_judgment(world.profile, "priority", world.line["line"], db.head_commit(world.conn),
                               "the bottleneck, chosen by the Agent", decision="approach_change")
        shown = status.research_state(world.profile, history=True)
        self.assertEqual(shown["search_exposures"][-1]["variants"], 3, "the state shows a judgment's stored fields")
        self.assertEqual([entry["decision"] for entry in shown["judgment_history"]["entries"][:2]],
                         ["approach_change", None])

    def test_reproductions_and_trials_stopped_before_the_strategy_are_not_counted(self):
        world = self.world
        registration, (kept,) = registered_grid(world, ["kept"])
        passed = self.replay(kept, registration)
        world.judge("interpretation", subjects=[{"role": "about", "trial_id": passed["trial_id"]}])
        registration, (stopped,) = registered_grid(world, ["stopped"])
        world.scenario = {"skip_reports": True}  # the runner exits 1 before writing any report
        refused = self.replay(stopped, registration)
        world.scenario = {}
        before = status.research_status(world.profile)
        self.assertEqual(refused["status"], "invalid")
        self.assertEqual(before["excluded_trials"], {"reproductions": [],
                                                     "stopped_before_strategy": [refused["trial_id"]]})
        done = reproduce.reproduce(passed["trial_id"], world.output("again"), ledger=world.profile, market=world.market)
        after = status.research_status(world.profile)
        self.assertEqual(after["excluded_trials"]["reproductions"], [done["reproduction_trial_id"]])
        self.assertEqual((after["trials"], after["multiple_testing"]), (before["trials"], before["multiple_testing"]))
        self.assertEqual(after["multiple_testing"]["research_trials"], 1, "only the trial whose strategy ran")
        self.assertEqual(after["invalid_research_runs"], 1, "the attempt itself still counts as invalid")


    def test_an_explore_that_changes_only_its_configuration_is_counted(self):
        """CF-09: the same source, image, window, instruments and export under another configuration (an explore's
        --leverage) is another test, not a reproduction of the earlier run; the same configuration again is one."""
        world = self.world
        data = source("leverage only")
        base = config(symbols=["AAAUSDT"], start="2026-01-05T00:00:00Z", trade_start="2026-01-06T00:00:00Z",
                      end="2026-01-08T00:00:00Z")
        levered = {**base, "account": {**base["account"], "leverage": 3}}
        first = world.open_precheck(data, effective_config=base, purpose="explore")
        world.seal_run(first)
        other = world.open_precheck(data, effective_config=levered, purpose="explore")
        world.seal_run(other)
        again = world.open_precheck(data, effective_config=base, purpose="explore")
        with db.connect(world.profile, "reader") as conn:
            found = testing.counted_trials(conn)
            looks = testing.looks(conn)
        counted = {row["trial_id"] for row in found["counted"]}
        self.assertEqual((first in counted, other in counted, found["reproductions"]), (True, True, [again]))
        # What the next version line's ledger is told: the counted trials alone, one row per window and contracts.
        self.assertEqual([look for look in looks if look["symbols"] == ["AAAUSDT"]
                          and look["trade_start"] == datetime(2026, 1, 6)],
                         [{"line": generation.line(product_version()), "trade_start": datetime(2026, 1, 6),
                           "trade_end": datetime(2026, 1, 8), "symbols": ["AAAUSDT"], "trials": 2}])
        self.assertEqual(sum(look["trials"] for look in looks), len(found["counted"]))
        with db.connect(world.profile, "reader") as conn, mock.patch.object(testing.publish, "ledger_line", return_value=None), \
                self.assertRaises(Refusal) as unnamed:
            testing.looks(conn)
        self.assertEqual(unnamed.exception.code, "LEDGER_UNKNOWN", "looks of no line would not be counted once there")

def trial(start: str, end: str, instruments=("BTCUSDT",), purpose="research") -> dict:
    return {"trade_start": datetime.fromisoformat(start), "trade_end": datetime.fromisoformat(end),
            "instruments": list(instruments), "purpose": purpose}


class MultipleTestingTests(unittest.TestCase):
    """The pure parts of the multiple-testing reading (findings 20261025-10 and 20261025-35)."""

    WINDOW = (datetime(2025, 10, 1), datetime(2026, 10, 1))

    def test_a_trial_counts_when_it_traded_a_line_contract_in_an_overlapping_window(self):
        cases = [(trial("2025-10-01", "2026-10-01"), True, "the same window"),
                 (trial("2025-01-01", "2026-10-01"), True, "a longer window holding it"),
                 (trial("2025-10-01", "2025-10-03", purpose="precheck"), True, "a short window inside it"),
                 (trial("2022-10-01", "2025-10-02"), True, "one shared day"),
                 (trial("2022-10-01", "2025-10-01"), False, "ends where the window starts"),
                 (trial("2026-10-01", "2026-11-01"), False, "starts where the window ends"),
                 (trial("2025-10-01", "2026-10-01", ("ETHUSDT",)), False, "another contract"),
                 (trial("2025-10-01", "2026-10-01", ("ETHUSDT", "BTCUSDT")), True, "a basket holding the contract")]
        for item, expected, note in cases:
            with self.subTest(note):
                self.assertEqual(testing.overlapping_trials([item], {"BTCUSDT"}, *self.WINDOW) == [item], expected)

    def test_the_mean_squared_correlation_and_effective_trials_match_a_hand_computed_matrix(self):
        # On days 1-4, corr(x, y) = 4/5, corr(x, z) = 3/5 and corr(y, z) = 0; over four days r² - (1 - r²)/2 is
        # 0.46, 0.04 and -0.5, so the adjusted mean square is 0 and ten trials count as ten. y's day 5 is not
        # x's or z's and changes none of them; w shares one day with each, so its pairs are left out.
        x = {1: 1.0, 2: 2.0, 3: 3.0, 4: 4.0}
        y = {1: 1.0, 2: 3.0, 3: 2.0, 4: 4.0, 5: 40.0}
        z = {1: 2.0, 2: 1.0, 3: 4.0, 4: 3.0}
        w = {1: 5.0, 9: 1.0}
        found = correlation.mean_squared_correlation([x, y, z, w])
        self.assertAlmostEqual(found, 0.0)
        self.assertAlmostEqual(correlation.effective_trials(found, 10), 10.0)
        self.assertAlmostEqual(correlation.mean_squared_correlation([x, y]), 0.46)
        self.assertIsNone(correlation.mean_squared_correlation([x, w]), "no pair with three common days")
        self.assertIsNone(correlation.mean_squared_correlation([x, {1: 1.0, 2: 5.0}]), "two common days")
        self.assertIsNone(correlation.mean_squared_correlation([x, {1: 0.0, 2: 0.0, 3: 0.0}]),
                          "a constant side has no correlation")
        flat = {day: 0.1 for day in range(30)}  # centring 0.1 leaves a residue, not exact zeros (#4686)
        self.assertIsNone(correlation.mean_squared_correlation([flat, dict(flat)]), "two constant non-zero sides")
        self.assertIsNone(correlation.mean_squared_correlation([flat, {day: float(day % 7) for day in range(30)}]))

    def test_effective_trials_are_the_participation_ratio_of_the_correlation_matrix(self):
        def ratio(matrix):
            eigenvalues = np.linalg.eigvalsh(matrix)
            return eigenvalues.sum() ** 2 / (eigenvalues ** 2).sum()

        def rank(matrix):
            off = matrix[~np.eye(len(matrix), dtype=bool)]
            return correlation.effective_trials(float((off ** 2).mean()), len(matrix))

        block = np.kron(np.eye(5), np.full((6, 6), 0.75)) + 0.1  # five families of six, 0.85 inside, 0.1 across
        np.fill_diagonal(block, 1.0)
        for matrix, expected, note in ((np.eye(30), 30.0, "identity: every trial counts"),
                                       (np.ones((30, 30)), 1.0, "all ones: one trial"),
                                       (block, ratio(block), "five families of six")):
            with self.subTest(note):
                self.assertAlmostEqual(rank(matrix), expected)
        self.assertLess(ratio(block), 7, "about one trial per family")
        self.assertEqual(correlation.effective_trials(-0.01, 30), 30.0, "never more trials than were run (#6460)")
        noisy = np.random.default_rng(5393).normal(size=(30, 2000))
        noisy[:6] += 3 * noisy[0]  # one family of six correlated variants among independent ones
        found = correlation.effective_trials(
            correlation.mean_squared_correlation([dict(enumerate(row)) for row in noisy]), 30)
        self.assertAlmostEqual(found, ratio(np.corrcoef(noisy)), delta=0.5, msg="the series' own matrix")
        many = np.random.default_rng(5393).normal(size=(2 * correlation.BLOCK + 5, 12))
        r2 = np.corrcoef(many)[np.triu_indices(len(many), 1)] ** 2
        self.assertAlmostEqual(correlation.mean_squared_correlation([dict(enumerate(row)) for row in many]),
                               float((r2 - (1 - r2) / 10).mean()), msg="pairs across blocks of series")
        short = np.random.default_rng(5393).normal(size=(40, 20))
        self.assertGreater(correlation.effective_trials(correlation.mean_squared_correlation(
            [dict(enumerate(row)) for row in short]), 40), 32,
            "independent trials sharing only 20 days are not counted as correlated")
        self.assertIsNone(correlation.effective_trials(None, 30))


def measured(annual, drawdown, sharpe, win, breakeven=2.0) -> dict:
    values = dict(zip(status.TABLE_MEASURES, (annual, drawdown, sharpe, win, breakeven, 0.0, 1.0), strict=True))
    return {name: {"value": value} for name, value in values.items()}


class RunMeasuresTests(unittest.TestCase):
    def test_the_command_line_offers_the_measures_research_runs_reads(self):
        from cli import research_commands
        self.assertEqual(research_commands.RUN_MEASURES, status.RUN_MEASURES)


class DominanceTests(unittest.TestCase):
    def test_a_run_dominates_when_no_worse_on_return_drawdown_and_sharpe_and_better_on_one(self):
        base = measured(0.10, 0.20, 1.0, 0.5)
        self.assertTrue(status._dominates(measured(0.10, 0.15, 1.0, 0.5), base), "a smaller drawdown is better")
        self.assertTrue(status._dominates(measured(0.12, 0.20, 1.1, 0.6), base))
        self.assertFalse(status._dominates(base, base), "equal on all three is no dominance")
        self.assertFalse(status._dominates(measured(0.20, 0.30, 2.0, 0.9), base), "a larger drawdown trades off")
        self.assertFalse(status._dominates(measured(0.20, 0.10, None, 0.9), base), "a missing measure never compares")
        self.assertTrue(status._dominates(measured(0.12, 0.20, 1.1, 0.1, 0.5), base),
                        "the plan win rate and the fee breakeven multiple are shown, not compared")
        self.assertFalse(status._dominates(measured(0.10, 0.20, 1.0, 0.9, 9.0), base),
                         "a higher win rate alone is no dominance")


class RobustnessTests(unittest.TestCase):
    """20261122-21: a one-year window has quarter columns, and a run of several contracts its net without the top one."""

    TOP = {"value": "2.00000000", "instrument": "SOLUSDT"}

    def facts(self, start: datetime, end: datetime, instruments=("BTCUSDT", "ETHUSDT", "SOLUSDT")) -> dict:
        begin, finish = clock.moment_ns(start), clock.moment_ns(end)
        return {"trade_start_ns": begin, "trade_end_ns": finish, "trial": {"instruments": list(instruments)}, "returns": [
            (ts, 0.002 if k < 92 else -0.0005, None) for k, ts in enumerate(range(begin, finish, metrics.DAY_NS))]}

    def test_a_one_year_window_of_several_contracts(self):
        facts = self.facts(datetime(2025, 10, 1), datetime(2026, 10, 1))
        found, quarters = splits.table_columns(facts, self.TOP), splits.dev_quarters(facts)
        self.assertEqual((found["worst_dev_year_return"], found["return_without_best_year"]), (None, None))
        self.assertEqual((found["worst_dev_quarter_return"], found["return_without_best_quarter"]),
                         (quarters["worst_quarter_return"], quarters["return_without_best_quarter"]))
        self.assertLess(found["return_without_best_quarter"], 0)
        self.assertEqual((found["net_without_top_instrument"], found["top_instrument"]), ("2.00000000", "SOLUSDT"))

    def test_one_contract_has_no_net_without_it(self):
        found = splits.table_columns(self.facts(datetime(2025, 10, 1), datetime(2026, 10, 1), ("SOLUSDT",)), self.TOP)
        self.assertEqual((found["net_without_top_instrument"], found["top_instrument"]), (None, None))

    def test_between_one_and_two_years_both_are_given(self):
        found = splits.table_columns(self.facts(datetime(2025, 1, 1), datetime(2026, 10, 1)), self.TOP)
        self.assertNotIn(None, [found[name] for name in (*splits.DEV_YEAR_COLUMNS, *splits.DEV_QUARTER_COLUMNS)])


@unittest.skipUnless(BINARY, SKIP)
class ComparisonTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = world = ReplayWorld("comparison")
        cls.addClassCleanup(world.close)
        world.fingerprint = FINGERPRINT
        registration, cls.refs = registered_grid(world, ["first", "second"])
        cls.runs = {}
        for ref, returns in zip(cls.refs, (None, CANDIDATE_RETURNS), strict=True):
            world.scenario = {"returns": returns} if returns else {}
            cls.runs[ref] = entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV,
                                      registration=registration)
            world.judge("interpretation", subjects=[{"role": "about", "trial_id": cls.runs[ref]["trial_id"]}])
        world.scenario = {}

    def test_the_multiple_testing_reading_takes_its_correlation_and_variance_from_the_line_runs(self):
        counts = status.research_status(self.world.profile)
        found, table = counts["multiple_testing"], counts["comparison"]
        ids = [self.runs[ref]["trial_id"] for ref in self.refs]
        with db.read_as_of(self.world.profile) as conn:
            rows = conn.rows("SELECT trial_id, trade_start FROM trial WHERE trial_id IN (%s, %s) ORDER BY trial_id",
                             tuple(ids))
            series = [{int(ts): float(value) for ts, value in conn.rows(
                "SELECT ts_event_ns, native_return FROM run_return WHERE trial_id = %s AND ts_event_ns >= %s",
                (trial_id, clock.moment_ns(start)))} for trial_id, start in rows]
            instruments = sorted({name for (name,) in conn.rows(
                "SELECT symbol FROM trial_instrument WHERE trial_id IN (%s, %s)", tuple(ids))})
        self.assertEqual((found["line"], found["instruments"], found["research_trials"], found["runs_with_returns"]),
                         (self.world.line["line"], instruments, 2, 2))
        self.assertGreaterEqual(found["all_purpose_trials"], found["research_trials"])
        self.assertEqual((found["sweep_variants"], found["trials_with_sweeps"]), (0, found["all_purpose_trials"]))
        self.assertEqual(set(series[0]), set(series[1]), "the two runs share their days")
        squared = statistics.correlation(*([days[day] for day in sorted(days)] for days in series)) ** 2
        self.assertAlmostEqual(found["mean_squared_correlation"], squared - (1 - squared) / (len(series[0]) - 2))
        self.assertAlmostEqual(found["effective_trials"],
                               correlation.effective_trials(found["mean_squared_correlation"], 2))
        sharpes = [item["measures"]["sharpe_365"]["value"] / math.sqrt(365) for item in table["runs"]]
        self.assertAlmostEqual(found["daily_sharpe_variance"], statistics.variance(sharpes),
                               msg="the report's Sharpe ratios, per day")
        for item, days in zip(table["runs"], series, strict=True):
            returns = [days[day] for day in sorted(days)]
            ends = {name: measures.deflated_sharpe(returns, found[name], found["daily_sharpe_variance"])
                    for name in ("effective_trials", "trials_with_sweeps")}
            self.assertEqual(item["deflated_sharpe"], {**ends, "development_passes": ends["effective_trials"] >= 0.5},
                             "each end at one count, over the trade window; the development gate on the effective one")
            self.assertIsNotNone(item["deflated_sharpe"]["effective_trials"])
        with db.read_as_of(self.world.profile) as conn, mock.patch.object(testing, "sweeps", return_value=5):
            counted = testing.counted_trials(conn)["counted"]
            unrun = {**next(trial for trial in counted if trial["trial_id"] == ids[0]), "trial_id": 10**6, "status": None}
            more = testing.multiple_testing(conn, self.world.line["line"], [*counted, unrun], lambda _: {i: {"economic_evidence_available": True, "reasons": []} for i in ids})
        self.assertEqual((more["effective_trials"], more["runs_with_returns"]),
                         (correlation.effective_trials(found["mean_squared_correlation"], 3), 2),
                         "a research trial without returns counts as a trial (#6460)")
        self.assertEqual(more["trials_with_sweeps"], more["all_purpose_trials"] + 5, "declared variants count (#6460)")

    def test_the_line_reading_alone_gives_the_status_reading_and_each_run_of_the_line_its_range(self):
        counts = status.research_status(self.world.profile)
        found = testing.line_testing(self.world.profile, self.world.line["line"])
        self.assertEqual((found["ledger_commit"], found["multiple_testing"]),
                         (counts["ledger_commit"], counts["multiple_testing"]))
        self.assertEqual(found["deflated_sharpe"], {str(item["trial_id"]): item["deflated_sharpe"]
                                                    for item in counts["comparison"]["runs"]})
        self.assertEqual(refused(testing.line_testing, self.world.profile, "no-such-line").code, "LINE_UNKNOWN")

    def test_y_a_recommendations_line_gives_the_status_readings(self):
        """#6450: the message gave one end of the range in most cases; the line gives both, as research status does."""
        judged = self.world.judge("recommendation", subjects=[{"role": "recommended", "candidate": self.refs[1]}])
        said = testing.recommendation_line(self.world.profile, judged)
        counts = status.research_status(self.world.profile)
        ends = next(item for item in counts["comparison"]["runs"] if item["candidate"] == self.refs[1])["deflated_sharpe"]
        few, many = counts["multiple_testing"]["effective_trials"], counts["multiple_testing"]["trials_with_sweeps"]
        self.assertIn(f"{few:.1f} effective to {many} with sweeps", said)
        self.assertIn(f"(trial {self.runs[self.refs[1]]['trial_id']}): {ends['effective_trials']:.3f} at {few:.1f} trials, "
                      f"{ends['trials_with_sweeps']:.3f} at {many}; ", said)
        self.assertIn(f"alone: {'passed' if ends['development_passes'] else 'not passed'} (its grid neighbours are not read "
                      "here); ", said)
        self.assertIn(f"overlap: none (ledger commit {counts['ledger_commit']})", said)
        real = report_candidates.passed_research_runs
        with mock.patch.object(report_candidates, "passed_research_runs", lambda *args: (
                [*real(*args)[0], {"candidate": self.refs[1], "trial_id": 10**6}], [])):
            self.assertEqual(testing.recommendation_line(self.world.profile, judged), said, "another line's later run")
        with mock.patch.object(testing, "deflated_range", return_value=None):
            self.assertIn("no run with economic evidence", testing.recommendation_line(self.world.profile, judged))
        with mock.patch.object(testing, "deflated_range", return_value={
                "effective_trials": None, "trials_with_sweeps": 0.25, "development_passes": None}):
            said = testing.recommendation_line(self.world.profile, judged)
        self.assertIn(f"not computable at {few:.1f} trials, 0.250 at {many}; ", said)
        self.assertIn("alone: undecided (its grid neighbours are not read here); ", said)

    def test_the_table_lists_every_available_run_with_its_report_measures_and_dominance(self):
        table = status.research_status(self.world.profile)["comparison"]
        self.assertEqual((table["line"], table["dev_start"], table["dev_end"], table["universe_rule"]),
                         (self.world.line["line"], "2026-01-01", "2026-02-01", self.world.line["universe_rule"]))
        self.assertEqual(table["candidates"], sorted(self.refs))
        self.assertEqual([item["trial_id"] for item in table["runs"]], [self.runs[ref]["trial_id"] for ref in self.refs])
        for item in table["runs"]:
            report = single.report(self.world.profile, item["trial_id"])
            measured_ = {**{name: value for item_ in report["slices"] for name, value in item_["measures"].items()},
                         **report["headline"]}
            self.assertEqual({name: item["measures"][name]["value"] for name in table["measures"]},
                             {name: measured_[name]["value"] for name in table["measures"]},
                             "the single-run report's measures, not a recomputation")
            self.assertEqual((item["worst_dev_year_return"], item["return_without_best_year"]), (None, None),
                             "a one-month window has no development years")
            self.assertEqual([item[name] for name in splits.DEV_QUARTER_COLUMNS], [None, None],
                             "nor development quarters")
            top = measured_["net_without_top_instrument"]
            self.assertIsNotNone(top["value"])
            self.assertEqual((item["net_without_top_instrument"], item["top_instrument"]),
                             (top["value"], top["instrument"]), "a run of several contracts")
        first, second = table["runs"]
        for item, other in ((first, second), (second, first)):
            dominated = status._dominates(other["measures"], item["measures"])
            self.assertEqual(item["dominated_by"], [other["trial_id"]] if dominated else [])
            complete = all(item["measures"][name]["value"] is not None for name in table["dominance_measures"])
            self.assertEqual(item["non_dominated"], (not dominated) if complete else None)

    def test_x_the_state_lists_the_runs_behind_the_current_image(self):
        trials = sorted(run["trial_id"] for run in self.runs.values())
        own = self.runs[self.refs[0]]
        with db.connect(self.world.profile, "reader") as conn:
            self.assertIsNone(status.research_state(self.world.profile)["runs_behind_image"], "unknown without the current image")
            digest = conn.one(f"SELECT {db.IMAGE_DIGEST} FROM trial WHERE trial_id = %s", (own["trial_id"],))["image_digest"]
            self.assertEqual(status.research_state(self.world.profile, current_image=digest)["runs_behind_image"], [])
            behind = status.research_state(self.world.profile, current_image="ghcr.io/x/y@sha256:new")
            self.assertEqual((behind["current_image"], behind["runs_behind_image"]), ("ghcr.io/x/y@sha256:new", trials))
        newer = "sha256:" + "9" * 64
        first = self.runs[self.refs[0]]["trial_id"]
        explore = self.world.open_precheck(source("first"), runtime={**RUNTIME, "image_ref": "ghcr.io/x/y@" + newer,
                                                                     "image_digest": newer}, purpose="explore")
        self.assertEqual(status.research_state(self.world.profile, current_image=newer)["runs_behind_image"], trials,
                         "an explore that does not reproduce the run moves nothing")
        with mock.patch.object(reproduction, "matches", side_effect=lambda _, later, original, **__: (later, original) == (explore, first)):
            self.assertEqual(status.research_state(self.world.profile, current_image=newer)["runs_behind_image"],
                             [trial_id for trial_id in trials if trial_id != first], "its reproduction on the image")

    def test_y_the_default_state_keeps_the_judgments_after_the_recommendation(self):
        first, second = self.refs
        self.world.judge("recommendation", subjects=[{"role": "recommended", "candidate": first},
                                                     {"role": "about", "candidate": second}])
        later = self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": self.runs[first]["trial_id"]}])
        default, full = status.research_state(self.world.profile), status.research_state(self.world.profile, full=True)
        self.assertEqual([item["judgment_id"] for item in default["interpretations"]], [later])
        self.assertEqual(default["earlier"], {"interpretations": len(full["interpretations"]) - 1,
                                              "search_exposures": len(full["search_exposures"])})
        self.assertGreater(len(full["interpretations"]), 1)
        self.assertIsNone(default["facts"])
        self.assertEqual(list(full)[:2], ["ledger_commit", "gates"], "a cut answer keeps the gates")
        self.assertEqual(full["facts"]["counts"]["research_attempts"], 2)
        self.assertIsNone(full["earlier"])
        self.assertNotIn("facts", default["interpretations"][0])
        self.assertEqual(default["recommendation"]["subjects"], [
            {"seq": seq, "role": role, "strategy_id": "rsi", "revision": int(ref.rpartition("@")[2])}
            for seq, role, ref in ((1, "recommended", first), (2, "about", second))], "no null key")
        facts = full["recommendation"].pop("facts")
        self.assertEqual([fact["candidate"]["revision"] for fact in facts],
                         [item["revision"] for item in full["recommendation"]["subjects"]])
        self.assertEqual((default["recommendation"], default["gates"], default["unreviewed_trials"]),
                         (full["recommendation"], full["gates"], full["unreviewed_trials"]))

    def test_y_the_state_counts_the_runs_since_the_recommended_sharpe_last_rose(self):
        """The change-of-approach gap is the recommended run's raw development Sharpe (sharpe-closing-rule-20261220
        2): a later run with a higher one becomes the reference, and the runs after it are counted."""
        first, second = self.refs
        ids = [self.runs[ref]["trial_id"] for ref in self.refs]
        self.world.judge("recommendation", subjects=[{"role": "recommended", "candidate": first}])
        with db.read_as_of(self.world.profile) as conn:
            sharpes = [iteration.development_sharpe(measures.run_facts(conn, trial_id)) for trial_id in ids]
        self.assertNotIn(None, sharpes)
        rose = sharpes[1] > sharpes[0]
        found = status.research_state(self.world.profile)["iteration"]
        self.assertEqual((found["recommended"], found["retunes"]), (first, []), "a grid of roots is no retune")
        self.assertEqual(found["gap"], {"reference_trial": ids[1] if rose else ids[0],
                                        "development_sharpe": max(sharpes) if rose else sharpes[0],
                                        "runs_without_narrowing": 0 if rose else 1, "null_reason": None})

        def steps():
            """The next steps of research_state and those the answer to a judgment gives, with a change due at one run."""
            with mock.patch.object(register, "REVIEW_EVERY", 1), db.read_as_of(self.world.profile) as conn:
                return (status.research_state(self.world.profile)["next_actions"],
                        status.line_gates(conn, lines.read_line(conn, self.world.line["line"]))[1])

        self.assertEqual(steps(), ([status.GO_ON] if rose else [status.CHANGE_DUE.format(runs=1, every=1), status.GO_ON],) * 2)
        level = {"reference_trial": ids[0], "development_sharpe": sharpes[0], "runs_without_narrowing": 1, "null_reason": None}
        with mock.patch.object(iteration, "gap", return_value=level):  # #4286: a due change is named first, on both routes
            self.assertEqual(steps(), ([status.CHANGE_DUE.format(runs=1, every=1), status.GO_ON],) * 2)
        self.assertEqual(status.research_state(self.world.profile)["next_actions"], [status.GO_ON], "one run of five")
        judgments.add_judgment(self.world.profile, "priority", self.world.line["line"], db.head_commit(self.world.conn),
                               "The fixture's bottleneck, chosen by the Agent.",
                               subjects=[{"trial_id": ids[1]}], decision="approach_change")
        found = status.research_state(self.world.profile)["iteration"]
        self.assertEqual((found["approach_changed_through"], found["gap"]["runs_without_narrowing"]), (ids[1], 0),
                         "a change of approach answers the runs it names")
        self.assertEqual(steps(), ([status.GO_ON], [status.GO_ON]))
        self.assertEqual((found["untouched_duties"], len(found["recommended_default_duties"])),
                         (sorted(strategies.DUTIES), len(strategies.DUTIES)), "a root registration changes no duty")
        self.assertEqual((found["recent_changed_duties"][-1]["changed_duties"], found["adopted_duties"]),
                         ([], {"added": 0, "removed": 0}))

    def test_z_a_later_failed_review_lists_the_run_apart_and_flags_its_earlier_report(self):
        first, second = self.refs
        trial_id = self.runs[second]["trial_id"]
        before = status.research_status(self.world.profile)["ledger_commit"]
        with db.read_as_of(self.world.profile) as conn:
            source_sha256 = strategies.read_candidate(conn, second)["source_sha256"]
            (precheck_id,), = conn.rows("SELECT trial_id FROM trial WHERE purpose = 'precheck' AND source_sha256 = %s",
                                        (source_sha256,))
        precheck.record_review(self.world.profile, self.world.review_body(
            precheck_id, "failed", causal={"status": "failed", "note": "found after the run was sealed"}), "reviewer-z")
        table = status.research_status(self.world.profile)["comparison"]
        self.assertEqual([item["trial_id"] for item in table["runs"]], [self.runs[first]["trial_id"]])
        (apart,) = table["without_economic_evidence"]
        self.assertEqual((apart["candidate"], apart["trial_id"]), (second, trial_id))
        self.assertTrue(any(reason.startswith("SOURCE_REVIEW_FAILED") for reason in apart["reasons"]))
        earlier = single.report(self.world.profile, trial_id, at=before)
        self.assertIsNotNone(earlier["headline"], "the historical reading stays readable")
        self.assertTrue(any("at the research head" in item and "SOURCE_REVIEW_FAILED" in item
                            for item in earlier["limitations"]))
        self.assertFalse(any("at the research head" in item
                             for item in single.report(self.world.profile, self.runs[first]["trial_id"], at=before)
                             ["limitations"]), "a run the head still qualifies carries no such note")

    def test_zz_the_full_state_and_the_runs_behind_read_their_runs_together(self):
        """#4284: a run named by several judgments is loaded once for its availability and once for its headline,
        with the facts a read of each subject alone gives; the runs behind take the same reads however many explores
        on the image share their sources."""
        ids = sorted(run["trial_id"] for run in self.runs.values())
        for _ in range(2):
            self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": trial_id} for trial_id in ids])
        with db.read_as_of(self.world.profile) as conn:
            checker, records = availability.check_identity(), precheck.review_records(conn)
            alone = {}
            for trial_id in ids:
                value = report_candidates.assess_listed(conn, trial_id, checker, records)
                derived = measures.derive_measures(measures.run_facts(conn, trial_id), wanted=measures.HEADLINE)
                alone[trial_id] = (value, {name: derived[name] for name in measures.HEADLINE}
                                   if value["economic_evidence_available"] else None)
        with mock.patch.object(sealed_runs, "load_run", side_effect=AssertionError("one run at a time")):
            full = status.research_state(self.world.profile, full=True)
        facts = [fact for item in full["interpretations"] for fact in item["facts"]]
        self.assertGreaterEqual(len(facts), 3 * len(ids))
        for fact in facts:
            self.assertEqual((fact["availability"], fact["headline"]), alone[fact["trial"]["trial_id"]])
        newer = "sha256:" + "9" * 64
        runtime = {**RUNTIME, "image_ref": "ghcr.io/x/y@" + newer, "image_digest": newer}

        def behind_reads() -> int:
            reads = 0
            with db.read_as_of(self.world.profile) as conn:
                for name in ("rows", "dicts", "one", "rows_in"):
                    method = getattr(conn, name)

                    def counted(*args, _method=method, **options):
                        nonlocal reads
                        reads += 1
                        return _method(*args, **options)
                    setattr(conn, name, counted)
                status._behind(conn, ids, newer)
            return reads
        self.world.open_precheck(source("first"), runtime=runtime, purpose="explore")
        few = behind_reads()
        for _ in range(3):
            self.world.open_precheck(source("first"), runtime=runtime, purpose="explore")
        self.assertEqual(behind_reads(), few, "one batched read of the pairs, not one per explore")


@unittest.skipUnless(BINARY, SKIP)
class SameKeyLineCandidatesTests(unittest.TestCase):
    """Lines on one market day and window, with runs of one execution identity (finding 20261105-01):
    a recommendation names the line's own candidates and its start; other lines' runs stay in the table."""

    @classmethod
    def setUpClass(cls):
        cls.world = world = ReplayWorld("same-key-candidates")
        cls.addClassCleanup(world.close)
        world.fingerprint = FINGERPRINT
        cls.mine, cls.mine_source = cls.run_one("mine")
        cls.other = cls.line("other", source("root"), "rsi@1")
        cls.theirs, _ = cls.run_one("theirs", line=cls.other)
        cls.started = cls.line("started", cls.mine_source, cls.mine)
        cls.follows, _ = cls.run_one("follows", line=cls.started)

    @classmethod
    def run_one(cls, tag: str, **kwargs) -> tuple[str, bytes]:
        published = cls.world.publish(tag, parent=None)
        ref = published["candidate"]
        registration = cls.world.register(cls.world.body([ref], {ref: cls.world.prechecked(published["source"])}),
                                          **kwargs)["registration_id"]
        entry.run(cls.world.profile, cls.world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        return ref, published["source"]

    @classmethod
    def line(cls, slug: str, data: bytes, start: str) -> str:
        with pinned():
            return lines.select_line(cls.world.conn, MARKET_DAY, start, slug=slug, market=market(),
                                     precheck=prechecked(data))["line"]

    def table(self, line: str) -> dict:
        return status.research_status(self.world.profile, line=line)["comparison"]

    def test_another_lines_candidate_of_the_same_identity_stays_in_runs_and_out_of_candidates(self):
        table = self.table(self.other)
        rows = {item["candidate"]: item for item in table["runs"]}
        self.assertEqual(set(rows), {self.mine, self.theirs, self.follows})
        self.assertEqual(rows[self.mine]["execution_identity"], rows[self.theirs]["execution_identity"],
                         "the two lines share an identity, so identity alone would name both")
        self.assertEqual(table["candidates"], [self.theirs])
        self.assertEqual(self.table(self.world.line["line"])["candidates"], [self.mine])

    def test_the_lines_start_is_named_though_another_line_ran_it(self):
        self.assertEqual(self.table(self.started)["candidates"], sorted([self.mine, self.follows]))

    def test_a_recommendations_line_names_the_other_lines_open_or_closed(self):
        """#6450; the recommended start ran on another line."""
        judged = judgments.add_judgment(self.world.profile, "recommendation", self.started, db.head_commit(self.world.conn),
                                        "the start", subjects=[{"candidate": self.mine}])["judgment_id"]
        real = lines.lines
        with mock.patch.object(lines, "lines", lambda conn: [
                {**item, "closed": item["name"] == self.other} for item in real(conn)]):
            said = testing.recommendation_line(self.world.profile, judged)
        self.assertIn(f"overlap: {self.world.line['line']} (open), {self.other} (closed) (ledger", said)
        self.assertIn(f"deflated Sharpe of {self.mine} (trial ", said)

    def test_research_runs_lists_a_lines_table_and_names_the_line_each_run_belongs_to(self):
        listed = status.research_runs(self.world.profile, line=self.other)
        self.assertEqual({item["trial_id"] for item in listed["runs"]},
                         {item["trial_id"] for item in self.table(self.other)["runs"]}, "the comparison table's runs")
        owners = {item["candidate"]: item["lines"] for item in listed["runs"]}
        self.assertEqual(owners, {self.mine: [self.world.line["line"]], self.theirs: [self.other],
                                  self.follows: [self.started]}, "the line a run belongs to, not every line it fits")
        self.assertEqual(len(listed["groups"]), 1, "one identity across the three lines")

    def test_the_listing_and_the_comparison_table_read_their_runs_together(self):
        """E4: one batched read of the runs a listing derives measures for, not one read per run."""
        with mock.patch.object(measures, "run_facts", side_effect=AssertionError("one run read at a time")):
            listed = status.research_runs(self.world.profile)
            table = self.table(self.other)
        self.assertEqual(len(listed["runs"]), 3)
        self.assertTrue(all(item["measures"] for item in table["runs"]))

    def test_status_counts_the_research_attempts_of_the_lines_it_reads(self):
        """L11: the open lines by default, the line named alone when one is named."""
        every = status.research_status(self.world.profile)
        self.assertEqual(sorted(every["lines"]), sorted([self.world.line["line"], self.other, self.started]))
        self.assertEqual((every["research_attempts"], every["audit_passed_research_runs"]), (3, 3))
        named = status.research_status(self.world.profile, line=self.other)
        self.assertEqual(named["lines"], [self.other])
        self.assertEqual((named["research_attempts"], named["audit_passed_research_runs"]), (1, 1),
                         "the other lines' attempts are not this line's")

    def test_the_full_state_of_a_named_line_counts_that_line(self):
        counts = status.research_state(self.world.profile, line=self.other, full=True)["facts"]["counts"]
        named = status.research_status(self.world.profile, line=self.other)
        self.assertEqual(counts["lines"], [self.other])
        self.assertEqual((counts["comparison"], counts["multiple_testing"]), (named["comparison"], named["multiple_testing"]))
        self.assertIsNotNone(counts["comparison"], "several lines are open, so only the line named gives a table")


OTHER_DIGEST = "sha256:" + "c" * 64
OTHER_IDENTITY = {**IDENTITY, "image_ref": "ghcr.io/qoeop/trade-runtime@" + OTHER_DIGEST, "image_digest": OTHER_DIGEST}
BETTER_RETURNS = [0.004, -0.0002, 0.003, -0.0001, 0.002]  # beats CANDIDATE_RETURNS on every measure it moves


@unittest.skipUnless(BINARY, SKIP)
class ExecutionIdentityTests(unittest.TestCase):
    """Two runs on the line's first image, then a better one on a rebuilt image (finding 20261025-25):
    rows carry their identity, dominance stays within one, and the recommendation and the unreviewed
    trials follow the line's latest identity."""

    @classmethod
    def setUpClass(cls):
        cls.world = world = ReplayWorld("identity")
        cls.addClassCleanup(world.close)
        world.fingerprint = FINGERPRINT
        cls.selected = db.head_commit(world.conn)
        registration, cls.refs = registered_grid(world, ["first", "second"])
        cls.trials = {}
        for ref, returns in zip(cls.refs, (None, CANDIDATE_RETURNS), strict=True):
            world.scenario = {"returns": returns} if returns else {}
            cls.trials[ref] = entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV,
                                        registration=registration)["trial_id"]
            world.judge("interpretation", subjects=[{"role": "about", "trial_id": cls.trials[ref]}])
        cls.before = db.head_commit(world.conn)
        published = world.publish("third", parent=None)
        cls.third = published["candidate"]
        precheck_id = world.open_precheck(published["source"], runtime={**RUNTIME, **OTHER_IDENTITY})
        capture_fixture(world.conn, precheck_id, published["source"])
        review = precheck.record_review(world.profile, world.review_body(precheck_id), "reviewer-b")["review_id"]
        with registration_seams.use(resolve_runtime=lambda ref: dict(OTHER_IDENTITY)):
            registration = world.register(world.body([cls.third], {cls.third: review}))["registration_id"]
            world.scenario = {"returns": BETTER_RETURNS}
            cls.trials[cls.third] = entry.run(world.profile, world.market, MARKET_DAY, cls.third, None,
                                              RUNNER_ARGV, registration=registration)["trial_id"]
        world.scenario = {}
        world.judge("interpretation", subjects=[{"role": "about", "trial_id": cls.trials[cls.third]}])

    def test_a_rows_carry_their_identity_and_dominance_stays_within_one(self):
        table = status.research_status(self.world.profile)["comparison"]
        rows = {item["candidate"]: item for item in table["runs"]}
        by_trial = {item["trial_id"]: item for item in table["runs"]}
        first, second = (rows[ref]["execution_identity"] for ref in self.refs)
        third = rows[self.third]["execution_identity"]
        self.assertEqual(first, second)
        self.assertEqual((first["image_digest"], third["image_digest"]), (IDENTITY["image_digest"], OTHER_DIGEST))
        self.assertNotEqual(first["keys"], third["keys"])
        with db.read_as_of(self.world.profile) as conn:
            receipt = evidence.load_bundle(conn, f"trial-{self.trials[self.third]}-start")["files"][problems.COVERAGE]
        self.assertEqual(third["execution"], json.loads(receipt)["effective_config"]["account"]["execution"])
        better, worse = rows[self.third], rows[self.refs[1]]
        self.assertTrue(status._dominates(better["measures"], worse["measures"]),
                        "the rebuilt image's run would dominate the old one if they were compared")
        self.assertNotIn(better["trial_id"], worse["dominated_by"])
        for item in table["runs"]:
            for other in item["dominated_by"]:
                self.assertEqual(by_trial[other]["execution_identity"]["keys"],
                                 item["execution_identity"]["keys"])
        self.assertTrue(better["non_dominated"], "alone in its identity")
        self.assertEqual(table["execution_identity"], third, "the line's latest trial sets its identity")
        self.assertEqual(table["candidates"], [self.third])

    def test_b_the_table_lists_the_candidates_of_the_lines_identity_at_its_commit(self):
        for at, expected in ((self.before, sorted(self.refs)), (self.selected, [])):
            with self.subTest(at=at):
                self.assertEqual(status.research_status(self.world.profile, at=at)["comparison"]["candidates"], expected)

    def test_c_the_unreviewed_trials_are_those_of_the_lines_identity_and_the_count_keeps_every_one(self):
        empty = status.research_state(self.world.profile, at=self.selected)
        old = status.research_state(self.world.profile, at=self.before)
        new = status.research_state(self.world.profile)
        self.assertEqual((empty["execution_identity"], empty["unreviewed_trials"]), (None, []))
        self.assertEqual(old["unreviewed_trials"], [self.trials[ref] for ref in self.refs])
        self.assertEqual(new["unreviewed_trials"], [self.trials[self.third]])
        self.assertEqual(new["execution_identity"]["image_digest"], OTHER_DIGEST)
        self.assertEqual(new["trials_on_line"], 3, "the trial count still counts every identity")

    def test_c_research_runs_groups_by_identity_and_orders_by_one_measure(self):
        listed = status.research_runs(self.world.profile)
        rows = {item["trial_id"]: item for item in listed["runs"]}
        first, second, third = (self.trials[ref] for ref in [*self.refs, self.third])
        self.assertEqual((listed["runs_listed"], [item["trial_id"] for item in listed["runs"]]),
                         (3, sorted(rows)), "every run, by trial ID without --by")
        with mock.patch.object(measures, "SERIES_ROWS", 1), \
                mock.patch.object(sealed_runs, "load_runs", wraps=sealed_runs.load_runs) as read:
            chunked = status.research_runs(self.world.profile)
        self.assertEqual(chunked, listed, "reading one run's series at a time lists the same runs")
        self.assertEqual(sorted(len(call.args[1]) for call in read.call_args_list if call.kwargs.get("series", True)),
                         [1, 1, 1], "E4, #4560: a listing holds one batch's series at a time")
        self.assertEqual(rows[first]["group"], rows[second]["group"])
        self.assertNotEqual(rows[first]["group"], rows[third]["group"])
        self.assertEqual({group["image_digest"] for group in listed["groups"]}, {IDENTITY["image_digest"], OTHER_DIGEST})
        for item in listed["runs"]:
            headline = single.report(self.world.profile, item["trial_id"])["headline"]
            self.assertEqual({key: item["measures"][key] for key in headline},
                             {key: value["value"] for key, value in headline.items()}, "the report's own values")
        for by, descending in (("sharpe_365", True), ("mark_max_drawdown", False)):
            ordered = status.research_runs(self.world.profile, by=by)["runs"]
            values = [item["measures"][by] for item in ordered if item["measures"][by] is not None]
            self.assertEqual(values, sorted(values, reverse=descending), by)
            self.assertEqual(values, [item["measures"][by] for item in ordered][:len(values)], "nulls last")
        kept = status.research_runs(self.world.profile, by="sharpe_365", limit=1)
        self.assertEqual((kept["runs_listed"], len(kept["runs"]), [group["group"] for group in kept["groups"]]),
                         (3, 1, [kept["runs"][0]["group"]]), "groups and lines cover the runs kept")
        self.assertEqual(kept["lines"], [self.world.line["line"]])

    def test_d_a_recommendation_of_the_new_identity_need_not_name_the_old_one(self):
        self.world.judge("recommendation", subjects=[{"role": "recommended", "candidate": self.third}])
        self.assertEqual(status.research_state(self.world.profile)["unreviewed_trials"], [])


class RulesTests(unittest.TestCase):
    """A retune changes only numbers (research-round): rules_of reads every number literal, every number spelled as
    a call's string argument, and arithmetic over numbers only, as one placeholder and drops docstrings, the duty
    header included."""

    @staticmethod
    def code(header: str, body: str) -> bytes:
        return f'"""{header}"""\nclass S:\n    """Doc."""\n{body}'.encode()

    def test_only_numbers_and_docstrings_may_differ_between_sources_of_one_rule(self):
        base = self.code("G3 x: default | a | b", "    LIMIT = 5\n    SCALE = -0.5\n")
        same = {"another number": self.code("G3 x: default | a | b", "    LIMIT = 6\n    SCALE = -0.5\n"),
                "arithmetic over numbers": self.code("G3 x: default | a | b", "    LIMIT = 2 * 3\n    SCALE = 1 / 4\n"),
                "another header": self.code("G3 x: adopted | c | d", "    LIMIT = 5\n    SCALE = -0.5\n")}
        other = {"a string": self.code("", "    LIMIT = 5\n    SCALE = -0.5\n    SIDE = 'BUY'\n"),
                 "a flag": self.code("", "    LIMIT = True\n    SCALE = -0.5\n"),
                 "a name in the arithmetic": self.code("", "    LIMIT = 5\n    SCALE = -LIMIT\n"),
                 "a name times a number": self.code("", "    LIMIT = 5\n    SCALE = LIMIT * 0.5\n"),
                 "a new assignment": self.code("", "    LIMIT = 5\n    SCALE = -0.5\n    CAP = 1\n")}
        for label, data in same.items():
            with self.subTest(label=label):
                self.assertEqual(iteration.rules_of(data), iteration.rules_of(base))
        for label, data in other.items():
            with self.subTest(label=label):
                self.assertNotEqual(iteration.rules_of(data), iteration.rules_of(base))

    def test_a_number_spelled_as_a_call_argument_is_a_number(self):
        # #4554: sizing constants written as Decimal("...") change in a retune
        def rules(body: str) -> str:
            return iteration.rules_of(self.code("", "    WEIGHT = Decimal('0.07')\n" + body))

        base = rules("    TICK = Price.from_str(value='0.10')\n")
        retune = iteration.rules_of(self.code("", "    WEIGHT = Decimal('-6E-2')\n    TICK = Price.from_str(value='0.5')\n"))
        self.assertEqual(retune, base)
        other = {"a non-numeric argument": "    TICK = Price.from_str(value='NaN')\n",
                 "a string the argument names": "    TICK = Price.from_str(value='BTCUSDT-PERP.BINANCE')\n",
                 "another call": "    TICK = Quantity.from_str(value='0.10')\n",
                 "a new rule": "    TICK = Price.from_str(value='0.10')\n    SIDE = 'BUY'\n"}
        for label, body in other.items():
            with self.subTest(label=label):
                self.assertNotEqual(rules(body), base)
        self.assertNotEqual(iteration.rules_of(self.code("", "    KEY = '0.07'\n")),
                            iteration.rules_of(self.code("", "    KEY = '0.06'\n")),
                            "a number string outside a call is a string")

    def test_the_stances_are_the_header_lines_as_written(self):
        data = b'"""Fixture.\n\n' + b"".join(duty_line(duty, "rule" if duty == "G3" else None)
                                             for duty in sorted(strategies.DUTIES)) + b'"""\n'
        found = strategies.stances_of(data)
        self.assertEqual((len(found), found["G3"], found["A1"]), (len(strategies.DUTIES), "adopted", "default"))


def coded(limit: int, adopted: bool) -> bytes:
    """A strategy whose code differs from another only by LIMIT, its header by G3's stance."""
    header = b"".join(duty_line(duty, f"limit {limit}" if adopted and duty == "G3" else None)
                      for duty in sorted(strategies.DUTIES))
    return b'"""Fixture strategy.\n\n' + header + b'"""\n' + SOURCE + f"TAG = 'coded'\nLIMIT = {limit}\n".encode()


@unittest.skipUnless(BINARY, SKIP)
class SizingRetuneTests(unittest.TestCase):
    """rsi@1, then P (a rule), S (P's code plus a sizing line) and T (S's code plus another line), each with a passed
    research run on the same inputs: S trades P's cycles and T other ones, so S is a retune of P and T a core."""

    def test_a_code_change_that_trades_its_parents_cycles_is_a_retune(self):
        world = World("state-sizing")
        self.addCleanup(world.close)
        opened = [(1_800_000_000_000_000_000 + n * 3_600_000_000_000, n) for n in range(3)]

        def sealed(trial_id: int, path: list[tuple[int, int]]) -> None:
            def insert(conn, op):
                # a reading of no fills, so the next registration needs no control run (its cycles are this test's)
                conn.rows("INSERT INTO run (trial_id, failure_reasons, fingerprints, report, product_commit, op_id) "
                          "VALUES (%s, NULL, '{}', %s, %s, %s)",
                          (trial_id, json.dumps({"activity": {"real_fills": {"passed": False, "code": "NO_FILLS",
                                                                             "count": 0}}}), "f" * 40, op))
                for seq, (at, held) in enumerate(path):
                    conn.rows("INSERT INTO run_cycle (trial_id, seq, instrument_id, side, ts_opened_ns, ts_closed_ns, "
                              "realized_pnl, commissions, funding) VALUES (%s, %s, 'BTCUSDT-PERP.BINANCE', 'long', %s, "
                              "%s, 0, 0, 0)", (trial_id, seq, at, at + (held + 1) * 60_000_000_000))
                return {"trial_id": trial_id}
            db.write(world.conn, "ingest_fixture", {"trial_id": trial_id}, "run", insert)

        def registered(ref: str, data: bytes, duties: list[str], path: list[tuple[int, int]] | None) -> int:
            body = world.body([ref], {ref: world.prechecked(data)}, duties=duties,
                              **({} if duties else {"comparison": None}))
            registration = world.register(body)["registration_id"]
            trial = world.research_trial(registration, data)
            world.seal_run(trial, "invalid") if path is None else sealed(trial, path)
            world.judge("interpretation", subjects=[{"role": "about", "registration_id": registration}])
            return registration

        registered("rsi@1", source("root"), [], None)
        parent, ids = "rsi@1", []
        for code, path in ((b"", opened), (b"SIZE = LIMIT * 2\n", opened), (b"SIZE = LIMIT * 2 + TAG.count('c')\n",
                                                                           opened[:2])):
            data = coded(5 + len(ids), True) + code  # each derived registration changes G3's header line
            ref = strategies.publish_candidate(world.profile, data, "rsi", "Fixture", f"step {len(ids)}",
                                               parent=parent, difference=f"step {len(ids)}")["candidate"]
            ids.append((ref, registered(ref, data, ["G3"], path)))
            parent = ref
        self.assertNotEqual(iteration.rules_of(coded(5, True)), iteration.rules_of(coded(5, True) + b"SIZE = LIMIT * 2\n"))
        (core, _), (_, retune), _ = ids
        self.assertEqual(status.research_state(world.profile)["iteration"]["retunes"],
                         [{"core": core, "count": 1, "registrations": [retune]}])


@unittest.skipUnless(BINARY, SKIP)
class IterationTests(unittest.TestCase):
    """A line from rsi@1 to P (a rule: G3 adopted), R1 (LIMIT only) and R2 (LIMIT, G3 back to default), each registered
    after its parent's one run was invalid: R1 and R2 are two retunes of the core P."""

    registrations: list[int]

    @classmethod
    def setUpClass(cls):
        cls.world = world = World("state-iteration")
        cls.addClassCleanup(world.close)
        cls.registrations = []

        def registered(ref: str, data: bytes, duties: list[str]) -> None:
            body = world.body([ref], {ref: world.prechecked(data)}, duties=duties,
                              **({} if duties else {"comparison": None}))
            registration = world.register(body)["registration_id"]
            world.seal_run(world.research_trial(registration, data), "invalid")
            world.judge("interpretation", subjects=[{"role": "about", "registration_id": registration}])
            cls.registrations.append(registration)

        registered("rsi@1", source("root"), [])
        cls.refs = ["rsi@1"]
        for limit, adopted in ((5, True), (6, True), (7, False)):
            data = coded(limit, adopted)
            ref = strategies.publish_candidate(world.profile, data, "rsi", "Fixture", f"limit {limit}",
                                               parent=cls.refs[-1], difference=f"limit {limit}")["candidate"]
            registered(ref, data, ["G3"])
            cls.refs.append(ref)

    def test_the_state_counts_the_retunes_of_each_core_and_the_duties_left_alone(self):
        root, core, first, second = self.refs
        retunes = [{"core": core, "count": 2, "registrations": self.registrations[2:]}]
        found = status.research_state(self.world.profile)["iteration"]
        self.assertEqual((found["recommended"], found["retunes"]), (None, retunes),
                         "a retune below a retune keeps the core; counted before any recommendation")
        self.world.judge("recommendation", subjects=[{"role": "recommended", "candidate": root}])
        self.assertEqual(status.research_state(self.world.profile)["iteration"]["retunes"], retunes,
                         "a recommendation of another core leaves the count of this one")
        self.world.judge("recommendation", subjects=[{"role": "recommended", "candidate": first}])
        found = status.research_state(self.world.profile)["iteration"]
        self.assertEqual((found["recommended"], found["retunes"]), (first, retunes))
        self.assertEqual(found["untouched_duties"], sorted(strategies.DUTIES - {"G3"}))
        self.assertEqual(found["recommended_default_duties"], sorted(strategies.DUTIES - {"G3"}))
        self.assertEqual(found["recent_changed_duties"],
                         [{"registration_id": registration, "changed_duties": duties} for registration, duties
                          in zip(self.registrations, ([], ["G3"], ["G3"], ["G3"]), strict=True)])
        self.assertEqual(found["adopted_duties"], {"added": 1, "removed": 1})
        self.assertIsNone(found["gap"]["runs_without_narrowing"], "no passed run of the recommended candidate")
