"""If this fails, the Dolt service compose runs (`ledger service run`) no longer comes up as it should:
on first start it bootstraps the ledger from its public copy's `main` (here a local file remote) into empty
directories only, with no archived line's branch or data, or, when `main` holds an earlier line's ledger, archives
that `main` under its line's name (checked, never forced) before a new ledger takes `main` (a real force push), root
reachable from beyond localhost, the accounts `ledger init` makes, a socketless service.json and the ledger profile, the separate Paper database beside it, never a
market; a bootstrap that fails or is
refused leaves nothing it made; every later start checks the service before serving and first removes
what an interrupted Dolt transfer left; the service collects unreachable chunks by itself; the host
reaches such a service over TCP and never stops it; while it runs it publishes what origin lacks; a signal while
it starts stops the server it launched. Throwaway services only, never the active ledger."""

from __future__ import annotations

import contextlib
from datetime import datetime
import json
import os
import random
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import pymysql

from deploy import generation
from ledger import admin, db, publish, server, service, strategies
from report import review, status, testing
from shared import profiles
from shared.errors import Refusal
from tests.ledger.dolt import BINARY, SERVICE_PORTS, SKIP, Service, service_port, source
from tests.helpers import bind_mounted, refused, scratch, tempdir


# What an earlier line's ledger counted of its looks at the market (deploy/generation.py looks).
LOOK = {"line": "v0.0", "trade_start": "2024-10-01T00:00:00", "trade_end": "2026-10-01T00:00:00",
        "symbols": ["BTCUSDT", "ETHUSDT"], "trials": 7}

# A first start of line v9 in its own process, which kills itself at one point: argv is that point, then
# service.start's. Its Dolt server is in the same process group, killed by the test (a container takes it along).
KILLED = """
import os, signal, sys
from pathlib import Path
from ledger import db, publish, service
from shared import profiles

point, service_root, data, backups, credentials, origin, port, binary = sys.argv[1:]
publish.LINE, publish.TAG, db.line_tag = "v9", "line/v9", lambda: "line/v9"
service.LISTEN = "127.0.0.1"


def die():
    os.kill(os.getpid(), signal.SIGKILL)


push, write = publish._push, profiles.private_write


def pushing(cursor, profile, url, ref, force=False):
    if point == ("before main" if force else "before tag"):
        die()
    push(cursor, profile, url, ref, force)
    if force and point == "after main":
        die()


def writing(path, value):
    write(path, value)
    if point == "after profile" and Path(path).name == "research.json":
        die()


publish._push, profiles.private_write = pushing, writing
service.start(Path(service_root), Path(data), Path(backups), Path(credentials), origin, int(port), binary, "isolated")
"""


class BackupLockTests(unittest.TestCase):
    def test_one_sync_of_a_backup_at_a_time(self):
        """`ledger export` and the service's rounds both sync the research backup: two first backups would remove each
        other's partial copy."""
        root = tempdir(self.addCleanup, prefix="bl-", dir=scratch())
        target, order = root / "backup", []
        inside = threading.Event()

        def first():
            with admin._backup_lock(target):
                inside.set()
                time.sleep(0.2)
                order.append("first")

        thread = threading.Thread(target=first)
        thread.start()
        inside.wait(10)
        with admin._backup_lock(target):
            order.append("second")
        thread.join(10)
        self.assertEqual(order, ["first", "second"])

    def test_a_sync_held_too_long_elsewhere_is_refused_not_waited_on_for_good(self):
        root = tempdir(self.addCleanup, prefix="bl-", dir=scratch())
        inside, done = threading.Event(), threading.Event()

        def hold():
            with admin._backup_lock(root / "backup"):
                inside.set()
                done.wait(10)

        thread = threading.Thread(target=hold)
        thread.start()
        inside.wait(10)
        with patch.object(admin, "LOCK_SECONDS", 0.2), patch.object(admin, "LOCK_POLL", 0.05), \
                self.assertRaises(Refusal) as caught, admin._backup_lock(root / "backup"):
            pass
        done.set()
        thread.join(10)
        self.assertEqual(caught.exception.code, "DOLT_BACKUP")

    def test_on_a_bind_mount_the_lock_lies_in_trade_locks_and_without_it_is_refused(self):
        """#5884: an flock on a Docker Desktop bind mount of the backups does not exclude a second sync."""
        root = tempdir(self.addCleanup, prefix="bl-", dir=scratch())
        elsewhere, inside, done = root / "locks", threading.Event(), threading.Event()
        (root / "backups").mkdir()
        with bind_mounted(self.addCleanup, root / "backups"):
            with patch.dict(os.environ, {"TRADE_LOCKS": ""}), self.assertRaises(Refusal) as caught, \
                    admin._backup_lock(root / "backups" / "backup"):
                pass
            self.assertEqual(caught.exception.code, "LOCK_UNSAFE")
            self.assertFalse((root / "backups" / ".backup.lock").exists())

            def hold():
                with admin._backup_lock(root / "backups" / "backup"):
                    inside.set()
                    done.wait(10)

            with patch.dict(os.environ, {"TRADE_LOCKS": str(elsewhere)}):
                thread = threading.Thread(target=hold)
                thread.start()
                inside.wait(10)
                with patch.object(admin, "LOCK_SECONDS", 0.2), patch.object(admin, "LOCK_POLL", 0.05), \
                        self.assertRaises(Refusal) as caught, admin._backup_lock(root / "backups" / "backup"):
                    pass
                done.set()
                thread.join(10)
        self.assertEqual(caught.exception.code, "DOLT_BACKUP")  # held: the second sync waited, then gave up
        self.assertEqual([path.name[:7] for path in elsewhere.iterdir()], ["backup-"])

    @unittest.skipIf(os.geteuid() == 0, "root writes any directory")
    def test_a_backup_directory_it_cannot_write_is_a_backup_refusal(self):
        root = tempdir(self.addCleanup, prefix="bl-", dir=scratch())
        root.chmod(0o500)
        self.addCleanup(root.chmod, 0o700)
        with self.assertRaises(Refusal) as caught, admin._backup_lock(root / "backup"):
            pass
        self.assertEqual(caught.exception.code, "DOLT_BACKUP")
        self.assertIn("permission denied", caught.exception.message)


