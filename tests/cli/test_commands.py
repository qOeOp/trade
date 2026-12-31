"""The command line driven as subprocesses: a temporary ledger made by `ledger temp`, a throwaway active market
directory with one contract, stand-in runtime
images and containers (tests/cli/standin.py), and every
declared command with its JSON result or its coded refusal and catalogue repair. Never the active
ledger."""

from __future__ import annotations

from datetime import date
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

from ledger import db, strategies
from market import notices
from registration import inputs, seams
from report.status import GO_ON
from shared import profiles
from shared.errors import Refusal
from shared.refusals import CATALOGUE
from tests.market.directory import directory, seed
from tests.ledger.dolt import BINARY, SKIP, duty_line
from tests.registration.world import clean_checkout
from tests.helpers import scratch, tempdir


ROOT = Path(__file__).resolve().parents[2]
NOT_TEMPORARY = Path.home() / "trade-cli-test-not-temporary"  # never created: the refusal comes first
MINUTE = 60_000
DAY = 86_400_000
FIRST = 1_766_534_400_000  # 2025-12-24T00:00:00Z
END = 1_769_904_000_000  # 2026-02-01T00:00:00Z
RUNNER = ["--start", "2025-12-31T00:00:00Z", "--trade-start", "2026-01-01T00:00:00Z", "--end", "2026-02-01T00:00:00Z",
          "--universe", "pool"]
PRECHECK = ["--start", "2026-01-05T00:00:00Z", "--trade-start", "2026-01-06T00:00:00Z", "--end",
            "2026-01-08T00:00:00Z", "--universe", "pool"]
DESIGN = {"method": "paired-circular-log-mean-v1", "minimum_effect": 0.01, "design_reason": "one point a year pays"}
OUTCOMES = {"improved": "refine further", "not_significant": "keep priority, change control",
            "loss": "lower priority"}
STOP = "F3 Dynamic protective / profit boundaries: adopted | stop at 2% | implementer"
HEADER = "".join(STOP + "\n" if duty == "F3" else duty_line(duty).decode() for duty in sorted(strategies.DUTIES))
SOURCE = (f'"""A command line fixture strategy.\n\n{HEADER}"""\nfrom nautilus_trader.trading import Strategy\n\n\n'
          'class Fixture(Strategy):\n    PAPER_RECOVERY = 1\n\n    def on_save(self):\n        return {}\n\n'
          '    def on_load(self, state):\n        pass\n')
CHILD_RETURNS = [0.004, -0.001, 0.002, 0.003, -0.002, 0.001]


def _fill_market(profile: dict) -> None:
    """BTCUSDT one-minute LAST and MARK bars from 2025-12-24 to 2026-02-01, funding, and the January universe."""
    count = (END - FIRST) // MINUTE
    i = np.arange(count)
    price = (100000 + (i % 997) / 10) * 10**8
    columns = {"ts_open": FIRST + i * MINUTE, **{name: price.astype(np.int64) for name in ("open", "high", "low", "close")}}
    bars = {("BTCUSDT", "LAST"): {**columns, "volume": np.where(i % 5 != 0, 15_000, 0).astype(np.int64)},
            ("BTCUSDT", "MARK"): {**columns, "volume": np.zeros(count, np.int64)}}
    seed(profile, month="2026-01", through="2026-02-01", terms=[("BTCUSDT", {"price_increment": "0.10",
                                                                            "size_increment": "0.001"})],
         bars=bars, funding={"BTCUSDT": [(FIRST + 8 * 3_600_000 * k, "0.0001") for k in range(3 * 39)]},
         # The commit test: a member traded on its month's eve; January's last day waits for February's members.
         members=[(date(2026, 1, 1), "BTCUSDT"), (date(2026, 2, 1), "BTCUSDT")])



HISTORY = 1_672_531_200_000  # 2023-01-01T00:00:00Z


def _fill_history(profile: dict) -> None:
    """A week of BTCUSDT bars and funding from 2023-01-01, BTCUSDT a universe member from 2023-01: with _fill_market
    twelve quarters of coverage before its last quarter end (2025-12-31), so a line opened on BTCUSDT gets the
    one-year development period 2023 (ledger.lines.development_period), where .github/scripts/fresh-install.sh
    replays."""
    count = 7 * 24 * 60
    i = np.arange(count)
    price = (17000 + (i % 997) / 10) * 10**8
    columns = {"ts_open": HISTORY + i * MINUTE, **{name: price.astype(np.int64) for name in ("open", "high", "low", "close")}}
    bars = {("BTCUSDT", "LAST"): {**columns, "volume": np.where(i % 5 != 0, 15_000, 0).astype(np.int64)},
            ("BTCUSDT", "MARK"): {**columns, "volume": np.zeros(count, np.int64)}}
    seed(profile, month="2023-01", through="2023-01-08", terms=[], bars=bars,
         funding={"BTCUSDT": [(HISTORY + 8 * 3_600_000 * k, "0.0001") for k in range(3 * 7)]},
         members=[(date(2023, 1, 1), "BTCUSDT")])

