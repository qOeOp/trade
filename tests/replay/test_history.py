"""The closing history test (replay.history, ledger.lines history_*, report.history): segments, the runner,
the line-close requirement and the reading."""

from __future__ import annotations

import contextlib
import fcntl
import io
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
import math
import os
import tempfile
import random
import re
import signal
import statistics
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cli import research_commands
from deploy import generation
from ledger import admin, execution, lines, strategies
from market import lifecycle as market_lifecycle
from market.tracks import TICKS
from registration import precheck, seams as registration_seams
from engine.run import SESSION_EVENTS
from replay import entry, history, room, seams as replay_seams
from report import graph, history as report_history, measures, single, status, testing
from runtime import container
from runtime.container import STAGE_MEMORY_BYTES
from tests.ledger.dolt import BINARY, MARKET_DAY, MARKET_DAYS, SKIP, close_line, product_bundle
from tests.registration.test_register import second_line
from tests.ledger.dolt import market as line_market, pinned, source
from tests.registration.world import ACCOUNT, RUNNER_ARGV, RUNNER_WINDOW, capture, config, months_rows
from tests.replay import world as replay_world
from tests.replay.test_stage_command import IDENTITY
from tests.replay.world import Market, ReplayWorld, registered_grid
from shared import clock, locks, pools
from shared.errors import Refusal
from shared.version import product_version
from tests.runtime.test_pairing import in_image
from tests.helpers import http_service, refused, tempdir


def rerun_differs():
    """Patch letting an invalid segment's rerun run (#4552 skips one that cannot change): the stand-in runtime has one
    image and the fixtures one export, so a failure the scenario makes and lifts stands in for one a new image or
    export would change."""
    return patch.object(history, "_unchanged", lambda *args: None)


def run_history(*args, memory, **kwargs):
    """replay.history.run_history on an engine whose reading is `memory` (replay.room.engine_memory)."""
    with replay_seams.use(memory=memory):
        return history.run_history(*args, **kwargs)


def look(reservations, need: int, memory):
    """One look of a replay of `need` bytes that does not wait: its reservation, or None."""
    reservations.memory = memory
    handle, ticket = reservations.take(reservations.fits(need))
    if ticket is not None:
        reservations.release(ticket)
    return handle


YEARS_MONTHS = [f"{year}-{month:02d}" for year in range(2023, 2027) for month in range(1, 13)][11:43]  # 2023-12 to 2026-07


class YearsMarket(Market):
    """The fake market from December 2023 to July 2026: before the fixtures' January 2026 development period lie the
    whole years 2024 and 2025, after it a six-month holdout."""

    def days(self, market_day):
        return date(2023, 12, 1), date(2026, 7, 31)


@contextlib.contextmanager
def passing_gates(development=0.9):
    """Every research run with the `development` deflated Sharpe and every countable holdout passing its gate: the
    fixture's one participant leaves both undefined (DiscountTests read the formula), and these tests read the segments,
    controls and missing readings around them."""
    real = report_history._discount

    def discount(holdouts, returns, prior):
        _, found = real(holdouts, returns, prior)
        return {sha: (None, None) if trial is None else (0.9, 0.8) for sha, trial in holdouts.items()}, found
    with (patch.object(report_history, "_discount", discount),
          patch.object(testing, "deflated_range", lambda *args: {"effective_trials": development})):
        yield


class SegmentTests(unittest.TestCase):
    def test_segments_are_the_veto_years_the_period_the_holdout_and_the_forward_part(self):
        found = lines.history_segments(date(2021, 10, 1), date(2024, 10, 1), date(2019, 9, 1), date(2026, 11, 11))
        self.assertEqual([(item["kind"], item["label"], item["start"], item["end"]) for item in found], [
            ("veto", "2018-10", date(2019, 9, 1), date(2019, 10, 1)),
            ("veto", "2019-10", date(2019, 10, 1), date(2020, 10, 1)),
            ("veto", "2020-10", date(2020, 10, 1), date(2021, 10, 1)),
            ("control", "development", date(2021, 10, 1), date(2024, 10, 1)),
            ("holdout", "holdout", date(2024, 10, 1), date(2026, 10, 1)),
            ("forward", "forward", date(2026, 10, 1), date(2026, 11, 11))])

    def test_the_veto_reserve_before_a_three_year_period_is_a_whole_year(self):
        """0.5.0 release run, 2026-11-22: a market from 2020-01 and the period 2021-10 to 2024-10. Cut by the calendar,
        the veto years were 2020 (trading from February after the warm-up) and 2021 to September, neither whole, so
        the veto years never decided and the holdout alone did."""
        found = lines.history_segments(date(2021, 10, 1), date(2024, 10, 1), date(2020, 1, 1), date(2026, 10, 31))
        self.assertEqual([(item["label"], item["start"], item["end"]) for item in found if item["kind"] == "veto"],
                         [("2019-10", date(2020, 1, 1), date(2020, 10, 1)), ("2020-10", date(2020, 10, 1), date(2021, 10, 1))])

    def test_a_veto_year_cut_only_by_the_warm_up_is_whole(self):
        """#3760, #3823: the market's first day on the reserved year's start, so any warm-up moved the trade start; read
        as a part year, the year was left out and require_unfalsified passed a candidate that lost it."""
        def year(input_start, trade_start):
            return report_history._whole_year({"input_start": datetime.fromisoformat(input_start),
                                               "trade_start": datetime.fromisoformat(trade_start),
                                               "trade_end": datetime(2022, 1, 1)})
        self.assertTrue(year("2021-01-01", "2021-01-01"))
        self.assertTrue(year("2021-01-01", "2021-01-02"), "one warm-up day after the market's first day")
        self.assertTrue(year("2021-01-01", "2021-07-01"), "a half-year warm-up")
        self.assertFalse(year("2021-03-01", "2021-03-02"), "the market's first day cut the year")
        self.assertTrue(year("2021-01-01", "2021-10-15"), "#3823: under SHORT_DAYS left, judged on nothing")

    def test_a_period_at_the_market_start_and_end_has_only_the_control(self):
        found = lines.history_segments(date(2026, 1, 1), date(2026, 4, 1), date(2026, 1, 1), date(2026, 4, 1))
        self.assertEqual([item["kind"] for item in found], ["control"])

    def test_a_holdout_the_market_does_not_reach_yet_is_cut_at_its_last_day(self):
        found = lines.history_segments(date(2026, 1, 1), date(2026, 2, 1), date(2026, 1, 1), date(2026, 4, 1))
        self.assertEqual([(item["kind"], item["start"], item["end"]) for item in found], [
            ("control", date(2026, 1, 1), date(2026, 2, 1)), ("holdout", date(2026, 2, 1), date(2026, 4, 1))])


class WindowTests(unittest.TestCase):
    """The window each segment replays (ledger.lines.trade_window) on inputs covered from 2023-10-01 (#6020)."""

    COVERED = datetime(2023, 10, 1)

    def window(self, kind, start, end, warmup):
        found = lines.trade_window({"kind": kind, "start": start, "end": end}, self.COVERED + warmup, warmup)
        return None if found is None else (found["input_start"], found["trade_start"], found["trade_end"])

    def test_the_control_trades_the_period_whatever_the_coverage_and_the_warm_up(self):
        for start in (date(2023, 10, 1), date(2025, 1, 1)):
            for warmup in (timedelta(0), timedelta(minutes=1), timedelta(days=21), timedelta(days=200, minutes=1)):
                with self.subTest(start=start, warmup=warmup):
                    midnight = datetime.combine(start, datetime.min.time())
                    self.assertEqual(self.window("control", start, date(2026, 1, 1), warmup),
                                     (midnight - warmup, midnight, datetime(2026, 1, 1)))

    def test_another_segment_cut_by_the_warm_up_trades_from_a_whole_day(self):
        """A day traded in part has no daily return, so its profit broke the compounding of the others'. The input
        still starts at the coverage start, which says whether a veto year is whole."""
        year = ("veto", date(2023, 10, 1), date(2024, 10, 1))
        end = datetime(2024, 10, 1)
        self.assertEqual(self.window(*year, timedelta(0)), (self.COVERED, self.COVERED, end))
        self.assertEqual(self.window(*year, timedelta(minutes=1)), (self.COVERED, datetime(2023, 10, 2), end))
        self.assertEqual(self.window(*year, timedelta(days=21)), (self.COVERED, datetime(2023, 10, 22), end))
        self.assertEqual(self.window(*year, timedelta(days=21, hours=5)), (self.COVERED, datetime(2023, 10, 23), end))
        self.assertEqual(self.window(*year, timedelta(days=365, minutes=1)),
                         (self.COVERED, datetime(2024, 9, 30, 0, 1), end), "under a day left: still a year to replay")
        self.assertIsNone(self.window(*year, timedelta(days=366)), "nothing left to trade")
        for kind in ("holdout", "forward"):
            self.assertEqual(self.window(kind, date(2024, 1, 1), date(2025, 1, 1), timedelta(days=100, minutes=1)),
                             (self.COVERED, datetime(2024, 1, 10), datetime(2025, 1, 1)))
            self.assertEqual(self.window(kind, date(2024, 1, 1), date(2025, 1, 1), timedelta(minutes=1)),
                             (datetime(2023, 12, 31, 23, 59), datetime(2024, 1, 1), datetime(2025, 1, 1)),
                             "well after the coverage start nothing moves")


class VerdictTests(unittest.TestCase):
    """The closing rule (sharpe-closing-rule-20261220.zh.md, owner 2026-12-20: 「选 0.5，批准设计」): the veto years and
    the holdout are judged apart, and a candidate passes when both do (3.7, user 2026-11-11, "否决和留出分开都要过"):
    every whole veto year of SHORT_DAYS or more returns at least 0, and the holdout's deflated Sharpe with its prior
    trials is at least 0.5; a test with no whole veto year is judged on the holdout alone. A verdict needs every
    reading it is defined on (20261114-12, user 2026-11-15): with one missing it is undecided, and so is a holdout whose
    deflated Sharpe cannot be computed."""

    PASSING = (0.8, 0.6)  # the holdout's deflated Sharpe at the participants, and with its prior trials
    HOLDOUT = {"kind": "holdout", "label": "holdout", "whole_year": False, "short": False, "untradable": False,
               "cut": False, "status": "passed",
               "measures": {"annual_return": 0.35, "mark_max_drawdown": 0.12, "worst_day_return": -0.04}}

    @staticmethod
    def cell(kind, annual, drawdown, whole=True, short=False, label="2020"):
        return {"kind": kind, "label": label, "whole_year": kind == "veto" and whole, "short": short,
                "untradable": False, "cut": False, "status": "passed", "measures": {"annual_return": annual, "mark_max_drawdown": drawdown,
                                                 "worst_day_return": -0.05}}

    @staticmethod
    def unread(label, status="invalid"):
        """A whole veto year whose run is invalid, or whose trial has no run (status None): no measures."""
        return {"kind": "veto", "label": label, "whole_year": True, "short": False, "untradable": False,
                "cut": False, "status": status}

    @classmethod
    def summary(cls, *cells, development=0.7, deflated=None, control=True, planned=None):
        """The summary of `cells`, the test planning the veto years among them unless `planned` says which."""
        planned = [cell["label"] for cell in cells if cell["kind"] == "veto"] if planned is None else planned
        planned = planned if isinstance(planned, dict) else dict.fromkeys(planned, False)
        return report_history._summary(list(cells), development, cls.PASSING if deflated is None else deflated, control, planned)

    @staticmethod
    def verdict(found):
        return found["passes"], found["judged_on"], found["missing"]

    def test_the_star_marks_only_the_segments_a_verdict_reads(self):
        """The History page's star (a cell's passes) is the verdict's own per-segment judgment: a whole veto year of
        its full length and the countable holdout; a part year, a short year and a cut holdout read in no verdict, so
        they take none."""
        whole, losing = self.cell("veto", 0.5, 0.1, label="2019"), self.cell("veto", -0.01, 0.02, label="2020")
        part = self.cell("veto", -0.5, 0.1, whole=False, label="2021-01")
        short = self.cell("veto", -0.5, 0.1, short=True, label="2022")
        cut = {**self.cell("holdout", 0.35, 0.12, label="holdout"), "cut": True}
        holdout = self.cell("holdout", 0.35, 0.12, label="holdout")
        cells = [whole, losing, part, short, cut, holdout]
        self.summary(*cells)
        self.assertEqual([cell.get("passes") for cell in cells], [True, False, None, None, None, True])
        self.summary(*cells, deflated=(0.6, 0.4))
        self.assertIs(holdout["passes"], False, "the holdout's star reads the deflated Sharpe with prior trials")

    def test_both_must_pass(self):
        years = [self.cell("veto", 0.0, 0.45, label="2019"), self.cell("veto", 0.5, 0.1),
                 self.cell("veto", 0.04, 0.38, label="2021")]
        passed = self.summary(*years, self.HOLDOUT)
        self.assertEqual((passed["veto"]["passes"], passed["holdout"]["passes"], *self.verdict(passed)),
                         (True, True, True, "development and veto and holdout", []),
                         "a flat year and any drawdown pass: drawdown is a reading only")
        self.assertEqual((passed["veto"]["losing_years"], passed["veto"]["worst_mark_max_drawdown"],
                          passed["veto"]["worst_day_return"], passed["holdout"]["worst_day_return"]), (0, 0.45, -0.05, -0.04))
        self.assertEqual(self.verdict(self.summary(*years, self.HOLDOUT, deflated=(0.9, 0.49))),
                         (False, "holdout", []), "the gate reads the deflated Sharpe with prior trials")
        self.assertEqual(self.verdict(self.summary(*years, self.HOLDOUT, deflated=(0.4, 0.5))),
                         (True, "development and veto and holdout", []), "0.5 itself passes")
        losing = self.summary(*years[:2], self.cell("veto", -0.001, 0.05, label="2021"), self.HOLDOUT)
        self.assertEqual((losing["passes"], losing["veto"]["losing_years"]), (False, 1),
                         "one losing whole year fails the veto, whatever the median")
        short = [self.summary(self.cell("veto", annual, dd, short=True), self.HOLDOUT)
                 for annual, dd in ((-0.5, 0.6), (None, None))]
        self.assertEqual([(found["passes"], found["veto"]["passes"], found["judged_on"]) for found in short],
                         [(True, True, "development and holdout")] * 2,
                         "#3823: a short whole year is shown and judged on nothing")
        self.assertEqual(self.verdict(self.summary({**self.unread("2020"), "short": True}, self.HOLDOUT)),
                         (None, None, ["veto 2020"]), "#4096: a short whole year without a passed run is missing")

    def test_a_year_that_lost_the_whole_account_is_a_losing_year(self):
        """#6444: its series is unusable past zero, so its annual return is null; that read as a missing year."""
        ruined, kept = self.cell("veto", None, 1.4, label="2021"), self.cell("veto", 0.5, 0.1)
        ruined["measures"]["worst_day_return"] = -1.0
        found = self.summary(kept, ruined, self.HOLDOUT)
        self.assertEqual((self.verdict(found), ruined["passes"]), ((False, "veto", []), False))
        self.assertEqual((found["veto"]["losing_years"], found["veto"]["worst_annual_return"],
                          found["veto"]["median_annual_return"]), (1, -1.0, -0.25))
        intraday = self.cell("veto", 0.067, 1.12, label="2021")  # below zero at a bar, above it again at the day's close
        self.assertEqual(self.verdict(self.summary(kept, intraday, self.HOLDOUT)), (False, "veto", []))
        ruined["measures"].update(worst_day_return=-0.99, mark_max_drawdown=0.99)  # no annual return for another reason
        self.assertEqual(self.verdict(self.summary(kept, ruined, self.HOLDOUT)), (None, None, ["veto 2021"]))

    def test_a_test_without_a_whole_veto_year_is_judged_on_the_holdout_alone(self):
        found = self.summary(self.cell("veto", -0.5, 0.6, whole=False), self.HOLDOUT)
        self.assertEqual((found["veto"]["whole_years"], found["veto"]["passes"], *self.verdict(found)),
                         (0, None, True, "development and holdout", []))

    def test_a_whole_veto_year_without_readings_leaves_the_verdict_undecided(self):
        """Before, such a year left the veto's denominator: the others, or the holdout alone, decided."""
        every = self.summary(self.unread("2020"), self.unread("2021", status=None), self.HOLDOUT)
        self.assertEqual((every["veto"]["whole_years"], every["veto"]["passes"], every["holdout"]["passes"]),
                         (2, None, True), "the years stay counted, and the holdout keeps its own verdict")
        self.assertEqual(self.verdict(every), (None, None, ["veto 2020", "veto 2021"]), "not the holdout alone")
        one = self.summary(self.cell("veto", 0.5, 0.1, label="2019"), self.unread("2020"),
                           self.cell("veto", 0.4, 0.1, label="2021"), self.HOLDOUT)
        self.assertEqual(self.verdict(one), (None, None, ["veto 2020"]))
        self.assertEqual((one["veto"]["whole_years"], one["veto"]["profitable_years"], one["veto"]["median_annual_return"],
                          one["veto"]["passes"]), (3, 2, 0.45, None),
                         "the readings are those of the years read; no verdict on a part of the years")
        unknown = self.summary(self.cell("veto", None, 0.1), self.cell("veto", 0.4, 0.1, label="2021"), self.HOLDOUT)
        self.assertEqual(self.verdict(unknown), (None, None, ["veto 2020"]), "a passed year without its annual return")

    def test_a_year_without_its_warm_up_is_no_reading_and_a_short_one_only_shown(self):
        """#5437: a year no contract held the declared WARMUP in is neither read nor missing, though planned."""
        untradable = {**self.unread("2020"), "untradable": True}
        found = self.summary(untradable, self.cell("veto", 0.0, 0.1, label="2021"),
                             self.cell("veto", -0.5, 0.6, short=True, label="2022"), self.HOLDOUT)
        veto = found["veto"]
        self.assertEqual((*self.verdict(found), veto["uncovered"]), (True, "development and veto and holdout", [], ["2020"]))
        self.assertEqual((veto["whole_years"], veto["profitable_years"], veto["worst_annual_return"],
                          veto["worst_mark_max_drawdown"]), (2, 0, 0.0, 0.6), "a flat year is no profit")

    def test_a_part_that_fails_decides_whatever_is_missing(self):
        """#3895 (owner 2026-11-29, "Approve both"): three-valued `and`. A losing year decides the veto whatever
        another year lacks, and a failing holdout decides the row whatever a veto year lacks."""
        failing = self.cell("holdout", -0.068, 0.237)
        self.assertEqual(self.verdict(self.summary(self.unread("2021-01"), failing, deflated=(0.2, 0.1))),
                         (False, "holdout", ["veto 2021-01"]))
        self.assertEqual(self.verdict(self.summary(self.cell("veto", -0.3, 0.1, label="2021-01"), failing,
                                                   deflated=(0.2, 0.1))), (False, "veto and holdout", []))
        self.assertEqual(self.verdict(self.summary(self.unread("2021-01"), failing, deflated=(0.2, 0.1), control=False)),
                         (None, None, ["veto 2021-01", "control"]), "a control yet to run may void the row")
        losing = self.cell("veto", -0.4, 0.5)
        self.assertEqual(self.verdict(self.summary(losing, self.unread("2021"), self.HOLDOUT)),
                         (False, "veto", ["veto 2021"]), "a losing year fails the veto whatever another year lacks")
        self.assertEqual(self.verdict(self.summary(losing, {**self.HOLDOUT, "status": "invalid"})),
                         (False, "veto", ["holdout"]))
        self.assertEqual(self.verdict(self.summary(losing, self.HOLDOUT, deflated=(None, None))),
                         (False, "veto", ["holdout deflated Sharpe"]))

    def test_a_part_veto_year_without_a_passed_run_blocks_only_a_passing_verdict(self):
        """20261120-01: the first veto year starts after the market's first day plus warm-up; its run sealed invalid
        (UNPROTECTED_POSITION) was neither read nor missing, so the holdout alone decided. #4072 (user 2026-12-01):
        a part year is read in no summary, so a whole year that fails decides False whatever it holds."""
        part = {**self.unread("2020"), "whole_year": False}
        alone = self.summary(part, self.HOLDOUT)
        self.assertEqual((alone["veto"]["whole_years"], *self.verdict(alone)), (0, None, None, ["veto 2020"]))
        years = self.summary(part, self.cell("veto", 0.5, 0.1, label="2021"), self.HOLDOUT)
        self.assertEqual(self.verdict(years), (None, None, ["veto 2020"]))
        losing = self.summary(part, self.cell("veto", -0.05, 0.1, label="2021"), self.HOLDOUT)
        self.assertEqual((losing["veto"]["passes"], losing["veto"]["losing_years"], *self.verdict(losing)),
                         (False, 1, False, "veto", ["veto 2020"]), "the whole year read loses money")
        rerun = self.summary(self.cell("veto", -0.5, 0.6, whole=False), self.HOLDOUT)
        self.assertEqual(self.verdict(rerun), (True, "development and holdout", []), "a passed part year is read in no summary")

    def test_a_whole_year_only_a_part_year_run_covers_is_missing(self):
        """#6351: the market's data grew back after the year ran in part, so the test plans the whole year. If this
        fails, Live takes a candidate one of whose veto years nothing judged."""
        part, good = self.cell("veto", -0.5, 0.6, whole=False), self.cell("veto", 0.5, 0.1, label="2021")
        short = self.cell("veto", -0.5, 0.6, short=True)  # whole by its input, but its warm-up left under SHORT_DAYS
        for cell in (part, short, {**part, "untradable": True, "status": "invalid"}):
            planned = {"2020": True, "2021": False}
            self.assertEqual(self.verdict(self.summary(cell, good, self.HOLDOUT, planned=planned)),
                             (None, None, ["veto 2020"]))
            self.assertEqual(self.verdict(self.summary(cell, self.HOLDOUT, planned={"2020": True})),
                             (None, None, ["veto 2020"]), "nor the holdout alone")
            losing = {**good, "measures": {**good["measures"], "annual_return": -0.01}}
            self.assertEqual(self.verdict(self.summary(cell, losing, self.HOLDOUT, planned=planned)),
                             (False, "veto", ["veto 2020"]), "a year that fails still decides")
            self.assertEqual(self.verdict(self.summary(cell, good, self.HOLDOUT, planned={"2020": False, "2021": False})),
                             (True, "development and veto and holdout", []), "a year planned in part, or closed on its part run")

    def test_a_segment_reads_its_latest_trial_with_a_run(self):
        """An invalid run's rerun supersedes it, and a trial left without a run (the host died) hides no run: a verdict
        reads one run of each segment."""
        def latest(*statuses, kind="veto"):
            row, = report_history._latest([{"trial_id": at, "status": status, "image_ref": "i", "trade_end": datetime(2021, 1, 1)}
                                           for at, status in enumerate(statuses)], lambda _: kind)
            return row["trial_id"], row["superseded"]
        for kind in ("veto", "holdout"):
            self.assertEqual([latest(None, "passed", kind=kind), latest("invalid", "passed", None, kind=kind),
                              latest("invalid", None, kind=kind), latest(None, None, kind=kind)],
                             [(1, [0]), (1, [0, 2]), (0, [1]), (1, [0])])

    def test_a_planned_veto_year_not_replayed_yet_leaves_the_verdict_undecided(self):
        """Gemini audit 2026-11-22: `line history --limit` or a failure leaves planned segments without a history
        trial, and the years present alone decided: the holdout alone with none, the one year replayed of three."""
        planned = ["2019", "2020", "2021"]
        none = self.summary(self.HOLDOUT, planned=planned)
        self.assertEqual((none["veto"]["whole_years"], none["holdout"]["passes"], *self.verdict(none)),
                         (0, True, None, None, ["veto 2019", "veto 2020", "veto 2021"]), "not the holdout alone")
        one = self.summary(self.cell("veto", 0.5, 0.1), self.HOLDOUT, planned=planned)
        self.assertEqual((one["veto"]["whole_years"], *self.verdict(one)), (1, None, None, ["veto 2019", "veto 2021"]))
        self.assertEqual(self.verdict(self.summary(self.HOLDOUT, planned=[])), (True, "development and holdout", []),
                         "a test that plans no veto year is judged on the holdout alone")

    def test_segments_not_run_since_the_holdout_failed_are_neither_missing_nor_read(self):
        def found(*cells, skipped, deflated=(0.4, 0.3), control=False):
            return report_history._summary([*cells, dict(self.HOLDOUT)], 0.7, deflated, control, {"2020": False, "2021": False}, (), skipped)
        alone = found(skipped=["2020", "2021", "development", "forward"])
        self.assertEqual((alone["veto"]["passes"], *self.verdict(alone)), (None, False, "holdout", []))
        passed = found(self.cell("veto", 0.2, 0.1), skipped=["2021", "development"])
        self.assertEqual((passed["veto"]["passes"], *self.verdict(passed)), (None, False, "holdout", []),
                         "one passing year read does not pass the veto years not run")
        lost = found(self.cell("veto", -0.2, 0.1), skipped=["2021", "development"])
        self.assertEqual((lost["veto"]["passes"], *self.verdict(lost)), (False, False, "veto and holdout", []))
        whole = found(self.cell("veto", 0.2, 0.1), self.cell("veto", 0.2, 0.1, label="2021"), skipped=["forward"], control=True)
        self.assertEqual(self.verdict(whole), (False, "holdout", []), "no verdict reads a forward segment")

    def test_a_failed_development_gate_fails_the_candidate(self):
        """#6378 (owner 2026-12-25: 「3是漏洞」): the closing verdict left the development gate out, so Live took
        pa_intraday_session_momentum@10, whose development deflated Sharpe was 0.07."""
        year = self.cell("veto", 0.5, 0.1)
        found = self.summary(year, self.HOLDOUT, development=0.49)
        self.assertEqual((found["veto"]["passes"], found["holdout"]["passes"], *self.verdict(found)),
                         (True, True, False, "development", []))
        self.assertEqual(self.verdict(self.summary(year, self.HOLDOUT, development=None)),
                         (None, None, ["development deflated Sharpe"]), "one that cannot be computed decides nothing")
        self.assertEqual(self.verdict(self.summary(year, self.HOLDOUT, development=0.49, control=False)),
                         (None, None, ["control"]), "a control yet to run may void the row")

    def test_without_a_control_run_nothing_is_decided(self):
        found = self.summary(self.cell("veto", 0.5, 0.1), self.HOLDOUT, control=False)
        self.assertEqual((found["veto"]["passes"], found["holdout"]["passes"], *self.verdict(found)),
                         (True, True, None, None, ["control"]))

    def test_without_a_countable_holdout_or_its_deflated_sharpe_nothing_is_decided(self):
        short = self.summary(self.cell("veto", 0.5, 0.1), self.cell("holdout", 0.35, 0.12, short=True))
        self.assertEqual(self.verdict(short), (None, None, ["holdout"]), "a short holdout counts in nothing")
        invalid = self.summary(self.cell("veto", 0.5, 0.1), {**self.HOLDOUT, "status": "invalid"})
        self.assertEqual(self.verdict(invalid), (None, None, ["holdout"]))
        every = self.summary(self.unread("2020"), control=False)
        self.assertEqual(self.verdict(every), (None, None, ["veto 2020", "control", "holdout"]))
        for deflated in ((None, None), (0.9, None)):
            with self.subTest(deflated=deflated):
                found = self.summary(self.cell("veto", 0.5, 0.1), self.HOLDOUT, deflated=deflated)
                self.assertEqual((found["holdout"]["passes"], *self.verdict(found)),
                                 (None, None, None, ["holdout deflated Sharpe"]),
                                 "an undefined deflated Sharpe (one participant, prior trials unread) is undecided")