@unittest.skipUnless(BINARY, SKIP)
class RunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """One source service whose research ledger is published to a file remote's main, with a candidate, and an
        archived line's branch beside it."""
        cls.source = Service()
        try:
            cls.remotes = Path(tempfile.mkdtemp(prefix="or-", dir=scratch()))
            ledger = cls.source.ledger("research")
            strategies.publish_candidate(ledger, source("cloned"), "cloned", "Fixture", "published before the clone")
            cls.origin = (cls.remotes / "research").as_uri()
            conn = server.connect_root(server.service_config(ledger.service_root), database=ledger.database)
            with conn.cursor() as cursor:
                cursor.execute("CALL DOLT_BRANCH('other-line')")
                cursor.execute("CALL DOLT_CHECKOUT('other-line')")
                cursor.execute("CALL DOLT_COMMIT('--allow-empty', '-m', 'only on another line')")
                cursor.execute("SELECT DOLT_HASHOF('other-line')")
                (cls.other,), = cursor.fetchall()
            conn.close()
            publish.set_remote(ledger, cls.origin)
            cls.published = publish.publish(ledger)["head"]
            conn = server.connect_root(server.service_config(ledger.service_root), database=ledger.database)
            with conn.cursor() as cursor:
                cursor.execute("CALL DOLT_PUSH('origin', 'other-line:v0.0')")
            conn.close()
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.source.close()
        shutil.rmtree(getattr(cls, "remotes", "/nonexistent"), ignore_errors=True)

    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="sv-", dir=scratch())
        self.service_root, self.data, self.backups = self.root / "s", self.root / "data", self.root / "backups"
        self.credentials = self.root / "user" / ".dolt"
        (self.credentials / "creds").mkdir(parents=True)
        (self.credentials / "config_global.json").write_text(json.dumps({"user.creds": "k1"}), encoding="utf-8")
        (self.credentials / "creds" / "k1.jwk").write_bytes(b'{"key": "fixture"}')
        environment = patch.dict(os.environ, {"TRADE_LEDGER_HOME": str(self.root / "profiles")})
        environment.start()
        self.addCleanup(environment.stop)
        listen = patch.object(service, "LISTEN", "127.0.0.1")
        listen.start()
        self.addCleanup(listen.stop)
        self.port = service_port()
        self.log = open(self.root / "server.log", "ab")  # noqa: SIM115 (closed by its owner)
        self.addCleanup(self.log.close)

    def start(self, origin: str | None = None, credentials: Path | None = None, readers: Path | None = None,
              controllers: Path | None = None, researchers: Path | None = None):
        process, config = service.start(self.service_root, self.data, self.backups,
                                       self.credentials if credentials is None else credentials,
                                       origin or self.origin, self.port, BINARY, "isolated", self.log, readers,
                                       controllers=controllers, researchers=researchers)
        self.addCleanup(server.stop, process)
        return process, config

    def test_a_first_start_bootstraps_the_ledger_from_its_public_copy(self):
        process, config = self.start()
        written = server.service_config(self.service_root)
        self.assertNotIn("socket", written)
        self.assertTrue(server.managed(written))
        self.assertEqual(written["port"], self.port)
        self.assertEqual(sorted(written["databases"]), ["paper", "research"])
        ledger = db.load_profile("research")
        self.assertEqual(sorted(path.name for path in profiles.home().glob("*.json")), ["paper.json", "research.json"],
                         "no market profile")
        execution = db.load_profile("paper")
        self.assertEqual((execution.holds, execution.kind, ledger.holds), ("paper", "isolated", "research"))
        with db.connect(execution, "reader") as conn:
            self.assertEqual(conn.rows("SELECT COUNT(*) FROM paper_run"), [(0,)])
        self.assertEqual((ledger.database, ledger.kind, ledger.backup_root), ("research", "isolated",
                                                                             self.backups / "research"))
        with db.connect(ledger, "writer") as conn:
            self.assertIsNone(conn.raw.unix_socket, "the host reaches a service compose runs over TCP")
        with db.read_as_of(ledger) as conn:
            self.assertEqual(conn.rows("SELECT strategy_id FROM candidate"), [("cloned",)],
                             "the published history comes with the clone")
        research = server.connect_root(config, database="research")
        self.addCleanup(research.close)
        with research.cursor() as cursor:
            cursor.execute("SELECT url FROM dolt_remotes WHERE name = 'origin'")
            self.assertEqual(cursor.fetchall(), ((self.origin,),), "the public copy stays the origin")
        with research.cursor() as cursor:
            cursor.execute("SELECT name FROM dolt_branches ORDER BY name")
            self.assertEqual([name for (name,) in cursor.fetchall()], ["main"], "the line's branch as main, alone")
            cursor.execute("SELECT name FROM dolt_remote_branches ORDER BY name")
            self.assertEqual([name for (name,) in cursor.fetchall()], [publish.TRACKING])
            with self.assertRaises(pymysql.MySQLError, msg="another line's commits are never fetched"):
                cursor.execute("CALL DOLT_BRANCH('probe', %s)", (self.other,))
            cursor.execute("SELECT host FROM mysql.user WHERE user = 'root' ORDER BY host")
            self.assertEqual([host for (host,) in cursor.fetchall()], ["%", "localhost"])
            cursor.execute("SELECT host, permissions FROM dolt_branch_control WHERE user = 'root' ORDER BY host")
            self.assertEqual([tuple(row) for row in cursor.fetchall()], [("%", "admin"), ("localhost", "admin")])
        self.assertEqual(
            (self.service_root / "home" / ".dolt" / "creds" / "k1.jwk").read_bytes(), b'{"key": "fixture"}')
        with db.read_as_of(ledger) as conn:
            checked = service.check(ledger)
            self.assertIsInstance(checked.pop("paper_backup_behind_seconds"), int)
            self.assertEqual(checked, {"action": "check", "running": True, "ledger_commit": conn.resolved_commit,
                                       "origin_diverged": False})
        self.assertEqual(server.start_service(self.service_root)["pid"], None, "the host only waits for it")
        self.assertEqual(refused(server.stop_service, self.service_root).code, "SERVICE_MANAGED")
        self.assertIsNone(process.poll(), "and never stops it")

    def test_every_later_start_checks_the_service_before_serving(self):
        process, _ = self.start()
        server.stop(process)
        process, _ = self.start()
        self.assertIsNone(process.poll(), "a checked service serves")
        server.stop(process)
        config = server.service_config(self.service_root)
        profiles.private_write(self.service_root / "service.json",
                          {**config, "databases": {**config["databases"], "gone": config["databases"]["research"]}})
        self.assertEqual(refused(self.start).code, "SERVICE_CHECK_FAILED")
        profiles.private_write(self.service_root / "service.json", {**config, "socket": str(self.root / "x.sock")})
        self.assertEqual(refused(self.start).code, "SERVICE_CHECK_FAILED", "a service the host runs is not served here")

    def test_a_database_without_its_profile_here_is_not_served_unchecked(self):
        """A moved data directory (#3695): the profile still names the old service directory, so the schema check
        must not pass over its database."""
        def mirror():
            process, _ = service.start(self.service_root, self.data, self.backups, None, self.origin, self.port,
                                       BINARY, None, self.log)
            self.addCleanup(server.stop, process)
            return process

        process = mirror()
        conn = server.connect_root(server.service_config(self.service_root), database="research")
        try:
            with conn.cursor() as cursor:
                cursor.execute("UPDATE ledger_schema SET version = 99")
                cursor.execute("CALL DOLT_COMMIT('-Am', 'another schema', '--skip-verification')")
        finally:
            conn.close()
        server.stop(process)
        self.assertEqual(refused(mirror).code, "SERVICE_CHECK_FAILED", "control: its profile names this directory")
        path = profiles.home() / "research.json"
        stored = json.loads(path.read_text(encoding="utf-8"))
        profiles.private_write(path, {**stored, "service": str(self.root / "old" / "s")})
        self.assertEqual(refused(mirror).code, "SERVICE_CHECK_FAILED", "its profile names the old directory")
        path.unlink()
        self.assertEqual(refused(mirror).code, "SERVICE_CHECK_FAILED", "it has no profile")

    def test_disk_dolt_no_longer_needs_is_reclaimed(self):
        process, config = self.start()
        server.stop(process)
        left = self.data / ".dolt" / "tmp" / "buffered_file_byte_sink_1974208896"
        left.parent.mkdir(parents=True, exist_ok=True)
        left.write_bytes(b"x" * 4096)
        ledger = db.load_profile("research")
        self.start()
        self.assertFalse(left.exists(), "a later start removes what an interrupted transfer left")
        self.assertTrue(left.parent.is_dir())
        with db.read_as_of(ledger) as conn:
            self.assertEqual(conn.rows("SELECT strategy_id FROM candidate"), [("cloned",)], "the ledger is untouched")
        conn = server.connect_root(config)
        self.addCleanup(conn.close)
        with conn.cursor() as cursor:
            cursor.execute("SELECT @@GLOBAL.dolt_auto_gc_enabled")
            self.assertEqual(cursor.fetchall(), ((1,),), "the service collects unreachable chunks by itself")

    def test_the_reader_only_service_file_reads_and_holds_nothing_that_writes(self):
        readers = self.root / "readers"
        process, config = self.start(readers=readers)
        written = json.loads((readers / "service.json").read_text(encoding="utf-8"))
        self.assertEqual(written, {"port": self.port, "databases": {
            name: {"reader": accounts["reader"]} for name, accounts in config["databases"].items()}})
        self.assertEqual(sorted(written["databases"]), ["paper", "research"])
        ledger = db.LedgerProfile(name="research", database="research", service_root=readers, kind=None)
        with db.read_as_of(ledger) as conn:
            self.assertEqual(conn.rows("SELECT strategy_id FROM candidate"), [("cloned",)])
        self.assertEqual(refused(db.connect, ledger, "writer").code, "LEDGER_UNKNOWN")
        for administrator in (server.admin, lambda profile: admin.sync_backup(profile, self.root / "backup", "")):
            self.assertEqual(refused(administrator, ledger).code, "LEDGER_UNKNOWN", "nor the service administrator")
        with db.read_as_of(ledger) as conn:
            for statement in (f"SELECT strategy_id FROM candidate INTO OUTFILE '{self.root / 'cloned.txt'}'",
                              f"SELECT LOAD_FILE('{self.service_root / 'service.json'}')"):
                with self.subTest(statement=statement), self.assertRaises(pymysql.MySQLError), \
                        conn.raw.cursor() as cursor:
                    cursor.execute(statement)
        self.assertFalse((self.root / "cloned.txt").exists(), "nor a server file")
        server.stop(process)
        (readers / "service.json").unlink()
        self.start(readers=readers)
        self.assertEqual(json.loads((readers / "service.json").read_text(encoding="utf-8")), written,
                         "every later start writes it again")

    def test_the_paper_controller_files_hold_paper_accounts_and_the_research_reader_only(self):
        """Item 8: the paper container mounts this directory, never the service directory."""
        controllers = self.root / "controllers"
        process, config = self.start(controllers=controllers)
        written = json.loads((controllers / "service.json").read_text(encoding="utf-8"))
        self.assertEqual(written, {"port": self.port, "databases": {
            "research": {"reader": config["databases"]["research"]["reader"]}, "paper": config["databases"]["paper"]}})
        self.assertTrue((controllers / "paper").is_dir(), "the mountpoint of the writable run directory")
        self.assertEqual(sorted(path.name for path in controllers.iterdir()),
                         ["paper", "paper.json", "research.json", "service.json"])
        research = db.LedgerProfile(name="research", database="research", service_root=controllers, kind=None)
        with db.read_as_of(research) as conn:
            self.assertEqual(conn.rows("SELECT strategy_id FROM candidate"), [("cloned",)])
        self.assertEqual(refused(db.connect, research, "writer").code, "LEDGER_UNKNOWN")
        for administrator in (server.admin, lambda profile: admin.sync_backup(profile, self.root / "backup", "")):
            self.assertEqual(refused(administrator, research).code, "LEDGER_UNKNOWN", "nor the service administrator")
        execution = db.LedgerProfile(name="paper", database="paper", service_root=controllers, kind="isolated",
                                     holds="paper")
        with db.connect(execution, "writer") as conn:
            self.assertEqual(conn.role, "writer")
        server.stop(process)
        self.assertEqual(refused(self.start, controllers=self.service_root).code, "USAGE_ERROR")

    def test_the_research_writer_file_writes_research_and_holds_nothing_else(self):
        """Product distribution step 1: the service that writes research on the user's behalf mounts this
        directory, never the service directory, so it holds neither Paper's accounts nor the administrator."""
        researchers = self.root / "researchers"
        process, config = self.start(researchers=researchers)
        written = json.loads((researchers / "service.json").read_text(encoding="utf-8"))
        self.assertEqual(written, {"port": self.port, "databases": {"research": config["databases"]["research"]}})
        self.assertEqual(sorted(written["databases"]["research"]), ["reader", "writer"])
        research = db.LedgerProfile(name="research", database="research", service_root=researchers, kind=None)
        with db.connect(research, "writer") as conn:
            self.assertEqual(conn.role, "writer")
        with db.read_as_of(research) as conn:
            self.assertEqual(conn.rows("SELECT strategy_id FROM candidate"), [("cloned",)])
        paper = db.LedgerProfile(name="paper", database="paper", service_root=researchers, kind="isolated",
                                 holds="paper")
        self.assertEqual(refused(db.connect, paper, "reader").code, "LEDGER_UNKNOWN", "nor Paper's accounts")
        for administrator in (server.admin, lambda profile: admin.sync_backup(profile, self.root / "backup", "")):
            self.assertEqual(refused(administrator, research).code, "LEDGER_UNKNOWN", "nor the service administrator")

    def test_the_release_host_check_passes_only_once_paper_answers_with_the_controller_s_accounts(self):
        """#3861: a new data generation reads both databases with the controller's accounts as soon as the ledger
        answers healthy, and a start writes them after the research ledger already answers."""
        controllers = self.root / "controllers"
        process, config = self.start(controllers=controllers)
        ledger = db.load_profile("research")
        self.assertEqual(service.check(ledger, controllers)["ledger_commit"], service.check(ledger)["ledger_commit"])
        written = json.loads((controllers / "service.json").read_text(encoding="utf-8"))
        stale = {**written, "databases": {**written["databases"], "paper": {
            role: {**account, "password": "a previous service's"} for role, account in
            written["databases"]["paper"].items()}}}
        profiles.private_write(controllers / "service.json", stale)  # left by the previous generation's mirror
        service.check(ledger)  # the research ledger already answers
        self.assertEqual(refused(service.check, ledger, controllers).code, "LEDGER_PERMISSION")
        (controllers / "service.json").unlink()
        self.assertEqual(refused(service.check, ledger, controllers).code, "LEDGER_UNKNOWN")

    def test_readers_never_replace_the_service_file(self):
        process, _ = self.start()
        server.stop(process)
        before = (self.service_root / "service.json").read_bytes()
        self.assertEqual(refused(self.start, readers=self.service_root).code, "USAGE_ERROR")
        self.assertEqual((self.service_root / "service.json").read_bytes(), before)

    def test_a_bootstrap_refused_or_failed_leaves_nothing_it_made(self):
        self.data.mkdir()
        (self.data / "keep").write_text("someone's", encoding="utf-8")
        self.assertEqual(refused(self.start).code, "BOOTSTRAP_REFUSED")
        self.assertEqual([path.name for path in self.data.iterdir()], ["keep"], "nothing was touched")
        self.assertFalse(self.service_root.exists())
        (self.data / "keep").unlink()
        self.assertEqual(refused(self.start, credentials=self.root / "none").code, "DOLTHUB_CREDENTIALS")
        self.assertFalse(self.service_root.exists(), "the key is checked before anything is made")
        (self.service_root / "paper").mkdir(parents=True)  # compose's mount of the paper run directory
        not_a_copy = self.root / "not-a-copy"
        not_a_copy.write_text("not a Dolt remote", encoding="utf-8")
        self.assertEqual(refused(self.start, origin=not_a_copy.as_uri()).code, "BOOTSTRAP_FAILED")
        self.assertEqual([path.name for path in self.service_root.iterdir()], ["paper"],
                         "an empty directory counts as empty and stays")
        self.assertEqual(list(self.data.iterdir()), [])
        self.assertEqual(list(profiles.home().glob("*.json")), [])
        process, _ = self.start()
        self.assertIsNone(process.poll(), "the next start bootstraps again")

    def copy(self, name: str) -> Path:
        origin = self.remotes / f"{name}-{self.port}"
        shutil.copytree(self.remotes / "research", origin)
        self.addCleanup(shutil.rmtree, origin, True)
        return origin

    def remote(self, origin: Path) -> dict:
        """The branches (name: head) and tags (name: commit) of file remote `origin`, read from a full clone."""
        environment = {**os.environ, "DOLT_ROOT_PATH": str(self.root / "reader"), "DOLT_DISABLE_EVENT_FLUSH": "true"}
        server.dolt_home(self.root / "reader", {"user.name": "reader", "user.email": "reader@example.invalid"})
        copy = self.root / f"read-{len(list(self.root.glob('read-*')))}"
        subprocess.run([BINARY, "clone", origin.as_uri(), str(copy)], cwd=self.root, env=environment, check=True,
                       capture_output=True)

        def rows(statement: str) -> dict:
            found = subprocess.run([BINARY, "sql", "-r", "csv", "-q", statement], cwd=copy, env=environment,
                                   check=True, capture_output=True, text=True).stdout.split()[1:]
            return dict(line.split(",") for line in found)

        return {"branches": {name.removeprefix("remotes/origin/"): head for name, head in rows(
                    "SELECT name, hash FROM dolt_remote_branches").items()},
                "tags": rows("SELECT tag_name, tag_hash FROM dolt_tags")}

    def tell(self, line: str) -> None:
        """What a cutover leaves for the new line's first start: how often the old ledger looked at the market."""
        self.backups.mkdir(exist_ok=True)
        (self.backups / generation.EARLIER_LOOKS).write_text(json.dumps({"line": line, "looks": [LOOK]}), encoding="utf-8")

    def later(self, line: str = "v9"):
        """This code as a version of `line`: the ledgers it makes carry that line's tag."""
        self.tell(line)
        patches = [patch.object(publish, "LINE", line), patch.object(publish, "TAG", f"line/{line}"),
                   patch.object(db, "line_tag", return_value=f"line/{line}")]
        for each in patches:
            each.start()
            self.addCleanup(each.stop)

    def test_a_later_line_archives_main_under_the_old_line_and_takes_main_in_its_place(self):
        origin = self.copy("bump")
        before = self.remote(origin)
        self.assertEqual(before["branches"], {"main": self.published, "v0.0": self.other})
        self.assertIn(db.line_tag(), before["tags"], "a ledger carries its line's tag from its first commit")
        self.later()
        self.assertEqual(refused(service.start, self.service_root, self.data, self.backups, None, origin.as_uri(),
                                 self.port, BINARY, None, self.log).code, "BOOTSTRAP_FAILED",
                         "a mirror never makes a ledger")
        self.assertEqual(self.remote(origin)["branches"], before["branches"], "and changes nothing")
        process, _ = self.start(origin=origin.as_uri())
        profile = db.load_profile("research")
        with db.read_as_of(profile) as conn:
            self.assertEqual(conn.rows("SELECT COUNT(*) FROM candidate"), [(0,)], "a new, empty ledger")
            head = conn.resolved_commit
        self.assertFalse(publish.where_published(profile)["unpublished"])
        self.assertEqual(publish.where(profile) | {"remote": None}, {"remote": None, "head": head, "tracked": ["main"],
                                                                     "line": "v9"})
        after = self.remote(origin)
        old = before["tags"]
        self.assertEqual(after["branches"], {"main": head, "v0.0": self.other,
                                             publish.line(publish.product_version()): self.published},
                         "the old line's main is kept as its branch; main is the new ledger")
        self.assertEqual(set(after["tags"]), {*old, "line/v9"})
        server.stop(process)
        # A later start publishes on main without force, and the archive stays as it is.
        process, _ = self.start(origin=origin.as_uri())
        strategies.publish_candidate(profile, source("new-line"), "new-line", "Fixture", "on the new line")
        published = publish.publish(profile)["head"]
        self.assertEqual(self.remote(origin)["branches"][publish.line(publish.product_version())], self.published)
        self.assertEqual(self.remote(origin)["branches"]["main"], published)

    def came_up(self, origin: Path) -> None:
        """A first start brings up a ledger of line v9 that is `main` of `origin`, with the old line's main archived."""
        process, _ = self.start(origin=origin.as_uri())
        profile = db.load_profile("research")
        with db.read_as_of(profile) as conn:
            head = conn.resolved_commit
        self.assertEqual(publish.publish(profile)["head"], head)
        self.assertEqual(self.remote(origin)["branches"], {
            "main": head, "v0.0": self.other, publish.line(publish.product_version()): self.published})
        server.stop(process)

    def test_a_new_line_s_ledger_holds_the_looks_it_was_told(self):
        """#6378: a line's ledger starts empty while its holdout does not change, so the count comes with it."""
        for origin in (self.copy("told").as_uri(), service.LOCAL):
            with self.subTest(origin=origin):
                self.later()
                process, _ = self.start(origin=origin)
                with db.connect(db.load_profile("research"), "reader") as conn:
                    self.assertEqual(testing.looks(conn), [{**LOOK, **{at: datetime.fromisoformat(LOOK[at]) for at in (
                        "trade_start", "trade_end")}}], "written with the schema, and told on to the next line")
                    self.assertEqual(conn.rows("SELECT COUNT(*) FROM dolt_status"), [(0,)])
                server.stop(process)
                self.reset()  # which leaves what was told
                process, _ = self.start(origin=service.LOCAL)
                with db.connect(db.load_profile("research"), "reader") as conn:
                    self.assertEqual(sum(look["trials"] for look in testing.looks(conn)), LOOK["trials"])
                server.stop(process)
                self.reset()

    def test_a_new_line_told_nothing_or_nonsense_is_refused_before_main_changes(self):
        origin = self.copy("untold")
        before = self.remote(origin)["branches"]
        self.later()
        told = self.backups / generation.EARLIER_LOOKS
        own = {**LOOK, "line": "v9"}
        stale = json.dumps({"line": "v8", "looks": [LOOK]})  # left by the cutover to an earlier line
        for text, code in ((None, "BOOTSTRAP_FAILED"), ("{", "BOOTSTRAP_REFUSED"), ('{"line": "v9"}', "BOOTSTRAP_REFUSED"),
                           (json.dumps({"line": "v9", "looks": [own]}), "BOOTSTRAP_REFUSED"), (stale, "BOOTSTRAP_REFUSED")):
            with self.subTest(text=text):
                told.unlink() if text is None else told.write_text(text, encoding="utf-8")
                self.assertEqual(refused(self.start, origin=origin.as_uri()).code, code)
                self.assertEqual(self.remote(origin)["branches"], before)
                self.assertEqual(list(self.data.iterdir()) if self.data.exists() else [], [])
        told.write_text(stale, encoding="utf-8")
        empty = self.remotes / f"empty-{self.port}"
        empty.mkdir()
        self.addCleanup(shutil.rmtree, empty, True)
        for where in (service.LOCAL, empty.as_uri()):
            self.assertIn("for line v8, not v9", refused(self.start, origin=where).message)
        self.assertFalse((empty / "manifest").exists(), "nothing was pushed, only read")
        told.unlink()  # not told apart from a first installation, so every reading of the ledger says it
        self.start(origin=service.LOCAL)
        with db.connect(db.load_profile("research"), "reader") as conn:
            self.assertEqual(testing.carried_looks(conn)["lines"], [])
        self.assertIn("no looks at the market of every v0 line, v1, v2", status.research_status("research")["carried_looks"]["note"])

    def test_a_later_line_killed_midway_is_never_served_and_comes_up_once_emptied(self):
        """Killed around its push, a first start left service.json and a profile: later starts then served a ledger
        that could never publish."""
        self.later()
        for point in ("before tag", "before main", "after main", "after profile"):
            with self.subTest(killed=point):
                origin = self.copy(point.replace(" ", "-"))
                child = subprocess.Popen(
                    [sys.executable, "-c", KILLED, point, *map(str, (
                        self.service_root, self.data, self.backups, self.credentials, origin.as_uri(), self.port,
                        BINARY))], start_new_session=True, stdout=self.log, stderr=self.log,
                    cwd=Path(service.__file__).parents[1])
                try:
                    child.wait(120)
                finally:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
                self.log.flush()
                self.assertEqual(child.returncode, -signal.SIGKILL, "it got to that point; its log ends: " + (
                    self.root / "server.log").read_text(errors="replace")[-3000:])
                after = self.remote(origin)["branches"]
                self.assertEqual(after[publish.line(publish.product_version())], self.published, "archived first")
                self.assertEqual(after["main"] != self.published, point.startswith("after"))
                self.assertFalse((self.service_root / "service.json").exists())
                self.assertEqual(refused(self.start, origin=origin.as_uri()).code, "BOOTSTRAP_REFUSED")
                self.assertEqual(self.remote(origin)["branches"], after, "refused before anything is pushed")
                self.reset()
                self.came_up(origin)
                if point.startswith("after"):
                    self.assertEqual(self.remote(origin)["branches"]["main"], after["main"], "fetched, not made again")
                self.reset()

    def reset(self) -> None:
        """The documented reset (deploy/README.md, First start)."""
        for directory in (self.service_root, self.data, profiles.home()):
            shutil.rmtree(directory, True)  # a killed start may not have made it

    def test_a_later_line_whose_push_fails_is_not_healthy_meanwhile_and_the_next_start_resumes(self):
        self.later()
        push = publish._push
        for point in ("tag", "main", "after main"):
            with self.subTest(failed=point):
                origin = self.copy(f"failing-{point.replace(' ', '-')}")

                def failing(cursor, profile, url, ref, force=False):
                    self.assertEqual(refused(db.load_profile, "research").code, "LEDGER_UNKNOWN", "check fails")
                    self.assertFalse((self.service_root / "service.json").exists())
                    if point == "after main" or (point == "main" and not force):
                        push(cursor, profile, url, ref, force)
                    if point == "tag" or force:
                        raise publish.refuse("PUBLISH_FAILED", "the network is gone")

                with patch.object(publish, "_push", failing):
                    self.assertEqual(refused(self.start, origin=origin.as_uri()).code, "PUBLISH_FAILED")
                self.assertEqual(list(self.data.iterdir()), [])
                self.came_up(origin)
                self.reset()

    def test_a_mirror_of_a_replaced_main_holds_the_new_line_alone(self):
        origin = self.copy("fresh")
        self.later()
        first, _ = self.start(origin=origin.as_uri())
        server.stop(first)
        mirror = self.root / "mirror"
        with patch.dict(os.environ, {"TRADE_LEDGER_HOME": str(mirror / "profiles")}):
            process, config = service.start(mirror / "s", mirror / "data", mirror / "backups", None, origin.as_uri(),
                                            server.free_port(), BINARY, None, self.log)
        self.addCleanup(server.stop, process)
        conn = server.connect_root(config, database="research")
        self.addCleanup(conn.close)
        with conn.cursor() as cursor:
            cursor.execute("SELECT name FROM dolt_remote_branches")
            self.assertEqual([name for (name,) in cursor.fetchall()], [publish.TRACKING], "main alone")
            cursor.execute("SELECT tag_name FROM dolt_tags")
            self.assertEqual([name for (name,) in cursor.fetchall()], ["line/v9"], "only its own line's tag")
            cursor.execute("SELECT COUNT(*) FROM candidate")
            self.assertEqual(cursor.fetchall(), ((0,),))
            for commit in (self.published, self.other):
                with self.assertRaises(pymysql.MySQLError, msg="no archived line's commits are fetched"):
                    cursor.execute("CALL DOLT_BRANCH('probe', %s)", (commit,))

    def test_an_archive_branch_holding_other_history_stops_the_new_line_before_main_changes(self):
        origin = self.copy("diverged")
        environment = {**os.environ, "DOLT_ROOT_PATH": str(self.root / "pusher"), "DOLT_DISABLE_EVENT_FLUSH": "true"}
        server.dolt_home(self.root / "pusher", {"user.name": "pusher", "user.email": "pusher@example.invalid"})
        work = self.root / "pusher-copy"
        subprocess.run([BINARY, "clone", origin.as_uri(), str(work)], cwd=self.root, env=environment, check=True,
                       capture_output=True)
        old_line = publish.line(publish.product_version())
        subprocess.run([BINARY, "push", "origin", f"{self.other}:{old_line}"], cwd=work, env=environment, check=True,
                       capture_output=True)
        before = self.remote(origin)["branches"]
        self.later()
        caught = refused(self.start, origin=origin.as_uri())
        self.assertEqual(caught.code, "BOOTSTRAP_FAILED")
        self.assertEqual(self.remote(origin)["branches"], before, "main is not replaced; the archive is not rewritten")
        self.assertEqual(list(self.data.iterdir()), [], "nothing is kept")

    def test_an_archive_branch_that_does_not_show_main_s_head_stops_the_new_line_before_main_changes(self):
        origin = self.copy("unheard")
        original = publish.dolt_cli

        def unheard(binary, directory, environment, *arguments):
            if arguments[0] == "push":  # the branch ends up at another commit than main's head (its parent)
                head = arguments[2].split(":")[0]
                (parent,), = publish._cli_rows(binary, directory, environment, "SELECT parent_hash FROM "
                                               f"dolt_commit_ancestors WHERE commit_hash = '{head}'")
                arguments = (*arguments[:2], f"{parent}:{arguments[2].split(':')[1]}")
            return original(binary, directory, environment, *arguments)

        before = self.remote(origin)["branches"]
        self.later()
        with patch.object(publish, "dolt_cli", side_effect=unheard):
            self.assertEqual(refused(self.start, origin=origin.as_uri()).code, "BOOTSTRAP_FAILED")
        self.assertEqual(self.remote(origin)["branches"]["main"], before["main"], "main is never forced without its "
                                                                                  "archive")

    def test_main_of_another_or_no_line_is_never_replaced(self):
        origin = self.copy("guard")
        before = self.remote(origin)["branches"]
        self.later("v0.0")  # main holds a later line than this code's
        (self.backups / generation.EARLIER_LOOKS).unlink()
        self.assertEqual(refused(self.start, origin=origin.as_uri()).code, "BOOTSTRAP_FAILED")
        self.assertEqual(self.remote(origin)["branches"], before)
        self.assertEqual(list(self.data.iterdir()), [], "nothing is kept")

    def test_an_empty_copy_starts_a_new_ledger_published_there(self):
        origin = self.remotes / f"new-{self.port}"
        origin.mkdir()
        self.addCleanup(shutil.rmtree, origin, True)
        self.start(origin=origin.as_uri())
        profile = db.load_profile("research")
        self.assertEqual(profile.kind, "isolated")
        with db.read_as_of(profile) as conn:
            head = conn.resolved_commit
        self.assertFalse(publish.where_published(profile)["unpublished"], "the new ledger is on its copy before anything writes")
        self.assertEqual(publish.set_remote(profile, origin.as_uri())["added"], False, "the copy stays its origin")
        (self.remotes / f"clone-{self.port}").mkdir()
        self.addCleanup(shutil.rmtree, self.remotes / f"clone-{self.port}", True)
        cloned = subprocess.run([BINARY, "clone", origin.as_uri(), "copy"], cwd=self.remotes / f"clone-{self.port}",
                                env={**os.environ, "DOLT_ROOT_PATH": str(self.service_root / "home"),
                                     "DOLT_DISABLE_EVENT_FLUSH": "true"}, capture_output=True, text=True)
        self.assertEqual(cloned.returncode, 0, cloned.stderr)
        self.assertIn(head, subprocess.run([BINARY, "log", "-n", "1"], cwd=self.remotes / f"clone-{self.port}" / "copy",
                                           env={**os.environ, "DOLT_ROOT_PATH": str(self.service_root / "home"),
                                                "DOLT_DISABLE_EVENT_FLUSH": "true", "NO_COLOR": "1"},
                                           capture_output=True, text=True, check=True).stdout)

    def test_a_local_first_start_makes_a_ledger_with_no_remote_and_no_key(self):
        """§12 row 12: research may stay on this computer; nothing is read from or published to a remote."""
        before = sorted(path.name for path in self.remotes.iterdir())
        self.start(origin=service.LOCAL, credentials=self.root / "no-key")
        profile = db.load_profile("research")
        self.assertEqual(profile.kind, "isolated")
        self.assertIsNone(publish.where(profile)["remote"])
        self.assertFalse(publish.where_published(profile)["unpublished"], "with no remote nothing is behind, so no round publishes")
        self.assertEqual(sorted(path.name for path in self.remotes.iterdir()), before, "no remote was written")
        installed = self.service_root / "home" / ".dolt" / "creds"
        self.assertEqual(list(installed.glob("*.jwk")) if installed.exists() else [], [], "no key was installed")
        named = self.service_root / "home" / ".dolt" / "config_global.json"
        self.assertNotIn("user.creds", json.loads(named.read_text(encoding="utf-8")) if named.exists() else {})
        self.assertEqual(refused(publish.publish, profile).code, "REMOTE_UNSET")

    def test_a_ledger_with_no_remote_is_backed_up_in_the_service_s_rounds(self):
        self.start(origin=service.LOCAL, credentials=self.root / "no-key")
        profile = db.load_profile("research")
        target = admin.backup_path(profile)
        assert target is not None
        synced: dict = {}

        def head():
            with db.read_as_of(profile) as conn:
                return db.head_commit(conn)

        service._back_up(service.LEDGER, synced, "research")
        self.assertEqual(admin.backup_head(target), head())
        strategies.publish_candidate(profile, source("local"), "local", "Fixture", "a commit on this computer only")
        service._back_up(service.LEDGER, synced, "research")
        self.assertEqual(admin.backup_head(target), head(), "the moved head is copied")

    def test_a_published_ledger_is_backed_up_in_the_rounds_so_its_review_reads_the_backup_current(self):
        self.start()
        profile = db.load_profile("research")
        self.assertIsNotNone(publish.where(profile)["remote"])
        target = admin.backup_path(profile)
        assert target is not None
        with db.read_as_of(profile) as conn:
            admin.sync_backup(profile, target, db.head_commit(conn))  # as a line close or `ledger export` does
        strategies.publish_candidate(profile, source("published"), "published", "Fixture", "a commit after the sync")
        service._back_up(service.LEDGER, {}, "research")
        with db.connect(profile, "reader") as conn:
            reviewed = review.review_all(conn)
        self.assertEqual(reviewed["history"]["status"], "current", "#5805: a published ledger's backup follows its head")
        self.assertNotIn("BACKUP_BEHIND", [finding["code"] for finding in reviewed["findings"]])

    def test_a_mirror_cannot_start_local(self):
        caught = refused(service.start, self.service_root, self.data, self.backups, None, service.LOCAL, self.port,
                         BINARY, None, self.log)
        self.assertEqual(caught.code, "USAGE_ERROR")
        self.assertFalse(self.service_root.exists() and any(self.service_root.iterdir()), "nothing was made")

    def test_a_running_service_publishes_what_origin_lacks_with_no_write_command(self):
        origin = self.remotes / f"behind-{self.port}"
        origin.mkdir()
        self.addCleanup(shutil.rmtree, origin, True)
        process, _ = self.start(origin=origin.as_uri())
        answers, ended, keep = [], threading.Event(), service.keep_backed_up

        def keeping(stop, publishing=True):
            try:
                keep(stop, publishing)
            finally:
                ended.set()

        with patch.object(service, "start", return_value=(process, {})), patch.object(service, "PUBLISH_RETRY", 0.05), \
                patch.object(service.signal, "signal"), patch.object(service, "keep_backed_up", keeping), \
                patch.object(server, "CONNECT_PAUSES", (0.05,) * 5):
            running = threading.Thread(target=lambda: answers.append(service.run(
                self.service_root, self.data, self.backups, self.credentials, None, self.port)))
            running.start()
            profile = db.load_profile("research")
            strategies.publish_candidate(profile, source("behind"), "behind", "Fixture", "a commit no command published")
            deadline = time.monotonic() + 60
            while publish.where_published(profile)["unpublished"] and time.monotonic() < deadline:
                time.sleep(0.05)
            caught_up = not publish.where_published(profile)["unpublished"]
            server.stop(process)
            running.join(60)
            # #5789: its daemon round, retrying a stopped server, ends here, not in a later test that patches what it calls
            self.assertTrue(ended.wait(60), "its backup rounds end after the server")
        self.assertTrue(caught_up, "the service published it")
        self.assertEqual(answers[0][1], 0, "the retry does not hold up the service's exit")

    def test_the_paper_backup_follows_paper_s_head(self):
        """U2: Paper's containers hold no administrator, so the service syncs Paper's backup when its head moves."""
        _, config = self.start()
        execution = db.load_profile("paper")
        target = admin.backup_path(execution)
        synced: dict = {}

        def head():
            with db.read_as_of(execution) as conn:
                return db.head_commit(conn)

        service._back_up(service.PAPER, synced, "paper")
        self.assertEqual(admin.backup_head(target), head())
        self.assertEqual(service.paper_backup_behind(), 0)
        conn = server.connect_root(config, database="paper")
        with conn.cursor() as cursor:
            cursor.execute("CALL DOLT_COMMIT('--allow-empty', '--date', %s, '-m', 'a stop')",
                           (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600)),))
        conn.close()
        self.assertNotEqual(admin.backup_head(target), head())
        # #5459: every round since this commit, an hour ago, failed; the last sync was an hour before it.
        os.utime(target / "manifest", (time.time() - 7200,) * 2)
        self.assertAlmostEqual(service.paper_backup_behind(), 3600, delta=300)
        with patch.object(admin, "sync_backup", wraps=admin.sync_backup) as syncing:
            service._back_up(service.PAPER, synced, "paper")
            self.assertEqual(admin.backup_head(target), head(), "the moved head is copied")
            self.assertEqual(service.paper_backup_behind(), 0, "a sync writes the manifest anew")
            service._back_up(service.PAPER, synced, "paper")
        self.assertEqual(syncing.call_count, 1, "an unchanged head is not synced again")

    def test_a_first_paper_backup_that_failed_partway_is_made_again(self):
        self.start()
        execution = db.load_profile("paper")
        target = admin.backup_path(execution)
        with db.read_as_of(execution) as conn:
            head = db.head_commit(conn)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.parent.chmod(0o500)
        failed = refused(admin.sync_backup, execution, target, head)
        target.parent.chmod(0o700)
        self.assertEqual(failed.code, "DOLT_BACKUP")
        self.assertIn("permission denied", failed.message, "the reason Dolt gave")
        # What Dolt leaves when its first sync fails: files, no manifest.
        partial = target.with_name("backup.partial")
        (partial / "oldgen").mkdir(parents=True)
        for path in (partial / "LOCK", partial / "oldgen" / "LOCK"):
            path.touch()
        with patch.object(admin, "backup_head", wraps=admin.backup_head) as reading:
            admin.sync_backup(execution, target, head)
        reading.assert_called_once_with(target)
        self.assertEqual(admin.backup_head(target), head)
        self.assertFalse(partial.exists())

    def test_a_new_ledger_its_copy_refuses_leaves_nothing_it_made(self):
        origin = self.remotes / f"refusing-{self.port}"
        origin.mkdir()
        self.addCleanup(shutil.rmtree, origin, True)
        with patch.object(publish, "_push", side_effect=publish.refuse("PUBLISH_FAILED", "the key cannot write")):
            self.assertEqual(refused(self.start, origin=origin.as_uri()).code, "PUBLISH_FAILED")
        self.assertEqual(list(self.data.iterdir()), [])
        self.assertEqual(list(profiles.home().glob("*.json")), [])
        self.assertFalse((self.service_root / "service.json").exists())

    def test_a_read_only_mirror_never_makes_a_ledger_from_an_empty_copy(self):
        origin = self.remotes / f"mirror-{self.port}"
        origin.mkdir()
        self.addCleanup(shutil.rmtree, origin, True)
        self.assertEqual(refused(service.start, self.service_root, self.data, self.backups, None, origin.as_uri(),
                                 self.port, BINARY, None, self.log).code, "BOOTSTRAP_FAILED")

    def test_a_first_start_without_an_origin_says_what_to_set(self):
        caught = refused(service.start, self.service_root, self.data, self.backups, self.credentials, "", self.port,
                         BINARY, "isolated", self.log)
        self.assertEqual(caught.code, "USAGE_ERROR")
        self.assertIn("TRADE_RESEARCH_ORIGIN", str(caught))

    def test_a_copy_that_is_no_ledger_is_named_as_that(self):
        work = self.root / "unrelated"
        work.mkdir()
        environment = {**os.environ, "DOLT_ROOT_PATH": str(self.root / "copy-home")}
        server.dolt_home(self.root / "copy-home", {"user.name": "elsewhere", "user.email": "elsewhere@example.invalid"})
        for command in (("init",), ("sql", "-q", "CREATE TABLE t (a INT PRIMARY KEY)"), ("add", "."),
                        ("commit", "-m", "another project")):
            subprocess.run([BINARY, *command], cwd=work, env=environment, check=True, capture_output=True)
        other = self.root / "other"
        subprocess.run([BINARY, "remote", "add", "other", other.as_uri()], cwd=work, env=environment, check=True,
                       capture_output=True)
        subprocess.run([BINARY, "push", "other", "main:main"], cwd=work, env=environment, check=True,
                       capture_output=True)
        caught = refused(self.start, origin=other.as_uri())
        self.assertEqual(caught.code, "BOOTSTRAP_FAILED")
        self.assertIn("not a ledger of line", caught.message)
        self.assertEqual(list(self.data.iterdir()), [], "nothing is kept")
        self.assertEqual(list(profiles.home().glob("*.json")), [])

    def test_a_copy_this_code_cannot_read_is_not_bootstrapped(self):
        work = self.root / "copy"
        environment = {**os.environ, "DOLT_ROOT_PATH": str(self.root / "copy-home")}
        server.dolt_home(self.root / "copy-home", {"user.name": "elsewhere", "user.email": "elsewhere@example.invalid"})
        subprocess.run([BINARY, "clone", "--branch", "main", self.origin, str(work)], cwd=self.root, env=environment,
                       check=True, capture_output=True)
        subprocess.run([BINARY, "sql", "-q", "UPDATE ledger_schema SET version = 99"], cwd=work, env=environment,
                       check=True, capture_output=True)
        subprocess.run([BINARY, "commit", "-Am", "future", "--skip-verification"], cwd=work, env=environment,
                       check=True, capture_output=True)
        newer = self.root / "newer"
        subprocess.run([BINARY, "remote", "add", "newer", newer.as_uri()], cwd=work, env=environment, check=True,
                       capture_output=True)
        for ref in (db.line_tag(), "main:main"):  # a branch push carries no tag
            subprocess.run([BINARY, "push", "newer", ref], cwd=work, env=environment, check=True, capture_output=True)
        self.assertEqual(refused(self.start, origin=newer.as_uri()).code, "SERVICE_CHECK_FAILED")
        self.assertEqual(list(self.data.iterdir()), [], "nothing is kept")
        self.assertEqual(list(profiles.home().glob("*.json")), [])