@unittest.skipUnless(BINARY, SKIP)
class CommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = Path(tempfile.mkdtemp(prefix="cli-profiles-", dir=scratch()))  # the profile directory
        cls.addClassCleanup(shutil.rmtree, cls.home, True)
        active = {"name": "market", "holds": "market", "kind": "active",  # the default market of the commands below
                  "root": directory(cls.addClassCleanup)["root"]}
        profiles.private_write(cls.home / "market.json", active)
        _fill_market(active)
        cls.tmp = tempdir(cls.addClassCleanup, prefix="cli-", dir=scratch())
        cls.checkout = clean_checkout(cls.tmp / "checkout")
        cls.env = {**os.environ, "TMPDIR": str(cls.tmp), "TRADE_LEDGER_HOME": str(cls.home),
                   "CLI_STANDIN_CHECKOUT": str(cls.checkout), "RESEARCH_DOLT_BINARY": BINARY}
        created = cls.ok("ledger", "temp")
        cls.ledger, cls.ledger_root = created["profile"], Path(created["root"])
        cls.addClassCleanup(cls.stop_temp)

    @classmethod
    def stop_temp(cls):
        code, _, err = cls.call("ledger", "service", "stop", "--ledger", cls.ledger)
        if code != 0:  # the root stays while its server may still run
            raise AssertionError(f"ledger service stop exited {code}: {err}")
        shutil.rmtree(cls.ledger_root, ignore_errors=True)

    @classmethod
    def call(cls, *argv, standin: bool = True, scenario: dict | None = None, env: dict | None = None):
        environment = {**cls.env, **(env or {}), "CLI_STANDIN_SCENARIO": json.dumps(scenario or {})}
        module = "tests.cli.standin" if standin else "cli.main"
        done = subprocess.run([sys.executable, "-m", module, *argv], cwd=ROOT, env=environment, capture_output=True,
                              text=True, timeout=600)
        out = json.loads(done.stdout) if done.stdout.strip() else None
        try:
            err = json.loads(done.stderr) if done.stderr.strip().startswith("{") else done.stderr
        except ValueError:
            err = done.stderr
        return done.returncode, out, err

    @classmethod
    def ok(cls, *argv, **options):
        code, out, err = cls.call(*argv, **options)
        if code != 0:
            raise AssertionError(f"{' '.join(argv)} exited {code}: {err}")
        return out

    def refused(self, code: str, *argv, **options) -> dict:
        exit_code, out, err = self.call(*argv, **options)
        self.assertEqual(exit_code, 1, f"{argv}: {out} {err}")
        self.assertIsInstance(err, dict, err)
        self.assertEqual(err["code"], code, err)
        self.assertEqual(err["next_actions"], list(CATALOGUE[code]))
        self.assertIn(err["write_status"], ("not_written", "unknown", "written"))
        return err

    def write(self, name: str, value) -> str:
        path = self.tmp / name
        path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
        return str(path)

    def review_items(self, name: str) -> str:
        return self.write(name, {item: {"status": "passed", "note": f"{item} read from the sealed precheck"}
                                 for item in ("api", "causal", "activity", "readiness")})

    def body(self, ref: str, review: int, **overrides) -> dict:
        body = {"prediction": {"mechanism": [], "outcomes": dict(OUTCOMES)},
                "control_trial_id": None,
                "rationale": {"external": "", "local": "", "conjecture": "a fixture rule earns its keep"},
                "sources": [], "comparison": dict(DESIGN),
                "grid": [ref], "prechecks": {ref: review}}
        body.update(overrides)
        if "comparison" not in overrides and body["control_trial_id"] is None:
            body["comparison"] = None  # a design only with a control run
        return body

    def prechecked(self, ref: str, name: str) -> int:
        """replay precheck and source review of a published candidate; returns the review ID."""
        found = self.ok("replay", "precheck", "--ledger", self.ledger, "--market-day", "head", "--candidate", ref,
                        "--output", str(self.tmp / f"precheck-{name}"), "--", *PRECHECK)  # --runtime: the main tag
        self.assertEqual((found["purpose"], found["status"]), ("precheck", "passed"))
        review = ("source", "review", "--ledger", self.ledger, "--candidate", ref, "--runtime", "stand-in:main",
                  "--trial-id", str(found["trial_id"]), "--verdict", "passed", "--reviewer", "reviewer-b",
                  "--items", self.review_items(f"items-{name}.json"))
        brief = self.tmp / f"precheck-{name}" / "review" / "brief.md"
        self.assertIn(str(brief), found["send_to_reviewer"])
        self.refused("REVIEW_BRIEF_UNREAD", *review, "--brief-code", "a-brief-of-the-author-s")  # #4061
        (code,) = re.findall(r"--brief-code (\w+)", brief.read_text())
        reviewed = self.ok(*review, "--brief-code", code)
        self.assertEqual(reviewed["precheck_trial"], found["trial_id"])
        return reviewed["review_id"]

    def lifecycle(self, market_day: str, codes: tuple[str, ...] = ("a" * 32,), delisted: str = "BTCUSDT") -> dict:
        """market lifecycle's function on the temporary ledger, with one notice and one halt standing in for Binance's
        CMS API and the stored trades (the fixture contract never halts)."""
        code = "a" * 32
        raw = json.dumps({"success": True, "data": {"code": code, "publishDate": END - 2 * DAY, "title": "Binance "
                          "Futures Will Delist BTCUSDT", "body": "<p>Binance Futures will settle BTCUSDT at "
                          "2026-01-31 23:55 (UTC).</p>"}}).encode()

        listed = json.dumps({"symbols": [{"symbol": delisted, "contractType": "PERPETUAL",
                                          "deliveryDate": END - 300_000}]}).encode()

        class Halted(seams.Market):
            def trade_halts(self, market_day):
                return {symbol: [(END, None)] for symbol in {"BTCUSDT", delisted}}
        with mock.patch.dict(os.environ, {"TRADE_LEDGER_HOME": str(self.home)}), seams.use(market=Halted), \
                mock.patch.object(notices, "fetch_notice", lambda found: raw), \
                mock.patch.object(notices, "fetch_deliveries", lambda: listed), mock.patch.object(notices.time, "sleep"):
            return inputs.record_lifecycle(db.profile(self.ledger, holds="research"), profiles.market(None), market_day,
                                           list(codes))

    def test_a_research_line_from_selection_to_the_comparison(self):
        ledger = ("--ledger", self.ledger)
        # Service and reads
        status = self.ok("ledger", "service", "status", *ledger)
        self.assertTrue(status["running"])
        found = self.ok("ledger", "sql", *ledger, "SELECT version FROM ledger_schema")
        self.assertEqual((found["columns"], found["rows"]), (["version"], [[db.SCHEMA_VERSION]]))
        explained = self.ok("ledger", "sql", *ledger, "EXPLAIN SELECT * FROM trial WHERE purpose = 'explore'")
        self.assertTrue(explained["rows"])
        estimates = [explained["columns"].index(name) for name in ("rows", "filtered")]
        self.assertTrue(any(row[index] is None for row in explained["rows"] for index in estimates))
        self.assertEqual(self.ok("ledger", "sql", *ledger, "SELECT 'NULL' AS literal, NULL AS absent, 7 AS n")["rows"],
                         [["NULL", None, 7]], "EXPLAIN compatibility does not change ordinary query types")
        self.refused("WRITE_VIA_SQL", "ledger", "sql", *ledger, "DELETE FROM candidate")
        self.refused("WRITE_VIA_SQL", "ledger", "sql", *ledger, "SELECT GET_LOCK('ledger/publish', 0)")
        # The rest is the server's to refuse (ceremony audit D4): the reader writes nothing, sets no global and
        # reaches no server file, whatever read word leads the statement.
        globals_before = self.ok("ledger", "sql", *ledger, "SELECT @@GLOBAL.max_connections")["rows"]
        self.call("ledger", "sql", *ledger, "SELECT 1 /*!; SET GLOBAL max_connections = 7 */")  # may answer SELECT 1
        outfile, dumpfile = self.tmp / "schema.txt", self.tmp / "schema.bin"
        for statement in ("WITH x AS (SELECT 1) DELETE FROM ledger_schema",
                          f"SELECT version FROM ledger_schema INTO OUTFILE '{outfile}'",
                          f"SELECT version INTO DUMPFILE '{dumpfile}' FROM ledger_schema"):
            with self.subTest(statement=statement):
                exit_code, _, err = self.call("ledger", "sql", *ledger, statement)
                self.assertEqual(exit_code, 1, err)
                self.assertIn(err["code"], ("SQL_STATEMENT_FAILED", "LEDGER_PERMISSION"), err)
        self.assertEqual(self.ok("ledger", "sql", *ledger, "SELECT version FROM ledger_schema")["rows"],
                         [[db.SCHEMA_VERSION]])
        self.assertEqual(self.ok("ledger", "sql", *ledger, "SELECT @@GLOBAL.max_connections")["rows"], globals_before)
        self.assertFalse(outfile.exists() or dumpfile.exists(), "no server file")
        exit_code, out, err = self.call("ledger", "sql", *ledger, "SELECT load_file('/etc/hosts') AS f")
        if exit_code == 0:  # the server's file stays unread: NULL, or an error
            self.assertEqual(out["rows"], [[None]])
        else:
            self.assertIn(err["code"], ("SQL_STATEMENT_FAILED", "LEDGER_PERMISSION"), err)
        self.assertEqual(self.ok("ledger", "sql", *ledger, "SELECT 'INTO OUTFILE' AS `load_file`")["rows"],
                         [["INTO OUTFILE"]])
        self.assertEqual(self.ok("ledger", "sql", *ledger, "SELECT REPLACE('a-b', '-', '') AS joined")["rows"],
                         [["ab"]], "a read is never refused for a keyword inside it")
        failed = self.refused("SQL_STATEMENT_FAILED", "ledger", "sql", *ledger, "SELECT bundle_name FROM evidence_bundles")
        self.assertIn("evidence_bundles", failed["message"], "the server's own text")
        state = self.ok("research", "state", *ledger)
        self.assertEqual((state["line"], state["next_actions"]), (None, ["Select the user's research line with "
                                                                          "`line select`."]))

        # Candidates
        root_file = self.write("root.py", SOURCE)
        root = self.ok("candidate", "publish", *ledger, "--file", root_file, "--strategy-id", "fixture",
                       "--entry-class", "Fixture", "--description", "the line's root")
        self.assertEqual((root["candidate"], root["parent"], root["replayed"]), ("fixture@1", None, False))
        link = self.tmp / "link.py"
        link.symlink_to(root_file)
        self.refused("SOURCE_UNREADABLE", "candidate", "publish", *ledger, "--file", str(link), "--strategy-id",
                     "fixture", "--entry-class", "Fixture", "--description", "a link")
        shown = self.ok("candidate", "show", *ledger, "--candidate", "fixture@1")
        self.assertEqual((shown["source_sha256"], shown["parent"]), (root["source_sha256"], None))
        self.assertNotIn("source", shown)
        exported = self.ok("candidate", "export", *ledger, "--candidate", "fixture@1",
                           "--output", str(self.tmp / "work" / "strategy.py"))
        self.assertEqual(Path(exported["path"]).read_text(), SOURCE)
        self.refused("PATH_EXISTS", "candidate", "export", *ledger, "--candidate", "fixture@1",
                     "--output", exported["path"])
        notes = Path(exported["path"]).parent / "AGENTS.md"
        original_notes = notes.read_bytes()
        collision = Path(exported["path"]).with_name("another.py")
        refused = self.refused("PATH_EXISTS", "candidate", "export", *ledger, "--candidate", "fixture@1",
                               "--output", str(collision))
        self.assertIn("fresh working directory", refused["message"])
        self.assertFalse(collision.exists())
        self.assertEqual(notes.read_bytes(), original_notes)
        free = refused["expected"].removeprefix("--output ")
        self.assertEqual((Path(free).name, Path(free).parent.parent), ("another.py", collision.parent.parent))
        self.ok("candidate", "export", *ledger, "--candidate", "fixture@1", "--output", free)
        self.refused("NOT_TEMPORARY_PATH", "candidate", "export", *ledger, "--candidate", "fixture@1",
                     "--output", str(NOT_TEMPORARY / "strategy.py"))

        # Evidence
        added = self.ok("evidence", "add", *ledger, "--bundle", "note-1", "--note", "why this line")
        self.assertEqual((added["write_status"], list(added["files"])), ("written", ["note.md"]))
        self.assertEqual(self.ok("evidence", "add", *ledger, "--bundle", "note-1", "--note", "why this line")[
            "write_status"], "replayed")
        self.refused("EMPTY_EVIDENCE", "evidence", "add", *ledger, "--bundle", "note-2")
        out = self.ok("evidence", "export", *ledger, "--bundle", "note-1", "--output", str(self.tmp / "note-1"))
        self.assertEqual((self.tmp / "note-1" / "note.md").read_text(), "why this line")
        self.assertEqual(out["files"][0]["name"], "note.md")

        # The line
        self.refused("USAGE_ERROR", "line", "select", *ledger, "--start", "fixture@1", "--window-start", "2026-01-01",
                     "--slug", "fixture-trend")  # the development period is the product's rule, not a choice
        selection = ("line", "select", *ledger, "--start", "fixture@1", "--slug", "fixture-trend")

        # Market facts and the lifecycle bundle
        coverage = self.ok("market", "coverage", "--start", "2025-12-31T00:00:00Z", "--end", "2026-01-02T00:00:00Z")
        commit = coverage["market_day"]
        self.assertEqual((coverage["scope"]["symbols"], coverage["scope"]["expanded"]), (["BTCUSDT"], True))
        self.assertEqual(coverage["coverage"][0]["last"]["missing_minutes"], 0)
        self.refused("LIFECYCLE_INPUT", "market", "lifecycle", *ledger, "--notice-code", "not-a-code")
        # A ledger's first bundle without codes names every halted contract a code is needed for (#5931).
        with self.assertRaises(Refusal) as first:
            self.lifecycle(commit, codes=())
        self.assertEqual((first.exception.code, first.exception.missing), ("LIFECYCLE_INPUT", ("BTCUSDT",)))
        # One Binance shows delisted that no notice covers stops the bundle; nothing of it is written.
        with self.assertRaises(Refusal) as unnoticed:
            self.lifecycle(commit, delisted="MOVRUSDT")
        self.assertEqual((unnoticed.exception.code, unnoticed.exception.missing), ("LIFECYCLE_INPUT", ("MOVRUSDT",)))
        self.refused("UNKNOWN_BUNDLE", "evidence", "export", *ledger, "--bundle", f"lifecycle-{commit}",
                     "--output", str(self.tmp / "unwritten"))
        written = self.lifecycle(commit)
        self.assertEqual(self.lifecycle(commit)["write_status"], "replayed")
        self.assertEqual((written["bundle"], written["episodes"], written["uncovered"]),
                         (f"lifecycle-{commit}", {"BTCUSDT": 1}, {}))
        listed = self.ok("market", "coverage", "--symbols", "BTCUSDT", "--start", "2025-12-31T00:00:00Z",
                         "--end", "2026-01-02T00:00:00Z", *ledger, "--lifecycle-bundle", written["bundle"])
        self.assertEqual((listed["lifecycle_missing"], len(listed["lifecycle"]["BTCUSDT"])), ([], 1))
        self.refused("INTERVAL_INVALID", "market", "coverage", "--symbols", "BTCUSDT", "--start",
                     "2025-12-31T00:00:30Z", "--end", "2026-01-02T00:00:00Z")
        bars = ("market", "bars", "--symbol", "BTCUSDT", "--start", "2026-01-01T00:00:00Z", "--end",
                "2026-01-03T00:00:00Z")
        page = self.ok(*bars, "--market-day", commit)
        state = self.ok("market", "state")
        self.assertEqual((state["market_day"], len(state["files"])), (commit, 64), "the newest day, as a market day of head")
        jan = FIRST + 8 * DAY
        self.assertEqual((page["market_day"], page["bars"]["count"], page["next_start"], page["funding"]["count"]),
                         (commit, 1440, "2026-01-02T00:00:00Z", 3))
        self.assertEqual(page["bars"]["rows"][0], [jan, jan + MINUTE - 1, *["100055.30000000"] * 4, "0.0000"])
        whole = self.ok(*bars, "--output", str(self.tmp / "new" / "bars.json"))  # its directory made, as candidate export does
        self.assertEqual((whole["bars"], whole["next_start"]), ({"columns": page["bars"]["columns"], "count": 2880}, None))
        written = json.loads(Path(whole["output"]).read_text(encoding="utf-8"))
        self.assertEqual((len(written["bars"]["rows"]), written["bars"]["rows"][:1440], written["funding"]["count"]),
                         (2880, page["bars"]["rows"], 6))
        self.refused("KLINE_INTERVAL_NOT_HELD", *bars, "--timeframe", "1d")  # this market imported no klines
        self.refused("PATH_EXISTS", *bars, "--output", whole["output"])
        self.refused("NOT_TEMPORARY_PATH", *bars, "--output", str(NOT_TEMPORARY / "bars.json"))
        self.refused("INTERVAL_INVALID", *bars, "--timeframe", "1d", "--price-type", "MARK")
        self.refused("MONTH_INVALID", "market", "import", "--month", "2026-13")
        self.refused("MONTH_EXISTS", "market", "import", "--month", "2025-12")  # a backfill into rows already held

        # The root: precheck, review and the line
        root_review = self.prechecked("fixture@1", "root")
        line = self.ok(*selection)
        self.assertEqual(line["line"], "fixture-trend")
        self.assertEqual((line["created"], line["market_day"]), (True, commit))

        # An exploration trades inside its line's development period
        draft = self.write("draft.py", SOURCE + "\nDRAFT = True\n")
        explore = ("replay", "explore", *ledger, "--strategy-file", draft, "--strategy-class", "Fixture")
        self.refused("WINDOW_OUTSIDE_DEVELOPMENT", *explore, "--line", "fixture-trend", "--output",
                     str(self.tmp / "explore-outside"), "--", "--start", "2025-12-30T00:00:00Z", "--trade-start",
                     "2025-12-31T00:00:00Z", "--end", "2026-01-02T00:00:00Z", "--universe", "pool")
        explored = self.ok(*explore, "--line", "fixture-trend", "--output", str(self.tmp / "explore"), "--", *PRECHECK)
        self.assertEqual((explored["purpose"], explored["status"]), ("explore", "passed"))
        directory = self.ok("replay", "report", *ledger, "--directory", str(self.tmp / "explore"))
        self.assertEqual((directory["source"], directory["availability"]["unverified"]),
                         ("directory", "unsealed, source unverified, not evidence"))

        # Registration and the sealed replay
        self.refused("PRECHECK_NOT_FOUND", "source", "review", *ledger, "--candidate", "fixture@1", "--runtime",
                     "stand-in:main", "--trial-id", str(explored["trial_id"]), "--verdict", "passed",
                     "--items", self.review_items("items-x.json"), "--reviewer", "reviewer-b", "--brief-code", "x")
        voting = self.write("items-v.json", {**json.loads(Path(self.review_items("items-y.json")).read_text()),
                                             "verdict": "failed"})
        self.refused("REVIEW_INVALID", "source", "review", *ledger, "--candidate", "fixture@1", "--runtime",
                     "stand-in:main", "--trial-id", str(explored["trial_id"]), "--verdict", "passed",
                     "--items", voting, "--reviewer", "reviewer-b", "--brief-code", "x")  # the options give the verdict; the file holds the items alone
        root_body = self.write("root-body.json", self.body("fixture@1", root_review))
        registered = self.ok("registration", "add", *ledger, "--body", root_body, "--", *RUNNER)
        self.assertEqual((registered["grid_points"], registered["line"], registered["replayed"]),
                         (1, "fixture-trend", False))
        self.assertTrue(self.ok("registration", "add", *ledger, "--body", root_body, "--", *RUNNER)["replayed"])
        leftovers = sorted(path.name for path in self.tmp.iterdir() if path.name.startswith(("market-export-",
                                                                                             "registration-inputs-")))
        self.assertEqual(leftovers, [])  # registration removes its fresh export and membership file
        self.refused("USAGE_ERROR", "replay", "run", *ledger, "--market-day", commit, "--candidate", "fixture@1",
                     "--", *RUNNER)
        ran = self.ok("replay", "run", *ledger, "--market-day", commit, "--candidate", "fixture@1", "--registration",
                      str(registered["registration_id"]), "--", *RUNNER)
        self.assertEqual((ran["purpose"], ran["status"]), ("research", "passed"))
        report = self.ok("replay", "report", *ledger, "--trial-id", str(ran["trial_id"]))
        self.assertEqual(report["source"], "sealed")
        self.assertTrue(report["availability"]["economic_evidence_available"], report["availability"])
        tables = self.ok("replay", "report", *ledger, "--trial-id", str(ran["trial_id"]), "--tables")
        self.assertEqual(tables["tables"]["reconciled"]["closed_cycles"], 1)

        # Judgments before the derived registration
        head = self.ok("ledger", "sql", *ledger, "SELECT DOLT_HASHOF('HEAD')")["rows"][0][0]
        first = self.ok("judgment", "add", *ledger, "--kind", "priority", "--line", line["line"], "--based-on", head,
                        "--body", self.write("first.md", "read the root"))
        gated = self.ok("research", "state", *ledger)
        self.assertEqual([gate["code"] for gate in gated["gates"]], ["INTERPRETATION_REQUIRED"])
        self.assertEqual(first["next_actions"], gated["next_actions"])
        judged = self.ok("judgment", "add", *ledger, "--kind", "interpretation", "--line", line["line"],
                         "--based-on", head, "--body", self.write("interpretation.md", "the root trades once"),
                         "--subject", f"role=about,trial={ran['trial_id']}")
        self.assertFalse(judged["replayed"])
        self.assertNotIn("next_actions", judged)
        self.refused("USAGE_ERROR", "judgment", "add", *ledger, "--kind", "interpretation", "--line", line["line"],
                     "--based-on", head, "--body", self.write("empty-subject.md", "x"),
                     "--subject", "role=about,candidate=")
        self.refused("USAGE_ERROR", "judgment", "add", *ledger, "--kind", "interpretation", "--line", line["line"],
                     "--based-on", head, "--body", self.write("superscript-subject.md", "x"),
                     "--subject", "role=about,trial=\u00b2")
        state = self.ok("research", "state", *ledger, "--history")
        self.assertEqual(state["judgment_history"]["entries"][0]["judgment_id"], judged["judgment_id"])
        self.assertEqual((state["gates"], state["next_actions"]), ([], [GO_ON]))
        older = self.ok("research", "state", *ledger, "--history-before", str(judged["judgment_id"]))
        self.assertEqual([entry["judgment_id"] for entry in older["judgment_history"]["entries"]],
                         [first["judgment_id"]])
        # #6196: a session stopped to ask for the closing test right after this answer
        for kind, subject in (("recommendation", "role=recommended,candidate=fixture@1"), ("priority", None)):
            told = self.ok("judgment", "add", *ledger, "--kind", kind, "--line", line["line"], "--based-on", head,
                           "--body", self.write(f"{kind}.md", kind), *(("--subject", subject) if subject else ()))
            self.assertEqual(told["next_actions"], [GO_ON])
            self.assertEqual("deflated Sharpe of fixture@1 (trial " in told.get("tell_user", ""), kind == "recommendation")

        # The child, registered against the root run as its control
        child_file = self.write("child.py", SOURCE.replace("pass", "WIDER = True").replace("2%", "4%"))
        child = self.ok("candidate", "publish", *ledger, "--file", child_file, "--strategy-id", "fixture",
                        "--entry-class", "Fixture", "--description", "the wider child", "--parent", "fixture@1",
                        "--difference", "widen the stop")
        self.assertEqual((child["candidate"], child["parent"]), ("fixture@2", "fixture@1"))
        child_review = self.prechecked("fixture@2", "child")
        mechanism = [{"slice": "trade_structure", "measure": "win_rate", "direction": "up", "duty": "F3",
                      "reason": "a wider stop is hit less often"}]
        child_body = self.body("fixture@2", child_review, control_trial_id=ran["trial_id"],
                               prediction={"mechanism": mechanism, "outcomes": dict(OUTCOMES)},
                               rationale={"external": "", "local": "the root's stop is hit early", "conjecture": ""})
        derived = self.ok("registration", "add", *ledger, "--body", self.write("child-body.json", child_body),
                          "--", *RUNNER)
        second = self.ok("replay", "run", *ledger, "--market-day", commit, "--candidate", "fixture@2", "--registration",
                         str(derived["registration_id"]), "--", *RUNNER, standin=True, scenario={"returns": CHILD_RETURNS})
        self.assertEqual(second["status"], "passed")
        compared = self.ok("hypothesis", "compare", *ledger, "--registration", str(derived["registration_id"]),
                           "--trial-id", str(second["trial_id"]))
        self.assertEqual((compared["trial_id"], compared["control_trial_id"]), (second["trial_id"], ran["trial_id"]))
        self.assertIn("evidence", compared)
        self.assertIn("attribution", compared)

        # Research facts and the candidate list
        counts = self.ok("research", "status", *ledger)
        self.assertEqual((counts["trials"], counts["research_attempts"]), (5, 2))  # an exploration, two prechecks
        state = self.ok("research", "state", *ledger)
        self.assertEqual((state["trials_on_line"], state["review_every"]), (2, 5))
        self.assertIsNotNone(state["current_image"])
        unpulled = self.ok("research", "state", *ledger, "--without-image")
        self.assertEqual((unpulled["current_image"], unpulled["runs_behind_image"]), (None, None))
        self.assertIn("fixture@1", counts["comparison"]["candidates"])
        candidates = self.ok("candidate", "list", *ledger)
        self.assertEqual([item["revision"] for item in candidates["candidates"]], [1, 2])
        self.assertEqual(len(candidates["candidates"][1]["attempts"]), 1)

        looks = self.ok("ledger", "looks", *ledger)
        self.assertEqual(sum(look["trials"] for look in looks["looks"]), counts["trials"])

        # Reproduction, review and export
        reproduced = self.ok("replay", "reproduce", *ledger, "--trial-id", str(ran["trial_id"]),
                             "--output", str(self.tmp / "reproduce"))
        self.assertTrue(reproduced["fingerprints_match"])
        _, review, _ = self.call("ledger", "review", *ledger)
        self.assertEqual(review["runs_checked"], 2)
        self.refused("BACKUP_TARGET_UNSET", "ledger", "export", *ledger)

    def test_init_creates_a_profile_once_and_reads_it_back(self):
        home = self.tmp / "init-home"
        env = {"TRADE_LEDGER_HOME": str(home)}
        created = self.ok("ledger", "init", "--name", "probe-init", "--kind", "isolated", "--service-root",
                          str(self.tmp / "init-service"), env=env)
        self.addCleanup(self.call, "ledger", "service", "stop", "--ledger", created["profile"], env=env)
        self.assertEqual((created["database"], created["branch_grant"], created["schema_version"]),
                         ("probe_init", "main", db.SCHEMA_VERSION))
        self.assertEqual(created["accounts"], {role: db.account_name("probe_init", role) for role in ("writer", "reader")})
        self.assertNotIn("password", json.dumps(created))
        self.refused("PROFILE_EXISTS", "ledger", "init", "--name", "probe-init", "--kind", "isolated", "--service-root",
                     str(self.tmp / "init-service"), env=env)
        # One profile file per name, whatever it holds: neither init replaces the other's profile.
        self.refused("PROFILE_EXISTS", "market", "init", "--name", "probe-init", "--kind", "isolated", "--root",
                     str(self.tmp / "init-market"), env=env)
        self.assertFalse((self.tmp / "init-market").exists())
        market = self.ok("market", "init", "--name", "probe-market", "--kind", "isolated", "--root",
                         str(self.tmp / "init-market"), env=env)
        kept = Path(market["profile"]).read_bytes()
        self.refused("PROFILE_EXISTS", "ledger", "init", "--name", "probe-market", "--kind", "isolated",
                     "--service-root", str(self.tmp / "init-service"), env=env)
        self.assertEqual(Path(market["profile"]).read_bytes(), kept)
        self.assertFalse(self.ok("ledger", "service", "stop", "--ledger", "probe-init", env=env)["running"])
        self.assertFalse(self.ok("ledger", "service", "status", "--ledger", "probe-init", env=env)["running"])
        self.refused("LEDGER_UNAVAILABLE", "candidate", "list", "--ledger", "probe-init", env=env)
        self.assertTrue(self.ok("ledger", "service", "start", "--ledger", "probe-init", env=env)["running"])
        # A Paper database on the same service: its own schema, never active, never the research ledger.
        self.refused("LEDGER_KIND", "ledger", "init", "--name", "probe-paper", "--kind", "active", "--holds", "paper",
                     "--service-root", str(self.tmp / "init-service"), "--backup-root", str(self.tmp / "b"), env=env)
        paper = self.ok("ledger", "init", "--name", "probe-paper", "--kind", "isolated", "--holds", "paper",
                        "--service-root", str(self.tmp / "init-service"), env=env)
        self.assertEqual((paper["holds"], paper["schema_version"]), ("paper", db.PAPER_SCHEMA_VERSION))
        self.refused("LEDGER_KIND", "candidate", "list", "--ledger", "probe-paper", env=env)
        self.refused("LEDGER_KIND", "paper", "list", "--ledger", "probe-init", env=env)
        self.assertTrue(self.ok("ledger", "service", "status", "--ledger", "probe-paper", env=env)["running"])
        # The release reads every database's generation through the health check, the Paper one included.
        self.assertTrue(self.ok("ledger", "service", "check", "--ledger", "probe-paper", env=env)["running"])

    def test_market_init_makes_a_directory(self):
        root = self.tmp / "market-kept"
        created = self.ok("market", "init", "--name", "market-kept", "--kind", "isolated", "--root", str(root))
        self.assertEqual(json.loads(Path(created["profile"]).read_text()),
                         {"name": "market-kept", "holds": "market", "kind": "isolated", "root": str(root)})
        self.assertEqual(sorted(path.name for path in root.iterdir()), ["lock"])
        self.refused("PROFILE_EXISTS", "market", "init", "--name", "market-kept", "--kind", "isolated", "--root",
                     str(self.tmp / "market-other"))
        self.refused("MARKET_EXISTS", "market", "init", "--name", "market-other", "--kind", "isolated", "--root",
                     str(root))
        broken = self.tmp / "market-broken-link"
        broken.symlink_to(self.tmp / "market-missing")
        for blocked in (broken, broken / "sub", self.tmp / "market-kept" / "lock" / "sub"):
            self.refused("MARKET_EXISTS", "market", "init", "--name", "market-other", "--kind", "isolated",
                         "--root", str(blocked))
        self.refused("MARKET_EMPTY", "market", "bars", "--market", created["profile"], "--symbol", "BTCUSDT",
                     "--start", "2026-01-01T00:00:00Z", "--end", "2026-01-02T00:00:00Z")
        self.refused("MARKET_EMPTY", "market", "state", "--market", created["profile"])

    def test_scaffolds_usage_and_refusals_outside_a_ledger(self):
        made = self.ok("candidate", "new", "--output", str(self.tmp / "scaffold"), "--strategy-id", "fresh",
                       "--entry-class", "Fresh")
        self.assertEqual(made["files"][0], "strategy.py")  # tests/cli/test_scaffold.py loads it natively
        self.refused("PATH_EXISTS", "candidate", "new", "--output", str(self.tmp / "scaffold"), "--strategy-id", "x")
        self.refused("NOT_TEMPORARY_PATH", "candidate", "new", "--output", str(NOT_TEMPORARY / "scaffold"), "--strategy-id", "x")
        self.refused("USAGE_ERROR", "nothing", "here")
        self.refused("USAGE_ERROR", "market", "follow", "--market", "m.json", "--bars-from", "2024-01",
                     "--symbols", "BTCUSDT")
        self.refused("USAGE_ERROR", "candidate", "publish", "--ledger", self.ledger)
        self.refused("USAGE_ERROR", "candidate", "list", "--ledger", self.ledger, "--", "--start", "x")
        self.refused("LEDGER_UNKNOWN", "candidate", "list", "--ledger", "no-such-profile")
        empty = self.tmp / "no-reports"  # `replay report --directory` alone reads no ledger, so it looks for none (#3708)
        empty.mkdir()
        env = {"TRADE_LEDGER_HOME": str(self.tmp / "no-profiles")}
        self.refused("NATIVE_SUMMARY_MISSING", "replay", "report", "--directory", str(empty), env=env)
        # an option a command does not read is refused, never ignored (#4969, #4970, #4971)
        for flags in (("--review", str(self.tmp / "review")), ("--tables",), ("--exposures",), ("--at", "main"),
                      ("--reproduction", str(empty)), ("--reproduction-trial", "0"), ("--first-precheck", str(empty))):
            with self.subTest(flags=flags):
                self.refused("USAGE_ERROR", "replay", "report", "--directory", str(empty), *flags, env=env)
        bound = self.refused("USAGE_ERROR", "replay", "report", "--directory", str(empty), "--exposures-to",
                             "2026-01-02T00:00:00Z", env=env)
        self.assertIn("--exposures-to read a sealed run", bound["message"], "the bound reaches the report (#6518)")
        for value in ("1767225600000", "2026-01-02", "2026-01-02T00:00:00", "2026-01-02T08:00:00+08:00"):
            with self.subTest(value=value):  # UTC with Z only: a bare number would be read as nanoseconds
                self.assertIn("--exposures-from", self.refused(
                    "USAGE_ERROR", "replay", "report", "--trial-id", "1", "--exposures", "--exposures-from", value,
                    env=env)["message"])
        for argv in (("stop", "--ledger", "no-such-profile", "--port", "9999"),
                     ("status", "--ledger", "no-such-profile", "--service-root", str(empty)),
                     ("start", "--ledger", "no-such-profile", "--controllers", str(empty)),
                     ("check", "--ledger", "no-such-profile", "--setup", "x:1"),
                     ("run", "--ledger", "no-such-profile", "--service-root", str(empty), "--data-dir", str(empty),
                      "--backup-root", str(empty))):
            with self.subTest(argv=argv):
                self.refused("USAGE_ERROR", "ledger", "service", *argv, env=env)
        self.refused("USAGE_ERROR", "paper", "defaults", "--ledger", "no-such-profile", "--candidate", "a@1", env=env)
        for argv in (("--trial-id", "1"), ("--trial-id", "1", "--directory", str(empty)), ()):
            self.refused("LEDGER_UNKNOWN", "replay", "report", *argv, env=env)
        # a ledger with no history trials has no line to plan on a market's days, so it needs no market profile
        self.assertEqual(self.ok("research", "history", "--ledger", self.ledger, env=env)["lines"], [])
        self.refused("LEDGER_UNKNOWN", "research", "history", "--ledger", self.ledger, "--market", "no-such-market", env=env)
        self.refused("NOT_TEMPORARY_PATH", "ledger", "temp", "--root", str(NOT_TEMPORARY / "ledger"))
