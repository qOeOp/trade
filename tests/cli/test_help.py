"""Every command's --help states its contract (what it writes and returns, and the one refusals line that
points to the catalogue), as the command line promises its Agents. No ledger."""

from __future__ import annotations

import argparse
import contextlib
from datetime import date
from decimal import Decimal
import importlib
import io
import json
import os
import re
import subprocess
import sys
import unittest
from unittest import mock

from cli import common, main, market_commands, research_commands
from cli.common import AT
from ledger import native_reports
from registration import register
from replay import entry
from report import graph, history, testing
from shared import pools
from shared.refusals import refuse
from tests.helpers import refused


def _commands(parser):
    """(noun, verb, parser) of every declared command."""
    for noun, noun_parser in next(a for a in parser._actions if isinstance(a.choices, dict)).choices.items():
        for verb, command in next(a for a in noun_parser._actions if isinstance(a.choices, dict)).choices.items():
            yield noun, verb, command


AT_HELP = AT(argparse.ArgumentParser()).help


class HelpTests(unittest.TestCase):
    def test_the_at_option_names_its_refusals(self):
        # db.read_as_of refuses a malformed ref INVALID_REF, one it cannot find UNKNOWN_REF (#4179).
        self.assertTrue("INVALID_REF" in AT_HELP and "UNKNOWN_REF" in AT_HELP)

    def test_every_option_has_help(self):
        for noun, verb, command in _commands(main.build_parser()):
            for action in command._actions:
                if not isinstance(action, argparse._HelpAction):
                    with self.subTest(command=f"{noun} {verb}", option=action.option_strings or action.dest):
                        self.assertTrue(action.help)
                        if "--at" in action.option_strings:  # the one AT option names its refusals
                            self.assertEqual(action.help, AT_HELP)

    def test_every_epilog_states_writes_returns_and_refuses_once_and_no_reads(self):
        for noun, verb, command in _commands(main.build_parser()):
            with self.subTest(command=f"{noun} {verb}"):
                for label, count in (("writes", 1), ("returns", 1), ("refuses", 1), ("reads", 0)):
                    self.assertEqual(len(re.findall(rf"(?m)^{label} ", command.epilog)), count, label)

    def test_version_names_the_pyproject_version(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            done = refused(main.main, ["--version"], error=SystemExit)
        self.assertEqual((done.code, out.getvalue()), (0, f"trade-research {main.product_version()}\n"))
        self.assertRegex(main.product_version(), r"^[0-9]+\.[0-9]+\.[0-9]+$")


class LiveRefusalShapeTests(unittest.TestCase):
    def test_a_live_refusal_prints_the_shared_shape(self):
        """A `live` command refuses before it writes: the shared shape, not_written (#5235)."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(main.main(["live", "logs", "--root", "/nonexistent", "--run-id", "r", "--tail", "0"]), 1)
        self.assertEqual(json.loads(err.getvalue()), {
            "code": "LIVE_LOG_LIMIT", "message": "tail must be between 1 and 2000 lines", "missing": [],
            "expected": None, "write_status": "not_written", "operation_id": None, "next_actions": []})


class UsageRefusalTests(unittest.TestCase):
    """A command line the parser refuses is USAGE_ERROR carrying that command's usage line and options, with a
    note for runner arguments without -- and for --line on a command its registration binds; nothing runs."""

    def refused(self, *argv: str) -> dict:
        err, ran, dispatch = io.StringIO(), mock.Mock(), main._dispatch

        def parsed(args, runner_argv):  # the parsed command would run `ran`, never the product
            args.run = ran
            return dispatch(args, runner_argv)
        with contextlib.redirect_stderr(err), mock.patch.object(main, "_dispatch", parsed):
            self.assertEqual(main.main(list(argv)), 1)
        ran.assert_not_called()
        refusal = json.loads(err.getvalue())
        self.assertEqual(refusal["code"], "USAGE_ERROR")
        self.assertIn("which `expected` lists", refusal["next_actions"][0])
        return refusal

    def test_the_refusal_carries_the_commands_usage_and_options(self):
        refusal = self.refused("research", "state", "--bogus")
        self.assertEqual(refusal["message"], "unrecognized arguments: --bogus")
        self.assertTrue(refusal["expected"].startswith("usage: python -m cli.main research state "))
        self.assertIn("--history-before HISTORY_BEFORE", refusal["expected"])
        self.assertNotIn("writes ", refusal["expected"])  # the contract stays in --help
        refusal = self.refused("hypothesis", "compare", "--registration", "1")
        self.assertEqual(refusal["message"], "the following arguments are required: --trial-id")
        self.assertIn("--trial-id TRIAL_ID", refusal["expected"])
        refusal = self.refused("candidate", "list", "--", "--start", "x")
        self.assertEqual(refusal["message"], "candidate list takes no runner arguments after --")
        self.assertTrue(refusal["expected"].startswith("usage: python -m cli.main candidate list "))

    def test_a_usage_error_a_handler_raises_carries_the_commands_options_too(self):
        err = io.StringIO()
        handler = mock.Mock(side_effect=refuse("USAGE_ERROR", "needs --ledger", missing=("--ledger",)))
        dispatch = main._dispatch

        def parsed(args, runner_argv):
            args.run = handler
            return dispatch(args, runner_argv)
        with contextlib.redirect_stderr(err), mock.patch.object(main, "_dispatch", parsed):
            self.assertEqual(main.main(["ledger", "export"]), 1)
        refusal = json.loads(err.getvalue())
        self.assertEqual((refusal["code"], refusal["message"], refusal["missing"]),
                         ("USAGE_ERROR", "needs --ledger", ["--ledger"]))
        self.assertTrue(refusal["expected"].startswith("usage: python -m cli.main ledger export "))

    def test_a_result_prints_as_json_with_binary_values_as_their_length_and_nan_as_null(self):
        out = io.StringIO()
        result = {"rows": [[b"\x00\x01", 1.5, float("nan"), None, 2, Decimal("0.10"), "é", float("inf"), float("-inf")]]}
        dispatch = main._dispatch

        def parsed(args, runner_argv):
            args.run = mock.Mock(return_value=result)
            return dispatch(args, runner_argv)
        with contextlib.redirect_stdout(out), mock.patch.object(main, "_dispatch", parsed):
            self.assertEqual(main.main(["ledger", "export"]), 0)
        self.assertIn('"é"', out.getvalue())  # not escaped
        self.assertEqual(json.loads(out.getvalue(), parse_constant=lambda name: self.fail(f"{name} is no JSON")),
                         {"rows": [[{"bytes": 2}, 1.5, None, None, 2, "0.10", "é", None, None]]})

    def test_a_long_answer_is_written_in_pieces_and_rows_that_refuse_as_they_are_listed_end_it_as_a_refusal(self):
        """#6277: stdout is unbuffered in the service image; one write of an answer of 3 GiB ended at byte
        2,147,479,552 with exit 0."""
        class Written(io.StringIO):
            pieces: list[int] = []

            def write(self, text):
                self.pieces.append(len(text))
                return super().write(text)

        def gone():
            yield {"total": Decimal("1")}
            raise refuse("REPORT_UNREADABLE", "reports/account.csv changed after it was read")
        result, dispatch = {"rows": [{"n": "é" * 5}] * 9}, main._dispatch

        def parsed(args, runner_argv):
            pools.ANSWER.callback(given.append, "room")  # as a read whose rows are read as they are printed
            args.run = mock.Mock(return_value=result)
            return dispatch(args, runner_argv)
        out, err, given = Written(), io.StringIO(), []
        with contextlib.redirect_stdout(out), mock.patch.object(main, "_dispatch", parsed), \
                mock.patch.object(common, "WRITTEN_AT_ONCE", 7):
            self.assertEqual(main.main(["ledger", "export"]), 0)
        self.assertEqual((out.getvalue(), max(out.pieces)), (json.dumps(result, ensure_ascii=False, indent=2) + "\n", 7))
        result = {"account": native_reports.Listed(gone())}
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err), \
                mock.patch.object(main, "_dispatch", parsed):
            self.assertEqual(main.main(["ledger", "export"]), 1)
        self.assertEqual(json.loads(err.getvalue())["code"], "REPORT_UNREADABLE")
        self.assertEqual(given, ["room"] * 2, "held until the answer is written, given back also when it is refused")

    def test_a_required_option_left_out_is_refused(self):
        for argv, option in ((("research", "unchanged", "--line", "l"), "--since"),
                             (("line", "history"), "--line"),
                             (("research", "comparison", "--trial-id", "1"), "--registration"),
                             (("research", "comparison", "--registration", "1"), "--trial-id"),
                             (("source", "review", "--candidate", "s@1", "--trial-id", "1", "--verdict", "passed",
                               "--items", "i.json", "--reviewer", "r"), "--runtime")):
            with self.subTest(argv=argv):
                self.assertEqual(self.refused(*argv)["message"], f"the following arguments are required: {option}")

    def test_a_count_option_takes_one_and_refuses_less(self):
        args, _ = main.build_parser().parse_known_args(["market", "import", "--month", "2024-01", "--workers", "1"])
        self.assertEqual(args.workers, 1)
        for text in ("0", "-1", "x"):
            with self.subTest(workers=text):
                refusal = self.refused("market", "import", "--month", "2024-01", "--workers", text)
                self.assertIn(f"must be a whole number of at least 1, got {text!r}", refusal["message"])

    def test_runner_arguments_without_the_separator_are_named(self):
        refusal = self.refused("replay", "precheck", "--candidate", "s@1", "--market-day", "head", "--output", "/tmp/o",
                               "--symbols", "BTCUSDT", "--start", "2024-01-01T00:00:00Z")
        self.assertEqual(refusal["message"], "unrecognized arguments: --symbols BTCUSDT --start 2024-01-01T00:00:00Z; "
                                             "runner arguments go after --")
        refusal = self.refused("replay", "precheck", "--candidate", "s@1", "--market-day", "head", "--output", "/tmp/o",
                               "--bogus", "--", "--start", "2024-01-01T00:00:00Z")
        self.assertEqual(refusal["message"], "unrecognized arguments: --bogus")
        self.assertNotIn("runner", self.refused("research", "state", "--start", "x")["message"])
        missing = self.refused("replay", "precheck", "--candidate", "s@1", "--start", "2024-01-01T00:00:00Z")
        self.assertIn("then, after the options: -- --start T", missing["expected"])
        self.assertNotIn("after the options", self.refused("research", "state", "--bogus")["expected"])

    def test_a_body_field_given_as_an_option_is_named(self):
        refusal = self.refused("registration", "add", "--body", "b.json", "--retry-of", "3", "--", "--start", "x")
        self.assertEqual(refusal["message"], "unrecognized arguments: --retry-of 3; retry_of: goes in the --body JSON, "
                                             "not on the command line")
        refusal = self.refused("registration", "add", "--body", "b.json", "--retry-of", "3")
        self.assertNotIn("runner arguments", refusal["message"])

    def test_a_line_on_a_command_its_registration_binds_is_still_refused_and_says_why(self):
        bound = "this command takes the research line from the registration (--registration), not --line"
        refusal = self.refused("replay", "run", "--registration", "5", "--candidate", "s@1", "--line", "l")
        self.assertEqual(refusal["message"], f"unrecognized arguments: --line l; {bound}")
        refusal = self.refused("hypothesis", "compare", "--registration", "1", "--trial-id", "2", "--line=l")
        self.assertEqual(refusal["message"], f"unrecognized arguments: --line=l; {bound}")
        self.assertNotIn("registration", self.refused("candidate", "list", "--line", "l")["message"])


    def test_a_registrations_probe_waits_for_room_among_the_hosts_replays(self):
        """#6254: `registration add` gives the registration replay.entry.admitted as the room its identity probe, which
        reads the export, runs in. If this fails, that probe starts beside a full room at a limit nothing reserved."""
        with mock.patch.object(research_commands, "research_profile", lambda a: "p"), \
                mock.patch.object(research_commands, "_json_file", lambda path, code: {"grid": []}), \
                mock.patch.object(research_commands.profiles, "market", lambda name: {}), \
                mock.patch.object(register, "register") as registered, mock.patch.object(entry, "admitted") as admitted, \
                contextlib.redirect_stdout(io.StringIO()):
            registered.return_value = dict.fromkeys(("registration_id", "line", "execution", "ledger_commit", "replayed",
                                                     "closing_warmup"))
            self.assertEqual(main.main(["registration", "add", "--body", "b.json", "--", "--start", "x"]), 0)
            registered.call_args.args[-1](123)
        admitted.assert_called_once_with("p", "the registration's identity probe", 123)


class ResearchReaderTests(unittest.TestCase):
    """The research readers print what their report gives, for the line and market named (#5620)."""

    def printed(self, *argv: str) -> dict:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(research_commands, "research_profile", lambda a: "p"):
            self.assertEqual(main.main(list(argv)), 0)
        return json.loads(out.getvalue())

    def test_history_reads_the_market_named(self):
        read = []
        with mock.patch.object(research_commands.profiles, "market", lambda name: {"market": name or "default"}), \
                mock.patch.object(history, "research_history",
                                  lambda profile, market, at, line: read.append(market()) or {"lines": []}):
            self.printed("research", "history", "--market", "named", "--holdout")
            self.printed("research", "history", "--holdout")
        self.assertEqual(read, [{"market": "named"}, {"market": "default"}])

    def test_multiple_testing_and_comparison_print_their_reading(self):
        with mock.patch.object(testing, "line_testing", lambda profile, line, at: {"line": line, "at": at}):
            self.assertEqual(self.printed("research", "multiple-testing", "--line", "l", "--at", "c"),
                             {"line": "l", "at": "c"})
        with mock.patch.object(graph, "version_comparison",
                               lambda profile, registration, trial, at: {"comparison": [registration, trial, at]}):
            self.assertEqual(self.printed("research", "comparison", "--registration", "3", "--trial-id", "4"),
                             {"comparison": [3, 4, None]})


class MonthImportTests(unittest.TestCase):
    def test_each_month_import_passes_its_own_options_to_its_module(self):
        """market import, import-trades, import-klines and import-metrics reach market.<module>.import_month."""
        called = {}
        for module, argv in (("store", ("import", "--workers", "3")),
                             ("tradeimport", ("import-trades", "--symbols", "ETHUSDT")),
                             ("klines", ("import-klines", "--intervals", "1h", "4h")),
                             ("metrics", ("import-metrics",))):
            def imported(*args, log, module=module):
                called[module] = args
                return {}
            with mock.patch.object(importlib.import_module(f"market.{module}"), "import_month", imported), \
                    mock.patch.object(market_commands.profiles, "market", lambda name: name), \
                    mock.patch.object(market_commands, "_market_cache", lambda root: root), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main.main(["market", *argv, "--month", "2024-03", "--market", "m",
                                            "--cache-root", "/c"]), 0)
        first = date(2024, 3, 1)
        self.assertEqual(called, {"store": ("m", first, "/c", 3, None), "tradeimport": ("m", first, "/c", ["ETHUSDT"]),
                                  "klines": ("m", first, "/c", ["1h", "4h"], None), "metrics": ("m", first, "/c", None)})


class ClosedPipeTests(unittest.TestCase):
    """A reader that stops early (`| head`) ends the command quietly: no traceback, the command's own exit code."""

    def _closed_pipe(self) -> int:
        read, write = os.pipe()
        os.close(read)  # nothing reads: the first write fails with EPIPE
        self.addCleanup(os.close, write)
        return write

    def test_result_printed_into_a_closed_pipe_keeps_the_exit_code(self):
        rows = {"rows": [{"trial": n} for n in range(20_000)]}  # larger than any pipe buffer
        out = os.fdopen(os.dup(self._closed_pipe()), "w")
        self.addCleanup(out.close)
        with mock.patch.object(main, "_dispatch", return_value=(rows, 0)), mock.patch.object(sys, "stdout", out):
            self.assertEqual(main.main(["research", "state"]), 0)

    def test_help_into_a_closed_pipe_exits_without_traceback(self):
        done = subprocess.run([sys.executable, "-m", "cli.main", "--help"], stdout=self._closed_pipe(),
                              stderr=subprocess.PIPE, text=True, check=False)
        self.assertEqual((done.returncode, done.stderr), (1, ""))
