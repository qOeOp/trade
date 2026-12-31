"""Ledger base on a throwaway Dolt 2.7.2 service: init, accounts, connections, pinned reads, writes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import stat
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import pymysql

from engine import config as engine_config
from ledger import db, evidence, execution, server, trials
from mcp_service import tools
from registration import precheck
from shared import paths, profiles as profile_directory
from shared.errors import Refusal
from tests.ledger.dolt import BINARY, SKIP, Service
from tests.helpers import refused, tempdir


def bundle_insert(name: str, wait=None):
    def insert(conn, op):
        conn.rows("INSERT INTO evidence_bundle (bundle, kind, op_id, created_at) VALUES (%s, 'agent', %s, '2000-01-01')",
                  (name, op))
        conn.rows("INSERT INTO evidence_content (content) VALUES (%s)", (name.encode(),))
        conn.rows("INSERT INTO evidence (bundle, path, sha256) VALUES (%s, 'a.txt', %s)",
                  (name, hashlib.sha256(name.encode()).hexdigest()))
        if wait is not None:
            wait()
        return {"bundle": name}
    return insert


def trial_insert(conn, op, purpose="explore", source_sha256="e" * 64, market_day="2026-03-01") -> int:
    """A trial row written directly (ledger.open_trial derives these columns from a coverage receipt)."""
    conn.rows("INSERT INTO trial (purpose, source_sha256, image_ref, platform, market_day, "
              "universe_rule, export_sha256, comparable_config_sha256, execution, starting_balance, input_start, "
              "trade_start, trade_end, runner_argv, op_id) VALUES (%s, %s, %s, 'linux/arm64', %s, "
              "'usdt-perp-listed30d-v1', %s, %s, 'bars', 100000, '2026-01-01', '2026-01-02', '2026-02-01', '[]', "
              "%s)",
              (purpose, source_sha256, "img@sha256:" + "a" * 64, market_day, "e" * 64, "c" * 64, op))
    (trial_id,), = conn.rows("SELECT LAST_INSERT_ID()")
    return trial_id


class ActiveLedgerWriterTests(unittest.TestCase):
    """No Dolt: the refusal comes before any connection; past it, a profile with no service is LEDGER_UNKNOWN."""

    def test_the_active_research_ledger_takes_writes_only_from_the_service_image(self):
        nowhere = Path(tempfile.gettempdir()) / "no-ledger-service"

        def code(kind, role, holds="research", code=""):
            profile = db.LedgerProfile(name="p", database="p", service_root=nowhere, kind=kind, holds=holds)
            with patch.dict(os.environ, {"TRADE_CODE": code}):
                return refused(db.connect, profile, role).code
        self.assertEqual(code("active", "writer"), "LEDGER_WRITE_OUTSIDE_IMAGE")
        for kind, role, holds, image in (("active", "reader", "research", ""), ("active", "writer", "research", "image"),
                                         ("temporary", "writer", "research", ""), ("isolated", "writer", "research", ""),
                                         (None, "writer", "research", "image"), ("isolated", "writer", "paper", "")):
            with self.subTest(kind=kind, role=role, holds=holds, image=image):
                self.assertEqual(code(kind, role, holds, image), "LEDGER_UNKNOWN")


class SchemaSpellingTests(unittest.TestCase):
    """No Dolt: the schema's ENUMs read as text."""

    def test_the_python_spellings_of_the_schema_enums_agree_with_it(self):
        schema = (Path(__file__).parents[2] / "ledger" / "schema.sql").read_text()
        tables = dict(re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", schema, re.S))

        def values(table: str, column: str) -> tuple[str, ...]:
            spelled, = re.findall(rf"^  {column} ENUM\(([^)]*)\)", tables[table], re.M)
            return tuple(re.findall(r"'(\w+)'", spelled))

        statuses = [values("source_review", f"{item}_status") for item in ("api", "causal", "activity", "readiness")]
        pairs = [(evidence.KINDS, values("evidence_bundle", "kind")),
                 (execution.OUTCOMES, values("trial_capture", "outcome_kind")),
                 *((execution.STATES, values("trial_capture", f"{stage}_state"))
                   for stage in ("native", "audit", "fingerprint")),
                 (trials.PURPOSES, values("trial", "purpose")), (trials.PURPOSES, values("source_review", "purpose")),
                 (trials.EXECUTIONS, values("trial", "execution")), (engine_config.EXECUTIONS, values("trial", "execution")),
                 *((precheck.ITEM_STATUSES, spelled) for spelled in statuses),
                 (precheck.VERDICTS, values("source_review", "verdict"))]
        for python, sql in pairs:
            self.assertEqual(python, sql)
        trial_kinds, = re.findall(r"CHECK \(\(kind IN \(([^)]*)\)\) = \(trial_id IS NOT NULL\)\)",
                                  tables["evidence_bundle"])
        self.assertEqual(evidence.TRIAL_KINDS, tuple(re.findall(r"'(\w+)'", trial_kinds)))


@unittest.skipUnless(BINARY, SKIP)
class DoltBinaryTests(unittest.TestCase):
    """No Dolt: stand-in executables."""

    def executable(self, body: str) -> Path:
        directory = tempdir(self.addCleanup, prefix="dolt-standin-")
        path = directory / "dolt"
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        path.chmod(0o755)
        return path

    def test_a_failing_version_check_is_refused_with_its_exit_code_and_stderr(self):
        binary = self.executable("echo 'Failed to load the global config.' >&2\nexit 1\n")
        caught = refused(server.binary, binary)
        self.assertEqual(caught.code, "DOLT_BINARY")
        self.assertIn("exit 1: Failed to load the global config.", caught.message)

    def test_the_version_check_runs_in_its_own_quiet_home_and_directory_and_removes_them(self):
        binary = self.executable(f"""[ "$(pwd -P)" = "$(cd "$DOLT_ROOT_PATH" && pwd -P)" ] || exit 3
[ "$DOLT_DISABLE_EVENT_FLUSH" = true ] || exit 4
grep -q '"versioncheck.disabled": "true"' "$DOLT_ROOT_PATH/.dolt/config_global.json" || exit 5
grep -q '"metrics.disabled": "true"' "$DOLT_ROOT_PATH/.dolt/config_global.json" || exit 6
echo "$DOLT_ROOT_PATH" > "$(dirname "$0")/home"
echo 'dolt version {server.DOLT_VERSION}'
""")
        self.assertEqual(server.binary(binary), str(binary.resolve()))
        home = Path((binary.parent / "home").read_text(encoding="utf-8").strip())
        self.assertNotEqual(home, Path.home())
        self.assertFalse(home.exists())


class LedgerBaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        cls.profile = cls.service.ledger("base")

    def seq(self, profile=None) -> int:
        return self.service.sql(profile or self.profile, "SELECT seq FROM ledger_head")[0][0]

    # init

    def test_init_creates_the_whole_schema_its_guards_and_private_accounts(self):
        profile = self.service.ledger("fresh")
        tables = {name for name, _ in self.service.sql(profile, "SHOW FULL TABLES")}
        created = {statement.split()[2] for statement in db._statements(db.SCHEMA.read_text(encoding="utf-8"))
                   if statement.startswith("CREATE TABLE")}
        self.assertLessEqual({"trial", "run", "research_registration", "line_close"}, created)
        self.assertLessEqual(created, tables)
        triggers = {name for (name,) in self.service.sql(profile, "SELECT trigger_name FROM "
                                                                  "information_schema.triggers")}
        self.assertLessEqual({"trial_created", "run_sealed"}, triggers)
        self.assertNotIn(("trial_capture", "created_at"), set(self.service.sql(profile, (
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = DATABASE()"))),
            "#4690: no stored column without a reader")
        self.assertEqual(self.service.sql(profile, "SELECT version FROM ledger_schema"), [(db.SCHEMA_VERSION,)])
        self.assertEqual(self.service.sql(profile, "SELECT singleton, op_id FROM ledger_head")[0], (1, "schema"))
        for path in (self.service.home / "fresh.json", profile.service_root / "service.json"):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, path)
        with db.connect(profile, "reader") as conn:
            self.assertEqual(conn.rows("SELECT COUNT(*) FROM dolt_status"), [(0,)])

    def test_the_writer_may_insert_everywhere_but_where_the_administrator_records_earlier_looks(self):
        """What earlier lines' ledgers counted sets the holdout gate: written with the schema, by nothing after it."""
        profile = self.service.ledger("granted")
        grants = " ".join(grant for (grant,) in self.service.sql(
            profile, f"SHOW GRANTS FOR '{db.account_name(profile.database, 'writer')}'@'%'"))
        with db.connect(profile, "writer") as conn:
            tables = {name for name, kind in conn.rows("SHOW FULL TABLES") if kind == "BASE TABLE"} - {"earlier_look"}
            for table in tables:
                self.assertRegex(grants, f"INSERT[^`]* ON `{profile.database}`.`{table}`")
            columns = "(line, trade_start, trade_end, symbols, trials) VALUES ('v0.1', '2024-01-01', '2025-01-01', 'A', 1)"
            for statement in (f"INSERT INTO earlier_look {columns}", f"REPLACE INTO earlier_look {columns}",
                              "UPDATE earlier_look SET trials = 1", "DELETE FROM earlier_look"):
                with self.subTest(statement):
                    self.assertEqual(refused(conn.rows, statement).code, "LEDGER_PERMISSION")
            self.assertEqual(conn.rows("SELECT COUNT(*) FROM earlier_look"), [(0,)])

    def test_earlier_looks_are_one_row_a_line_window_and_contracts(self):
        profile = self.service.ledger("looked")
        insert = "INSERT INTO earlier_look (line, trade_start, trade_end, symbols, trials) VALUES "
        self.service.sql(profile, insert + "('v0.1', '2024-01-01', '2025-01-01', 'A,B', 2), "
                                           "('v0.1', '2024-01-01', '2025-01-01', 'A', 2)")
        for row, why in (("('v0.1', '2024-01-01', '2025-01-01', 'A,B', 3)", "counted twice"),
                         ("('v0.2', '2024-01-01', '2025-01-01', 'A', 0)", "no look"),
                         ("('v0.2', '2025-01-01', '2025-01-01', 'A', 1)", "an empty window")):
            with self.subTest(why), self.assertRaises(pymysql.MySQLError):
                self.service.sql(profile, insert + row)

    def test_init_result_holds_no_password(self):
        result = db.init("nopass", "test_nopass", self.profile.service_root, "isolated", dolt_binary=BINARY)
        config = server.service_config(self.profile.service_root)
        secrets = {config["root_password"], *(item["password"] for item in config["databases"]["test_nopass"].values())}
        dumped = json.dumps(result, default=str) + json.dumps(db.load_profile("nopass").as_json())
        self.assertFalse(any(secret in dumped for secret in secrets))

    def test_long_database_names_have_distinct_private_accounts(self):
        profiles = [db.init(f"long-{suffix}", "x" * 63 + suffix, self.profile.service_root, "isolated",
                            dolt_binary=BINARY)["profile"] for suffix in ("a", "b")]
        config = server.service_config(self.profile.service_root)
        names = [config["databases"][profile.database][role]["user"]
                 for profile in profiles for role in db.ROLES]
        self.assertEqual(len(set(names)), 4)
        self.assertTrue(all(len(name) <= 32 for name in names))
        self.assertEqual(config["databases"][self.profile.database]["writer"]["user"],
                         db.account_name(self.profile.database, "writer"))
        for profile, other in ((profiles[0], profiles[1]), (profiles[1], profiles[0])):
            with db.connect(profile, "writer") as writer:
                self.assertEqual(db.write(writer, "probe", {"bundle": "long"}, "evidence_bundle",
                                          bundle_insert("long"))["write_status"], "written")
            for role in db.ROLES:
                with db.connect(profile, role) as conn:
                    self.assertEqual(conn.rows("SELECT version FROM ledger_schema"), [(db.SCHEMA_VERSION,)])
                    with self.assertRaises(Refusal):
                        conn.rows(f"SELECT version FROM `{other.database}`.ledger_schema")

    def test_init_refusals(self):
        for name, database in (("bad name", "ok"), ("ok", "bad-database")):
            with self.subTest(name=name):
                self.assertEqual(refused(lambda: db.init(name, database, self.profile.service_root, "isolated",
                                                         dolt_binary=BINARY)).code, "INVALID_NAME")
        self.assertEqual(refused(lambda: db.init("x", "x", self.profile.service_root, "eternal",
                                                 dolt_binary=BINARY)).code, "INVALID_NAME")
        self.assertEqual(refused(lambda: db.init("base", "other", self.profile.service_root, "isolated",
                                                 dolt_binary=BINARY)).code, "PROFILE_EXISTS")
        # A market's profile or a file that does not read as a profile is never replaced either.
        for stem, content in (("market", '{"name": "market", "holds": "market", "kind": "isolated", "root": "/m"}'),
                              ("unreadable", "not json")):
            with self.subTest(stem=stem):
                kept = self.service.home / f"{stem}.json"
                kept.write_text(content)
                self.addCleanup(kept.unlink)
                self.assertEqual(refused(lambda: db.init(stem, stem, self.profile.service_root, "isolated",
                                                         dolt_binary=BINARY)).code, "PROFILE_EXISTS")
                self.assertEqual(kept.read_text(), content)
        self.assertEqual(refused(lambda: db.init("again", self.profile.database, self.profile.service_root,
                                                 "isolated", dolt_binary=BINARY)).code, "LEDGER_EXISTS")
        self.assertEqual(refused(lambda: db.init("nobin", "nobin", self.profile.service_root, "isolated",
                                                 dolt_binary=Path("/bin/echo"))).code, "DOLT_BINARY")
        deep = self.service.root / ("d" * 120)
        self.assertEqual(refused(lambda: db.init("deep", "deep", deep, "isolated", dolt_binary=BINARY)).code,
                         "LEDGER_START")
        self.assertFalse(deep.exists())
        left = self.service.root / "left"  # a directory with files but no service.json (#4842)
        left.mkdir()
        (left / "data").mkdir()
        self.assertEqual(refused(lambda: db.init("left", "left", left, "isolated", dolt_binary=BINARY)).code,
                         "PATH_EXISTS")
        self.assertEqual([path.name for path in left.iterdir()], ["data"])

    def test_init_takes_an_existing_empty_service_directory(self):
        service = Service()
        self.addCleanup(service.close)
        service.service_root.mkdir(mode=0o755)  # as mktemp -d or an interrupted init leaves it (#4842)
        service.ledger("empty")
        self.assertTrue((service.service_root / "service.json").exists())
        self.assertEqual(stat.S_IMODE(service.service_root.stat().st_mode), 0o700)

    def test_the_active_ledger_is_unique_and_lives_outside_temporary_roots(self):
        backup = self.service.root / "backup"
        self.assertEqual(refused(lambda: db.init("live", "live", self.service.root / "live", "active",
                                                 backup_root=backup, dolt_binary=BINARY)).code, "ISOLATION_BREACH")
        self.assertEqual(refused(lambda: db.init("live", "live", paths.REPOSITORY / "never-created", "active",
                                                 dolt_binary=BINARY)).code, "ISOLATION_BREACH")
        self.assertFalse((self.service.root / "live").exists())
        self.assertFalse((paths.REPOSITORY / "never-created").exists())
        active = self.service.home / "prod.json"
        active.write_text(json.dumps({"name": "prod", "kind": "active", "holds": "research", "database": "research",
                                      "service": "/nonexistent", "backup": None}))
        self.addCleanup(active.unlink)
        self.assertEqual(refused(lambda: db.init("copy", "research", self.profile.service_root, "isolated",
                                                 dolt_binary=BINARY)).code, "ISOLATION_BREACH")
        self.assertEqual(refused(lambda: db.init("second", "second", paths.REPOSITORY / "never-created", "active",
                                                 backup_root=paths.REPOSITORY / "never-backup",
                                                 dolt_binary=BINARY)).code, "LEDGER_EXISTS")

    # connect

    def test_connect_refusals(self):
        with self.assertRaises(ValueError):
            db.connect(self.profile, "admin")
        unknown = db.LedgerProfile(**{**self.profile.__dict__, "database": "test_missing"})
        self.assertEqual(refused(lambda: db.connect(unknown, "reader")).code, "LEDGER_UNKNOWN")
        self.assertEqual(refused(db.load_profile, "nope").code, "LEDGER_UNKNOWN")
        stopped = tempdir(self.addCleanup, prefix="lgx-", dir="/tmp")
        config = server.service_config(self.profile.service_root)
        (stopped / "service.json").write_text(json.dumps({**config, "socket": str(stopped / "none.sock")}))
        self.assertEqual(refused(lambda: db.connect(db.LedgerProfile(**{**self.profile.__dict__,
                                                                         "service_root": stopped}), "reader")).code,
                         "LEDGER_UNAVAILABLE")
        wrong = json.loads(json.dumps(config))
        wrong["databases"][self.profile.database]["reader"]["password"] = "wrong"
        (stopped / "service.json").write_text(json.dumps(wrong))
        self.assertEqual(refused(lambda: db.connect(db.LedgerProfile(**{**self.profile.__dict__,
                                                                         "service_root": stopped}), "reader")).code,
                         "LEDGER_PERMISSION")
        with patch.dict(db.SCHEMAS, research=(db.SCHEMA, db.SCHEMA_VERSION + 1)):
            self.assertEqual(refused(lambda: db.connect(self.profile, "reader")).code, "SCHEMA_MISMATCH")

    def test_statements_keep_their_read_timeout_after_the_short_handshake(self):
        with db.connect(self.profile, "reader") as conn:
            self.assertEqual(conn.raw._read_timeout, 600)
            self.assertEqual(conn.rows("SELECT 1"), [(1,)])
        root = server.connect_root(server.service_config(self.profile.service_root))
        self.addCleanup(root.close)
        self.assertIsNone(root._read_timeout)

    def test_the_writer_may_only_insert_and_bump_the_head_on_the_research_branch(self):
        writer = db.connect(self.profile, "writer")
        self.addCleanup(writer.close)
        for statement in ("UPDATE candidate SET description = 'x'", "DELETE FROM evidence_bundle",
                          "REPLACE INTO evidence_bundle (bundle, kind, op_id) VALUES ('b', 'agent', 'o')", "TRUNCATE trial",
                          "DROP TABLE run", "UPDATE ledger_schema SET version = 2", "DELETE FROM ledger_head",
                          "CALL DOLT_RESET('--hard', 'HEAD~1')", "CALL DOLT_TAG('x')", "CALL DOLT_BRANCH('x')",
                          "CALL DOLT_CHECKOUT('-b', 'y')", "ALTER TABLE run ADD COLUMN x INT",
                          "DELETE FROM dolt_branch_control",
                          "UPDATE run SET product_commit = REPEAT('e', 40)"):  # a reading is a commitment (#5523)
            with self.subTest(statement=statement):
                self.assertEqual(refused(lambda: writer.rows(statement)).code, "LEDGER_PERMISSION")
        reader = db.connect(self.profile, "reader")
        self.addCleanup(reader.close)
        self.assertEqual(refused(lambda: reader.rows(
          "INSERT INTO evidence_bundle (bundle, kind, op_id) VALUES ('r', 'agent', 'r')")).code, "LEDGER_PERMISSION")
        self.service.sql(self.profile, "CALL DOLT_BRANCH('side', 'main')")
        config = server.service_config(self.profile.service_root)
        account = config["databases"][self.profile.database]["writer"]
        raw = pymysql.connect(unix_socket=config["socket"], user=account["user"], password=account["password"],
                              database=f"{self.profile.database}/side", autocommit=True)
        self.addCleanup(raw.close)
        # Dolt 2.7.2 lets the writer insert into a table with a BEFORE INSERT trigger on another branch (ledger.db);
        # what holds is that nothing else is written there and nothing is committed.
        for statement in ("INSERT INTO evidence_content (content) VALUES ('s')",
                          "CALL DOLT_COMMIT('-a', '-m', 'side')"):
            with self.subTest(branch="side", statement=statement), self.assertRaises(pymysql.MySQLError), \
                    raw.cursor() as cursor:
                cursor.execute(statement)

    def test_no_account_reads_or_writes_a_server_file(self):
        out = tempdir(self.addCleanup)
        for role in ("reader", "writer"):
            with db.connect(self.profile, role) as conn:
                for statement in (f"SELECT version FROM ledger_schema INTO OUTFILE '{out / role}.txt'",
                                  f"SELECT version FROM ledger_schema INTO DUMPFILE '{out / role}.bin'",
                                  f"SELECT LOAD_FILE('{self.profile.service_root / 'service.json'}')"):
                    with self.subTest(role=role, statement=statement), self.assertRaises(pymysql.MySQLError), \
                            conn.raw.cursor() as cursor:
                        cursor.execute(statement)
        self.assertEqual(list(out.iterdir()), [])

    def test_the_writer_cannot_overwrite_through_upserts_or_generated_hashes(self):
        with db.connect(self.profile, "writer") as writer:
            db.write(writer, "probe", {"bundle": "upsert"}, "evidence_bundle", bundle_insert("upsert"))
            self.assertEqual(refused(lambda: writer.rows(
              "INSERT INTO evidence_bundle (bundle, kind, op_id) VALUES ('upsert', 'agent', 'u') "
              "ON DUPLICATE KEY UPDATE op_id = 'hijacked'")).code, "LEDGER_PERMISSION")

            def forged(statement):
                def insert(conn, op):
                    conn.rows("INSERT INTO evidence_bundle (bundle, kind, op_id) VALUES ('forged', 'agent', %s)",
                              (op,))
                    conn.rows(statement, ("0" * 64,))
                    return {}
                return insert

            # The ledger derives a content's hash, and a bundle file can only name a stored content.
            for number, statement in enumerate(("INSERT INTO evidence_content (content, sha256) VALUES ('x', %s)",
                                                "INSERT INTO evidence (bundle, path, sha256) VALUES ('forged', 'a', %s)")):
                self.assertEqual(refused(lambda: db.write(writer, "probe", {"forged": number}, "evidence_bundle",
                                                          forged(statement))).code, "DOLT_SQL_ERROR")
        (stored,), = self.service.sql(self.profile, "SELECT op_id FROM evidence_bundle WHERE bundle = 'upsert'")
        self.assertTrue(stored.startswith("probe:"))
        self.assertEqual(self.service.sql(self.profile, "SELECT COUNT(*) FROM evidence_bundle WHERE bundle = 'forged'"),
                         [(0,)])

    def test_a_market_day_is_a_date_and_reads_back_as_its_reference(self):
        with db.connect(self.profile, "writer") as writer:
            def trial(market_day):
                return db.write(writer, "probe", {"market_day": market_day}, "trial",
                                lambda conn, op: {"trial_id": trial_insert(conn, op, market_day=market_day)})

            self.assertEqual(refused(lambda: trial("2026-02-30")).code, "DOLT_SQL_ERROR")  # no such day
            trial_id = trial("2026-03-01")["record"]["trial_id"]
            statement = "SELECT market_day FROM trial WHERE trial_id = %s"
            self.assertEqual((writer.rows(statement, (trial_id,)), writer.one(statement, (trial_id,))),
                             ([("2026-03-01",)], {"market_day": "2026-03-01"}))

    def test_run_rows_keep_reports_and_open_positions_consistent(self):
        with db.connect(self.profile, "writer") as writer:

            def run(failure_reasons, fingerprints, cycle_closed=None, open_unrealized=None,
                    report=lambda reasons: None if reasons else "{}"):
                def insert(conn, op):
                    trial_id = trial_insert(conn, op)
                    reading = report(failure_reasons)
                    conn.rows("INSERT INTO run (trial_id, failure_reasons, fingerprints, report, product_commit, op_id) "
                              "VALUES (%s, %s, %s, %s, %s, %s)", (trial_id, failure_reasons, fingerprints, reading,
                                                                  None if reading is None else "f" * 40, op))
                    conn.rows("INSERT INTO run_cycle (trial_id, seq, instrument_id, side, ts_opened_ns, ts_closed_ns, "
                              "realized_pnl, commissions, funding, open_unrealized) VALUES (%s, 1, 'A', 'long', 1, %s, "
                              "0, 0, 0, %s)", (trial_id, cycle_closed, open_unrealized))
                    return {"trial_id": trial_id}
                return db.write(writer, "probe", {"run": [failure_reasons, fingerprints, cycle_closed, open_unrealized]},
                                "trial", insert)

            passed = run(None, '{"orders": 1}', cycle_closed=None, open_unrealized="1.5")
            invalid = run('["A1"]', None, cycle_closed=2)
            for arguments in (('["A1"]', '{"orders": 1}'), (None, None), ('{"code": "A1"}', None),
                              (None, '{"orders": 1}', 2, "1.5"), (None, '{"orders": 1}', None, None, lambda _: None),
                              ('["A1"]', None, 3, None, lambda _: "{}")):  # a passed run, and only one, holds a reading
                with self.subTest(arguments=arguments):
                    self.assertEqual(refused(lambda: run(*arguments)).code, "DOLT_SQL_ERROR")
        statuses = dict(self.service.sql(self.profile, "SELECT trial_id, status FROM run WHERE trial_id IN (%s, %s)",
                                         (passed["record"]["trial_id"], invalid["record"]["trial_id"])))
        self.assertEqual(statuses, {passed["record"]["trial_id"]: "passed", invalid["record"]["trial_id"]: "invalid"})

    # read_as_of

    def test_read_as_of_pins_an_exact_commit_and_reads_its_state(self):
        with db.connect(self.profile, "writer") as writer:
            before = db.head_commit(writer)
            written = db.write(writer, "probe", {"bundle": "pinned"}, "evidence_bundle", bundle_insert("pinned"))
        with db.read_as_of(self.profile, before) as old, db.read_as_of(self.profile) as new:
            self.assertEqual(old.resolved_commit, before)
            self.assertEqual(new.resolved_commit, written["commit"])
            self.assertEqual(old.rows("SELECT COUNT(*) FROM evidence_bundle WHERE bundle = 'pinned'"), [(0,)])
            self.assertEqual(new.rows("SELECT COUNT(*) FROM evidence_bundle WHERE bundle = 'pinned'"), [(1,)])
            self.assertEqual(refused(lambda: db.write(new, "x", {}, "evidence_bundle", bundle_insert("never"))).code,
                             "READ_ONLY_CONNECTION")
            self.assertEqual(refused(lambda: new.rows(
              "INSERT INTO evidence_bundle (bundle, kind, op_id) VALUES ('n', 'agent', 'n')")).code,
                "LEDGER_PERMISSION")
        with db.read_as_of(self.profile, "main") as branch:
            self.assertEqual(branch.resolved_commit, written["commit"])

    def test_read_as_of_refusals(self):
        for ref in ("", "a;DROP TABLE run", "../x", "x y"):
            with self.subTest(ref=ref):
                self.assertEqual(refused(lambda: db.read_as_of(self.profile, ref)).code, "INVALID_REF")
        self.assertEqual(refused(lambda: db.read_as_of(self.profile, "nosuchbranch")).code, "UNKNOWN_REF")
        self.assertEqual(refused(lambda: db.read_as_of(self.profile, "a" * 32)).code, "UNKNOWN_REF")
        with patch.dict(db.SCHEMAS, research=(db.SCHEMA, db.SCHEMA_VERSION + 1)):
            self.assertEqual(refused(lambda: db.read_as_of(self.profile)).code, "SCHEMA_MISMATCH")

    # write

    def test_a_write_advances_the_head_once_and_stamps_its_time(self):
        start = self.seq()
        with db.connect(self.profile, "writer") as writer:
            written = db.write(writer, "probe", {"bundle": "once"}, "evidence_bundle", bundle_insert("once"))
            # a row an UPDATE wrote the op_id to names its commit too (#4984)
            self.assertEqual(db._commit_of(writer, "ledger_head", written["op_id"]), written["commit"])
        self.assertEqual(self.seq(), start + 1)
        (created,), = self.service.sql(self.profile, "SELECT created_at FROM evidence_bundle WHERE bundle = 'once'")
        self.assertLess(abs(created - datetime.now(UTC).replace(tzinfo=None)), timedelta(minutes=1))

    def test_write_refusals_leave_nothing_behind(self):
        start = self.seq()
        with db.connect(self.profile, "reader") as reader:
            self.assertEqual(refused(lambda: db.write(reader, "x", {}, "evidence_bundle", bundle_insert("r"))).code,
                             "READ_ONLY_CONNECTION")
        with db.connect(self.profile, "writer") as writer:

            def unpublished_trial(purpose):
                def insert(conn, op):
                    trial_insert(conn, op, purpose, "f" * 64)
                    return {}
                return insert

            for purpose in ("precheck", "research"):
                with self.subTest(purpose=purpose):
                    self.assertEqual(refused(lambda: db.write(writer, "probe", {"t": purpose}, "trial",
                                                              unpublished_trial(purpose))).code, "DOLT_SQL_ERROR")

            def update(conn, op):
                conn.rows("UPDATE candidate SET description = 'edited'")
                return {}

            self.assertEqual(refused(lambda: db.write(writer, "probe", {"u": 1}, "candidate", update)).code,
                             "LEDGER_PERMISSION")

            def duplicate(conn, op):
                conn.rows("INSERT INTO ledger_schema VALUES (1, 1)")
                return {}

            self.assertEqual(refused(lambda: db.write(writer, "probe", {"d": 1}, "evidence_bundle", duplicate)).code,
                             "DOLT_SQL_ERROR")
            self.assertEqual(writer.rows("SELECT COUNT(*) FROM trial WHERE source_sha256 = %s", ("f" * 64,)), [(0,)])
        self.assertEqual(self.seq(), start)
        self.assertEqual(self.service.sql(self.profile, "SELECT COUNT(*) FROM dolt_status"), [(0,)])

    def test_a_dirty_working_set_is_never_committed_under_another_operation(self):
        profile = self.service.ledger("dirty")
        self.service.sql(profile, "INSERT INTO evidence_bundle (bundle, kind, op_id) VALUES ('stray', 'agent', 's')")
        with db.connect(profile, "writer") as writer:
            self.assertEqual(refused(lambda: db.write(writer, "probe", {"b": 1}, "evidence_bundle",
                                                      bundle_insert("mine"))).code, "DIRTY_WORKING_SET")
        self.assertEqual(self.seq(profile), 0)

    def test_concurrent_writes_are_refused_not_merged(self):
        barrier, outcomes = threading.Barrier(2), {}

        def race(label):
            with db.connect(self.profile, "writer") as writer:
                try:
                    outcomes[label] = db.write(writer, "race", {"bundle": label}, "evidence_bundle",
                                               bundle_insert(label, lambda: barrier.wait(timeout=20)))["write_status"]
                except Refusal as exc:
                    outcomes[label] = exc.code

        threads = [threading.Thread(target=race, args=(label,)) for label in ("race-a", "race-b")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(outcomes.values()), ["CONCURRENT_WRITE", "written"])
        stored = {name for (name,) in self.service.sql(self.profile, "SELECT bundle FROM evidence_bundle")}
        self.assertEqual(len(stored & {"race-a", "race-b"}), 1)
        loser = next(label for label, value in outcomes.items() if value == "CONCURRENT_WRITE")
        with db.connect(self.profile, "writer") as writer:
            retried = db.write(writer, "race", {"bundle": loser}, "evidence_bundle", bundle_insert(loser))
        self.assertEqual(retried["write_status"], "written")

    def test_the_same_command_twice_at_once_is_a_concurrent_write(self):
        """Both set the head row to one operation, which Dolt merges; the rows' own IDs differ, so the merge breaks the
        operation's unique key (1105, not 1213), which reached the caller as a raw Dolt error (#6605)."""
        barrier, outcomes = threading.Barrier(2), []

        def insert(conn, op):
            conn.rows("SET foreign_key_checks = 0")  # no line is needed for the race
            conn.rows("INSERT INTO judgment (line_id, kind, body, based_on_commit, op_id) VALUES (1, 'interpretation', "
                      "'twice', %s, %s)", ("a" * 32, op))
            barrier.wait(timeout=20)
            return {}

        def race():
            with db.connect(self.profile, "writer") as writer:
                try:
                    outcomes.append(db.write(writer, "twice", {}, "judgment", insert)["write_status"])
                except Refusal as exc:
                    outcomes.append(exc.code)

        threads = [threading.Thread(target=race) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(outcomes), ["CONCURRENT_WRITE", "written"])

    def test_a_write_allowed_attempts_reruns_after_a_concurrent_write(self):
        barrier, outcomes, calls = threading.Barrier(2), {}, {"race-c": 0, "race-d": 0}

        def wait_once(label):
            def wait():
                calls[label] += 1
                if calls[label] == 1:
                    barrier.wait(timeout=20)
            return wait

        def race(label):
            with db.connect(self.profile, "writer") as writer:
                outcomes[label] = db.write(writer, "race", {"bundle": label}, "evidence_bundle",
                                           bundle_insert(label, wait_once(label)), attempts=3)["write_status"]

        threads = [threading.Thread(target=race, args=(label,)) for label in calls]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes, {"race-c": "written", "race-d": "written"})
        self.assertEqual(sorted(calls.values()), [1, 2])
        stored = {name for (name,) in self.service.sql(self.profile, "SELECT bundle FROM evidence_bundle")}
        self.assertLessEqual({"race-c", "race-d"}, stored)


@unittest.skipUnless(BINARY, SKIP)
class OverTcpTests(unittest.TestCase):
    """TRADE_DOLT_HOST: a container that cannot reach the service's socket connects over TCP, to that host on
    the service's own port, with every account the paper daemon's commands use; a service the container
    started itself is reached over its own socket."""

    def test_every_account_reaches_the_service_on_its_own_port(self):
        service = Service()
        self.addCleanup(service.close)
        ledger = service.ledger("research")
        config = server.service_config(service.service_root)
        # As from a container: the service's server is no process it can see.
        with patch.dict("os.environ", {server.DOLT_HOST: "127.0.0.1"}), patch.object(server, "_server_here", return_value=None):
            with db.connect(ledger, "writer") as writer:
                self.assertEqual((writer.raw.unix_socket, writer.raw.port), (None, config["port"]))
                db.write(writer, "tcp", {"bundle": "tcp"}, "evidence_bundle", bundle_insert("tcp"))
            with db.connect(ledger, "reader") as reader:
                self.assertEqual(reader.rows("SELECT bundle FROM evidence_bundle"), [("tcp",)])
            root = server.connect_root(config)
            self.addCleanup(root.close)
            self.assertEqual((root.unix_socket, root.port), (None, config["port"]))
            with root.cursor() as cursor:
                cursor.execute("SELECT CURRENT_USER()")
                self.assertEqual(cursor.fetchone()[0], "root@localhost")


    def test_a_service_whose_port_was_taken_while_it_was_down_restarts_on_another(self):
        service = Service()
        self.addCleanup(service.close)
        ledger = service.ledger("research")
        port = server.service_config(service.service_root)["port"]
        server.stop_service(service.service_root)
        with socket.socket() as taken:  # as any bind(0) of this host may take it (#3996)
            taken.bind(("127.0.0.1", port))
            taken.listen()
            try:
                service.ledger("second")  # `ledger init` on the stopped service starts it
            except Refusal as refusal:
                self.fail(f"it did not restart: {refusal.code}")
        moved = server.service_config(service.service_root)["port"]
        self.assertNotEqual(moved, port)
        with patch.dict("os.environ", {server.DOLT_HOST: "127.0.0.1"}), patch.object(server, "_server_here", return_value=None):
            with db.connect(ledger, "reader") as reader:
                self.assertEqual(reader.raw.port, moved)

    def test_a_new_service_whose_port_is_taken_before_it_starts_records_the_one_it_listens_on(self):
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen()
            free = server.free_port
            with patch.object(server, "free_port", side_effect=[taken.getsockname()[1], free()]):
                service = Service()
                self.addCleanup(service.close)
                service.ledger("research")
            self.assertNotEqual(server.service_config(service.service_root)["port"], taken.getsockname()[1])

    def test_a_service_this_host_starts_is_reached_over_its_socket(self):
        # The paper container sets TRADE_DOLT_HOST to the compose ledger; `ledger temp` there starts its own
        # service, which listens on no port of that host.
        service = Service()
        self.addCleanup(service.close)
        with patch.dict("os.environ", {server.DOLT_HOST: "ledger.invalid"}):
            ledger = service.ledger("own")
            with db.connect(ledger, "writer") as writer:
                self.assertEqual(writer.raw.unix_socket, server.service_config(service.service_root)["socket"])


    def test_a_service_starts_again_after_its_server_was_killed(self):
        """Dolt refuses to listen on a socket file that is there, and a killed server leaves its own (#6605)."""
        service = Service()
        self.addCleanup(service.close)
        ledger = service.ledger("killed")
        config = server.service_config(service.service_root)
        with patch.object(server, "SOCKET_CLOSES", 0.2):
            server._remove_dead_socket(Path(config["socket"]))
        self.assertTrue(Path(config["socket"]).exists(), "one that answers stays")
        pid = server.server_pid(service.service_root)
        os.kill(pid, signal.SIGKILL)
        for _ in range(200):
            if server.server_pid(service.service_root) is None:
                break
            time.sleep(0.05)
        self.assertTrue(Path(config["socket"]).exists())
        self.assertTrue(server.start_service(service.service_root)["running"])
        with db.connect(ledger, "reader") as reader:
            self.assertEqual(reader.rows("SELECT 1"), [(1,)])


class ServerPidTests(unittest.TestCase):
    def test_a_root_without_a_pid_file_has_no_server_and_is_never_written(self):
        # The IDE reads the ledger through a read-only mount of its reader-only service file, where any unlink,
        # even of a missing file, fails with EROFS on Linux.
        with tempfile.TemporaryDirectory() as name, \
                patch.object(Path, "unlink", side_effect=OSError(30, "Read-only file system")):
            self.assertIsNone(server.server_pid(Path(name)))


@unittest.skipUnless(BINARY, SKIP)
class OwnerTests(unittest.TestCase):
    # A test process that starts a service, through start_service (`ledger service start`) or, with argv[1] "run",
    # again through the launcher `ledger service run` and `ledger mirror` use; prints the server's process ID and
    # the fixture's root.
    OWNER = """import sys
from ledger import server, service
from tests.ledger.dolt import BINARY, Service
fixture = Service()
root = fixture.ledger().service_root
pid = server.server_pid(root)
if sys.argv[1:] == ["run"]:
    server.stop_service(root)
    log = open(root / "server.log", "ab")  # held, with the server's Popen, until this process is killed
    launched = service._launch(BINARY, root, log)
    pid = launched.pid
print(pid, fixture.root, flush=True)
sys.stdin.read()
"""

    def test_a_killed_test_process_takes_its_service_and_its_root_along(self):
        for launcher in ("start", "run"):
            with self.subTest(launcher=launcher):
                self.killed_owner(launcher)

    def killed_owner(self, launcher: str) -> None:
        # The child is its own owner; server.OWNER spelled out, so a tree without it fails here rather than errs.
        environment = {key: value for key, value in os.environ.items() if key != "TRADE_LEDGER_SERVICE_OWNER"}
        with subprocess.Popen([sys.executable, "-c", self.OWNER, launcher], cwd=Path(__file__).parents[2],
                              env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as owner:
            assert owner.stdout is not None
            pid_text, root = owner.stdout.readline().split()
            owner.kill()
        pid = int(pid_text)
        self.addCleanup(shutil.rmtree, root, True)

        def running() -> bool:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return False
            return True

        deadline = time.monotonic() + 15
        while running() and time.monotonic() < deadline:
            time.sleep(0.2)
        if running():
            os.kill(pid, signal.SIGTERM)  # the server this test started, by its process ID
            self.fail(f"Dolt server {pid} outlived the killed process that started it")
        deadline = time.monotonic() + 30
        while Path(root).exists() and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertFalse(Path(root).exists(), "the service root outlived the killed process that made it")


class UnansweredServiceTests(unittest.TestCase):
    """A service that accepts connections but never sends its greeting (stalled by a long write, or a hung
    process, container or Docker host): every connection fails within the handshake timeout, not the 600 s
    statement budget, says the service is running but did not answer rather than not running, and is tried again
    before the refusal (no pauses here). No Dolt: a listening socket that nobody accepts from is enough."""

    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="lgh-", dir="/tmp")
        self.accounts = {"probe": {"reader": {"user": "r", "password": "p"}, "writer": {"user": "w", "password": "p"}}}
        self.profile = db.LedgerProfile(name="probe", database="probe", service_root=self.root)
        for name, value in (("HANDSHAKE_TIMEOUT", 0.5), ("CONNECT_PAUSES", (0, 0))):
            patcher = patch.object(server, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def listener(self, family=socket.AF_INET, path: Path | None = None) -> socket.socket:
        process = socket.socket(family, socket.SOCK_STREAM)
        self.addCleanup(process.close)
        process.bind(str(path) if path else ("127.0.0.1", 0))
        process.listen(64)  # unaccepted connections stay queued across the retries
        return process

    def service(self, **config) -> None:
        (self.root / "service.json").write_text(json.dumps({**config, "root_password": "p", "databases": self.accounts}))

    def refused(self, call) -> tuple[Refusal, float]:
        started = time.monotonic()
        caught = refused(call)
        return caught, time.monotonic() - started

    def assert_hung(self, refusal: Refusal, elapsed: float, endpoint: str) -> None:
        self.assertEqual(refusal.code, "LEDGER_UNAVAILABLE")
        self.assertIn(f"the ledger service at {endpoint} accepts connections but did not answer within 0.5 s",
                      refusal.message)
        self.assertNotIn("not running", refusal.message)
        self.assertIn("a long write such as an import can stall it", refusal.message)
        self.assertIn("rerun the same command once after a minute or two", refusal.next_actions[0])
        self.assertIn("a restart rolls back a write in progress", refusal.next_actions[0])
        self.assertIn("docker ps", refusal.next_actions[0])
        self.assertLess(elapsed, 5)

    def test_a_compose_service_that_accepts_but_never_answers_is_retried_then_reported_hung(self):
        port = self.listener().getsockname()[1]
        self.service(port=port)
        for role in ("reader", "writer"):
            refusal, elapsed = self.refused(lambda role=role: db.connect(self.profile, role))
            self.assert_hung(refusal, elapsed, f"127.0.0.1:{port}")
            self.assertIn("(tried 3 times over", refusal.message)
        with patch.dict("os.environ", {server.DOLT_HOST: "127.0.0.1"}):
            refusal, elapsed = self.refused(lambda: db.connect(self.profile, "reader"))
        self.assert_hung(refusal, elapsed, f"127.0.0.1:{port}")
        refusal, elapsed = self.refused(lambda: server.start_service(self.root))
        self.assertEqual(refusal.code, "LEDGER_START")
        self.assertIn("accepts connections but did not answer", refusal.message)
        self.assertIn("rerun after a minute or two", refusal.expected)
        self.assertLess(elapsed, 5)

    def test_a_socket_service_that_accepts_but_never_answers_is_reported_hung_at_once(self):
        path = self.root / "mysql.sock"
        self.listener(socket.AF_UNIX, path)
        self.service(socket=str(path), port=0)
        refusal, elapsed = self.refused(lambda: db.connect(self.profile, "reader"))
        self.assert_hung(refusal, elapsed, str(path))

    def test_a_service_that_turns_silent_is_refused_within_the_callers_patience(self):
        self.service(port=self.listener().getsockname()[1])
        with patch.object(server, "HANDSHAKE_TIMEOUT", 30), patch.dict(os.environ, {server.PATIENCE: "1.5"}):
            refusal, elapsed = self.refused(lambda: server.patient_connection(server.service_config(self.root)))
        self.assertIn("did not answer within 1.5 s", refusal.message)
        self.assertLess(elapsed, 10)

    def test_a_connection_not_accepted_twice_then_accepted_connects(self):
        self.service(port=1)
        opened, failures = object(), [pymysql.err.OperationalError(2003, "refused")] * 2
        pauses: list[float] = []

        def attempt(config, **options):
            if failures:
                raise failures.pop()
            return opened

        with patch.object(server, "CONNECT_PAUSES", (5, 10, 20, 25, 30)), \
                patch.object(server, "service_connection", attempt), patch.object(server.time, "sleep", pauses.append):
            self.assertIs(server.patient_connection(server.service_config(self.root)), opened)
        self.assertEqual(pauses, [5, 10])

    def test_a_connection_never_accepted_is_refused_after_the_pauses_and_says_so(self):
        self.service(port=1)
        pauses: list[float] = []
        clock = [0.0]

        def attempt(config, **options):
            clock[0] += 7  # each attempt takes 7 s
            raise pymysql.err.OperationalError(2003, "refused")

        def sleep(seconds):
            pauses.append(seconds)
            clock[0] += seconds

        with patch.object(server, "CONNECT_PAUSES", (5, 10, 20, 25, 30)), \
                patch.object(server, "service_connection", attempt), patch.object(server.time, "sleep", sleep), \
                patch.object(server.time, "monotonic", lambda: clock[0]):
            refusal, _ = self.refused(lambda: server.patient_connection(server.service_config(self.root)))
        self.assertEqual(refusal.code, "LEDGER_UNAVAILABLE")
        self.assertEqual(pauses, [5, 10, 20, 25])  # at 95 s a fifth pause would pass 90 s of patience
        self.assertIn("not running or does not accept connections (tried 5 times over 95 s)", refusal.message)
        self.assertIn("already waited the minute or two", refusal.next_actions[0])
        pauses.clear()  # a caller that ends the command after 50 s has it refused before that (#6301)
        with patch.object(server, "CONNECT_PAUSES", (5, 10, 20, 25, 30)), \
                patch.object(server, "service_connection", attempt), patch.object(server.time, "sleep", sleep), \
                patch.object(server.time, "monotonic", lambda: clock[0]), \
                patch.dict(os.environ, {server.PATIENCE: str(tools.LEDGER_PATIENCE)}):
            began = clock[0]
            refusal, _ = self.refused(lambda: server.patient_connection(server.service_config(self.root)))
        self.assertEqual((refusal.code, pauses), ("LEDGER_UNAVAILABLE", [5, 10]))
        self.assertLess(clock[0] - began, tools.TIMEOUT_SECONDS - 5)

    def test_a_replays_write_outlasts_an_absent_service_only_while_it_may_return(self):
        """#6302: an ordinary connection's refusal is waited out for BACK_PATIENCE; another refusal, or a socket
        service this host stopped, is not."""
        for config, error, tries in (({"port": 1}, 2003, 3), ({"port": 1}, 1045, 1), ({"socket": "/nowhere/s"}, 2003, 1)):
            clock, asked = [0.0], []

            def sleep(seconds, clock=clock):
                clock[0] += seconds

            def attempt(config, asked=asked, error=error, **options):
                asked.append(1)
                raise pymysql.err.OperationalError(error, "no")

            with self.subTest(config=config, error=error), patch.object(server, "CONNECT_PAUSES", ()), \
                    patch.object(db, "BACK_PATIENCE", 10), patch.object(server, "service_connection", attempt), \
                    patch.object(db.time, "monotonic", lambda clock=clock: clock[0]):
                self.service(**config)
                self.refused(lambda: db.write_once_back(self.profile, lambda conn: None, pause=sleep))
                self.assertEqual(len(asked), tries)

    def test_an_account_error_or_a_stopped_socket_service_is_refused_at_once(self):
        for config, error, code in (
                ({"port": 1}, pymysql.err.OperationalError(1045, "denied"), "LEDGER_PERMISSION"),
                ({"port": 1}, pymysql.err.OperationalError(1049, "unknown database"), "UNKNOWN_REF"),
                ({"socket": str(self.root / "mysql.sock"), "port": 0}, pymysql.err.OperationalError(2002, "no socket"),
                 "LEDGER_UNAVAILABLE")):
            self.service(**config)
            calls: list[dict] = []

            def attempt(config, error=error, **options):
                calls.append(options)
                raise error

            with patch.object(server, "service_connection", attempt), \
                    patch.object(server.time, "sleep", side_effect=AssertionError("no retry")):
                refusal, _ = self.refused(lambda: server.patient_connection(server.service_config(self.root)))
            self.assertEqual((refusal.code, len(calls)), (code, 1))
            self.assertNotIn("tried", refusal.message)

    def test_a_closed_port_is_still_a_service_that_is_not_running(self):
        closed = self.listener()
        port = closed.getsockname()[1]
        closed.close()
        self.service(port=port)
        refusal, _ = self.refused(lambda: db.connect(self.profile, "reader"))
        self.assertEqual(refusal.code, "LEDGER_UNAVAILABLE")
        self.assertIn("not running", refusal.message)


@unittest.skipUnless(BINARY, SKIP)
class InitRecoveryTests(unittest.TestCase):
    """A service per test, so that a failing first init is also the one that secures the service."""

    def setUp(self):
        self.service = Service()
        self.addCleanup(self.service.close)

    def admin(self, statement: str, params=None, database: str | None = None) -> list[tuple]:
        conn = server.connect_root(server.service_config(self.service.service_root), database=database)
        try:
            with conn.cursor() as cursor:
                cursor.execute(statement, params)
                return list(cursor.fetchall())
        finally:
            conn.close()

    def left(self, database: str, profile: str) -> dict:
        """What the service, its configuration and the profile directory hold of `database`. The
        service-wide dolt_branch_control is read with a database selected, an empty one of the test's."""
        self.admin("CREATE DATABASE IF NOT EXISTS lookout")
        databases = {name for (name,) in self.admin("SHOW DATABASES")}
        accounts = {db.account_name(database, role) for role in db.ROLES}
        users = {user for (user,) in self.admin("SELECT user FROM mysql.user") if user in accounts}
        grants = self.admin("SELECT * FROM dolt_branch_control WHERE `database` = %s", (database,), "lookout")
        return {"database": database in databases, "users": users, "grants": grants,
                "recorded": database in server.service_config(self.service.service_root)["databases"],
                "profile": (self.service.home / f"{profile}.json").exists()}

    def init(self, name: str, database: str) -> dict:
        return db.init(name, database, self.service.service_root, "isolated", dolt_binary=BINARY)

    def test_a_failed_init_removes_what_it_created_and_the_same_name_can_be_made_again(self):
        nothing = {"database": False, "users": set(), "grants": [], "recorded": False, "profile": False}
        real_tables, real_write = db._ledger_tables, profile_directory.private_write

        def tables_then_fail(*args):
            real_tables(*args)  # the tables, both accounts, their grants and the branch grant exist
            raise RuntimeError("forced after the branch grant")

        def profile_write_fails(path, value):
            if path.parent == self.service.home:
                raise OSError("forced at the profile")
            real_write(path, value)

        for name, failure in (("first", patch.object(db, "_ledger_tables", tables_then_fail)),
                              ("late", patch.object(profile_directory, "private_write", profile_write_fails))):
            with self.subTest(failure=name):
                database = f"test_{name}"
                with failure, self.assertRaises((RuntimeError, OSError)):
                    self.init(name, database)
                self.assertEqual(self.left(database, name), nothing)
                self.init(name, database)
                with db.connect(db.load_profile(name), "writer") as writer:
                    written = db.write(writer, "probe", {"bundle": name}, "evidence_bundle", bundle_insert(name))
                self.assertEqual(written["write_status"], "written")

    def test_a_database_dropped_by_the_administrator_is_rebuilt_under_the_same_name(self):
        name = database = "rebuilt"
        self.init(name, database)
        old = server.service_config(self.service.service_root)["databases"][database]
        self.admin(f"DROP DATABASE `{database}`")
        (self.service.home / f"{name}.json").rename(self.service.home / f"{name}.archived")
        self.assertTrue(self.left(database, name)["users"])
        self.assertTrue(self.left(database, name)["grants"])
        self.init(name, database)
        state = self.left(database, name)
        self.assertEqual(len(state["grants"]), 1)
        self.assertEqual(state["users"], {db.account_name(database, role) for role in db.ROLES})
        new = server.service_config(self.service.service_root)["databases"][database]
        self.assertNotEqual(old["writer"]["password"], new["writer"]["password"])
        with db.connect(db.load_profile(name), "writer") as writer:
            written = db.write(writer, "probe", {"bundle": "again"}, "evidence_bundle", bundle_insert("again"))
        self.assertEqual(written["write_status"], "written")

    def test_a_name_the_service_holds_in_another_case_is_refused_and_kept(self):
        self.init("cased", "test_cased")
        self.assertEqual(refused(self.init, "upper", "TEST_CASED").code, "LEDGER_EXISTS")
        self.assertEqual(self.left("test_cased", "cased")["database"], True)
        with db.connect(db.load_profile("cased"), "reader") as reader:
            self.assertEqual(reader.rows("SELECT version FROM ledger_schema"), [(db.SCHEMA_VERSION,)])