class ResearchWriterFileTests(unittest.TestCase):
    def test_it_holds_the_port_and_the_research_ledger_s_two_accounts_only(self):
        researchers = tempdir(self.addCleanup) / "researchers"
        accounts = {role: {"user": f"lg-{role}", "password": role} for role in db.ROLES}
        config = {"port": 13330, "root_password": "never copied", "secured": True,
                  "databases": {"research": accounts, "paper": {"writer": {"user": "p", "password": "p"}}}}
        service.write_researchers(researchers, config)
        self.assertEqual(json.loads((researchers / "service.json").read_text(encoding="utf-8")),
                         {"port": 13330, "databases": {"research": accounts}})
        self.assertEqual((researchers / "service.json").stat().st_mode & 0o777, 0o600)

    def test_no_two_service_files_share_a_directory_nor_the_service_s(self):
        """One directory for two would leave the research writer, or Paper's accounts, in a reader's file."""
        root = tempdir(self.addCleanup)
        shared = root / "shared"
        for given in ({"readers": shared, "researchers": shared}, {"controllers": shared, "researchers": shared},
                      {"readers": shared, "controllers": shared}, {"readers": shared, "researchers": shared / "in"},
                      {"researchers": shared, "controllers": shared / "in"}, {"researchers": root / "service"}):
            with self.subTest(given=sorted(given)):
                failure = refused(service.start, root / "service", root / "data", root / "backups", None, None,
                                  **given)
                self.assertEqual(failure.code, "USAGE_ERROR")
                self.assertFalse(shared.exists())

    def test_a_first_start_the_ide_finishes_writes_it_too(self):
        root = tempdir(self.addCleanup)
        starts = []

        def finish(setup, origin, credentials, binary, listen, check, start):
            start("origin", print)

        with patch.object(service.first_run, "serve", finish), patch.object(server, "binary", lambda given: "dolt"), \
                patch.object(service, "start", lambda *args, **kwargs: starts.append(kwargs) or (None, {})):
            service._first_start(root / "service", root / "data", root / "backups", root / "key", None, 1,
                                 None, "127.0.0.1:1", researchers=root / "researchers")
        self.assertEqual(starts[0]["researchers"], root / "researchers")

    def test_a_mirror_writes_none(self):
        root = tempdir(self.addCleanup)
        failure = refused(service.start, root / "service", root / "data", root / "backups", None, None, kind=None,
                          researchers=root / "researchers")
        self.assertEqual(failure.code, "USAGE_ERROR")
        self.assertFalse((root / "researchers").exists())