class ReadingTests(unittest.TestCase):
    def test_a_holdout_reads_year_by_year_from_its_daily_returns(self):
        start = datetime(2024, 10, 1)
        day = lambda n: report_history.clock.moment_ns(start + timedelta(days=n))
        # A year that doubles and falls 10% from its peak, then 30 days of a 1% daily loss.
        returns = [(day(0), 1.0), (day(1), -0.1), *((day(n), 0.0) for n in range(2, 365)),
                   *((day(365 + n), -0.01) for n in range(30))]
        first, second = report_history._years(returns, start)
        self.assertEqual((first["label"], first["days"], second["label"], second["days"]), ("2024-10", 365, "2025-10", 30))
        self.assertAlmostEqual(first["annual_return"], 0.8)
        self.assertAlmostEqual(first["close_drawdown"], 0.1)
        self.assertAlmostEqual(second["close_drawdown"], 1 - 0.99 ** 30)
        self.assertAlmostEqual(second["annual_return"], (0.99 ** 30) ** (365 / 30) - 1)
        self.assertEqual((first["short"], second["short"]), (False, True))
        self.assertEqual(report_history._years([], start), [])
        leap = datetime(2024, 2, 29)
        on = [(report_history.clock.moment_ns(leap + timedelta(days=n)), 0.0) for n in range(400)]
        self.assertEqual([(y["label"], y["days"]) for y in report_history._years(on, leap)], [("2024-02", 365), ("2025-02", 35)],
                         "a year from 29 February ends on 28 February")

    def test_an_invalid_run_names_each_cause_once_without_the_audit_exit(self):
        reasons = [{"code": "AUDIT_EXIT_NONZERO", "locator": "audit"},
                   {"code": "AUDIT_FINDINGS", "locator": "UNPROTECTED_POSITION: IPUSDT held"},
                   {"code": "AUDIT_FINDINGS", "locator": "UNPROTECTED_POSITION: ENAUSDT held"},
                   {"code": "AUDIT_FINDINGS", "locator": "FILL_ABOVE_BAR_VOLUME: order filled"},
                   {"code": "RUNNER_REFUSED", "locator": "replay:WARMUP_INSUFFICIENT"},
                   {"code": "NATIVE_EXIT_NONZERO", "locator": "native"},
                   {"code": "STAGE_MEMORY_LIMIT", "locator": "stage"}]
        self.assertEqual(report_history.causes(json.dumps(reasons)), ["UNPROTECTED_POSITION", "FILL_ABOVE_BAR_VOLUME",
                                                                       "WARMUP_INSUFFICIENT", "STAGE_MEMORY_LIMIT"])
        self.assertEqual(report_history.causes(None), [])
        self.assertEqual(report_history.causes([{"code": "AUDIT_FINDINGS", "locator": "audit/audit.json"}]), ["AUDIT_FINDINGS"])
        self.assertEqual(report_history.causes([{"code": "AUDIT_NOT_RUN", "locator": "audit"}]), ["AUDIT_NOT_RUN"],
                         "a follow-on failure alone is named")


class UnfalsifiedTests(unittest.TestCase):
    """20261120-05 (user 2026-11-21): Live takes only a candidate its line's closing history test decided and
    did not falsify; an undecided verdict is refused apart, naming what it lacks."""

    SOURCE = "a" * 64

    @staticmethod
    def line(name, *rows):
        return {"line": name, "rows": list(rows)}

    def row(self, *cells, control=True, reproduces=True, source=SOURCE, planned=None, deflated=None):
        summary = VerdictTests.summary(*cells, control=control, planned=planned, deflated=deflated) if reproduces else None
        return {"source_sha256": source, "candidate": "rsi@1", "run": 7, "summary": summary}

    def refused(self, *tested):
        caught = refused(report_history.verdict, self.SOURCE, list(tested))
        return caught.code, list(caught.missing)

    def test_a_decided_verdict_admits_and_a_falsified_one_refuses(self):
        passed = self.row(VerdictTests.HOLDOUT)
        failed = self.row(VerdictTests.HOLDOUT, deflated=(0.6, 0.3))
        self.assertEqual(report_history.verdict(self.SOURCE, [self.line("one", passed)]),
                         {"line": "one", "judged_on": "development and holdout"})
        self.assertEqual(self.refused(self.line("one", failed)), ("CANDIDATE_FALSIFIED", ["one"]))
        self.assertEqual(self.refused(self.line("one", passed), self.line("two", failed)),
                         ("CANDIDATE_FALSIFIED", ["two"]), "falsified on any line it was tested on")
        # The Live launch page shows the same decision before preparation.
        found = report_history.decision(self.SOURCE, [self.line("one", passed), self.line("two", failed)])
        self.assertEqual((found["state"], found["line"]), ("falsified", "two"))
        self.assertEqual(report_history.decision(self.SOURCE, [])["state"], "undecided")

    def test_an_undecided_verdict_is_refused_apart_and_names_what_it_lacks(self):
        self.assertEqual(self.refused(), ("HISTORY_UNDECIDED", ["line history"]), "no history trial of the source")
        self.assertEqual(self.refused(self.line("one", self.row(VerdictTests.HOLDOUT, control=False))),
                         ("HISTORY_UNDECIDED", ["one: control"]))
        self.assertEqual(self.refused(self.line("one", self.row(VerdictTests.HOLDOUT, reproduces=False))),
                         ("HISTORY_UNDECIDED", ["one: control"]), "a control unlike the research run voids the row")
        self.assertEqual(self.refused(self.line("one", self.row(VerdictTests.HOLDOUT, source="b" * 64))),
                         ("HISTORY_UNDECIDED", ["one: economic evidence"]), "a source the test no longer judges")
        self.assertEqual(self.refused(self.line("one", self.row(VerdictTests.unread("2020"), VerdictTests.HOLDOUT))),
                         ("HISTORY_UNDECIDED", ["one: veto 2020"]))
        self.assertEqual(self.refused(self.line("one", self.row(VerdictTests.HOLDOUT, planned=["2020", "2021"]))),
                         ("HISTORY_UNDECIDED", ["one: veto 2020", "one: veto 2021"]),
                         "a passed control and holdout with the planned veto years not replayed yet")


class DiscountTests(unittest.TestCase):
    """3.7: a candidate picked by these readings is picked among the participants, so each holdout's deflated Sharpe
    takes the participant count as its trials, through the one formula (measures.deflated_sharpe)."""

    def test_each_holdout_is_deflated_at_the_participant_count(self):
        rng = random.Random(4548)
        returns = {trial: [rng.gauss(mean, 0.01) for _ in range(100)] for trial, mean in ((1, 0.004), (2, 0.0), (3, -0.002))}
        holdouts = {"a": 1, "b": 2, "c": 3, "d": None}
        found, discount = report_history._discount(holdouts, returns, 6)
        daily = [measures.sharpe_365(returns[trial]) / math.sqrt(365) for trial in (1, 2, 3)]
        self.assertEqual(discount, {"trials": 4, "trials_with_prior": 10, "holdouts_with_returns": 3,
                                    "daily_sharpe_variance": statistics.variance(daily)})
        for sha, trial in zip("abc", (1, 2, 3), strict=True):
            plain, prior = found[sha]
            self.assertEqual(plain, measures.deflated_sharpe(returns[trial], 4, statistics.variance(daily)))
            self.assertEqual(prior, measures.deflated_sharpe(returns[trial], 10, statistics.variance(daily)),
                             "the trials that already looked at the holdout join the participants")
            self.assertLess(prior, plain)
        self.assertGreater(found["a"][0], found["c"][0])
        self.assertEqual(found["d"], (None, None), "a participant without a countable holdout")

    def test_a_single_holdout_has_no_deflated_sharpe(self):
        found, discount = report_history._discount({"a": None, "b": 2}, {2: [0.01, -0.01, 0.02] * 10}, None)
        self.assertEqual((discount["holdouts_with_returns"], discount["daily_sharpe_variance"]), (1, None))
        self.assertEqual(found, {"a": (None, None), "b": (None, None)}, "one holdout leaves no variance")
        self.assertIsNone(discount["trials_with_prior"], "no prior count read")

    def test_only_a_passed_whole_holdout_counts(self):
        for changed in ({}, {"kind": "veto"}, {"short": True}, {"cut": True}, {"status": "invalid"}, {"status": None}):
            self.assertIs(report_history._countable({**VerdictTests.HOLDOUT, **changed}), not changed, changed)


