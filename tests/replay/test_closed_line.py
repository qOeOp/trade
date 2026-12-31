"""A closed line is judged on the trials up to its closing commit (report.testing.judged_at, #6585)."""

from __future__ import annotations

from datetime import date
import random
import statistics
import unittest
from unittest.mock import patch

from cli import research_commands
from ledger import db, lines, strategies
from registration import precheck
from replay import entry, history, room
from report import graph, history as report_history, status, testing
from runtime.container import STAGE_MEMORY_BYTES
from shared.errors import Refusal
from tests.helpers import refused
from tests.ledger.dolt import BINARY, MARKET_DAY, SKIP
from tests.registration.test_register import second_line
from tests.registration.world import RUNNER_ARGV, months_rows
from tests.replay import test_history as fixtures, world as replay_world
from tests.replay.world import ReplayWorld, registered_grid


@unittest.skipUnless(BINARY, SKIP)
class ClosedLineTests(unittest.TestCase):
    """#6585: a closed line is judged on the trials up to its closing commit (owner 2026-12-29: 「都同意」)."""

    @staticmethod
    def series(sharpe, seed, near=None, days=31):
        """`days` returns of exactly the per-day `sharpe`; correlated about 0.97 with the noise `near` when given."""
        made = random.Random(seed)
        noise = [made.gauss(0, 1) for _ in range(days)]
        if near:
            noise = [.97 * a + (1 - .97 ** 2) ** .5 * b for a, b in zip(near, noise, strict=True)]
        mean, spread = statistics.fmean(noise), statistics.stdev(noise)
        noise = [(value - mean) / spread for value in noise]
        return noise, [round((value + sharpe) * .01, 8) for value in noise]

    def closing(self, name, sharpes):
        """A world whose line tested one candidate per development Sharpe of `sharpes`, the first with the best holdout."""
        self.enterContext(patch.object(lines, "holdout_end", lambda end: date(2026, 8, 1)))
        self.enterContext(patch.object(replay_world, "inspect_stand_in", replay_world.windowed_stand_in))
        self.enterContext(patch.object(room, "reservation", lambda *_: STAGE_MEMORY_BYTES))
        world = self.w = ReplayWorld(name)
        self.addCleanup(world.close)
        world.market = fixtures.YearsMarket({MARKET_DAY: months_rows(fixtures.YEARS_MONTHS)})
        self.line, self.dev = world.line["line"], [self.series(sharpe, 10 + at) for at, sharpe in enumerate(sharpes)]
        held = [self.series(sharpe, 50 + at, days=181)[1] for at, sharpe in enumerate((.20, .02, -.02, -.05))]
        registration, refs = registered_grid(world, [f"a{at}" for at in range(len(sharpes))])
        self.shas = []
        for ref, (_, returns) in zip(refs, self.dev, strict=True):
            world.scenario = {"returns": returns}
            entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV, registration=registration)
            self.shas.append(strategies.read_candidate(world.conn, ref)["source_sha256"])
        real = history._segment

        def segment(ledger, market, day, line_id, item, *rest):
            at = self.shas.index(item["source_sha256"])
            world.scenario = {"returns": held[at] if item["kind"] == "holdout" else
                              self.dev[at][1] if item["kind"] == "control" else [.002, -.001]}
            return real(ledger, market, day, line_id, item, *rest)
        with patch.object(history, "_segment", segment):
            fixtures.run_history(world.profile, world.market, MARKET_DAY, self.line, memory=fixtures.ConcurrentHistoryTests.memory(1))

    def close(self):
        return research_commands.line_close(self.w.profile, self.line, b"summary", self.w.market)["ledger_commit"]

    def reading(self, sha=None):
        """(what Live's check says of a candidate, by default the first; its row's summary; the holdout's prior trials;
        the line's multiple-testing reading)."""
        sha = sha or self.shas[0]
        try:
            said = report_history.require_unfalsified(self.w.conn, sha, self.w.market) and "accepted"
        except Refusal as caught:
            said = caught.code
        (found,) = report_history.tested_lines(self.w.conn, sha, self.w.market)
        tests = testing.line_testing(self.w.profile, self.line)["multiple_testing"]
        self.assertEqual(status.research_status(self.w.profile, line=self.line)["multiple_testing"], tests)
        counts = {name: tests[name] for name in ("research_trials", "all_purpose_trials", "sweep_variants", "trials_with_sweeps")}
        self.assertEqual(graph.line_counts(self.w.profile, self.line)["trial_counts"], counts)
        drawn = graph.research_graph(self.w.profile, self.line, comparisons=False)
        self.assertEqual(drawn["line"]["trial_counts"], counts)
        return said, [row["summary"] for row in found["rows"]], found["holdout_prior_trials"], tests

    def at_head(self):
        """The same check on every trial of the ledger, as a closed line was judged before #6585."""
        with patch.object(lines, "closing_commit", lambda conn, line: None):
            return self.reading()

    def other(self, returns):
        """Another line on the same contracts and period runs one research trial per series of `returns`."""
        world = self.w
        line = second_line(world, "rsi-twin")
        made = [world.publish(f"b{at}", parent=None) for at in range(len(returns))]
        # every grid is registered before the first one runs, which would ask for an interpretation
        grids = [world.register(world.body([item["candidate"] for item in grid], {
            item["candidate"]: world.prechecked(item["source"]) for item in grid}), line=line)["registration_id"]
            for grid in (made[at:at + 5] for at in range(0, len(made), 5))]
        for at, item in enumerate(made):
            world.scenario = {"returns": returns[at]}
            entry.run(world.profile, world.market, MARKET_DAY, item["candidate"], None, RUNNER_ARGV,
                      registration=grids[at // 5])
        return line

    def copies(self, sharpe, count=10):
        """`count` near-copies of the first candidate's returns, as a plateau grid of the same rule gives."""
        return [self.series(sharpe + .01 * (at % 5 - 2), 90 + at, self.dev[0][0])[1] for at in range(count)]

    def unlike(self):
        return [self.series((-.3, .3, .1, -.1, .2)[at % 5], 90 + at)[1] for at in range(10)]

    def fail_review(self, sha):
        (trial_id,), = self.w.conn.rows("SELECT trial_id FROM trial WHERE purpose = 'precheck' AND source_sha256 = %s", (sha,))
        precheck.record_review(self.w.profile, self.w.review_body(
            trial_id, "failed", causal={"status": "failed", "note": "found later"}), "reviewer-z")

    def test_near_copies_another_line_runs_later_do_not_turn_a_refusal_into_an_acceptance(self):
        self.closing("closed-refused", (.12, .30, -.20, -.35))
        opened = self.reading()
        self.close()
        closed = self.reading()
        self.assertEqual((closed[0], closed[1][0]["judged_on"]), ("CANDIDATE_FALSIFIED", "development"))
        self.assertEqual(closed, opened, "the closing itself changes no reading")
        self.other(self.copies(.12))
        self.assertEqual(self.at_head()[0], "accepted", "the case bites: read with the later trials it passes")
        self.assertEqual(self.reading(), closed)

    def test_unlike_trials_another_line_runs_later_do_not_turn_an_acceptance_into_a_refusal(self):
        self.closing("closed-accepted", (.30, .28, .26, .24))
        self.close()
        closed = self.reading()
        self.assertEqual(closed[0], "accepted")
        self.other(self.unlike())
        self.assertEqual(self.at_head()[0], "CANDIDATE_FALSIFIED", "the case bites: read with the later trials it fails")
        self.assertEqual(self.reading(), closed)

    def test_an_open_line_moves_with_every_trial_until_it_closes(self):
        self.closing("closed-open", (.12, .30, -.20, -.35))
        before = self.reading()
        self.other(self.copies(.12))
        opened = self.reading()
        self.assertEqual((before[0], opened[0]), ("CANDIDATE_FALSIFIED", "accepted"))
        self.assertEqual(opened, self.at_head())
        commit = self.close()
        self.assertEqual(lines.closing_commit(self.w.conn, self.line), commit)
        self.assertEqual(self.reading(), opened, "what ran before the closing counts")
        with db.read_as_of(self.w.profile, commit) as conn:
            self.assertEqual(lines.closing_commit(conn, self.line), commit, "read at an earlier commit too")

    def test_a_run_sealed_after_the_closing_counts_as_it_stood_then(self):
        """Another line's trials opened before the closing and sealed after it: their returns came later."""
        self.closing("closed-pending", (.12, .30, -.20, -.35))
        closed, real = [], entry.seams.current.run

        def run(*args):
            if not closed:
                self.close()
                closed.append(self.reading())
            return real(*args)
        with entry.seams.use(run=run):
            self.other(self.copies(.12))
        self.assertEqual(self.at_head()[0], "accepted")
        self.assertEqual(self.reading(), closed[0])

    def test_a_holdout_another_line_reads_later_is_no_earlier_search_of_it(self):
        self.closing("closed-holdout", (.30, .28, .26, .24))
        self.close()
        closed = self.reading()
        other = self.other(self.copies(.30, 1))
        fixtures.run_history(self.w.profile, self.w.market, MARKET_DAY, other,
                             memory=fixtures.ConcurrentHistoryTests.memory(1))
        self.assertEqual(self.at_head()[2]["by_line"], [{"line": other, "purpose": "history", "trials": 1}])
        self.assertEqual(self.reading(), closed)
        (theirs,) = report_history.research_history(self.w.profile, lambda: self.w.market, line=other)["lines"]
        self.assertEqual(theirs["holdout_prior_trials"]["by_line"], [{"line": self.line, "purpose": "history", "trials": 4}],
                         "the open line counts the closed one's")

    def test_a_recommendation_on_a_closed_line_reads_its_closing_too(self):
        self.closing("closed-recommended", (.12, .30, -.20, -.35))
        self.close()
        self.other(self.copies(.12))
        (name,), = self.w.conn.rows("SELECT CONCAT(strategy_id, '@', revision) FROM candidate WHERE source_sha256 = %s",
                                    (self.shas[0],))
        judgment = self.w.judge("recommendation", subjects=[{"role": "recommended", "candidate": name}])
        self.assertIn("this run's development gate, read on the first alone: not passed (its grid neighbours are not read here)",
                      testing.recommendation_line(self.w.profile, judgment))

    def test_reviews_of_another_line_that_fail_later_move_nothing(self):
        self.closing("closed-reviewed", (.30, .28, .26, .24))
        other = self.other(self.unlike())
        self.close()
        closed = self.reading()
        self.assertEqual(closed[0], "CANDIDATE_FALSIFIED")
        for (sha,) in self.w.conn.rows("SELECT DISTINCT t.source_sha256 FROM trial t JOIN research_line l ON "
                                       "l.line_id = t.line_id WHERE l.name = %s AND t.purpose = 'research'", (other,)):
            self.fail_review(sha)
        self.assertEqual(self.at_head()[0], "accepted", "the case bites: read with today's evidence it passes")
        self.assertEqual(self.reading(), closed)

    def test_a_source_review_that_fails_after_the_closing_still_refuses(self):
        self.closing("closed-review", (.30, .28, .26, .24))
        self.close()
        self.assertEqual(self.reading()[0], "accepted")
        other = self.reading(self.shas[1])
        self.fail_review(self.shas[0])
        self.assertEqual(self.reading()[0], "HISTORY_UNDECIDED")
        self.assertEqual(self.reading(self.shas[1]), other, "the others keep their verdict")

    def test_a_ledger_without_the_closing_commit_is_refused_by_name(self):
        """A history squashed or cut short shows the closing as added by a commit that holds later trials too."""
        self.closing("closed-squashed", (.12, .30, -.20, -.35))
        self.close()
        self.other(self.copies(.12, 1))
        (first,), = self.w.conn.rows("SELECT commit_hash FROM dolt_log WHERE commit_order = 1")
        for statement in (f"CALL DOLT_RESET('--soft', '{first}')", "CALL DOLT_COMMIT('-A', '-m', 'squashed')"):
            self.w.service.sql(self.w.profile, statement)
        self.assertEqual(refused(report_history.require_unfalsified, self.w.conn, self.shas[0], self.w.market).code,
                         "CLOSING_COMMIT_MISSING")
        self.assertEqual(refused(testing.line_testing, self.w.profile, self.line).code, "CLOSING_COMMIT_MISSING")