class PortTests(unittest.TestCase):
    def test_a_service_port_is_never_one_bind_zero_hands_out(self):
        """A test restarting its service on one port must not race the bind(0) ports of the modules beside it (#3996)."""
        if sys.platform == "linux":
            first, last = map(int, Path("/proc/sys/net/ipv4/ip_local_port_range").read_text().split())
        else:
            first, last = (int(subprocess.run(["sysctl", "-n", f"net.inet.ip.portrange.{name}"], check=True,
                                              capture_output=True, text=True).stdout) for name in ("first", "last"))
        self.assertTrue(SERVICE_PORTS.stop <= first or SERVICE_PORTS.start > last, (first, last))
        self.assertIn(service_port(), SERVICE_PORTS)

    def test_a_service_port_is_drawn_once_while_its_holder_lives(self):
        """Two test processes never restart services on one port: a drawn port stays reserved (#3996)."""
        first = service_port()
        with patch("random.choice", side_effect=[first, *random.sample(SERVICE_PORTS, 50)]):
            self.assertNotEqual(service_port(), first)


# `ledger service run` or `ledger mirror` (argv[1]) of a later start, its server a stand-in whose process ID goes to
# argv[3], waiting at its readiness check (argv[2] written) as a signal comes.
STARTING = """
from pathlib import Path
import subprocess, sys, time
from ledger import replica, server, service

which, marker, pid = sys.argv[1:]
root = Path(marker).parent
config = {"port": 13999, "databases": {"research": {"reader": {}}}}
server.service_config = lambda _root: config
server.binary = lambda _binary=None: "dolt"
server.write_config = lambda *_arguments, **_named: None
service._clear = lambda _path: None


def launch(*_arguments):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    Path(pid).write_text(str(child.pid))
    return child


def waiting(*_arguments, **_named):
    Path(marker).write_text("starting")
    time.sleep(60)


service._launch, server.wait_ready = launch, waiting
if which == "run":
    service.run(root, root, root, None, None, port=13999)
else:
    replica.run(root, root, root, "file:///nowhere", 13999, root / "readers", root / "controllers", "127.0.0.1", 0, [])
"""


class SignalTests(unittest.TestCase):
    def test_a_signal_while_starting_stops_the_server_it_launched(self):
        """SIGTERM before `serve` passes signals to the server leaves through the start's cleanup (#5362)."""
        for which in ("run", "mirror"):
            with self.subTest(which), tempfile.TemporaryDirectory() as root:
                marker, pid, log = Path(root) / "starting", Path(root) / "server.pid", Path(root) / "stderr"
                with log.open("w") as err:  # not a pipe: a server left running would hold it open
                    child = subprocess.Popen([sys.executable, "-c", STARTING, which, str(marker), str(pid)],
                                             stdout=subprocess.DEVNULL, stderr=err)
                deadline = time.monotonic() + 30
                while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                stand_in = int(pid.read_text())
                try:
                    child.send_signal(signal.SIGTERM)
                    self.assertEqual(child.wait(timeout=30), 0, log.read_text())
                    with self.assertRaises(ProcessLookupError, msg="the server it launched is stopped"):
                        os.kill(stand_in, 0)
                finally:
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(stand_in, signal.SIGKILL)  # the stand-in this test started, by its process ID