class ReservationTests(unittest.TestCase):
    def test_a_segment_reserves_its_measured_bound_twice_over_at_most_a_stage_limit(self):
        mib = 2**20
        with patch.multiple(container, BASE_BYTES=100 * mib, CONTRACT_BYTES=5 * mib, FILL_BYTES=mib // 4,
                            PERIOD_BYTES=2 * mib):
            self.assertEqual(room.reservation(10, 400), room.HEADROOM * (100 + 50 + 100) * mib)
            self.assertEqual(room.reservation(10, 400, 3), room.HEADROOM * (100 + 50 + 60 + 100) * mib,
                             "each contract's bars of each declared kline period")
            self.assertEqual(room.reservation(10**6, 0), STAGE_MEMORY_BYTES, "never above a stage's limit")
        # Measured 2026-12-23 and 2026-12-24 (contracts, fills, kline periods over a minute: the most anon + kernel of any
        # stage, GiB). Each fits in its reservation with room for a peak between samples, and the reservation is not more
        # than about HEADROOM times what it measures.
        measured = {(526, 230, 0): 3.83, (525, 2398, 0): 3.87, (116, 340, 0): 1.50, (116, 4325, 0): 1.53,
                    (638, 17323, 0): 4.74, (298, 1971, 0): 2.27, (37, 207, 0): 1.07, (37, 2098, 0): 1.07,
                    # a source that only subscribes; 604 (a whole year), 600 with one period and 3 with metrics
                    (600, 0, 0): 4.19, (300, 0, 0): 2.27, (604, 0, 1): 5.99, (300, 0, 1): 2.86, (150, 0, 1): 2.03,
                    (600, 0, 3): 8.18, (300, 0, 3): 4.23, (600, 0, 1): 5.81, (3, 0, 1): 1.11}
        for (contracts, fills, periods), held in measured.items():
            with self.subTest(contracts=contracts, fills=fills, periods=periods):
                reserved = room.reservation(contracts, fills, periods) / 2**30
                self.assertGreaterEqual(reserved, 1.8 * held, "room for a peak between samples")
                self.assertLessEqual(reserved, 2.5 * held, "the bound tracks what the replay holds")
                # A caller that does not know the periods: three over a week still fit; a stage killed is replayed at 16 GiB.
                self.assertGreater(room.reservation(contracts, fills) / 2**30, 1.05 * held)
        # A probe that opens and closes every contract every four hours: what a fill costs grows with the fills.
        self.assertGreaterEqual(room.reservation(116, 55_119) / 2**30, 1.8 * 1.95)
        self.assertEqual(room.reservation(116, 201_725), STAGE_MEMORY_BYTES)
        self.assertGreater(STAGE_MEMORY_BYTES / 2**30, 1.7 * 9.15, "202k fills: 9.15 GiB held, 12.5 with page cache")
        self.assertLessEqual(3 * room.reservation(194, 1462), 25161318400 - 2 * 2**30 - room.MARGIN,
                             "#4551: three one-year pool veto segments at once on the 24 GiB engine")
        # The identity probe of an export with metrics (memory.peak, MiB) is not replayed again when it is killed.
        for contracts, peak in ((3, 951), (600, 3077)):
            self.assertGreater(container.probe_memory(contracts) / mib, 1.3 * peak)
        # #6837: metrics and both index series over months are held beside a full window's bars. If this fails, such a
        # probe is killed and the replay refused, or a small export's registration waits for room it does not use.
        for (contracts, days, tables), held in {(1, 427, 3): 955, (3, 427, 3): 1469, (20, 427, 3): 1602, (20, 427, 1): 1070,
                                                (20, 61, 3): 1531, (100, 427, 3): 2104, (250, 61, 3): 2032}.items():
            with self.subTest(contracts=contracts, days=days, tables=tables):
                self.assertGreater(container.probe_memory(contracts, 0, days, tables) / mib, 1.3 * held)
        for contracts, days, tables in ((20, 7, 3), (2, 32, 3), (20, 427, 1), (20, 427, 0), (600, 365, 1)):
            self.assertEqual(container.probe_memory(contracts, 0, days, tables), container.probe_memory(contracts))

    def test_a_quote_or_trade_tick_replay_reserves_by_its_exports_busiest_day(self):
        """#6193: such a replay reserved the whole 16 GiB, unmeasured, so on the 16 GiB engine of a 32 GiB computer it
        ran alone. If this fails, it does again, or one with a busy day is admitted as a small one and the engine runs
        out of memory."""
        self.assertEqual(container.WINDOW_TICKS, SESSION_EVENTS, "the events BASE_BYTES includes are the engine's window")
        # Measured 2026-12-24 (contracts, fills, the busiest day's quotes and trade ticks: the most anon + kernel of any
        # stage, MiB), the last not used in the fit.
        measured = {(1, 672, 96_166): 371, (1, 672, 8_670_000): 2403, (1, 672, 18_210_000): 4749,
                    (3, 8928, 3_080_000): 1244, (10, 6720, 4_140_000): 1290, (3, 2014, 34_280_000): 8877}
        for (contracts, fills, ticks), held in measured.items():
            with self.subTest(contracts=contracts, ticks=ticks):
                self.assertGreaterEqual(container.stage_peak(contracts, fills, 0, ticks) / 2**20, held)
                self.assertGreaterEqual(room.reservation(contracts, fills, 0, ticks) / 2**20, 1.8 * held)
        # #6254: an identity probe holds its first day whole: 3.23 GiB, killed at 2
        self.assertGreater(container.probe_memory(3, 12_000_000) / 2**30, 1.8 * 3.23)
        week = {"start": clock.moment_ns(clock.utc("2026-10-05T00:00:00Z")),
                "end": clock.moment_ns(clock.utc("2026-10-12T00:00:00Z"))}
        inputs = {"symbols": ["BTCUSDT"], "root": "/x"}
        for track in TICKS:
            for ticks, need in ((3_000_000, room.reservation(1, 20_000, 0, 3_000_000)), (40_000_000, STAGE_MEMORY_BYTES)):
                with self.subTest(track=track, ticks=ticks), \
                        patch.object(entry.registration_runner, "busiest_day", return_value=ticks) as counted:
                    self.assertEqual(entry.reserved(inputs, week, (track,)), need)
                    counted.assert_called_once_with(inputs, (track,))
        self.assertLess(3 * room.reservation(1, 20_000, 0, 3_000_000), 13.5 * 2**30, "three at once on that computer")

    def test_docker_memory_is_its_total_what_other_containers_hold_and_what_replays_elsewhere_are_limited_to(self):
        """#6189, #6186, #6188: read from the engine's API in one-shot form, each look anew. If this fails, an
        admission waits seconds for `docker stats` and has docker-api log a refused /events, a running replay's own
        container counts against the room its reservation already holds, or a replay another place reserved (the
        MCP service's beside a checkout's) counts for the little it holds and not for its limit."""
        stats = {"a": {"memory_stats": {"usage": 3 * 2**30, "stats": {"inactive_file": 2**30}}},
                 "b": {"memory_stats": {"usage": 2**29, "stats": {"total_inactive_file": 2**20}}},
                 "stage": {"memory_stats": {"usage": 7 * 2**30, "limit": 16 * 2**30, "stats": {}}}, "ended": {"memory_stats": {}},
                 "theirs": {"memory_stats": {"usage": 2**30, "limit": 16 * 2**30, "stats": {}}},
                 "sized": {"memory_stats": {"usage": 3 * 2**30, "limit": 16 * 2**30, "stats": {}}},
                 "within": {"memory_stats": {"usage": 2**30, "limit": 16 * 2**30, "stats": {}}},
                 "theirsized": {"memory_stats": {"usage": 2**30, "limit": 16 * 2**30, "stats": {}}},
                 "theirsover": {"memory_stats": {"usage": 5 * 2**30, "limit": 16 * 2**30, "stats": {}}},
                 "unlabelled": {"memory_stats": {"usage": 2**28, "limit": 16 * 2**30, "stats": {}}},
                 "probe": {"memory_stats": {"usage": 2**29, "limit": 2**30, "stats": {}}},
                 "theirprobe": {"memory_stats": {"usage": 2**29, "limit": 2**30, "stats": {}}},
                 "compared": {"memory_stats": {"usage": 2**27, "limit": 3 * 2**30, "stats": {}}},
                 "kept": {"memory_stats": {"usage": 2**31, "limit": 3 * 2**30, "stats": {}}},
                 "begun": {"memory_stats": {"usage": 2**20, "limit": 3 * 2**30, "stats": {}}}}
        mine, elsewhere = "2" * 16, "1" * 16
        labels = {"a": None, "b": {"trade.paper.role": "runner"}, "stage": {container.ROOM: mine},
                  "ended": {}, "gone": {}, "theirs": {container.ROOM: elsewhere}, "unlabelled": {},
                  # #6179: replays that reserved 2 GiB of their 16 GiB limit, here and elsewhere
                  "sized": {container.ROOM: mine, container.RESERVED: str(2 * 2**30)},
                  "within": {container.ROOM: mine, container.RESERVED: str(2 * 2**30)},
                  "theirsized": {container.ROOM: elsewhere, container.RESERVED: str(2 * 2**30)},
                  "theirsover": {container.ROOM: elsewhere, container.RESERVED: str(2 * 2**30)},
                  # #6265: identity probes limited to 1 GiB inside replays that reserved 4 GiB, here and elsewhere
                  "probe": {container.ROOM: mine, container.RESERVED: str(4 * 2**30)},
                  "theirprobe": {container.ROOM: elsewhere, container.RESERVED: str(4 * 2**30)},
                  # #6271: a comparison's stage, which no place reserved, limited to 3 GiB and just started
                  "compared": {container.ROOM: container.UNRECORDED},
                  # a held replay's container, which says no room: what it holds and what a day's cut may add
                  "kept": {container.GROWS: str(2**28)},
                  "begun": {container.GROWS: str(2**28)}}  # one just started: half its limit
        asked, answers = [], {"/info": {"MemTotal": 67305488384}}

        def answer(method, path, body, headers):
            asked.append(path)
            found = re.fullmatch(r"/containers/(\w+)/stats\?stream=false&one-shot=true", path)
            told = (answers.get(path, [{"Id": key, "Labels": found} for key, found in labels.items()])
                    if found is None else stats.get(found.group(1)))
            return 404 if told is None else 200, told
        folder = tempdir(self.addCleanup, dir="/tmp")
        http_service(self.addCleanup, answer, folder / "d")
        with patch.dict(os.environ, {"DOCKER_HOST": f"unix://{folder / 'd'}"}):
            self.assertEqual(room.engine_memory(mine),
                             (67305488384, 2 * 2**30 + 2**29 - 2**20 + 2**28 + 2**30 + 2**31 + 2**28 + 3 * 2**29, (16 + 2 + 5 + 4 + 3) * 2**30, (16 + 2 + 2 + 4) * 2**30),
                             "without the inactive page cache, this place's stage, and containers that ended; a "
                             "replay's stage reserved elsewhere by its limit. #6179: a stage whose replay reserved "
                             "less than its limit counts here for the 1 GiB it holds over that, elsewhere for what "
                             "it reserved or holds, the more of the two. #6265: a probe elsewhere counts for its "
                             "replay's whole reservation, one here for nothing beside it. #6271: an unrecorded "
                             "replay's stage counts for its limit in every place, a held replay's "
                             "container for what it holds and may add at once, never under half its limit. #6352: this "
                             "place's rooms by its containers, for one whose reservation died")
            self.assertEqual(sorted(asked), sorted(["/info", "/containers/json", *(
                f"/containers/{key}/stats?stream=false&one-shot=true" for key in labels)]))
            answers["/info"] = {}
            self.assertEqual(room.engine_memory(mine), (0, 0, 0, 0), "an unreadable answer leaves no room beside those held")
        with patch.dict(os.environ, {"DOCKER_HOST": f"unix://{folder / 'none'}"}):
            self.assertEqual(room.engine_memory(mine), (0, 0, 0, 0))
        with patch.dict(os.environ, {"DOCKER_HOST": "ssh://host"}):
            self.assertEqual(room.engine_memory(mine), (0, 0, 0, 0))

    def test_room_is_judged_on_what_docker_holds_now(self):
        """#6186: the reading was kept from when no reservation was held. If this fails, memory an export held at
        the last idle moment keeps a replay that fits waiting while others run back to back, and one failed Docker
        read keeps every later replay waiting until the host is idle."""
        gib, folder = 2**30, Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"TRADE_LOCKS": str(folder)}))
        reservations = room.Reservations(SimpleNamespace(service_root=folder), replay_seams.current.memory)
        other, reads = [27 * gib], []

        def memory(place):
            reads.append(place)
            return (70 * gib, other[0], 0, 0) if other[0] >= 0 else (0, 0, 0, 0)
        held = [look(reservations, 16 * gib, memory), look(reservations, 16 * gib, memory)]
        self.assertEqual(reads, [room.label(SimpleNamespace(service_root=folder))] * 2, "read as this place")
        self.assertIsNone(look(reservations, 16 * gib, memory), "48 GiB of replays beside 27 GiB do not fit in 70")
        other[0] = 15 * gib
        held.append(look(reservations, 16 * gib, memory))
        self.assertIsNotNone(held[-1], "the other containers gave memory back while replays ran")
        for handle in held:
            reservations.release(handle)
        other[0] = -1  # Docker does not answer
        first = look(reservations, 16 * gib, memory)
        self.assertIsNone(look(reservations, 16 * gib, memory), "no room beside a held one while Docker is unread")
        other[0] = 15 * gib
        second = look(reservations, 16 * gib, memory)
        self.assertIsNotNone(second, "the failed read is not kept")
        reservations.release(first)
        reservations.release(second)

    def test_a_container_whose_reservation_died_still_holds_its_room(self):
        """#6352: a reservation ends with its process, and this place's containers were left to it: after a SIGKILL a
        container ran on counted at nothing, and a replay that does not fit beside it was admitted."""
        gib, folder = 2**30, Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"TRADE_LOCKS": str(folder)}))
        reservations = room.Reservations(SimpleNamespace(service_root=folder), replay_seams.current.memory)
        engine = lambda here: lambda _: (24 * gib + room.MARGIN, 0, 0, here)  # noqa: E731
        self.assertIsNone(look(reservations, 16 * gib, engine(12 * gib)), "beside an orphan of 12 GiB")
        held = look(reservations, 12 * gib, engine(12 * gib))
        self.assertIsNotNone(held, "one that fits beside it")
        second = look(reservations, 12 * gib, engine(12 * gib))
        self.assertIsNotNone(second, "a room is counted once, by its file or by its container")
        reservations.memory = lambda _: (64 * gib, 2 * gib, 3 * gib, 25 * gib)
        self.assertIn("(7 GiB needed; 64.0 GiB on the Docker engine; held now: an unnamed use x2 24.0 GiB, replays whose "
                      "process ended 1.0 GiB, replays started elsewhere on this Docker engine 3.0 GiB, other containers "
                      "2.0 GiB; waiting, with this one: 0)", reservations.says(7 * gib), "#6457: every holder is named")
        reservations.memory = lambda _: (0, 0, 0, 0)
        self.assertIn("Docker does not answer now; held now: an unnamed use x2", reservations.says(7 * gib))
        for handle in (held, second):
            reservations.release(handle)

    def test_replays_another_place_runs_on_the_engine_hold_their_limits_here(self):
        """#6188: reservations were counted per lock directory, each against the whole engine. If this fails, a
        checkout's replays and the MCP service's are admitted as if the other ran none, and their limits together
        pass the engine's memory."""
        gib = 2**30
        service, checkout = (Path(self.enterContext(tempfile.TemporaryDirectory())) for _ in range(2))
        one = lambda elsewhere: lambda _: (16 * gib + room.MARGIN, 0, elsewhere, 0)  # noqa: E731 - room for one replay
        with patch.dict(os.environ, {"TRADE_LOCKS": str(service)}):
            theirs = room.Reservations(SimpleNamespace(service_root=service), replay_seams.current.memory)
            running = look(theirs, 16 * gib, one(0))  # its stage runs: 16 GiB of limit on the engine, labelled theirs
        ours = room.Reservations(SimpleNamespace(service_root=checkout), replay_seams.current.memory)
        self.assertNotEqual(ours.label, theirs.label)
        self.assertIsNone(look(ours, 16 * gib, one(16 * gib)), "the service's running stage holds the room")
        mine = look(ours, 16 * gib, one(0))
        self.assertIsNotNone(mine, "admitted once the engine shows no replay elsewhere")
        self.assertIsNone(look(ours, gib, one(0)), "and this place's own reservation counts as before")
        ours.release(mine)
        theirs.release(running)

    def test_a_replay_reserves_by_its_size_and_keeps_its_stages_limit(self):
        """#6179 (owner decision 2026-12-24): every replay that is no history segment reserved the whole 16 GiB
        stage limit whatever it held. If this fails, a seven-day precheck of 50 contracts that holds under half a
        GiB keeps every other replay on a 16 GiB engine waiting again."""
        gib, bars = 2**30, ()
        week = {"start": clock.moment_ns(clock.utc("2026-10-25T00:00:00Z")),
                "end": clock.moment_ns(clock.utc("2026-11-01T00:00:00Z"))}
        symbols = [f"C{n}USDT" for n in range(50)]
        inputs = {"symbols": symbols}
        need = entry.reserved(inputs, week, bars)
        self.assertEqual(need, room.reservation(50, 20_000),
                         "as a history segment of its contracts in the month its window touches, 20,000 fills assumed")
        self.assertEqual(entry.reserved(inputs, week, bars, 1260), room.reservation(50, 1260),
                         "a reproduction: the fills its run sealed")
        self.assertEqual(entry.reserved(inputs, week, ("metrics",)),
                         need, "metrics take no room worth reserving")
        year = {"start": clock.moment_ns(clock.utc("2025-11-01T00:00:00Z")), "end": week["end"]}
        self.assertEqual(entry.reserved(inputs, year, bars), room.reservation(50, 200 * 600),
                         "a longer first replay: 200 fills a contract month, more than any measured (184)")
        # (change check) a probe of 116 contracts over a year made 201,725 fills and held 9.15 GiB: three such first
        # replays must not be admitted at once on a 16 GiB engine
        self.assertEqual(entry.reserved({"symbols": symbols + [f"D{n}USDT" for n in range(66)]}, year, bars), STAGE_MEMORY_BYTES)
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"TRADE_LOCKS": str(folder)}))
        reservations = room.Reservations(SimpleNamespace(service_root=folder), replay_seams.current.memory)
        floor = lambda _: (16 * gib, gib + gib // 2, 0, 0)  # noqa: E731 - the 32 GiB computer's engine: room for 13.5 GiB
        held = []
        while (handle := look(reservations, need, floor)) is not None:
            held.append(handle)
        self.assertEqual(len(held), (16 * gib - gib - gib // 2 - room.MARGIN) // need)
        self.assertGreaterEqual(len(held), 3, "several prechecks at once where the whole limit admitted one")
        over = lambda _: (16 * gib, gib + gib // 2 + need, 0, 0)  # noqa: E731 - one stage holds a reservation more than it took
        reservations.release(held.pop())
        self.assertIsNone(look(reservations, need, over), "what a stage holds over its reservation is room no replay gets")
        for handle in held:
            reservations.release(handle)
        place = room.label(SimpleNamespace(service_root=folder))
        command = container.container_command(IDENTITY, [(folder, "/reports", False)], "engine.audit", [], "replay-x",
                                              held=container.Held(place, need))
        self.assertIn(f"{container.RESERVED}={need}", command)
        self.assertEqual(command[command.index("--memory") + 1], container.STAGE_MEMORY, "the stage's limit is whole")
        for wrong in (0, -1, 1.5, True, "1g --privileged"):
            with self.assertRaisesRegex(ValueError, "reserved"):
                container.container_command(IDENTITY, [(folder, "/reports", False)], "engine.audit", [], "replay-x",
                                            held=container.Held(place, wrong))

    def test_a_reserved_replays_stage_carries_its_places_label(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        place = room.label(SimpleNamespace(service_root=folder))
        for memory, limit in ((None, STAGE_MEMORY_BYTES), (3 * 2**30, 3 * 2**30)):  # a history segment's own limit
            command = container.container_command(IDENTITY, [(folder, "/reports", False)], "engine.audit", [], "replay-x",
                                                  memory, container.Held(place, limit))
            self.assertIn(f"{container.ROOM}={place}", command)
            self.assertNotIn(container.RESERVED, " ".join(command), "its limit says the bytes")
        self.assertNotIn(container.ROOM, " ".join(container.container_command(
            IDENTITY, [(folder, "/reports", False)], "engine.audit", [], "replay-x")), "an unreserved replay has none")
        with self.assertRaisesRegex(ValueError, "room"):
            container.container_command(IDENTITY, [(folder, "/reports", False)], "engine.audit", [], "replay-x",
                                        held=container.Held("x --privileged", 1))


@unittest.skipUnless(BINARY, SKIP)
class HistoryRunTests(unittest.TestCase):
    def setUp(self):
        self.world = ReplayWorld("history")
        self.addCleanup(self.world.close)  # after the contexts below, which restore the world's seams
        # Room for three replays at once, so these tests run the segments concurrently.
        self.enterContext(replay_seams.use(memory=lambda _: (3 * STAGE_MEMORY_BYTES + room.MARGIN, 0, 0, 0)))
        self.enterContext(patch.object(room, "reservation", lambda *_: STAGE_MEMORY_BYTES))

    def test_a_line_closes_only_after_every_segment_has_a_history_run(self):
        world = self.world
        line = world.line["line"]
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))  # passed history runs
        registration, (ref,) = registered_grid(world, ["kept"])  # an open line takes a registration
        passed = entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV,
                           registration=registration)
        self.assertEqual(passed["status"], "passed")
        days = (date(2025, 11, 1), date(2026, 4, 1), MARKET_DAYS[2])  # the fake market: 2025-11 to 2026-03
        caught = refused(close_line, world.profile, line, b"summary", days)
        self.assertEqual(caught.code, "HISTORY_INCOMPLETE")
        self.assertEqual(len(caught.missing), 3, "2025 (from November), the control and the holdout")
        source = world.conn.one("SELECT source_sha256 FROM trial WHERE trial_id = %s", (passed["trial_id"],))
        unfalsified = report_history.require_unfalsified

        def undecided():
            caught = refused(unfalsified, world.conn, source["source_sha256"], world.market)
            self.assertEqual(caught.code, "HISTORY_UNDECIDED")
            return list(caught.missing)
        self.assertEqual(undecided(), ["line history"], "20261120-05: no history trial of it yet")

        first = history.run_history(world.profile, world.market, MARKET_DAY, line, limit=1)
        self.assertEqual((len(first["ran"]), first["left"], first["participants"]), (1, 2, 1))
        world.judge("interpretation", subjects=[{"role": "about", "trial_id": passed["trial_id"]}])
        late = world.publish("late", parent=None)
        reviews = {late["candidate"]: world.prechecked(late["source"])}
        closing = refused(world.register, world.body([late["candidate"]], reviews))
        self.assertEqual(closing.code, "LINE_ENDED", "the first history trial began the line's closing")
        rest = history.run_history(world.profile, world.market, MARKET_DAY, line)
        self.assertEqual((len(rest["ran"]), rest["left"]), (2, 0))
        self.assertEqual(history.run_history(world.profile, world.market, MARKET_DAY, line)["ran"], [],
                         "a rerun resumes: nothing is left")

        one_at_a_time = AssertionError("one run read at a time")
        with patch.object(execution, "read_capture", side_effect=one_at_a_time), \
                patch.object(measures, "run_facts", side_effect=one_at_a_time):
            read = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]
        self.assertEqual(read["participants"], 1)
        (row,) = read["rows"]
        self.assertEqual(row["run"], passed["trial_id"])
        self.assertRegex(row["candidate"], r"^[\w.-]+@\d+$", "the participant is named as the IDE names a version")
        self.assertTrue(row["control_reproduces"], "the control replays the research run bit for bit")
        cells = {cell["kind"]: cell for cell in row["cells"]}
        self.assertEqual(set(cells), {"veto", "control", "holdout"})
        self.assertEqual(cells["veto"]["trade_start"], "2025-11-02T00:00:00",
                         "the year starts one warm-up day after the market's first day")
        self.assertFalse(cells["veto"]["whole_year"])
        self.assertEqual((cells["holdout"]["trade_start"], cells["holdout"]["trade_end"]),
                         ("2026-02-01T00:00:00", "2026-04-01T00:00:00"), "the holdout, cut at the market's last day")
        self.assertEqual(row["summary"]["veto"]["whole_years"], 0)
        self.assertTrue(cells["holdout"]["short"], "two months of holdout in the fixture market")
        self.assertEqual((row["summary"]["passes"], row["summary"]["judged_on"], row["summary"]["missing"]),
                         (None, None, ["development deflated Sharpe", "holdout"]),
                         "no whole veto year and the part year passed, so it is read in no summary; "
                         "no countable holdout to judge by")
        with patch.object(report_history, "research_history", lambda *_: {"lines": [read]}), \
             patch.object(research_commands, "research_profile", lambda _: world.profile):
            shown, whole = (research_commands.research_history(SimpleNamespace(
                market=None, at=None, line=line, holdout=holdout))["lines"][0] for holdout in (False, True))
        self.assertEqual(whole, read)
        with patch.object(testing, "multiple_testing", side_effect=AssertionError("read, then dropped (#6974)")):
            unread = report_history.research_history(world.profile, lambda: world.market, line=line, gated=False)
        self.assertEqual(report_history.without_holdout(unread)["lines"], [shown])
        self.assertCountEqual([cell["kind"] for cell in shown["rows"][0]["cells"]], ["veto", "control"],
                              "another line of the quarter holds the rest out; the two replay side by side, "
                              "so either may be recorded first")
        self.assertEqual(shown["rows"][0]["summary"], {"development": None, "veto": row["summary"]["veto"], "holdout": None,
                                                       "passes": None, "judged_on": None, "missing": None})
        self.assertEqual((shown["discount"], shown["withheld"]), (None, ["holdout"]))
        self.assertEqual(undecided(), [f"{line}: {item}" for item in row["summary"]["missing"]],
                         "a candidate is refused while the verdict lacks a reading")

        # 20261120-04: a sealed history run reads as a research run does, on the Runs page and in `replay report`,
        # and still enters no research comparison or ranking (the research_runs assertions below).
        control = cells["control"]["trial_id"]
        report = single.report(world.profile, control)
        self.assertEqual((report["availability"]["economic_evidence_available"], report["availability"]["reasons"]),
                         (True, []))
        self.assertIsNotNone(report["headline"], "its readings are not masked")
        self.assertTrue(single.report(world.profile, control, tables=True)["tables"]["daily_returns"], "--tables reads it")
        drawn = graph.research_graph(world.profile, line, comparisons=False, counts=False, holdout=True)
        found = next(t for c in drawn["candidates"] for t in c["trials"] if t["trial_id"] == control)
        self.assertEqual((found["purpose"], found["eligible"]), ("history", True))
        self.assertIsNotNone(found["annual_return"])
        plain = graph.research_graph(world.profile, line, comparisons=False, counts=False)
        self.assertEqual({t["purpose"] for c in plain["candidates"] for t in c["trials"]},
                         {t["purpose"] for c in drawn["candidates"] for t in c["trials"]} - {"history"},
                         "an agent's graph shows no run that tells the holdout")
        self.assertEqual([gap for gap in plain["gaps"] if gap not in drawn["gaps"]], [plain["gaps"][-1]], "and says so")
        self.assertIn("withheld", plain["gaps"][-1])
        self.assertEqual([item["trial_id"] for item in status.research_runs(world.profile)["runs"]], [passed["trial_id"]],
                         "no history run among the line's research runs")

        backups = tempdir(self.addCleanup, prefix="backups-", dir="/tmp")
        profile = replace(world.profile, backup_root=backups / "export")
        with patch.object(report_history, "market_days", return_value=days):
            closed = research_commands.line_close(profile, line, b"summary", {})
        self.assertFalse(closed["replayed"])
        self.assertEqual([status.research_state(world.profile, line, full=full)["line"]["summary"] for full in (False, True)],
                         [None, "summary"], "a closing summary tells the holdout: read only when asked for")
        self.assertEqual(closed["backup"]["ledger_commit"], closed["ledger_commit"], "U2: closing syncs the backup")
        self.assertEqual(admin.backup_head(admin.backup_path(profile)), closed["ledger_commit"])
        self.assertEqual(refused(history.run_history, world.profile, world.market, MARKET_DAY, line).code, "LINE_ENDED")
        # L11: a closed line is read when named, never by default
        self.assertEqual((lines.list_lines(world.profile)["lines"], status.research_runs(world.profile)["runs"],
                          status.research_status(world.profile)["lines"]), ([], [], []))
        self.assertEqual([item["trial_id"] for item in status.research_runs(world.profile, line=line)["runs"]],
                         [passed["trial_id"]])
        self.assertEqual(status.research_status(world.profile, line=line)["research_attempts"], 1)

        with pinned(date(2026, 1, 1), date(2026, 2, 1)):
            started = lines.select_line(world.conn, MARKET_DAY, ref, slug="started-from-it", precheck=lines.clean_precheck,
                                        market=line_market(latest_complete_day=date(2026, 3, 31)))["line"]
        shown = {name: {t["purpose"] for c in graph.research_graph(world.profile, name, comparisons=False, counts=False, holdout=True)
                        ["candidates"] for t in c["trials"]} for name in (line, started)}
        self.assertEqual(("history" in shown[line], "history" in shown[started]), (True, False),
                         "the closing test stays on its own line's graph")

    def test_a_corrupt_captured_file_no_reading_uses_refuses_the_test(self):
        """The reading, and with it the Live gate (require_unfalsified), checks every captured byte of
        every run it reads: the research run, each segment, and a control that did not pass."""
        world = self.world
        line = world.line["line"]
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        registration, (ref,) = registered_grid(world, ["kept"])
        research = entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        source = world.conn.one("SELECT source_sha256 FROM trial WHERE trial_id = %s", (research["trial_id"],))

        def run(segments, **scenario):
            world.scenario = {"returns": [0.002, -0.001], **scenario}
            return [item["status"] for item in
                    history.run_history(world.profile, world.market, MARKET_DAY, line, limit=segments)["ran"]]

        def tamper(statement, params):
            conn = world.service.admin(world.profile)
            try:
                with conn.cursor() as cursor:
                    cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
                    cursor.execute(statement, params)
                    cursor.execute("CALL DOLT_COMMIT('-a', '-m', 'tamper: stored bytes')")
            finally:
                conn.close()

        def check():
            trials = world.conn.dicts("SELECT MAX(t.trial_id) AS trial_id FROM trial t JOIN run r ON r.trial_id = "
                                      "t.trial_id GROUP BY t.purpose, t.trade_start, t.trade_end ORDER BY trial_id")
            for trial in trials:  # the latest of each segment; a superseded run is not read
                stored = world.conn.one(
                    "SELECT c.sha256, c.content FROM evidence e JOIN evidence_content c ON c.sha256 = e.sha256 "
                    "WHERE e.bundle = %s AND e.path = 'reports/summary.json'", (f"trial-{trial['trial_id']}-capture",))
                with self.subTest(**trial):
                    tamper("DELETE FROM evidence_content WHERE sha256 = %s", (stored["sha256"],))
                    for read in (lambda: report_history.research_history(world.profile, lambda: world.market, line=line),
                                 lambda: report_history.require_unfalsified(world.conn, source["source_sha256"],
                                                                            world.market)):
                        self.assertEqual(refused(read).code, "LEDGER_CORRUPT")
                    tamper("INSERT INTO evidence_content (content) VALUES (%s)", (stored["content"],))
            report_history.research_history(world.profile, lambda: world.market, line=line)

        self.assertEqual([*run(2), *run(1, audit_passed=False, audit_exit=1)], ["passed", "passed", "invalid"])
        check()  # with an invalid control
        with rerun_differs():
            self.assertEqual(run(None), ["passed"])
        check()  # the rerun control passed

    def test_a_grid_point_registered_before_the_closing_runs_no_more(self):
        """The first history trial fixed the candidates, so a grid point still unrun takes no research run."""
        world = self.world
        line = world.line["line"]
        registration, (ref,) = registered_grid(world, ["kept"])
        pending, (later,) = registered_grid(world, ["unrun"])  # its own grid: no exposure to the history trial
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        history.run_history(world.profile, world.market, MARKET_DAY, line, limit=1)
        trials = world.conn.rows("SELECT COUNT(*) FROM trial")
        caught = refused(entry.run, world.profile, world.market, MARKET_DAY, later, None, RUNNER_ARGV,
                         registration=pending)
        self.assertEqual(caught.code, "LINE_ENDED")
        self.assertIn("a research run now would be a result the test leaves out", caught.message)
        self.assertEqual(world.conn.rows("SELECT COUNT(*) FROM trial"), trials, "no trial was written")

    def test_a_holdout_counts_the_earlier_searches_of_a_line_sharing_it(self):
        """20261112-17: lines opened in one quarter share a holdout, so one line's closing replays are earlier
        searches of the other's holdout; a line's own history trials are not."""
        world = self.world
        mine = world.line["line"]
        registration, (ref,) = registered_grid(world, ["mine"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        other = second_line(world, "rsi-twin")  # the same development period and holdout
        self.assertEqual((lines.read_line(world.conn, other)["dev_end"], lines.read_line(world.conn, mine)["dev_end"]),
                         ("2026-02-01", "2026-02-01"))
        theirs = world.publish("theirs", parent=None)
        body = world.body([theirs["candidate"]], {theirs["candidate"]: world.prechecked(theirs["source"])})
        entry.run(world.profile, world.market, MARKET_DAY, theirs["candidate"], None, RUNNER_ARGV,
                  registration=world.register(body, line=other)["registration_id"])

        def prior(line):
            return report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]["holdout_prior_trials"]

        history.run_history(world.profile, world.market, MARKET_DAY, mine)
        self.assertEqual((prior(mine)["trials"], prior(mine)["by_line"]), (0, []),
                         "the line's own holdout replay is not an earlier search of it")
        self.assertEqual(prior(mine)["instruments"], ["AAAUSDT", "BBBUSDT"], "those of its research trials")
        self.assertEqual(prior(other)["by_line"], [{"line": mine, "purpose": "history", "trials": 1}],
                         "the other line's holdout replay; its veto year and control end before the holdout")
        history.run_history(world.profile, world.market, MARKET_DAY, other)
        self.assertEqual(prior(mine)["by_line"], [{"line": other, "purpose": "history", "trials": 1}])
        self.assertEqual(prior(other)["trials"], 1, "unchanged by its own closing")
        by_line = report_history.research_history(world.profile, lambda: world.market)["lines"]
        self.assertEqual([item["holdout_prior_trials"]["trials"] for item in by_line], [1, 1])

    def test_an_earlier_ledger_s_looks_read_as_the_same_trials_in_this_one_would(self):
        """#6378: another line's trials in this ledger, and the same ones counted by an earlier version line's ledger and
        told to this one, give a line the same holdout reading."""
        world = self.world
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        self.enterContext(patch.object(report_history, "SHORT_DAYS", 30))  # the stand-in market's holdout has 59
        mine = world.line["line"]
        registration, refs = registered_grid(world, ["one", "two"])
        for ref in refs:
            entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        other = second_line(world, "rsi-twin")
        theirs = world.publish("theirs", parent=None)
        body = world.body([theirs["candidate"]], {theirs["candidate"]: world.prechecked(theirs["source"])})
        entry.run(world.profile, world.market, MARKET_DAY, theirs["candidate"], None, RUNNER_ARGV,
                  registration=world.register(body, line=other)["registration_id"])
        for returns, limit in (([0.002, -0.001], 1), ([0.003, -0.002], None)):  # two holdouts that differ
            world.scenario = {"returns": returns}
            history.run_history(world.profile, world.market, MARKET_DAY, mine, limit=limit)
        history.run_history(world.profile, world.market, MARKET_DAY, other)

        def read():
            return report_history.research_history(world.profile, lambda: world.market, line=mine)["lines"][0]

        together = read()
        self.assertEqual((together["holdout_prior_trials"]["trials"], together["holdout_prior_trials"]["earlier_lines"]), (1, []))
        self.assertGreater(together["discount"]["daily_sharpe_variance"], 0, "a deflated Sharpe the count moves")
        whole = testing.counted_trials
        elsewhere = {trial for (trial,) in world.conn.rows("SELECT trial_id FROM trial WHERE line_id = "
                                                           "(SELECT line_id FROM research_line WHERE name = %s)", (other,))}

        def kept(there):
            def counted(conn, *args, **kwargs):
                found = whole(conn, *args, **kwargs)
                return {**found, "counted": [trial for trial in found["counted"] if (trial["trial_id"] in elsewhere) == there]}
            return patch.object(testing, "counted_trials", counted)

        with kept(True), patch.object(testing.publish, "ledger_line", return_value="v0.4"):
            told = testing.looks(world.conn)
        for look in told:
            world.service.sql(world.profile, "INSERT INTO earlier_look (line, trade_start, trade_end, symbols, trials) "
                              "VALUES (%s, %s, %s, %s, %s)", (look["line"], look["trade_start"], look["trade_end"],
                                                              ",".join(look["symbols"]), look["trials"]))
        world.service.sql(world.profile, "CALL DOLT_COMMIT('-Am', 'told')")
        with kept(False):
            split = read()
        self.assertEqual(split["holdout_prior_trials"], {
            **together["holdout_prior_trials"], "by_line": [], "carried_looks": {"lines": [
                {"line": "v0.4", "trials": sum(look["trials"] for look in told)}],
                "note": generation.uncounted(generation.line(product_version()), ["v0.4"])}, "earlier_lines": [{"line": "v0.4", "trials": 1}]})
        self.assertEqual({**split, "holdout_prior_trials": None}, {**together, "holdout_prior_trials": None})

    def test_a_control_that_does_not_reproduce_the_run_voids_its_row(self):
        world = self.world
        line = world.line["line"]
        registration, (ref,) = registered_grid(world, ["drifting"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        world.fingerprint = {"fills": {"rows": 3, "sha256": "1" * 64, "by_utc_day": {}}}
        history.run_history(world.profile, world.market, MARKET_DAY, line)
        (row,) = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]["rows"]
        self.assertIs(row["control_reproduces"], False)
        self.assertIsNone(row["summary"])

    def test_a_row_without_a_verdict_is_named_with_its_reason_before_the_line_closes(self):
        """#6022: a line whose control did not reproduce its run closed for good and nothing had said so. The reading
        before `line close` names the row, what differs and that a closing is final. Segments still
        left do not hide it: the reading plans on the market's newest day, `line close` on the line's own."""
        world = self.world
        line = world.line["line"]
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        registration, (ref,) = registered_grid(world, ["drifting"])
        passed = entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        same = world.fingerprint

        def steps(holdout=True):
            found = report_history.research_history(world.profile, lambda: world.market, line=line)
            return (found if holdout else report_history.without_holdout(found))["lines"][0]["next_actions"]

        def control():
            return next(row["trial_id"] for row in reversed(lines.history_trials(world.conn, world.line["line_id"]))
                        if row["trade_start"] == datetime(2026, 1, 1))
        world.fingerprint = {**same, "fills": {"rows": 3, "sha256": "1" * 64, "by_utc_day": {}}}
        while not any(row["trade_start"] == datetime(2026, 1, 1) for row in lines.history_trials(
                world.conn, world.line["line_id"])):
            history.run_history(world.profile, world.market, MARKET_DAY, line, limit=1)
        self.assertEqual(len(steps()), 1, "also while segments are left")
        history.run_history(world.profile, world.market, MARKET_DAY, line)
        (step,) = steps()
        for said in (ref, f"control trial {control()}", f"run {passed['trial_id']}", "differ in fills)", "cannot be redone",
                     "the user", f"`line close --line {line}`"):
            self.assertIn(said, step)
        self.assertEqual(steps(holdout=False), [step], "the default reading, without the holdout, says it too")
        with patch.object(history, "running_trials", lambda ledger: set()):
            self.assertIn("next_actions", history.progress(world.profile, world.market, line)["next_actions"][0])

        read = lines.history_trials
        voided = control()
        with patch.object(lines, "history_trials", lambda *args: [
                {**row, "status": "invalid", "failure_reasons": [{"code": "AUDIT_FINDINGS", "locator": "UNPROTECTED_POSITION:1"}]}
                if row["trial_id"] == voided else row for row in read(*args)]):
            (step,) = steps()
        self.assertIn("invalid: UNPROTECTED_POSITION", step)
        self.assertIn(f"`line history --line {line}`", step, "an invalid control may be replayed once more")
        days = (date(2025, 11, 1), date(2026, 4, 1), MARKET_DAYS[2])
        self.assertEqual(close_line(world.profile, line, b"summary", days)["line"], line, "no refusal")
        self.assertEqual(steps(), [], "closed: nothing left to decide")

    def test_a_control_replays_the_run_s_own_window_when_the_period_starts_at_the_coverage_start(self):
        """#6020: the pool's first universe month is the period's first (the market's bars start earlier, so the run
        read its warm-up before it), and the control traded one warm-up later than the run it must reproduce. A test
        sealed so far on that later window replays its control once more; a line closed on it reads as it did."""
        world = self.world
        line = world.line["line"]
        world.market = Market({MARKET_DAY: months_rows(["2026-01", "2026-02", "2026-03"])})
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        registration, (ref,) = registered_grid(world, ["kept"])
        passed = entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)

        def shifted(segment, earliest, warmup, window=lines.trade_window):
            found = window(segment, earliest, warmup)
            return found if segment["kind"] != "control" else {
                **found, "input_start": earliest - warmup, "trade_start": earliest}

        def read():
            return report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]

        def control():
            return next(cell for cell in read()["rows"][0]["cells"] if cell["kind"] == "control")
        same, world.fingerprint = world.fingerprint, {
            **world.fingerprint, "fills": {"rows": 3, "sha256": "1" * 64, "by_utc_day": {}}}
        with patch.object(lines, "trade_window", shifted):
            history.run_history(world.profile, world.market, MARKET_DAY, line)
            before, whole = control(), read()
        world.fingerprint = same
        self.assertEqual(len(whole["next_actions"]), 1)
        self.assertEqual(read()["next_actions"], [], "a control left to replay again is no reason yet (#6022)")
        self.assertEqual(before["trade_start"], "2026-01-02T00:00:00")
        self.assertEqual(read()["progress"]["with_run"], whole["progress"]["with_run"] - 1, "the open line's control is left")
        with patch.object(lines, "read_line", lambda *args, real=lines.read_line: {**real(*args), "closed": True}):
            self.assertEqual(read(), {**whole, "closed": True, "next_actions": []})
        (ran,) = history.run_history(world.profile, world.market, MARKET_DAY, line)["ran"]
        self.assertEqual((ran["segment"], control()["superseded"]), ("development", [before["trial_id"]]))
        windows = world.conn.rows_in("SELECT input_start, trade_start, trade_end FROM trial WHERE trial_id IN ()",
                                     [passed["trial_id"], ran["history_trial_id"]])
        self.assertEqual(windows[0], windows[1])
        self.assertEqual(history.run_history(world.profile, world.market, MARKET_DAY, line)["ran"], [])

    def test_an_interrupted_control_is_missing_not_a_reproduction_failure(self):
        """#3761: a control trial without a run (an interrupted `line history`) read as a control that does not
        reproduce the research run, voiding the row's summary instead of naming the control missing."""
        world = self.world
        line = world.line["line"]
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        registration, (ref,) = registered_grid(world, ["kept"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)

        def interrupt(*args, **kwargs):
            raise KeyboardInterrupt

        with patch.object(lines, "history_segments", lambda *args, segments=lines.history_segments: [
                item for item in segments(*args) if item["kind"] == "control"]):
            with replay_seams.use(run=interrupt), self.assertRaises(KeyboardInterrupt):
                history.run_history(world.profile, world.market, MARKET_DAY, line)
        (control,) = lines.history_trials(world.conn, world.line["line_id"])
        self.assertIsNone(control["status"], "a control trial without a run")
        (row,) = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]["rows"]
        self.assertIsNone(row["control_reproduces"])
        self.assertIn("control", row["summary"]["missing"])
        self.assertIsNone(row["summary"]["passes"])
        history.run_history(world.profile, world.market, MARKET_DAY, line)
        (row,) = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]["rows"]
        self.assertIs(row["control_reproduces"], True, "resuming replays the control")
        self.assertNotIn("control", row["summary"]["missing"])

    def test_progress_reads_what_an_interrupted_test_left_and_a_rerun_resumes_it(self):
        """#5899: a closing test's progress for a session that did not start it, after its process ended."""
        world = self.world
        line = world.line["line"]
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        registration, (ref,) = registered_grid(world, ["kept"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        alone = lambda _: (STAGE_MEMORY_BYTES + room.MARGIN, 0, 0, 0)  # noqa: E731 - one segment at a time
        run_history(world.profile, world.market, MARKET_DAY, line, limit=1, memory=alone)

        def interrupt(*args, **kwargs):
            raise KeyboardInterrupt
        with replay_seams.use(run=interrupt), self.assertRaises(KeyboardInterrupt):
            run_history(world.profile, world.market, MARKET_DAY, line, memory=alone)
        (lost,) = [row["trial_id"] for row in lines.history_trials(world.conn, world.line["line_id"])
                   if row["status"] is None]

        def progress(running):
            with patch.object(history, "running_trials", lambda ledger: running):
                return history.progress(world.profile, world.market, line)
        found = progress(set())
        self.assertEqual({key: found[key] for key in ("total", "passed", "invalid", "running", "left", "interrupted",
                                                      "sealed_runs", "estimated_finish")},
                         {"total": 3, "passed": 1, "invalid": 0, "running": [], "left": 2, "interrupted": 1,
                          "sealed_runs": 1, "estimated_finish": None})
        self.assertEqual(found["work_left_seconds"], 2 * found["mean_segment_seconds"])
        self.assertIn(f"`line history --line {line}` resumes", found["next_actions"][0])
        with history._line_lock(world.profile, world.line["line_id"]):  # #6452: a test alive, waiting or exporting
            found = progress(set())
        self.assertEqual((found["running"], found["left"]), ([], 2))
        self.assertIn("The test is alive", found["next_actions"][0], "a second `line history` would be refused")
        self.assertIn("resumes", progress(set())["next_actions"][0], "the lock went with the test")
        found = progress({lost})
        self.assertEqual(([item["history_trial_id"] for item in found["running"]], found["left"],
                          found["interrupted"]), ([lost], 1, 0), "a trial whose container runs is running")
        self.assertIsNotNone(found["estimated_finish"])
        self.assertIn("again later", found["next_actions"][0])
        self.assertIsNone(progress(None)["running"], "Docker not answering is not nothing running")

        rest = history.run_history(world.profile, world.market, MARKET_DAY, line)
        self.assertEqual((len(rest["ran"]), rest["left"]), (2, 0), "nothing blocks the rerun, which resumes")
        found = progress(set())
        self.assertEqual((found["passed"], found["left"], found["interrupted"], found["sealed_runs"]), (3, 0, 0, 3))
        self.assertIn("`line close", found["next_actions"][0])

    def test_a_terminated_history_test_stops_its_stages_and_removes_its_exports(self):
        """#4791: SIGTERM (a host restart, `kill`) ended `line history` without stopping its stages or removing its
        shared exports; it now ends as SIGINT does, and the caller's handler is restored."""
        world = self.world
        line = world.line["line"]
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        registration, (ref,) = registered_grid(world, ["kept"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        escaped = []
        previous = signal.signal(signal.SIGTERM, lambda *_: escaped.append(True))  # SIG_DFL would end this process
        self.addCleanup(signal.signal, signal.SIGTERM, previous)
        stopping, stop = threading.Event(), replay_seams.Stop.ask
        removed, cleanup = [], history.registration_inputs.cleanup

        def stopped(stages):
            stop(stages)
            stopping.set()

        def terminate(command, stdout, stderr, timeout):
            os.kill(os.getpid(), signal.SIGTERM)  # handled on the main thread, which waits on the segments
            stopping.wait(10)
            return 0

        def removes(exported):
            removed.append(exported)
            cleanup(exported)
        with (patch.object(lines, "history_segments", lambda *args, segments=lines.history_segments: [
                item for item in segments(*args) if item["kind"] == "control"]),
              patch.object(replay_seams.Stop, "ask", stopped),
              patch.object(history.registration_inputs, "cleanup", removes),
              replay_seams.use(run=terminate), self.assertRaises(SystemExit) as caught):
            history.run_history(world.profile, world.market, MARKET_DAY, line)
        self.assertEqual((escaped, caught.exception.code, stopping.is_set()), ([], 143, True))
        self.assertTrue([exported for exported in removed if exported is not None], "the shared export is removed")
        (control,) = lines.history_trials(world.conn, world.line["line_id"])
        self.assertIsNone(control["status"], "the terminated control has no run, so the next call resumes it")
        signal.raise_signal(signal.SIGTERM)
        self.assertEqual(escaped, [True], "the caller's SIGTERM handler is restored")

    def test_a_terminated_history_test_ends_an_export_that_would_not(self):
        """#6151: a segment exports on its own thread, so SIGTERM left the test waiting for the export's workers, for
        good when they hang; also when it does not wake the main thread, which waits on the segments, and when it comes
        before the main thread has the segment's future."""
        world = self.world
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        registration, (ref,) = registered_grid(world, ["kept"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)

        def hangs(*args, **kwargs):
            with pools.worker_pool(1) as pool:
                waited = pool.submit(time.sleep, 30)
                time.sleep(1)
                signal.pthread_kill(threading.get_ident(), signal.SIGTERM)  # the kernel may pick any thread
                return waited.result()

        class Slow(history.ThreadPoolExecutor):
            def submit(self, *args, **kwargs):
                attempt = super().submit(*args, **kwargs)
                time.sleep(3)  # SIGTERM comes before the caller has the future
                return attempt
        for name, executor in (("waiting", history.ThreadPoolExecutor), ("starting", Slow)):
            with self.subTest(name):
                began = time.monotonic()
                with (patch.object(history.registration_inputs, "market_inputs", hangs),
                      patch.object(history, "ThreadPoolExecutor", executor), self.assertRaises(SystemExit) as caught):
                    history.run_history(world.profile, world.market, MARKET_DAY, world.line["line"])
                self.assertEqual(caught.exception.code, 143)
                self.assertLess(time.monotonic() - began, 15)

    def test_a_second_history_test_of_a_line_is_refused_while_one_runs(self):
        """#5538: two `line history` calls on one line replayed the same segments and interrupted each other's."""
        world = self.world
        with history._line_lock(world.profile, world.line["line_id"]):
            caught = refused(history.run_history, world.profile, world.market, MARKET_DAY, world.line["line"])
        self.assertEqual(caught.code, "HISTORY_RUNNING")
        flock, started = fcntl.flock, []

        def start():
            with history._line_lock(world.profile, world.line["line_id"]):
                started.append(True)
        test = threading.Thread(target=start)

        def looks(handle, operation):  # the test starts while `line progress` has the line's lock
            flock(handle, operation)
            if operation & fcntl.LOCK_NB and test.ident is None:
                test.start()
                test.join(0.3)
        with patch.object(history.fcntl, "flock", looks):
            self.assertFalse(history._alive(world.profile, world.line["line_id"]))
        test.join(10)
        self.assertEqual(started, [True], "#6452: a look at the lock refuses no test")

    def test_the_locks_lie_where_trade_locks_names_when_the_service_directory_is_read_only(self):
        """#5882: compose mounts mcp's ledger service directory read-only, and every history test failed there."""
        world, elsewhere = self.world, Path(self.enterContext(tempfile.TemporaryDirectory())) / "locks"
        mode = world.profile.service_root.stat().st_mode
        world.profile.service_root.chmod(0o500)
        try:
            with patch.dict(os.environ, {"TRADE_LOCKS": str(elsewhere)}), \
                    history._line_lock(world.profile, world.line["line_id"]):
                caught = refused(history.run_history, world.profile, world.market, MARKET_DAY, world.line["line"])
        finally:
            world.profile.service_root.chmod(mode)
        self.assertEqual(caught.code, "HISTORY_RUNNING")
        name = f"history-{world.profile.database}-{world.line['line_id']}"
        self.assertEqual(sorted(path.name for path in elsewhere.iterdir()), [name, f"{name}-alive"])
        for unusable in (PermissionError(), Refusal("LOCK_UNSAFE", "no flock holds there")):
            with patch.object(room, "folder", side_effect=unusable):
                self.assertFalse(history._alive(world.profile, world.line["line_id"]), "#6452: progress still answers")

    def test_a_running_history_test_says_what_runs_and_for_how_long(self):
        """#5538: a test of hours printed nothing between a segment's start and its end."""
        world = self.world
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        registration, (ref,) = registered_grid(world, ["kept"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        said, inner = [], replay_seams.current.run

        def slow(*args, **kwargs):
            time.sleep(0.3)
            return inner(*args, **kwargs)
        with (patch.object(history, "HEARTBEAT", 0.1), replay_seams.use(run=slow),
              patch.object(history, "_progress", lambda line, began: said.append(line))):
            history.run_history(world.profile, world.market, MARKET_DAY, world.line["line"], limit=1)
        self.assertTrue(any(re.fullmatch(r"1 running \(.+ for 0:00:0\d\), 0 queued", line) for line in said), said)
        self.assertRegex(said[-1], r"^ended .+ after 0:00:\d\d: ")

    def test_an_invalid_whole_veto_year_or_a_missing_control_leaves_the_verdict_undecided(self):
        """20261114-12: before, the invalid year left the veto's denominator and a row without a control run was
        judged all the same, so this row read `passes` true twice."""
        world = self.world
        line = world.line["line"]
        world.market = YearsMarket({MARKET_DAY: months_rows(YEARS_MONTHS)})
        self.enterContext(passing_gates())
        registration, (ref,) = registered_grid(world, ["kept"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)

        def summary():
            (row,) = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]["rows"]
            return row["control_reproduces"], row["summary"]

        def replay(count, **scenario):
            world.scenario = {"returns": [0.001], **scenario}  # about 44% a year with no drawdown
            return [(item["segment"], item["status"]) for item in
                    history.run_history(world.profile, world.market, MARKET_DAY, line, limit=count)["ran"]]

        with patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in):
            self.assertEqual(replay(2), [("holdout", "passed"), ("2023-01", "passed")], "the holdout first")
            world.scenario = {"returns": [0.001], "audit_passed": False, "audit_exit": 1}
            (failed,) = history.run_history(world.profile, world.market, MARKET_DAY, line, limit=1)["ran"]
            (year,) = [cell for cell in report_history.research_history(world.profile, lambda: world.market, line=line)[
                "lines"][0]["rows"][0]["cells"] if cell["label"] == "2024-01"]
            self.assertEqual((failed["segment"], failed["status"], failed["causes"]),
                             ("2024-01", "invalid", year["causes"]), "line history names what research history does")
            self.assertTrue(year["causes"])
            self.assertEqual(replay(1), [("2025-01", "passed")])
            reproduces, found = summary()
            self.assertIsNone(reproduces)
            self.assertEqual((found["veto"]["whole_years"], found["veto"]["passes"], found["holdout"]["passes"]),
                             (2, None, True), "2024 and 2025; 2023 starts in December")
            self.assertEqual((found["passes"], found["judged_on"], found["missing"]),
                             (None, None, ["veto 2024-01", "control"]))
            self.assertEqual(replay(1), [("development", "passed")], "a segment without a run before a rerun")
            reproduces, found = summary()
            self.assertTrue(reproduces)
            self.assertEqual((found["veto"]["median_annual_return"] > 0, found["holdout"]["passes"]),
                             (True, True), "the year read and the holdout both pass")
            self.assertEqual((found["passes"], found["judged_on"], found["missing"]), (None, None, ["veto 2024-01"]))

            # 20261120-03: an invalid segment is replayed again, once per call; one failing again stays invalid
            (first,), = world.conn.rows("SELECT t.trial_id FROM trial t JOIN run r ON r.trial_id = t.trial_id "
                                        "WHERE t.purpose = 'history' AND r.status = 'invalid'")
            world.scenario = {"returns": [0.001], "audit_passed": False, "audit_exit": 1}
            with rerun_differs():
                again = history.run_history(world.profile, world.market, MARKET_DAY, line)
                self.assertEqual([(item["segment"], item["status"], item["replaces"]) for item in again["ran"]],
                                 [("2024-01", "invalid", first)])
                self.assertEqual((again["left"], again["invalid_left"]), (0, 0))
                self.assertEqual(replay(None), [("2024-01", "passed")], "the next call replays it again")
        reproduces, found = summary()
        self.assertEqual((found["passes"], found["judged_on"], found["missing"]),
                         (True, "development and veto and holdout", []), "the rerun supersedes the invalid year")
        (row,) = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]["rows"]
        (year,) = [cell for cell in row["cells"] if cell["label"] == "2024-01"]
        self.assertEqual((year["status"], year["superseded"], len(row["cells"])),
                         ("passed", [first, again["ran"][0]["history_trial_id"]], 5),
                         "one cell per segment: 2023, 2024, 2025, the holdout and the control")
        for cell in row["cells"]:  # a constant daily return has no Sharpe ratio: each null measure says why
            nulls = {name for name, value in cell["measures"].items() if value is None}
            self.assertEqual(set(cell.get("null_reasons", {})), nulls, cell["label"])
        self.assertTrue(year["null_reasons"]["sharpe_365"].startswith("ZERO_VARIANCE"))
        found = status.research_status(world.profile)["excluded_trials"]["reproductions"]
        self.assertEqual(len(found), 2, "a rerun looks at what its first trial did: counted once")

    def test_veto_years_not_replayed_yet_leave_the_verdict_undecided(self):
        """Gemini audit 2026-11-22: with a passed control and holdout and no veto year replayed, the holdout alone
        decided and a Live run took the candidate; with one year of three, that year alone."""
        world = self.world
        line = world.line["line"]
        world.market = YearsMarket({MARKET_DAY: months_rows(YEARS_MONTHS)})
        self.enterContext(passing_gates())
        registration, (ref,) = registered_grid(world, ["kept"])
        passed = entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        source = world.conn.one("SELECT source_sha256 FROM trial WHERE trial_id = %s", (passed["trial_id"],))
        segments = lines.history_segments
        world.scenario = {"returns": [0.001]}  # about 44% a year with no drawdown

        def replay(*kinds):
            with patch.object(lines, "history_segments", lambda *args: [
                    item for item in segments(*args) if item["kind"] in kinds]):
                return [item["segment"] for item in
                        history.run_history(world.profile, world.market, MARKET_DAY, line)["ran"]]

        def verdict():
            (row,) = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]["rows"]
            caught = refused(report_history.require_unfalsified, world.conn, source["source_sha256"], world.market)
            return (row["summary"]["holdout"]["passes"], row["summary"]["passes"],
                    row["summary"]["missing"], caught.code, list(caught.missing))

        with patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in):
            self.assertEqual(replay("control", "holdout"), ["holdout", "development"])
            self.assertEqual(verdict(), (True, None, ["veto 2023-01", "veto 2024-01", "veto 2025-01"], "HISTORY_UNDECIDED",
                                         [f"{line}: veto 2023-01", f"{line}: veto 2024-01", f"{line}: veto 2025-01"]))
            with patch.object(lines, "history_segments", lambda *args: [
                    item for item in segments(*args) if item["label"] == "2024-01"]):
                self.assertEqual([item["segment"] for item in history.run_history(
                    world.profile, world.market, MARKET_DAY, line)["ran"]], ["2024-01"])
            self.assertEqual(verdict(), (True, None, ["veto 2023-01", "veto 2025-01"], "HISTORY_UNDECIDED",
                                         [f"{line}: veto 2023-01", f"{line}: veto 2025-01"]))
            history.run_history(world.profile, world.market, MARKET_DAY, line)
        self.assertEqual(report_history.require_unfalsified(world.conn, source["source_sha256"], world.market),
                         {"line": line, "judged_on": "development and veto and holdout"}, "every planned year replayed")
        with passing_gates(development=0.4):  # #6378: Live took a candidate that had failed its development gate
            caught = refused(report_history.require_unfalsified, world.conn, source["source_sha256"], world.market)
        self.assertEqual(caught.code, "CANDIDATE_FALSIFIED")
        self.assertIn("(failing: development)", caught.message)

    def test_veto_years_before_the_data_a_run_requires_are_not_planned(self):
        """#3759: a --metrics run's closing test planned the years before the market held metrics, runs the engine
        refuses (METRICS_MISSING), which left the candidate undecided for good; and a selection's later listing
        likewise. Only the years from its coverage start are veto years to replay."""
        world = self.world
        line = world.line["line"]
        world.market = YearsMarket({MARKET_DAY: months_rows(YEARS_MONTHS)})
        world.market.tracks = {"metrics": months_rows([month for month in YEARS_MONTHS if month >= "2025-01"])}
        self.enterContext(passing_gates())
        registration, (ref,) = registered_grid(world, ["kept"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, [*RUNNER_ARGV, "--metrics"],
                  registration=registration)
        with patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in):
            ran = history.run_history(world.profile, world.market, MARKET_DAY, line)
        self.assertEqual(sorted(item["segment"] for item in ran["ran"]), ["2025-01", "development", "holdout"])
        (row,) = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]["rows"]
        self.assertEqual(row["summary"]["missing"], [], "the years before 2025 are no veto years the verdict lacks")
        self.assertEqual(row["summary"]["veto"]["uncovered"], ["2024-01"],
                         "but the line's start covered 2024 whole (2023 starts in December), so the verdict names it")

    def test_veto_years_a_declared_warmup_leaves_untradable_or_short_are_read_as_the_windows(self):
        """#5437: a source's declared WARMUP is in no window, so a veto segment no contract could trade (the engine's
        WARMUP_INSUFFICIENT) was missing for good, and a whole year left two months was held to the return target.
        Another refusal, and a holdout's, stay missing."""
        world = self.world
        line = world.line["line"]
        world.market = YearsMarket({MARKET_DAY: months_rows(YEARS_MONTHS)})
        self.enterContext(passing_gates())
        registration, (ref,) = registered_grid(world, ["kept"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)

        def refusal(code):
            return {"native_exit": 1, "runtime_failures": json.dumps(
                {"stage": "replay", "exception_type": "Refusal", "code": code, "message": code})}

        def replay(**scenario):
            world.scenario = {"returns": [0.001], **scenario}  # about 44% a year with no drawdown
            (item,) = history.run_history(world.profile, world.market, MARKET_DAY, line, limit=1)["ran"]
            return item["segment"], item["status"]

        def row():
            (found,) = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]["rows"]
            return found

        first = int(datetime(2025, 11, 1, tzinfo=UTC).timestamp()) * 10**9
        with patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in), rerun_differs():
            self.assertEqual(replay(**refusal("WARMUP_INSUFFICIENT")), ("holdout", "invalid"))
            self.assertEqual(replay(**refusal("KLINE_INTERVAL_NOT_HELD")), ("2023-01", "invalid"),
                             "a segment without a run before the invalid holdout again")
            self.assertEqual(replay(**refusal("WARMUP_INSUFFICIENT")), ("2024-01", "invalid"))
            self.assertEqual(replay(returns=[0.0001], summary={"trade_start_by_strategy": {
                "R1-AAA": first, "R1-BBB": first + 86400 * 10**9}}), ("2025-01", "passed"))
            self.assertEqual(replay(), ("development", "passed"))
            found = row()
            self.assertEqual(found["summary"]["missing"], ["veto 2023-01", "holdout"])
            self.assertEqual({cell["label"]: (cell["short"], cell["untradable"]) for cell in found["cells"]},
                             {"2023-01": (True, False), "2024-01": (False, True), "2025-01": (True, False),
                              "control": (True, False), "holdout": (False, False)})
            self.assertEqual(replay(**refusal("WARMUP_INSUFFICIENT")), ("2023-01", "invalid"), "a part year")
            with patch.object(lines, "history_segments", lambda *args, segments=lines.history_segments: [
                    item for item in segments(*args) if item["kind"] == "holdout"]):
                self.assertEqual(replay(), ("holdout", "passed"))
        found = row()["summary"]
        self.assertEqual((found["veto"]["whole_years"], found["veto"]["uncovered"], found["veto"]["passes"]),
                         (1, ["2024-01"], True), "2025 short, judged on nothing; 2024 read in no verdict, and named")
        self.assertEqual(VerdictTests.verdict(found), (True, "development and holdout", []))
        # #6351: with the market's data back to its start, 2023 is planned whole; a closed line keeps its part run.
        world.market = YearsMarket({MARKET_DAY: months_rows([f"2023-{month:02}" for month in range(1, 12)] + YEARS_MONTHS)})
        world.market.days = lambda market_day: (date(2023, 1, 1), date(2026, 7, 31))
        self.assertEqual(VerdictTests.verdict(row()["summary"]), (None, None, ["veto 2023-01"]))
        with patch.object(lines, "read_line", lambda *args, read=lines.read_line: {**read(*args), "closed": True}):
            self.assertEqual(VerdictTests.verdict(row()["summary"]), (True, "development and holdout", []))

    def test_a_run_requiring_data_the_line_start_did_not_names_the_years_it_cannot_cover(self):
        """A participant's --metrics run loses a whole veto year the line's start covered: the plan marks it
        uncovered, from the precheck line select read; a later precheck of the start with metrics does not move it."""
        world = self.world
        world.market = YearsMarket({MARKET_DAY: months_rows(YEARS_MONTHS)})
        world.market.tracks = {"metrics": months_rows([month for month in YEARS_MONTHS if month >= "2025-01"])}
        registration, (ref,) = registered_grid(world, ["kept"])
        passed = entry.run(world.profile, world.market, MARKET_DAY, ref, None, [*RUNNER_ARGV, "--metrics"],
                           registration=registration)
        world.prechecked(source("root"))  # the start's precheck a line opened now reads: bars only
        line = lines.select_line(world.conn, MARKET_DAY, "rsi@1", slug="rsi-reviewed",
                                 market=line_market(latest_complete_day=date(2026, 3, 31)),
                                 precheck=lines.clean_precheck)
        participant = {"trial_id": passed["trial_id"], "source_sha256": world.conn.one(
            "SELECT source_sha256 FROM trial WHERE trial_id = %s", (passed["trial_id"],))["source_sha256"]}

        def uncovered():
            return [item["label"] for item in lines.history_plan(
                world.conn, line["line_id"], *report_history.market_days(world.market), [participant])
                    if item["uncovered"]]

        self.assertEqual(uncovered(), ["2024-01"], "2023 starts in December, a part year of the line")
        trial_id = world.open_precheck(source("root"), identity_overrides={
            "receipts": {"AAAUSDT": {"pieces": [{"counts": {"bar": 1, "metrics": 1}}]}}})
        capture(world.conn, trial_id, source("root"))
        precheck.record_review(world.profile, world.review_body(trial_id), "reviewer-c")
        self.assertEqual(uncovered(), ["2024-01"], "a precheck sealed after the line opened does not move its coverage")

    def test_named_contracts_count_from_their_listing(self):
        """#3759: a contract listed in 2024-12 and in the universe from 2025-02 gives a run naming it no veto year
        before its listing, and the whole of 2025, which its bars cover."""
        world = self.world
        world.market = YearsMarket({MARKET_DAY: [(month, symbol) for month, symbol in months_rows(YEARS_MONTHS)
                                                 if symbol == "AAAUSDT" or month >= "2025-02"]})
        world.market.listed = {"BBBUSDT": date(2024, 12, 20)}
        registration, (ref,) = registered_grid(world, ["kept"])
        passed = entry.run(world.profile, world.market, MARKET_DAY, ref, None,
                           [*RUNNER_WINDOW, "--symbols", "AAAUSDT", "BBBUSDT"], registration=registration)
        plan = lines.history_plan(world.conn, world.line["line_id"], *report_history.market_days(world.market),
                                  [{"source_sha256": world.conn.one("SELECT source_sha256 FROM trial WHERE trial_id = %s",
                                                                    (passed["trial_id"],))["source_sha256"],
                                    "trial_id": passed["trial_id"]}])
        self.assertEqual([(item["label"], item["window"] and item["window"]["trade_start"].date(), item["uncovered"])
                          for item in plan if item["kind"] == "veto"],
                         [("2023-01", None, False), ("2024-01", date(2024, 12, 21), True),
                          ("2025-01", date(2025, 1, 1), False)])

    def test_a_holdout_cut_by_an_earlier_market_day_decides_nothing(self):
        """20261122-20 (user 2026-11-22, 「授权」): `line history --market-day` at a day whose market ends inside the
        holdout replays a cut holdout of 90 days or more; it passed `require_unfalsified` (Live) while the
        holdout planned on the market's newest day had no run and `line close` refused. A day before the line's own
        market day is refused, and a holdout ending before min(planned end, market end) reads as missing."""
        world = self.world
        line = world.line["line"]
        early, newest = "2026-02-15", "2026-08-01"

        class Growing(YearsMarket):
            def days(self, market_day):  # the market at MARKET_DAY ends four months into the holdout
                latest = {early: date(2026, 2, 14), MARKET_DAY: date(2026, 5, 31)}.get(market_day, date(2026, 7, 31))
                return date(2023, 12, 1), latest

        world.market = Growing({day: months_rows(YEARS_MONTHS) for day in (early, MARKET_DAY, newest)})
        self.enterContext(passing_gates())
        registration, (ref,) = registered_grid(world, ["kept"])
        passed = entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        source = world.conn.one("SELECT source_sha256 FROM trial WHERE trial_id = %s", (passed["trial_id"],))["source_sha256"]
        world.scenario = {"returns": [0.001]}  # about 44% a year with no drawdown
        self.assertEqual(refused(history.run_history, world.profile, world.market, early, line).code,
                         "HISTORY_MARKET_DAY_EARLY", "a market day before the line's own")
        with patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in):
            cut = history.run_history(world.profile, world.market, MARKET_DAY, line)
            self.assertIn("holdout", [item["segment"] for item in cut["ran"]])
            (row,) = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]["rows"]
            holdout = next(cell for cell in row["cells"] if cell["kind"] == "holdout")
            self.assertEqual((holdout["trade_end"], holdout["short"]), ("2026-06-01T00:00:00", False))
            self.assertEqual((row["summary"]["passes"], row["summary"]["missing"]), (None, ["holdout"]))
            caught = refused(report_history.require_unfalsified, world.conn, source, world.market)
            self.assertEqual((caught.code, list(caught.missing)), ("HISTORY_UNDECIDED", [f"{line}: holdout"]))
            history.run_history(world.profile, world.market, newest, line)  # the holdout to the market's end
        self.assertEqual(report_history.require_unfalsified(world.conn, source, world.market),
                         {"line": line, "judged_on": "development and veto and holdout"})

    def test_without_a_market_day_the_test_runs_and_closes_at_the_line_s_own(self):
        """#4549: a pool line's runs fix lifecycle-<line's market day>, which load_lifecycle loads at no other day, so
        `line history` at the market's newest day was refused LIFECYCLE_INPUT for every line whose market moved on.
        Without --market-day the test runs at the line's own market day, and `line close` plans it there too: a line
        whose own day ends at the holdout's end has no forward segment to replay, which the newest day would require."""
        world = self.world
        newest = "2026-08-01"

        class Moved(YearsMarket):
            def days(self, market_day):  # the line's own day ends at the holdout's end
                return date(2023, 12, 1), date(2026, 2, 28) if market_day == MARKET_DAY else date(2026, 7, 31)

        world.market = Moved({day: months_rows(YEARS_MONTHS) for day in (MARKET_DAY, newest)})
        registration, (ref,) = registered_grid(world, ["kept"])
        entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        line = world.line["line"]
        with patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in), \
                patch.object(lines, "holdout_end", lambda dev_end: date(2026, 3, 1)):
            ran = history.run_history(world.profile, world.market, None, line)
            self.assertEqual(ran["market_day"], MARKET_DAY)
            self.assertNotIn("forward", [item["segment"] for item in ran["ran"]])
            closed = research_commands.line_close(world.profile, line, b"summary", world.market)
        self.assertFalse(closed["replayed"])

    def test_a_later_market_day_loads_its_bundle_only_when_it_extends_the_run_s(self):
        """#4676 (owner 2026-12-06: "Authorize both"): notices recorded after a line's market day reach its closing
        test. At a later market day whose lifecycle bundle cites every notice of the run's recorded one, each segment
        loads that bundle and its history trial records it; a later bundle dropping one of them does not extend it, so
        the run's own is loaded and refused LIFECYCLE_INPUT at that day, as before."""
        world, dropped, newest = self.world, "2026-07-01", "2026-08-01"
        world.market = YearsMarket({day: months_rows(YEARS_MONTHS) for day in (MARKET_DAY, dropped, newest)})
        a = "a" * 32
        for day, codes in ((MARKET_DAY, [a]), (dropped, ["b" * 32]), (newest, [a, "b" * 32])):
            product_bundle(world.conn, f"lifecycle-{day}", {
                "lifecycle.json": json.dumps({"market_day": day, "episodes": {}}).encode(),
                **{f"binance-{code}.json": code.encode() for code in codes}}, kind="lifecycle")
        argv = [*RUNNER_ARGV, "--lifecycle-bundle", f"lifecycle-{MARKET_DAY}"]
        published = world.publish("kept", parent=None)
        precheck_id = world.open_precheck(published["source"], {"lifecycle_bundle": f"lifecycle-{MARKET_DAY}"})
        capture(world.conn, precheck_id, published["source"])
        review = precheck.record_review(world.profile, world.review_body(precheck_id), "reviewer-b")["review_id"]
        registration = world.register(world.body([published["candidate"]], {published["candidate"]: review}),
                                      runner_argv=argv)["registration_id"]
        entry.run(world.profile, world.market, MARKET_DAY, published["candidate"], None, argv, registration=registration)
        line = world.line["line"]
        with patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in):
            caught = history.run_history(world.profile, world.market, dropped, line)
            self.assertEqual((caught["ran"], {item["code"] for item in caught["refused"]}), ([], {"LIFECYCLE_INPUT"}))
            self.assertTrue(all(f"lifecycle-{MARKET_DAY}" in item["message"] for item in caught["refused"]))
            try:
                ran = history.run_history(world.profile, world.market, newest, line)
            except Refusal as exc:
                self.fail(f"a later bundle extending the run's is refused: {exc}")
        self.assertTrue(ran["ran"])
        self.assertEqual({(str(row["market_day"]), row["lifecycle_bundle"]) for row in world.conn.dicts(
            "SELECT market_day, lifecycle_bundle FROM trial WHERE purpose = 'history'")}, {(newest, f"lifecycle-{newest}")})

    def test_a_source_without_economic_evidence_is_no_candidate(self):
        """20261114-13: the test's candidates are the participants whose research run carries economic evidence, as
        `research status` judges it. Before, a source whose review had failed was replayed, shown with its
        development readings and given a summary."""
        world = self.world
        line = world.line["line"]
        registration, refs = registered_grid(world, ["kept", "early", "late"])
        runs = {ref: entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV,
                               registration=registration)["trial_id"] for ref in refs}
        kept, early, late = refs

        def fail_review(ref):
            sha = strategies.read_candidate(world.conn, ref)["source_sha256"]
            (trial_id,), = world.conn.rows("SELECT trial_id FROM trial WHERE purpose = 'precheck' AND source_sha256 = %s",
                                           (sha,))
            precheck.record_review(world.profile, world.review_body(
                trial_id, "failed", causal={"status": "failed", "note": "found after the run was sealed"}), "reviewer-z")

        def read():
            found = report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]
            return ([row["candidate"] for row in found["rows"]], found["participants"], found["discount"]["trials"],
                    [(item["candidate"], item["run"], item["reasons"][0].split(":")[0])
                     for item in found["without_economic_evidence"]])

        def varying():
            return testing.line_testing(world.profile, line)["multiple_testing"]["runs_with_returns"]

        self.assertEqual(read(), ([kept, early, late], 3, 3, []))
        self.assertEqual(varying(), 3)
        fail_review(early)
        self.assertEqual(varying(), 2, "its holdout never ran, so no look is kept")
        apart = status.research_status(world.profile, line=line)["comparison"]["without_economic_evidence"]
        self.assertEqual([item["candidate"] for item in apart], [early], "the judgment `research status` reads")
        ran = history.run_history(world.profile, world.market, MARKET_DAY, line)
        self.assertEqual({item["run"] for item in ran["ran"]}, {runs[kept], runs[late]}, "the failed source is not replayed")
        self.assertEqual((ran["participants"], ran["left"], [item["candidate"] for item in ran["without_economic_evidence"]]),
                         (2, 0, [early]))
        self.assertEqual(read(), ([kept, late], 2, 2, [(early, runs[early], "SOURCE_REVIEW_FAILED")]))

        fail_review(late)  # after its history runs: judged on read, it loses its row and its readings, not its look
        self.assertEqual(read(), ([kept], 1, 2, [(early, runs[early], "SOURCE_REVIEW_FAILED"),
                                                 (late, runs[late], "SOURCE_REVIEW_FAILED")]))
        self.assertEqual(varying(), 2, "the look at its holdout stays in the development gate too")
        days = (date(2025, 11, 1), date(2026, 4, 1), MARKET_DAYS[2])
        locked = tempdir(self.addCleanup, prefix="locked-", dir="/tmp")
        locked.chmod(0o555)  # like a root-owned mount point: searchable, not writable
        self.addCleanup(locked.chmod, 0o755)
        profile = replace(world.profile, backup_root=locked / "export")
        with patch.object(report_history, "market_days", return_value=days):
            closed = research_commands.line_close(profile, line, b"summary", {})
        self.assertFalse(closed["replayed"], "`line close` requires the candidates' segments only")
        self.assertEqual((closed["backup"], closed["backup_failed"]["code"]), (None, "EXPORT_PATH_INVALID"),
                         "#4207: a backup directory that cannot be created is reported, after the closing stands")
        self.assertTrue(lines.read_line(world.conn, line)["closed"])


@unittest.skipUnless(BINARY, SKIP)
class ConcurrentHistoryTests(unittest.TestCase):
    """A-24: segments replay several at once; what they seal is what one at a time seals."""

    @staticmethod
    def memory(width):
        return lambda _: (width * STAGE_MEMORY_BYTES + room.MARGIN, 0, 0, 0)

    def world(self, name, reserve=True, returns=([0.002, -0.001], [0.003, -0.001]), market=None):
        world = ReplayWorld(name)
        self.addCleanup(world.close)
        world.market = market or world.market
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        if reserve:  # each segment reserves a whole stage limit, so `memory(width)` admits `width` at once
            self.enterContext(patch.object(room, "reservation", lambda *_: STAGE_MEMORY_BYTES))
        registration, refs = registered_grid(world, ["first", "second", "third"][:len(returns)])
        for daily in returns:
            world.scenario = {"returns": daily}
            entry.run(world.profile, world.market, MARKET_DAY, refs.pop(0), None, RUNNER_ARGV,
                      registration=registration)
        world.scenario = {"returns": [0.002, -0.001]}
        return world

    @staticmethod
    def at_once(record, overlap=False):
        """A replay.seams.run that records the most stage processes running at one time.

        With overlap, the first stage waits (up to 10 s) for a second one to start, so stand-in stages that finish
        at once still show whether the runner started several together."""
        inner, cond, running, met = replay_seams.current.run, threading.Condition(), [0], [False]

        def run(*args):
            with cond:
                running[0] += 1
                record.append(running[0])
                if running[0] > 1:
                    met[0] = True
                    cond.notify_all()
                elif overlap and not met[0]:
                    cond.wait_for(lambda: met[0], timeout=10)
            try:
                return inner(*args)
            finally:
                with cond:
                    running[0] -= 1
        return run

    @staticmethod
    def sealed(world):
        """Each history run's segment and what it sealed: status, reasons, fingerprints, reading and returns."""
        rows = world.conn.dicts(
            "SELECT t.trial_id, t.source_sha256, t.trade_start, t.trade_end, r.status, r.failure_reasons, r.fingerprints, "
            "r.report FROM trial t JOIN run r ON r.trial_id = t.trial_id WHERE t.purpose = 'history' ORDER BY t.source_sha256, t.trade_start")
        for row in rows:
            row["returns"] = world.conn.rows("SELECT ts_event_ns, native_return FROM run_return WHERE trial_id = %s "
                                             "ORDER BY ts_event_ns", (row.pop("trial_id"),))
        return rows

    def test_segments_wait_for_what_other_processes_reserve(self):
        """#5662: a line history in another process holds memory; a segment starts only once its reservation is
        gone, and a reservation whose holder ended (unlocked) counts for nothing and is removed."""
        world = self.world("history-host", returns=([0.002, -0.001],))
        folder = world.profile.service_root / "locks"
        folder.mkdir(exist_ok=True)
        (folder / "segment-ended").write_text(str(100 * STAGE_MEMORY_BYTES))
        holder = subprocess.Popen([sys.executable, "-c", (
            "import fcntl, sys\n"
            "handle = open(sys.argv[1], 'w'); fcntl.flock(handle.fileno(), fcntl.LOCK_EX)\n"
            "handle.write('1'); handle.flush(); print('held', flush=True); sys.stdin.read()"),
            str(folder / "segment-other")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.enterContext(holder)  # closes its pipes and waits for it
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline(), "held\n")
        record: list[int] = []
        waits, progress = threading.Event(), history._progress

        def watched(line, began):
            if "waits for room" in line:
                waits.set()
            progress(line, began)
        done: list[dict] = []
        with (patch.object(room, "POLL", 0.05), patch.object(history, "_progress", watched),
              replay_seams.use(run=self.at_once(record))):
            test = threading.Thread(target=lambda: done.append(run_history(
                world.profile, world.market, MARKET_DAY, world.line["line"], memory=self.memory(1))))
            test.start()
            self.assertTrue(waits.wait(30), "the first segment waits for the other process's reservation")
            self.assertEqual(record, [], "no stage started while the other process held memory")
            holder.kill()
            holder.wait()
            test.join(120)
        self.assertFalse(test.is_alive())
        self.assertEqual((len(done[0]["ran"]), max(record)), (3, 1), "then every segment, one at a time")
        self.assertEqual(list(folder.glob("segment-*")), [], "the ended holders' files are removed, and the test's own")

    def test_a_research_run_waits_for_room_other_processes_reserve(self):
        """#5920: research replays from several sessions and line histories share one Docker engine; a research run
        holds its reservation among the host's, waits (saying so) while another process's leave no
        room, and starts once they do. If this fails, research replays start beside line history segments and other
        replays whatever the engine's memory, or fail instead of waiting."""
        world = ReplayWorld("research-room")
        self.addCleanup(world.close)
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        registration, (ref,) = registered_grid(world, ["waiting"])
        folder = room.folder(world.profile)
        holder = subprocess.Popen([sys.executable, "-c", (
            "import fcntl, sys\n"
            "handle = open(sys.argv[1], 'w'); fcntl.flock(handle.fileno(), fcntl.LOCK_EX)\n"
            "handle.write(sys.argv[2]); handle.flush(); print('held', flush=True); sys.stdin.read()"),
            str(folder / "segment-line history of busy-line-0"), str(STAGE_MEMORY_BYTES)], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True)
        self.enterContext(holder)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline(), "held\n")
        waits, held, inner, done = threading.Event(), [], replay_seams.current.run, []

        class Progress(io.StringIO):
            def write(self, text):
                if "waits for room" in text:
                    waits.set()
                return super().write(text)

        def run(*args):
            held.append(room.Reservations(world.profile, replay_seams.current.memory).held())
            return inner(*args)
        trials = world.conn.rows("SELECT COUNT(*) FROM trial")
        with (patch.object(room, "POLL", 0.05), contextlib.redirect_stderr(Progress()) as said,
              replay_seams.use(run=run, memory=self.memory(1)), world.probed() as probed):
            test = threading.Thread(target=lambda: done.append(entry.run(
                world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)))
            test.start()
            self.assertTrue(waits.wait(30), "the research run waits for the other process's reservation")
            self.assertEqual((held, probed, world.conn.rows("SELECT COUNT(*) FROM trial")), ([], [], trials),
                             "no stage or identity probe (#6254) started and no trial was written while it waited")
            holder.kill()
            holder.wait()
            test.join(120)
        self.assertFalse(test.is_alive())
        self.assertIn(f"held now: line history of busy-line {STAGE_MEMORY_BYTES / 2**30:.1f} GiB; waiting, with this one: 1). "
                      "It starts by itself, in arrival order, as those replays end", said.getvalue(), "#6457: the wait names what holds the room")
        self.assertEqual(done[0]["status"], "passed")
        self.assertEqual({command["held"].room for command in world.commands}, {room.label(world.profile)},
                         "#6188: each stage carries its place's label, by which other places count its limit")
        # #6179: it reserves what its size takes, and its stages keep the whole limit and say what was reserved
        (sized,) = {*held, *probed}
        self.assertLess(sized, STAGE_MEMORY_BYTES // 4, "each stage ran holding the reservation of a replay of its size")
        self.assertEqual({(command["memory"], command["held"].size) for command in world.commands}, {(None, sized)})
        self.assertEqual(world.said, [(room.label(world.profile), sized)], "#6265: and its probe's container says it")
        self.assertEqual(list(folder.glob("segment-*")), [], "its reservation went with the run")

    def test_a_research_run_reserves_for_its_prechecks_fills_over_its_window(self):
        """#6179: a research run's cited precheck counted its fills, so the run holds room for PRECHECK_FILLS times as
        many a contract a trading day over its own contracts and window, and for a first replay's estimate when that
        precheck counted none or sealed no count. If this fails, a research run over a long window holds the whole
        stage limit whatever it trades, one whose precheck traded a few of its contracts is admitted as if it traded
        no more, or one whose precheck never traded as if it made no fills."""
        world = ReplayWorld("research-precheck-fills")
        self.addCleanup(world.close)
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        sealed = {"counted": 5, "none": 0, "unsealed": None}
        refs, reviews = [], {}
        for tag, fills in sealed.items():
            published = world.publish(tag, parent=None)
            refs.append(published["candidate"])
            reviews[refs[-1]] = world.prechecked(published["source"], days=2, **(
                {} if fills is None else {"fingerprint": {"fills": {"rows": fills, "sha256": "0" * 64}}}))
        registration, needs = world.register(world.body(refs, reviews))["registration_id"], []
        for ref, fills in zip(refs, sealed.values(), strict=True):
            with (patch.object(entry, "reserved", wraps=entry.reserved) as reserved,
                  patch.object(entry, "admitted", wraps=entry.admitted) as admitted, replay_seams.use(memory=self.memory(1))):
                done = entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
            self.assertEqual(done["status"], "passed")
            exported, window, tracks, given = reserved.call_args.args
            symbols = exported["symbols"]
            # the precheck traded one contract for two days, the run trades the pool's two for January
            self.assertEqual(given, math.ceil(entry.PRECHECK_FILLS * fills * 31 / 2 * len(symbols) / 1) if fills else None, ref)
            self.assertEqual(len(symbols), 2)
            needs.append(admitted.call_args.args[2])
            self.assertEqual(needs[-1], entry.reserved(exported, window, tracks, given))
        self.assertLess(needs[0], needs[1], "fewer fills than a first replay is assumed to make")
        self.assertEqual(needs[1], needs[2])
        day, week = 86_400 * 10**9, {"trade_start": 0, "end": 7 * 86_400 * 10**9}
        self.assertEqual([entry.research_fills((100, 7 * day, 200), week, 50), entry.research_fills((100, 14 * day, 50), week, 50)],
                         [entry.PRECHECK_FILLS * 100] * 2, "never fewer than the precheck's, for fewer contracts or days")

    def test_sigterm_ends_a_replays_wait_for_room_and_leaves_no_ticket(self):
        """#5920 (change check): task_cancel sends SIGTERM to a replay still waiting for room; it ends as an interrupt
        before its trial is written, and its ticket goes with it. If this fails, a cancelled replay keeps its place and
        holds every later one back."""
        world = ReplayWorld("room-cancel")
        self.addCleanup(world.close)
        reservations = room.Reservations(world.profile, replay_seams.current.memory)
        running = look(reservations, STAGE_MEMORY_BYTES, self.memory(1))
        self.addCleanup(reservations.release, running)
        timer = threading.Timer(0.5, os.kill, (os.getpid(), signal.SIGTERM))
        self.addCleanup(timer.cancel)
        with (patch.object(room, "POLL", 0.05), replay_seams.use(memory=self.memory(1)),
              contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ended):
            timer.start()
            with entry.admitted(world.profile, "the research run"):
                self.fail("no room was free")
        self.assertEqual(ended.exception.code, 128 + signal.SIGTERM)
        self.assertEqual(list(reservations.folder.glob("wait-*")), [], "its ticket went with it")

    def test_a_pending_upgrade_starts_no_other_segment_and_the_next_call_resumes(self):
        """#5898: the services' upgrade waits for every task to end, and a line history of days started segment after
        segment, so the upgrade never found them idle. If this fails, a pending upgrade starves behind the test."""
        world = self.world("history-hold", returns=([0.002, -0.001],))
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "locks"
        self.enterContext(patch.dict(os.environ, {"TRADE_LOCKS": str(folder)}))
        inner = replay_seams.current.run

        def upgrade_pending(*args):  # the entry holds the services while the first segment runs
            self.assertTrue(locks.hold())
            return inner(*args)
        with replay_seams.use(run=upgrade_pending):
            held = run_history(world.profile, world.market, MARKET_DAY, world.line["line"],
                                       memory=self.memory(1))
        self.assertEqual((len(held["ran"]), held["left"]), (1, 2),
                         "the running segment seals; no other starts, and the rest is left")
        self.assertTrue(held["paused"])
        self.assertEqual(held["ran"][0]["status"], "passed", "nothing running was interrupted")
        (folder / locks.HOLD).unlink()  # the upgrade recreates the services without it
        resumed = run_history(world.profile, world.market, MARKET_DAY, world.line["line"],
                                      memory=self.memory(1))
        self.assertEqual((len(resumed["ran"]), resumed["left"], resumed["paused"]), (2, 0, False))

    def test_a_stopped_history_test_leaves_the_queue_while_its_running_segments_end(self):
        """Once a segment failed no further one starts, so the test's ticket goes at once. If this fails, it holds
        every later replay on the host back until its last running segment ends, hours for a full pool."""
        world = self.world("history-queue", returns=([0.002, -0.001], [0.003, -0.001], [0.001, 0.0]))
        inner, waits, failed, taken = replay_seams.current.run, threading.Event(), threading.Event(), []
        progress, reservations = history._progress, room.Reservations(world.profile, replay_seams.current.memory)

        def watched(line, began):
            progress(line, began)
            if "waits for room" in line:
                self.assertIn(f"held now: line history of {world.line['line']} x2 ", line, "#6457: whose the room is")
                waits.set()

        def run(*args):
            self.assertTrue(waits.wait(30), "the third segment waits for room, holding a ticket")
            if not failed.is_set():
                failed.set()
                raise RuntimeError("the first segment fails")
            end = time.monotonic() + 30
            while not taken and time.monotonic() < end:  # another replay, which the freed room holds
                time.sleep(0.05)
                taken.extend(filter(None, [look(reservations, 1, self.memory(2))]))
            return inner(*args)
        with (patch.object(room, "POLL", 0.05), patch.object(history, "_progress", watched),
              replay_seams.use(run=run), self.assertRaises(RuntimeError)):
            run_history(world.profile, world.market, MARKET_DAY, world.line["line"], memory=self.memory(2))
        self.assertEqual(len(taken), 1, "another replay takes the failed segment's room while the second runs")
        reservations.release(taken[0])

    def test_concurrent_segments_seal_what_serial_ones_do(self):
        found = {}
        for width in (1, 3):
            world = self.world(f"history-{width}")
            record: list[int] = []
            with replay_seams.use(run=self.at_once(record, overlap=width > 1)):
                done = run_history(world.profile, world.market, MARKET_DAY, world.line["line"],
                                           memory=self.memory(width))
            found[width] = (done, self.sealed(world), max(record))
        (serial, serial_rows, one), (parallel, parallel_rows, many) = found[1], found[3]
        self.assertEqual((one, many > 1), (1, True), "one stage at a time, then several")
        self.assertEqual(len(serial["ran"]), 6, "two candidates by three segments")
        self.assertEqual([{**item, "history_trial_id": None} for item in parallel["ran"]],
                         [{**item, "history_trial_id": None} for item in serial["ran"]],
                         "the same segments in the same order, with the same status")
        self.assertEqual({key: value for key, value in parallel.items() if key != "ran"},
                         {key: value for key, value in serial.items() if key != "ran"})
        self.assertEqual(parallel_rows, serial_rows, "item by item the same sealed status, reading and fingerprints")
        self.assertTrue(all(row["status"] == "passed" for row in serial_rows))

    def test_one_source_s_decision_reads_its_own_runs_alone(self):
        """#4911: Live's check (tested_lines) read every participant's runs of the line to decide
        one source; read for that source alone, its row and decision are the whole test's, and of the other
        participants it reads only their research runs (whether each still counts as a participant) and the holdout
        runs their shared deflated Sharpe counts."""
        world = self.world("history-one", market=YearsMarket({MARKET_DAY: months_rows(YEARS_MONTHS)}))
        self.enterContext(passing_gates())
        history.run_history(world.profile, world.market, MARKET_DAY, world.line["line"])
        days = report_history.market_days(world.market)
        checker, records = report_history.availability.check_identity(), precheck.review_records(world.conn)
        whole = report_history.line_history(world.conn, world.line["line"], testing.counted_trials(world.conn)["counted"],
                                            checker, records, days)
        self.assertEqual(len(whole["rows"]), 2)
        holdouts = {row["source_sha256"]: next(cell["trial_id"] for cell in row["cells"] if cell["kind"] == "holdout")
                    for row in whole["rows"]}
        for row in whole["rows"]:
            loaded = []
            with patch.object(report_history.sealed_runs, "load_runs",
                              side_effect=lambda conn, ids, *args, inner=report_history.sealed_runs.load_runs, **kwargs:
                              loaded.extend(ids) or inner(conn, ids, *args, **kwargs)):
                (scoped,) = report_history.tested_lines(world.conn, row["source_sha256"], world.market)
            (own,) = scoped["rows"]
            mine = {row["run"], *(cell["trial_id"] for cell in row["cells"])}
            self.assertEqual(set(loaded), mine | set(holdouts.values()) | {other["run"] for other in whole["rows"]},
                             "its research run and its history runs, and of the others their research runs and holdouts")
            self.assertEqual((own, scoped["discount"]), (row, whole["discount"]))
            self.assertEqual(report_history.decision(row["source_sha256"], [scoped]),
                             report_history.decision(row["source_sha256"], [whole]))
            self.assertIsNotNone(row["summary"]["passes"], "a decided verdict is compared")

    def test_a_candidate_that_loses_its_evidence_after_its_holdout_ran_changes_no_other_verdict(self):
        """#6443 (owner 2026-12-26: 「三项都批准」): both gates dropped its look, so a falsified candidate passed, and the
        passing one of a closed line became undecided for good."""
        def noise(sharpe, seed):
            draw = random.Random(seed)
            values = [draw.gauss(0, 1) for _ in range(180)]
            mean, spread = statistics.fmean(values), statistics.stdev(values)
            return [((value - mean) / spread + sharpe) * 0.01 for value in values]

        self.enterContext(patch.object(lines, "holdout_end", lambda dev_end: date(2026, 8, 1)))
        segment = history._segment
        for name, holdouts, verdict in (("falsified", (0.15, 0.10, -0.5), "CANDIDATE_FALSIFIED"),
                                        ("closed", (0.2, 0.1), "accepted")):
            with self.subTest(name), contextlib.ExitStack() as stack:
                world = self.world(f"history-lost-{name}", market=YearsMarket({MARKET_DAY: months_rows(YEARS_MONTHS)}),
                                   returns=([0.002, -0.001], [0.003, -0.001], [0.004, -0.001])[:len(holdouts)])
                line = world.line["line"]
                shas = [sha for (sha,) in world.conn.rows(
                    "SELECT source_sha256 FROM trial WHERE purpose = 'research' ORDER BY trial_id")]

                def steered(ledger, market, day, line_id, item, *rest):
                    at = shas.index(item["source_sha256"])
                    world.scenario = {"returns": noise(holdouts[at], at + 1) if item["kind"] == "holdout" else [0.002, -0.001]}
                    return segment(ledger, market, day, line_id, item, *rest)
                stack.enter_context(patch.object(history, "_segment", steered))

                def reading():
                    (found,) = report_history.tested_lines(world.conn, shas[0], world.market)
                    try:
                        said = report_history.require_unfalsified(world.conn, shas[0], world.market) and "accepted"
                    except Refusal as caught:
                        said = caught.code
                    tests = testing.line_testing(world.profile, line)["multiple_testing"]
                    self.assertEqual(status.research_status(world.profile, line=line)["multiple_testing"], tests)
                    return said, found["rows"], found["discount"], tests

                def fail_review(sha):
                    (trial_id,), = world.conn.rows(
                        "SELECT trial_id FROM trial WHERE purpose = 'precheck' AND source_sha256 = %s", (sha,))
                    precheck.record_review(world.profile, world.review_body(
                        trial_id, "failed", causal={"status": "failed", "note": "found later"}), "reviewer-z")

                run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(1))
                if name == "closed":
                    research_commands.line_close(world.profile, line, b"summary", world.market)
                before = reading()
                self.assertEqual(before[0], verdict)
                fail_review(shas[-1])
                self.assertEqual(reading(), before)
                self.assertEqual(refused(report_history.require_unfalsified, world.conn, shas[-1], world.market).code,
                                 "HISTORY_UNDECIDED", "the one that failed is still refused")

    def test_participants_of_a_segment_share_one_export(self):
        """#4552: two participants of one selection replay each segment over the same inputs, exported once and
        removed once both have sealed, at one export_sha256 per segment as before; their segments start together, so
        one at a time holds one export on disk, not one per segment."""
        for width in (1, 3):
            world = self.world(f"history-shared-{width}")
            export, calls, roots, most = world.market.export_catalogs, [], [], [0]

            def counted(*args, **kwargs):
                found = export(*args, **kwargs)
                calls.append(args[2:4])
                roots.append(found["root"])
                most[0] = max(most[0], sum(Path(root).exists() for root in roots))
                return found
            with patch.object(world.market, "export_catalogs", counted):
                done = run_history(world.profile, world.market, MARKET_DAY, world.line["line"],
                                           memory=self.memory(width))
            self.assertEqual(len(done["ran"]), 6)
            self.assertEqual([item["segment"] for item in done["ran"]],
                             ["holdout"] * 2 + [item["segment"] for item in done["ran"][2:4]] * 2,
                             "returned holdouts first, then participant by participant, as planned")
            self.assertTrue(all(item["status"] == "passed" for item in done["ran"]))
            self.assertEqual((len(calls), len(set(calls))), (3, 3), "one export per segment, not per pair")
            self.assertFalse([root for root in roots if Path(root).exists()], "every shared export is removed")
            if width == 1:
                self.assertEqual(most[0], 1, "one export on disk at a time")
            hashes = world.conn.rows("SELECT trade_start, COUNT(*), COUNT(DISTINCT export_sha256) FROM trial "
                                     "WHERE purpose = 'history' GROUP BY trade_start")
            self.assertEqual(sorted((count, distinct) for _, count, distinct in hashes), [(2, 1)] * 3)

    def test_an_unreadable_research_run_lets_the_segments_before_it_seal(self):
        """#4552 doctor check: a participant's run is read when its segment starts, so one that cannot be replayed
        raises there and the segment started before it seals, as before. #5311: one that refuses (here its image's
        effective configuration differs) does not stop the other participants' holdouts; each refusal is reported,
        its segments stay left with every one that waits for the gate, `line history` exits 1 and the line still refuses to close."""
        world = self.world("history-unreadable")
        line = world.line["line"]
        stored_runner_argv = history.reproduce.stored_runner_argv
        unreadable = world.conn.rows("SELECT MIN(trial_id) FROM trial WHERE purpose = 'research'")[0][0]  # the second by Sharpe
        error: BaseException = RuntimeError("unreadable run")

        def refusing(stored, *args):
            if stored["trial"]["trial_id"] == unreadable:
                raise error
            return stored_runner_argv(stored, *args)
        self.enterContext(patch.object(history.reproduce, "stored_runner_argv", refusing))
        with self.assertRaises(RuntimeError):
            run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(1))
        self.assertEqual(len(self.sealed(world)), 1, "the segment started before the refusing one sealed")
        error = Refusal("REPRODUCTION_CONFIG_DIFFERS", "the image gives another effective configuration")
        done = run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(1))
        self.assertEqual((len(done["ran"]), done["left"]), (0, 5),
                         "the gate reads every holdout, so no other segment starts while one has no run")
        self.assertEqual([(item["run"], item["segment"], item["code"]) for item in done["refused"]],
                         [(unreadable, "holdout", "REPRODUCTION_CONFIG_DIFFERS")])
        days = (date(2025, 11, 1), date(2026, 4, 1), MARKET_DAYS[2])
        self.assertEqual(refused(close_line, world.profile, line, b"summary", days).code,
                         "HISTORY_INCOMPLETE")
        with (patch.object(research_commands, "research_profile", lambda _: world.profile),
              patch.object(research_commands.profiles, "market", lambda _: world.market),
              replay_seams.use(memory=self.memory(1))):
            again, code = research_commands.line_history(SimpleNamespace(market=None, market_day=MARKET_DAY,
                                                                         line=line, limit=None, runtime=None))
        self.assertEqual((code, len(again["refused"])), (1, 1), "line history exits 1 while one refuses")

    def test_a_segment_every_source_fails_on_its_inputs_seals_each_run_and_the_line_closes(self):
        """#5297 (「按主方案实现」 2026-12-12, replacing the #4552 hold): when every participant's run of a segment fails
        on the same input finding, each still replays and seals its invalid run, so the line closes on them."""
        world = self.world("history-shared-failure", returns=([0.002, -0.001], [0.003, -0.001], [0.001, 0.0]))
        export = world.market.export_catalogs
        # The export derives the contract's termination from where its data ends, as the removed hold required.
        episode = market_lifecycle.derived_episode("AAAUSDT", "AAAUSDT-PERP.BINANCE", 1786752000 * 10**9)

        def ending(*args, **kwargs):
            done = export(*args, **kwargs)
            receipt = done["receipts"].get("AAAUSDT")
            if receipt is not None:
                receipt["pieces"][0]["episode"] = episode
                (Path(done["root"]) / "AAAUSDT" / "export.json").write_text(json.dumps(receipt))
            return done
        self.enterContext(patch.object(world.market, "export_catalogs", ending))
        line = world.line["line"]
        world.scenario = {"returns": [0.002, -0.001], "audit_passed": False, "audit_exit": 1,
                          "findings": ["POSITION_OPEN_AT_TERMINATION: AAAUSDT-PERP.BINANCE position P-1 (S-1, A-1) "
                                       "holds 1 before 2026-02-15T09:00:00+00:00 (derived from the data end)"]}
        first = run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(1))
        self.assertEqual((len(first["ran"]), first["left"]), (9, 0), "three participants by three segments ran")
        self.assertNotIn("held", first)
        self.assertTrue(all(item["status"] == "invalid" for item in first["ran"]))
        # A past segment's export is the same at a later market day, so a hold on it could never lift (#5297).
        world.market.market_days["2026-04-01"] = world.market.market_days[MARKET_DAY]
        again = run_history(world.profile, world.market, "2026-04-01", line, memory=self.memory(1))
        self.assertEqual((again["ran"], [item["skipped"]["reason"] for item in again["skipped"]]),
                         ([], ["RERUN_UNCHANGED"] * 9), "a later day exports the same inputs and repeats nothing")
        closed = research_commands.line_close(world.profile, line, b"summary", world.market)
        self.assertEqual(closed["line"], line)

    def test_a_rerun_that_cannot_change_is_skipped_and_reported(self):
        """#4552 (「都授权」 2026-12-05, narrowing 20261120-03): an invalid segment whose export, image and configuration
        all equal its invalid run's, which ran to its end, is not replayed again but reported as skipped; the line
        closes on its invalid runs as before."""
        world = self.world("history-skipped")
        line = world.line["line"]
        world.scenario = {"returns": [0.002, -0.001], "audit_passed": False, "audit_exit": 1,
                          "findings": ["ORDER_FILL_MISMATCH: O-1 fill F-1 differs"]}
        first = run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(3))
        self.assertEqual(len(first["ran"]), 6)
        self.assertTrue(all(item["status"] == "invalid" for item in first["ran"]))
        world.scenario = {"returns": [0.002, -0.001]}  # a rerun would pass: it is not run
        again = run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(3))
        self.assertEqual((again["ran"], len(again["skipped"]), again["invalid_left"]), ([], 6, 0))
        invalid = {item["history_trial_id"] for item in first["ran"]}
        for item in again["skipped"]:
            reason = item["skipped"]
            self.assertEqual(reason["reason"], "RERUN_UNCHANGED")
            self.assertIn(reason["history_trial_id"], invalid)
            stored = world.conn.one("SELECT export_sha256, comparable_config_sha256 FROM trial WHERE trial_id = %s",
                                    (reason["history_trial_id"],))
            self.assertEqual((reason["export_sha256"], reason["comparable_config_sha256"]),
                             (stored["export_sha256"], stored["comparable_config_sha256"]))
        with patch.object(history, "running_trials", lambda ledger: set()):
            found = history.progress(world.profile, world.market, line)
        self.assertEqual((found["invalid"], found["left"], found["work_left_seconds"]), (6, 0, None))
        self.assertIn("`line close", found["next_actions"][0], "invalid runs leave nothing to resume")
        days = (date(2025, 11, 1), date(2026, 4, 1), MARKET_DAYS[2])
        closed = close_line(world.profile, line, b"summary", days)  # a skipped pair keeps its invalid run
        self.assertEqual(closed["line"], line)

    def images(self, **accounts) -> dict[str, str]:
        """Runtime images by name, `own` the one runs are on by default, each giving its `accounts` keys in place of
        the stand-in's; returns their references."""
        own = dict(replay_world.IDENTITY)
        found = {name: own if name == "own" else {
            **own, "image_digest": f"sha256:{index:064x}",
            "image_ref": own["image_ref"].rsplit("@", 1)[0] + f"@sha256:{index:064x}"}
            for index, name in enumerate(accounts)}
        by_ref = {identity["image_ref"]: name for name, identity in found.items()}

        def inspect(identity, argv, inputs, *_):
            shown = replay_world.windowed_stand_in(identity, argv, inputs)
            effective = shown["effective_config"]
            return {**shown, "effective_config": {**effective, "account": {
                **effective["account"], **accounts[by_ref[identity["image_ref"]]]}}}
        self.enterContext(registration_seams.use(
            resolve_runtime=lambda ref: {**found[by_ref.get(ref, ref or "own")],
                                         "build_revision": replay_world.BUILD_REVISION},
            probe_runtime=lambda identity, argv: inspect(identity, argv, {
                "symbols": argv[argv.index("--symbols") + 1:][:1], "root": "/inputs/market"}),
            require_main_build=lambda identity, inspection: replay_world.BUILD_REVISION))
        self.enterContext(patch.object(replay_world, "inspect_stand_in", inspect))
        return {name: identity["image_ref"] for name, identity in found.items()}

    def moved_world(self, name, own="DefaultFillModel", struck=True):
        """(world, line, image references, run): a line whose candidates ran on `own`, the first segment of its test
        invalid for the defect when `struck`."""
        self.enterContext(patch.dict(ACCOUNT, {"bar_execution": True, "fill_model": own}))
        world = ReplayWorld(name)
        self.addCleanup(world.close)
        refs = self.images(own={}, fixed={"fill_model": "MinuteFillModel"},
                           later={"fill_model": "MinuteFillModel"}, defective={},
                           other={"fill_model": "MinuteFillModel", "queue_position": "changed"})
        self.enterContext(patch.object(room, "reservation", lambda *_: STAGE_MEMORY_BYTES))
        registration, grid = registered_grid(world, ["first", "second"])
        for daily in ([0.002, -0.001], [0.003, -0.001]):
            world.scenario = {"returns": daily}
            entry.run(world.profile, world.market, MARKET_DAY, grid.pop(0), None, RUNNER_ARGV, registration=registration)
        line = world.line["line"]

        def run(runtime=None, limit=None):
            return run_history(world.profile, world.market, MARKET_DAY, line, limit, runtime, memory=self.memory(1))
        if struck:
            world.scenario = {"returns": [0.002, -0.001], "audit_passed": False, "audit_exit": 1,
                              "findings": ["FILL_ABOVE_BAR_VOLUME: order O-1 filled 2, bar volume 1"]}
            self.assertEqual([item["status"] for item in run(limit=1)["ran"]], ["invalid"])
        world.scenario = {"returns": [0.002, -0.001]}
        return world, line, refs, run

    def read(self, world, line):
        return report_history.research_history(world.profile, lambda: world.market, line=line)["lines"][0]

    def test_in_the_image_a_line_keeps_its_image_across_a_pair_change(self):
        """In the service image a line that moved resumes on the image it moved to, whatever runtime the release now
        pairs with, and an image whose build paired none runs no segment."""
        world, line, refs, run = self.moved_world("history-pair-change")
        run()  # every segment on the runs' own image first, so the control the moved test also replays there is read
        first = run("fixed", limit=1)["ran"]
        with in_image(None):
            self.assertEqual(refused(run).code, "RUNTIME_UNPAIRED")
        with in_image(refs["later"]):
            rest = run()["ran"]
        images = world.conn.rows_in("SELECT DISTINCT image_ref FROM trial WHERE trial_id IN ()",
                                    [item["history_trial_id"] for item in first + rest])
        self.assertEqual([ref for ref, in images], [refs["fixed"]], "the line keeps the image it moved to")

    def test_a_line_moves_whole_to_a_corrected_image(self):
        """#5317 (owner 2026-12-17: 「按方案做」): every segment of every candidate, passed ones too, is replayed on the
        corrected image, the earlier runs are superseded, and the line closes on the new ones alone."""
        world, line, refs, run = self.moved_world("history-moved")
        self.assertEqual(len(run()["ran"]), 5)
        self.assertEqual([item["skipped"]["reason"] for item in run()["skipped"]], ["RERUN_UNCHANGED"],
                         "the same image repeats the defect")
        self.assertIsNone(self.read(world, line)["image"])
        first = run("fixed", limit=1)["ran"]
        days = (date(2025, 11, 1), date(2026, 4, 1), MARKET_DAYS[2])
        self.assertEqual(refused(close_line, world.profile, line, b"summary", days).code,
                         "HISTORY_INCOMPLETE")
        part = self.read(world, line)
        self.assertEqual(sorted(len(row["cells"]) for row in part["rows"]), [0, 1], "no reading of the earlier image")
        rest = run()["ran"]  # without --runtime it resumes on the image it moved to
        self.assertEqual(len(first + rest), 6, "the passed segments too; each run's own control is kept")
        images = world.conn.rows_in("SELECT DISTINCT image_ref FROM trial WHERE trial_id IN ()",
                                    [item["history_trial_id"] for item in first + rest])
        self.assertEqual([ref for ref, in images], [refs["fixed"]])
        whole = self.read(world, line)
        self.assertEqual(whole["image"], refs["fixed"])
        for row in whole["rows"]:
            self.assertEqual([len(cell["superseded"]) for cell in row["cells"]], [1, 1, 1])
            self.assertIs(row["control_reproduces"], True, "read from the control on the run's own image")
            self.assertNotIn("control", row["summary"]["missing"])
        self.assertEqual(run()["ran"], [])
        self.assertEqual(close_line(world.profile, line, b"summary", days)["line"], line)

    def test_a_moved_test_needs_both_controls(self):
        world, line, _, run = self.moved_world("history-moved-controls")
        done = run("fixed")["ran"]  # moved before any control ran: each run's own image still replays the period
        self.assertEqual(sorted(item["segment"] for item in done).count("development on the run's own image"), 2)
        self.assertEqual(len(done), 8)
        (latest,) = world.conn.rows("SELECT MAX(trial_id) FROM trial WHERE purpose = 'history' AND image_ref = %s AND "
                                    "trade_start = '2026-01-01'", (self.read(world, line)["image"],))[0]
        trials = lines.history_trials

        def failed(conn, line_id):
            return [{**row, "status": "invalid"} if row["trial_id"] == latest else row for row in trials(conn, line_id)]
        with patch.object(lines, "history_trials", failed):
            rows = self.read(world, line)["rows"]
        self.assertEqual(sorted("control" in row["summary"]["missing"] for row in rows), [False, True])

    def test_a_move_is_refused_whole_before_any_trial(self):
        """An image that cannot carry every candidate would leave the line half moved, with no way back: no trial."""
        world, _, _, run = self.moved_world("history-move-refused")
        self.assertEqual(refused(run, "other").code, "REPRODUCTION_CONFIG_DIFFERS", "another difference")
        self.assertEqual(refused(run, "defective").code, "REPRODUCTION_CONFIG_DIFFERS", "the same defect")
        with registration_seams.use(require_main_build=registration_seams.DEFAULT.require_main_build):
            self.assertEqual(refused(run, "fixed").code, "RUNTIME_NOT_MAIN", "no image of this repository")
        with patch.object(report_history, "candidates", lambda *_: ([], [])):
            self.assertEqual(refused(run, "other").code, "REPRODUCTION_CONFIG_DIFFERS",
                             "a participant left out today may return: every one is checked")
        self.assertEqual(len(lines.history_trials(world.conn, world.line["line_id"])), 1, "the run before the move")

    def test_a_line_moves_once(self):
        world, line, refs, run = self.moved_world("history-moved-once")
        planned = lines.history_plan

        def behind(*args, **kwargs):
            """Another `line history --runtime` moves the line once this one has checked and planned its own (from
            another kernel, which the line's lock does not reach)."""
            found = planned(*args, **kwargs)
            with (patch.object(lines, "history_plan", planned),
                  patch.object(history, "_line_lock", lambda *_: contextlib.nullcontext())):
                run("fixed", limit=1)
            return found
        with patch.object(lines, "history_plan", behind):
            late = run("later")
        self.assertEqual({item["code"] for item in late["refused"]}, {"HISTORY_IMAGE_FIXED"}, "checked in the write")
        self.assertEqual({row["image_ref"] for row in lines.history_trials(world.conn, world.line["line_id"])},
                         {refs["fixed"], refs["own"]}, "the third image has no trial")
        self.assertEqual(self.read(world, line)["image"], refs["fixed"])
        self.assertEqual(refused(run, "later").code, "HISTORY_IMAGE_FIXED")
        self.assertEqual(refused(run, "own").code, "HISTORY_IMAGE_FIXED")
        self.assertEqual(len(run("fixed", limit=1)["ran"]), 1)

    def test_a_line_without_the_defect_does_not_move(self):
        _, _, _, run = self.moved_world("history-not-moved", own="MinuteFillModel")
        self.assertEqual(refused(run, "fixed").code, "HISTORY_IMAGE_UNNEEDED")

    def test_a_test_that_read_whole_is_not_read_again(self):
        """A move after a complete test with nothing the defect struck would be a second draw of a known verdict."""
        _, _, _, run = self.moved_world("history-move-unstruck", struck=False)
        self.assertEqual(refused(run, "fixed").code, "HISTORY_IMAGE_UNNEEDED", "before any history run")
        self.assertEqual({item["status"] for item in run()["ran"]}, {"passed"})
        self.assertEqual(refused(run, "fixed").code, "HISTORY_IMAGE_UNNEEDED")

    def test_a_rerun_sealed_after_the_line_closed_is_refused(self):
        """#5299: `line close` lands while a rerun of an invalid segment is between its container and its seal; the
        seal refuses LINE_ENDED in its own write, so no history run is stored after the line's line_close row."""
        world = self.world("history-close-during-rerun")
        line = world.line["line"]
        world.scenario = {"returns": [0.002, -0.001], "audit_passed": False, "audit_exit": 1,
                          "findings": ["ORDER_FILL_MISMATCH: O-1 fill F-1 differs"]}
        first = run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(1))
        self.assertTrue(first["ran"] and all(item["status"] == "invalid" for item in first["ran"]))
        days = (date(2025, 11, 1), date(2026, 4, 1), MARKET_DAYS[2])
        execute = entry.execute

        def closing(*args, **kwargs):
            done = execute(*args, **kwargs)
            close_line(world.profile, line, b"summary", days)  # every segment has a run: it closes
            return done
        world.scenario = {"returns": [0.002, -0.001]}
        with rerun_differs(), patch.object(entry, "execute", closing):
            with contextlib.suppress(Refusal):
                run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(1))
        late = world.conn.rows("SELECT r.trial_id FROM run r JOIN trial t ON t.trial_id = r.trial_id "
                               "WHERE t.purpose = 'history' AND r.trial_id NOT IN %s", ([item["history_trial_id"]
                                                                                        for item in first["ran"]],))
        self.assertEqual(late, [], "no history run is sealed onto the closed line")

    def test_a_research_run_sealed_after_the_line_closed_is_refused(self):
        """#5299 (change check): a research trial bound before the line's closing began, still running when
        `line history` and `line close` land, refuses LINE_ENDED at its seal and so joins no closed line's test."""
        world = ReplayWorld("history-close-during-research")
        self.addCleanup(world.close)
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        self.enterContext(patch.object(room, "reservation", lambda *_: STAGE_MEMORY_BYTES))
        registration, refs = registered_grid(world, ["first", "second", "third"])
        world.scenario = {"returns": [0.002, -0.001]}
        for ref in refs[:2]:
            entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
        line = world.line["line"]
        days = (date(2025, 11, 1), date(2026, 4, 1), MARKET_DAYS[2])
        execute = entry.execute

        def closing(*args, **kwargs):
            done = execute(*args, **kwargs)
            with patch.object(entry, "execute", execute):
                history.run_history(world.profile, world.market, MARKET_DAY, line)
                close_line(world.profile, line, b"summary", days)
            return done
        # Room for a segment beside the research run's own reservation, which it holds while the test runs.
        with patch.object(entry, "execute", closing), replay_seams.use(memory=self.memory(2)):
            caught = refused(entry.run, world.profile, world.market, MARKET_DAY, refs[2], None, RUNNER_ARGV,
                             registration=registration)
        self.assertEqual(caught.code, "LINE_ENDED")
        line_id = world.conn.one("SELECT line_id FROM line_close")["line_id"]
        self.assertEqual(len(lines.history_participants(world.conn, line_id)), 2, "the closed line's test is unchanged")

    def test_a_run_that_never_judged_the_strategy_reruns_and_recovers(self):
        """#4552 doctor check: a Docker client exiting 125 seals a completed outcome with no reports; the rerun on the
        same export, image and configuration still runs, and passes."""
        world = self.world("history-host-failure")
        line = world.line["line"]
        world.scenario = {"returns": [0.002, -0.001], "skip_reports": True, "native_exit": 125}
        first = run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(3))
        self.assertTrue(first["ran"] and all(item["status"] == "invalid" for item in first["ran"]))
        world.scenario = {"returns": [0.002, -0.001]}
        again = run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(3))
        self.assertEqual((again["skipped"], [item["status"] for item in again["ran"]]), ([], ["passed"] * 6))

    def test_a_rerun_runs_when_anything_differs_or_the_run_did_not_settle(self):
        run = "ghcr.io/x/y@sha256:" + "a" * 64
        replaced = {"export_sha256": "e" * 64, "image_digest": "sha256:" + "a" * 64,
                    "comparable_config_sha256": history.trials.comparable_config_sha256(config()),
                    "failure_reasons": [{"code": "AUDIT_FINDINGS", "message": "", "locator": "x"}]}
        item = {"done": 7}
        self.assertEqual(history._unchanged(item, run, replaced, "e" * 64, config())["reason"], "RERUN_UNCHANGED")
        self.assertIsNone(history._unchanged(item, run, None, "e" * 64, config()), "no invalid run")
        self.assertIsNone(history._unchanged(item, run, replaced, "f" * 64, config()), "another export")
        other = "ghcr.io/x/y@sha256:" + "b" * 64
        self.assertIsNone(history._unchanged(item, other, replaced, "e" * 64, config()), "another image")
        self.assertIsNone(history._unchanged(item, run, replaced, "e" * 64, {**config(), "execution_bar_minutes": 60}),
                          "another configuration")
        for code in history.UNSETTLED:
            unsettled = {**replaced, "failure_reasons": [*replaced["failure_reasons"],
                                                         {"code": code, "message": "", "locator": None}]}
            self.assertIsNone(history._unchanged(item, run, unsettled, "e" * 64, config()), code)
        never = {**replaced, "failure_reasons": [{"code": code, "message": "", "locator": None} for code in (
            "NATIVE_EXIT_NONZERO", "AUDIT_NOT_RUN", "AUDIT_RESULT_MISSING", "SUMMARY_MISSING", "FINGERPRINT_MISSING")]}
        self.assertIsNone(history._unchanged(item, run, never, "e" * 64, config()),
                          "a stage that exited without judging the strategy (Docker 125, a memory kill) reruns")

    def test_segments_reserving_their_derived_bound_share_one_stage_limit(self):
        """#4551: on room for one 16 GiB stage, segments whose research runs bound them far lower run together; a
        research run recorded as a quote replay, which no measurement bounds, reserves the whole limit and runs
        alone."""
        found = {}
        for quotes in (False, True):
            world = self.world(f"history-derived-{quotes}", reserve=False)
            record: list[int] = []
            recorded = SimpleNamespace(recorded_coverage=execution.recorded_coverage, recorded_inputs=lambda coverage: {
                **execution.recorded_inputs(coverage), "tracks": ("quote",) * quotes})
            probes, probe, said = [], registration_seams.current.inspect_runtime, set()
            with (replay_seams.use(run=self.at_once(record, overlap=not quotes)),
                  registration_seams.use(inspect_runtime=lambda *args: probes.append(args[3]) or said.add(args[4]) or probe(*args)),
                  patch.object(history, "execution", recorded)):
                done = run_history(world.profile, world.market, MARKET_DAY, world.line["line"],
                                           memory=self.memory(1))
            limits = {spec["memory"] for spec in world.commands[-18:]}
            self.assertEqual(set(probes), limits, "#6254: a segment's identity probe is limited to its reservation too")
            self.assertEqual(said, {(room.label(world.profile), limit) for limit in limits},
                             "#6265: and says the segment's reservation as its stages do")
            found[quotes] = (len(done["ran"]), max(record), limits)
        self.assertEqual(found[True], (6, 1, {STAGE_MEMORY_BYTES}), "a quote replay alone, at the whole limit")
        ran, most, limits = found[False]
        self.assertEqual(ran, 6)
        self.assertGreater(most, 1, "bars segments bounded far below the limit run several at once")
        self.assertTrue(limits and max(limits) * most <= STAGE_MEMORY_BYTES,
                        "each stage is limited to its reservation, so those running never exceed the room")

    def test_a_segment_killed_at_its_lower_limit_is_replayed_at_once_at_the_whole_limit(self):
        """#4551: the killed attempt seals no run, so a later call would see the segment as never run and give it the
        same limit; the same call replays it at the stage limit instead, and every segment seals."""
        world = self.world("history-killed", reserve=False)
        inner, killed = replay_seams.current.run, []

        def run(*args):
            if not killed:
                killed.append(True)
                raise replay_seams.MemoryLimit(137)
            return inner(*args)
        with replay_seams.use(run=run):
            done = run_history(world.profile, world.market, MARKET_DAY, world.line["line"],
                                       memory=self.memory(1))
        self.assertEqual(len(done["ran"]), 6)
        self.assertTrue(all(item["status"] == "passed" for item in done["ran"]))
        first = world.commands[-19]  # the killed native stage, then the stages of six segments
        retried = [spec for spec in world.commands[-18:] if spec["memory"] == STAGE_MEMORY_BYTES]
        self.assertLess(first["memory"], STAGE_MEMORY_BYTES)
        self.assertEqual(len(retried), 3, "the killed segment's three stages again, at the whole limit")

    def test_a_failing_segment_lets_the_others_seal_and_a_rerun_resumes(self):
        world = self.world("history-resume")
        line = world.line["line"]
        export, failed, started = world.market.export_catalogs, threading.Event(), threading.Barrier(2)

        def flaky(market_day, symbols, start_ns, end_ns, *args, **kwargs):
            if not failed.is_set():
                with contextlib.suppress(threading.BrokenBarrierError):
                    # the three segments room admits have started (the first two share one export); the barrier
                    # picks one of the two exports to fail
                    if started.wait(timeout=10) == 0:
                        failed.set()
                        raise RuntimeError("export failed")
            return export(market_day, symbols, start_ns, end_ns, *args, **kwargs)
        run_history(world.profile, world.market, MARKET_DAY, line, limit=2, memory=self.memory(3))  # the holdouts
        with patch.object(world.market, "export_catalogs", flaky):
            with self.assertRaises(RuntimeError):
                run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(3))
        sealed = len(self.sealed(world))
        self.assertEqual(sealed, 2 + 2, "the two segments started beside the failing one sealed; none started after it")
        rest = run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(3))
        self.assertEqual((len(rest["ran"]), rest["left"], len(self.sealed(world))), (2, 0, 6),
                         "a rerun replays only the segments without a run")
        self.assertEqual(run_history(world.profile, world.market, MARKET_DAY, line, memory=self.memory(3))["ran"],
                         [], "and nothing once each has one")


class HoldoutFirstTests(unittest.TestCase):
    """The holdouts replay first and a candidate whose holdout fails its gate goes no further (owner 2026-12-24: 「同意」,
    closing-holdout-first-20261224.zh.md): two candidates over 2023-12 to 2026-07, five segments each."""

    world, memory = ConcurrentHistoryTests.world, staticmethod(ConcurrentHistoryTests.memory)

    def setUp(self):
        self.enterContext(patch.object(lines, "holdout_end", lambda dev_end: date(2026, 8, 1)))  # the market's end
        self.w = self.world("history-first", market=YearsMarket({MARKET_DAY: months_rows(YEARS_MONTHS)}))
        self.line = self.w.line["line"]
        self.bad, self.good = [sha for (sha,) in self.w.conn.rows(
            "SELECT source_sha256 FROM trial WHERE purpose = 'research' ORDER BY trial_id")]
        self.deflated = {self.good: 0.8, self.bad: 0.3}  # each holdout's deflated Sharpe with prior trials
        real = report_history._discount

        def discount(holdouts, returns, prior):
            return {sha: (None, None) if trial is None else (0.9, self.deflated[sha])
                    for sha, trial in holdouts.items()}, real(holdouts, returns, prior)[1]
        self.enterContext(patch.object(report_history, "_discount", discount))

    def run_test(self, limit=None):
        return run_history(self.w.profile, self.w.market, MARKET_DAY, self.line, limit, memory=self.memory(3))

    def progress(self):
        with patch.object(history, "running_trials", lambda ledger: set()):
            return history.progress(self.w.profile, self.w.market, self.line)

    def close(self):
        return research_commands.line_close(self.w.profile, self.line, b"summary", self.w.market)

    def rows(self, holdout=True):
        found = report_history.research_history(self.w.profile, lambda: self.w.market, line=self.line)
        (line,) = (found if holdout else report_history.without_holdout(found))["lines"]
        return line, {row["source_sha256"]: row for row in line["rows"]}

    def left(self, *missing):
        """The line refuses to close, naming the segments `missing` ((source, label))."""
        caught = refused(self.close)
        self.assertEqual((caught.code, sorted(caught.missing)),
                         ("HISTORY_INCOMPLETE", sorted(f"{sha[:12]}:{label}" for sha, label in missing)))

    def failed(self, days):
        """The candidates whose holdout fails its gate on `days`."""
        line_id = self.w.line["line_id"]
        return report_history.failed_holdouts(self.w.conn, line_id, days, report_history.qualified(self.w.conn, line_id))

    REST = ("2023-01", "2024-01", "2025-01", "development")

    def rest(self, *sources):
        return [(sha, label) for sha in sources for label in self.REST]

    def test_a_candidate_whose_holdout_failed_is_replayed_no_further_and_the_line_closes(self):
        done = self.run_test()
        self.assertEqual([item["segment"] for item in done["ran"]], ["holdout", "holdout", *self.REST], "holdouts first")
        self.assertEqual({item["source_sha256"] for item in done["ran"][2:]}, {self.good})
        self.assertEqual((done["left"], done["invalid_left"], done["not_run"]), (0, 0, 4))
        self.assertEqual(self.run_test()["ran"], [], "nothing is left")
        line, rows = self.rows()
        self.assertEqual(line["progress"], {"segments": 6, "with_run": 6, "invalid": 0, "not_run": 4})
        bad, good = rows[self.bad], rows[self.good]
        self.assertEqual((bad["not_run"], [cell["kind"] for cell in bad["cells"]], bad["control_reproduces"]),
                         (list(self.REST), ["holdout"], None), "not run: no cell, no reproduction claimed")
        summary = bad["summary"]
        self.assertEqual((summary["passes"], summary["judged_on"], summary["missing"], summary["veto"]["passes"],
                          summary["veto"]["whole_years"], summary["veto"]["worst_annual_return"]),
                         (False, "holdout", [], None, 0, None), "the veto neither passes, fails nor reads zero")
        self.assertEqual((good["not_run"], good["summary"]["passes"], good["control_reproduces"]), ([], True, True))
        self.assertEqual(refused(report_history.require_unfalsified, self.w.conn, self.bad, self.w.market).code,
                         "CANDIDATE_FALSIFIED")
        self.assertEqual(report_history.require_unfalsified(self.w.conn, self.good, self.w.market)["judged_on"],
                         "development and veto and holdout")
        ranges = testing.line_testing(self.w.profile, self.line)["deflated_sharpe"]
        self.assertEqual([row["summary"]["development"] for row in (bad, good)], [
            {"deflated_sharpe": ranges[str(row["run"])]["effective_trials"],
             "passes": ranges[str(row["run"])]["development_passes"]} for row in (bad, good)], "`research status`'s gate")
        self.assertEqual(self.close()["line"], self.line)

    def test_without_the_holdout_nothing_shows_whose_failed(self):
        self.run_test()
        line, rows = self.rows(holdout=False)
        bad, good = ({key: value for key, value in rows[sha].items() if key not in
                      ("source_sha256", "candidate", "run", "development")} for sha in (self.bad, self.good))
        self.assertEqual(bad, good, "which segments a candidate has would tell")
        self.assertEqual((line["withheld"], line["next_actions"], line["progress"]),
                         (["control", "holdout", "veto"], [], None), "a count of what was not run would tell too")
        self.deflated[self.bad] = 0.5  # nobody fails: the veto and the control show as ever
        self.run_test()
        self.assertEqual(sorted(cell["kind"] for cell in self.rows(holdout=False)[1][self.bad]["cells"]),
                         ["control", "veto", "veto", "veto"])

    def test_progress_says_the_most_it_can_take_until_every_holdout_has_a_run(self):
        self.run_test(1)
        found = self.progress()
        self.assertEqual({key: found[key] for key in ("total", "holdouts_left", "not_run", "passed", "left")},
                         {"total": 10, "holdouts_left": 1, "not_run": 0, "passed": 1, "left": 9})
        self.assertIn("the most it can take", found["next_actions"][-1])
        self.run_test(1)
        found = self.progress()
        self.assertEqual({key: found[key] for key in ("total", "holdouts_left", "not_run", "passed", "left")},
                         {"total": 6, "holdouts_left": 0, "not_run": 4, "passed": 2, "left": 4})
        self.assertEqual(found["work_left_seconds"], 4 * found["mean_segment_seconds"])
        self.assertEqual((len(self.run_test()["ran"]), self.progress()["left"]), (4, 0), "the next call resumes")

    def test_nobody_has_failed_while_a_holdout_has_no_run(self):
        done = self.run_test(1)
        self.assertEqual(([item["segment"] for item in done["ran"]], done["left"], done["not_run"]), (["holdout"], 9, 0))
        ran = done["ran"][0]["source_sha256"]
        (other,) = {self.bad, self.good} - {ran}
        for value in (0.1, 0.9):  # a gate read now would fail it, or pass it
            self.deflated[ran] = value
            self.left((other, "holdout"), *self.rest(self.bad, self.good))
            row = self.rows()[1][ran]
            self.assertEqual((row["not_run"], row["summary"]["holdout"]["passes"], row["summary"]["missing"][-1],
                              row["summary"]["holdout"]["deflated_sharpe_with_prior_trials"]), ([], None, "other holdouts", None))
        self.assertIn(f"{self.line}: other holdouts", refused(
            report_history.require_unfalsified, self.w.conn, ran, self.w.market).missing, "nor is it admitted to Live")

    def test_a_source_that_regains_its_evidence_after_the_line_closed_blocks_nobody(self):
        """No holdout can run any more, so waiting for its own would leave the line undecided for good."""
        (trial_id,), = self.w.conn.rows("SELECT trial_id FROM trial WHERE purpose = 'precheck' AND source_sha256 = %s",
                                        (self.bad,))
        precheck.record_review(self.w.profile, self.w.review_body(
            trial_id, "failed", causal={"status": "failed", "note": "resolved later"}), "reviewer-z")
        self.run_test()
        self.close()
        with patch.object(precheck, "review_records", lambda *args: []):
            line, rows = self.rows()
            self.assertEqual((line["participants"], rows[self.bad]["cells"], rows[self.bad]["summary"]["missing"][-1]),
                             (2, [], "holdout"))
            self.assertEqual(report_history.require_unfalsified(self.w.conn, self.good, self.w.market)["line"], self.line)

    def test_a_segment_missing_for_any_other_reason_still_refuses_the_close(self):
        self.run_test(2)  # the holdouts alone
        self.left(*self.rest(self.good))
        self.run_test(3)
        self.left((self.good, "development"))
        self.deflated[self.bad] = None
        self.left((self.good, "development"), *self.rest(self.bad))
        self.deflated[self.bad] = 0.5  # the gate itself passes
        self.left((self.good, "development"), *self.rest(self.bad))
        self.deflated[self.bad] = 0.3
        days = report_history.market_days(self.w.market)
        failed = self.failed(days)
        self.assertEqual(failed, {self.bad})
        with patch.object(lines, "holdout_end", lambda dev_end: date(2026, 9, 1)):  # the market ends inside the holdout
            self.assertEqual(self.failed(days), set(),
                             "a holdout replayed in part fails nobody")

    def test_an_invalid_holdout_fails_nobody_and_a_damaged_one_refuses(self):
        self.w.scenario = {"returns": [0.002, -0.001], "audit_passed": False, "audit_exit": 1}
        first = self.run_test(1)["ran"][0]
        self.assertEqual(first["status"], "invalid")
        self.deflated[first["source_sha256"]] = 0.1
        self.w.scenario = {"returns": [0.002, -0.001]}
        self.run_test(1)
        failed = {sha for sha, value in self.deflated.items() if value < 0.5} - {first["source_sha256"]}
        self.left(*self.rest(*({self.bad, self.good} - failed)))
        with patch.object(report_history, "_readings", side_effect=Refusal("LEDGER_CORRUPT", "damaged bytes")):
            self.assertEqual(refused(self.close).code, "LEDGER_CORRUPT", "a holdout that cannot be read excuses nothing")

    def test_a_holdout_that_lost_the_whole_account_has_no_deflated_sharpe(self):
        """#6444: past zero a further loss reads as a gain, so its deflated Sharpe could pass the gate."""
        self.w.scenario = {"returns": [0.002, -1.5, 0.003]}
        ruined = self.run_test(1)["ran"][0]["source_sha256"]
        self.w.scenario = {"returns": [0.002, -0.001]}
        for value in (0.9, 0.1):  # what the formula gives for it decides nothing either way
            self.deflated[ruined] = value
            self.run_test()
            line, rows = self.rows()
            summary = rows[ruined]["summary"]
            self.assertEqual((summary["holdout"]["passes"], summary["holdout"]["deflated_sharpe"], summary["missing"],
                              line["discount"]["trials"]), (None, None, ["holdout deflated Sharpe"], 2))
            self.assertEqual(refused(report_history.require_unfalsified, self.w.conn, ruined, self.w.market).code,
                             "HISTORY_UNDECIDED")
        (other,) = {self.bad, self.good} - {ruined}
        self.deflated[other] = 0.8
        self.run_test()
        real, (before, rows) = report_history._readings, self.rows()
        (holdout,) = (cell["trial_id"] for cell in rows[other]["cells"] if cell["kind"] == "holdout")
        # #6476: at zero by the mark and above it again at the day's end, so its daily returns stay usable
        for drawdown, value, expected in ((0.999, 0.8, (True, [])), (1.0, 0.8, (None, ["holdout deflated Sharpe"])),
                                          (1.0, 0.3, (False, []))):
            def readings(*args, drawdown=drawdown):
                found = real(*args)
                found[0][holdout]["measures"]["mark_max_drawdown"] = drawdown
                return found
            self.deflated[other] = value
            with self.subTest(drawdown=drawdown, value=value), patch.object(report_history, "_readings", readings):
                line, found = self.rows()
                self.assertEqual((found[other]["summary"]["passes"], found[other]["summary"]["missing"]), expected)
                self.assertEqual((line["discount"], found[ruined]), (before["discount"], rows[ruined]),
                                 "its look still counts for the others")
                if expected[0] is None:
                    self.assertEqual(refused(report_history.require_unfalsified, self.w.conn, other, self.w.market).code,
                                     "HISTORY_UNDECIDED", "nor is it admitted to Live")

    def test_a_gate_that_moves_later_asks_for_the_segments_and_the_next_call_replays_them(self):
        self.run_test()
        self.deflated[self.bad] = 0.6  # as when a participant loses its economic evidence
        self.assertIsNone(self.rows()[1][self.bad]["summary"]["passes"], "never a pass on what was not run")
        self.left(*self.rest(self.bad))
        self.assertEqual({item["source_sha256"] for item in self.run_test()["ran"]}, {self.bad})
        self.close()

    def test_a_holdout_replayed_again_that_moves_the_gate_gets_its_segments_in_the_same_call(self):
        self.w.scenario = {"returns": [0.002, -0.001], "audit_passed": False, "audit_exit": 1}
        invalid = self.run_test(1)["ran"][0]
        (other,) = {self.bad, self.good} - {invalid["source_sha256"]}
        self.w.scenario = {"returns": [0.002, -0.001]}
        discount = report_history._discount

        def moving(holdouts, returns, prior):  # the other passes only beside a second reading
            found, line = discount(holdouts, returns, prior)
            return {**found, other: (0.9, 0.8 if holdouts[invalid["source_sha256"]] is not None else 0.2)}, line
        self.deflated[invalid["source_sha256"]] = 0.8
        with patch.object(report_history, "_discount", moving), rerun_differs():
            done = self.run_test()
            self.assertEqual((len(done["ran"]), done["left"], done["not_run"]), (1 + 4 + 1 + 4, 0, 0))
            self.assertEqual([item["source_sha256"] for item in done["ran"][-4:]], [other] * 4)
            self.close()

    def test_an_invalid_control_run_before_the_holdout_failed_is_replayed_once_more(self):
        with patch.object(lines, "history_segments", lambda *args, segments=lines.history_segments: [
                item for item in segments(*args) if item["kind"] == "control"]):
            self.w.scenario = {"returns": [0.002, -0.001], "audit_passed": False, "audit_exit": 1}
            self.run_test()
        self.w.scenario = {"returns": [0.002, -0.001]}
        with rerun_differs():
            done = self.run_test()
        self.assertIn((self.bad, "development"), {(item["source_sha256"], item["segment"]) for item in done["ran"]})
        self.assertEqual((done["not_run"], done["invalid_left"]), (3, 0))
        bad = self.rows()[1][self.bad]
        self.assertEqual((bad["control_reproduces"], bad["summary"]["passes"]), (True, False))

    def test_a_segment_refused_before_its_holdout_failed_on_a_rerun_is_not_left(self):
        self.w.scenario = {"returns": [0.002, -0.001], "audit_passed": False, "audit_exit": 1}
        invalid = self.run_test(1)["ran"][0]["source_sha256"]
        (other,) = {self.bad, self.good} - {invalid}
        self.w.scenario = {"returns": [0.002, -0.001]}
        self.deflated.update({invalid: 0.2, other: 0.8})
        replay = history._replay

        def refusing(*args):  # the first veto year of the one whose holdout is invalid refuses
            chosen = args[4]
            kept = [i for i, item in enumerate(chosen) if (item["source_sha256"], item["label"]) != (invalid, "2023-01")]
            pick = lambda values: [values[i] for i in kept]  # noqa: E731
            ran, stopped, unrun, paused = replay(*args[:4], *(pick(values) for values in args[4:7]), *args[7:])
            gone = [item for i, item in enumerate(chosen) if i not in kept]
            return ran, stopped, unrun + gone, paused
        with patch.object(history, "_replay", refusing), rerun_differs():
            done = self.run_test()
        self.assertEqual((done["left"], done["not_run"]), (0, 1), "counted once")
        self.close()

    def test_a_test_begun_in_the_old_order_finishes(self):
        """Before, each candidate's veto years and control ran before its holdout."""
        with patch.object(lines, "history_segments", lambda *args, segments=lines.history_segments: [
                item for item in segments(*args) if item["kind"] != "holdout"]):
            begun = self.run_test(6)
        self.assertEqual({item["segment"] for item in begun["ran"]}, set(self.REST))
        done = self.run_test()
        self.assertEqual([item["segment"] for item in done["ran"][:2]], ["holdout", "holdout"])
        self.assertEqual((done["left"], {item["source_sha256"] for item in done["ran"][2:]} - {self.good}), (0, set()))
        bad = self.rows()[1][self.bad]
        self.assertEqual(sorted([*bad["not_run"], *(cell["label"].replace("control", "development")
                                                    for cell in bad["cells"] if cell["kind"] != "holdout")]),
                         sorted(self.REST), "what ran before stays read, the rest is not run")
        self.assertEqual((bad["summary"]["passes"], bad["summary"]["missing"]), (False, []))
        self.close()
