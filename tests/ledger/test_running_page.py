"""If this fails, a ledger kept on this computer can no longer be connected to DoltHub from the IDE's page once it runs
(docs/plans/product-distribution-20261208.zh.md §4.5): the page must get a key made only into an empty directory, the
connection must refuse while something writes or a Paper run is not sealed, restart the server in place with the key
(its waiter never seeing that stop), publish, and forget a repository that took nothing. Throwaway services and file
remotes only."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import signal
import threading
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from ledger import admin, db, first_run, publish, running_page, second_backup, server, service, strategies
from shared.refusals import refuse
from shared.version import product_version
from tests.ledger.dolt import BINARY, SKIP, service_port, source
from tests.helpers import refused, scratch, tempdir


class RunningLedger(unittest.TestCase):
    """A ledger kept here, running, with its page on a port of its own."""

    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="rp-", dir=scratch())
        self.service_root, self.data, self.backups = self.root / "s", self.root / "data", self.root / "backups"
        self.credentials = self.root / "dolthub"
        self.credentials.mkdir()
        for patcher in (patch.dict(os.environ, {"TRADE_LEDGER_HOME": str(self.root / "profiles")}),
                        patch.object(service, "LISTEN", "127.0.0.1")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.port = service_port()
        self.log = open(self.root / "server.log", "ab")  # noqa: SIM115 (closed by its owner)
        self.addCleanup(self.log.close)
        process, _ = self.launch(service.LOCAL)
        self.running = running_page.Running(process, lambda: self.launch(None)[0])
        self.addCleanup(lambda: self.running.process and server.stop(self.running.process))
        self.address = f"127.0.0.1:{server.free_port()}"
        self.page = running_page.Page(self.service_root, self.credentials, BINARY, self.running, service.LEDGER,
                                      service.PAPER)
        http = running_page.serve(self.address, self.page, "127.0.0.1")
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        self.remote = self.root / "remote"
        self.remote.mkdir()

    def launch(self, origin: str | None):
        return service.start(self.service_root, self.data, self.backups, self.credentials, origin, self.port, BINARY,
                             "isolated", self.log)

    def call(self, method: str = "GET", path: str = first_run.PATH, body: dict | None = None) -> tuple[int, dict]:
        conn = http.client.HTTPConnection(self.address, timeout=60)
        try:
            conn.request(method, path, None if body is None else json.dumps(body), {"Host": self.address})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def connected(self) -> dict:
        for _ in range(1200):
            _, answer = self.call()
            if answer["connect"]["state"] in ("done", "failed"):
                return answer
            time.sleep(0.05)
        self.fail(f"the connection never ended: {answer}")

    def connect(self, remote: Path) -> tuple[int, dict]:
        with patch.object(first_run, "origin_of", return_value=remote.as_uri()):
            return self.call("POST", running_page.CONNECT, {"repository": "owner/repository"})

    def profile(self) -> db.LedgerProfile:
        return db.load_profile(service.LEDGER)


@unittest.skipUnless(BINARY, SKIP)
class ConnectTests(RunningLedger):
    def test_a_ledger_kept_here_reads_as_local_and_answers_only_the_ide(self):
        status, answer = self.call()
        self.assertEqual((status, answer["state"], answer["local"], answer["repository"]), (200, "done", True, None))
        self.assertIsNone(answer["public_key"], "no key is made until the page asks for one")
        conn = http.client.HTTPConnection(self.address, timeout=10)
        conn.request("GET", first_run.PATH, headers={"Host": "elsewhere:1"})
        self.assertEqual(conn.getresponse().status, 403)
        conn.close()

    def test_the_key_is_made_into_an_empty_directory_and_connecting_restarts_and_publishes(self):
        status, answer = self.call("POST", running_page.KEY)
        self.assertEqual(status, 200)
        self.assertTrue(answer["public_key"])
        self.assertTrue((self.credentials / "config_global.json").is_file())
        before = self.running.process
        status, answer = self.connect(self.remote)
        self.assertEqual(status, 202)
        self.assertIn(answer["connect"]["state"], ("running", "done"), "the connection may end before the answer (#6052)")
        answer = self.connected()
        self.assertEqual(answer["connect"], {"state": "done", "step": None, "refusal": None})
        self.assertFalse(answer["local"])
        self.assertIsNot(self.running.process, before, "the server was restarted in place")
        self.assertIsNotNone(before.poll())
        key = json.loads((self.credentials / "config_global.json").read_text(encoding="utf-8"))["user.creds"]
        self.assertTrue((self.service_root / "home" / ".dolt" / "creds" / f"{key}.jwk").is_file(), "the key is installed")
        profile = self.profile()
        self.assertEqual(publish.where(profile)["remote"], self.remote.as_uri())
        self.assertFalse(publish.where_published(profile)["unpublished"], "the ledger is on its new copy")
        self.assertEqual(refused(self.page.key).code, "REMOTE_MISMATCH", "a published ledger needs no new key")

    def test_a_waiter_sees_no_exit_at_a_restart(self):
        codes: list[int] = []
        waiting = threading.Thread(target=lambda: codes.append(self.running.wait()))
        waiting.start()
        self.running.restart()
        time.sleep(0.5)
        self.assertEqual(codes, [], "the restart's stop is not the server's exit")
        assert self.running.process is not None
        self.running.process.terminate()
        waiting.join(60)
        self.assertEqual(len(codes), 1)

    def test_a_signal_during_a_restart_reaches_the_server_it_starts(self):
        """`docker compose stop` while a connection restarts the server still stops the service."""
        relaunch = self.running.relaunch
        started = threading.Event()

        def slow():
            self.running.send_signal(signal.SIGTERM)  # between the old server's stop and the new one's start
            started.set()
            return relaunch()

        self.running.relaunch = slow
        codes: list[int] = []
        waiting = threading.Thread(target=lambda: codes.append(self.running.wait()))
        waiting.start()
        self.running.restart()
        waiting.join(60)
        self.assertTrue(started.is_set())
        self.assertEqual(len(codes), 1, "the wait ended")
        assert self.running.process is not None
        self.assertIsNotNone(self.running.process.poll(), "the new server was stopped")

    def test_a_writing_session_or_an_unsealed_paper_run_refuses_and_changes_nothing(self):
        self.call("POST", running_page.KEY)
        config = server.service_config(self.service_root)
        assert config is not None
        writer = config["databases"]["research"]["writer"]
        held = server.service_connection(config, user=writer["user"], password=writer["password"],
                                         database="research", autocommit=True)
        try:
            self.connect(self.remote)
            answer = self.connected()
        finally:
            held.close()
        self.assertEqual(answer["connect"]["refusal"]["code"], "LEDGER_BUSY")
        self.assertTrue(answer["local"])
        conn = server.connect_root(config, database="paper")
        with conn.cursor() as cursor:
            cursor.execute("INSERT INTO paper_source (source, entry_class) VALUES ('x', 'X')")
            cursor.execute("INSERT INTO paper_run (source_sha256, image_ref, symbols, market_day, config, op_id) "
                           "VALUES (SHA2('x', 256), 'image', '[]', '2026-01-01', '{}', 'op-run')")
            cursor.execute("CALL DOLT_COMMIT('-Am', 'an unsealed run')")
        conn.close()
        before = self.running.process
        self.connect(self.remote)
        answer = self.connected()
        self.assertEqual(answer["connect"]["refusal"]["code"], "LEDGER_BUSY")
        self.assertIn("1 Paper run not sealed", answer["connect"]["refusal"]["message"])
        self.assertIs(self.running.process, before, "nothing was restarted")
        self.assertIsNone(publish.where(self.profile())["remote"])

    def test_a_repository_that_takes_nothing_is_forgotten(self):
        self.call("POST", running_page.KEY)
        with patch.object(publish, "publish", side_effect=refuse("PUBLISH_REJECTED", "another ledger's history")):
            self.connect(self.remote)
            answer = self.connected()
        self.assertEqual(answer["connect"]["refusal"]["code"], "PUBLISH_REJECTED")
        self.assertTrue(answer["local"], "the origin named for it is removed")
        status, answer = self.connect(self.remote)
        self.assertEqual(status, 202, "it can be connected again")
        self.assertEqual(self.connected()["connect"]["state"], "done")

    def test_connecting_needs_the_key_first(self):
        status, answer = self.connect(self.remote)
        self.assertEqual((status, answer["code"]), (400, "DOLTHUB_CREDENTIALS"))

    def test_with_no_remote_the_rounds_publish_nothing_and_log_nothing(self):
        with patch.object(publish, "publish") as publishing, patch.object(service.first_run, "log") as logged:
            service._publish_if_behind()
        publishing.assert_not_called()
        self.assertEqual(logged.call_args_list, [], "no refused publish every round")


@unittest.skipUnless(BINARY, SKIP)
class SecondBackupTests(RunningLedger):
    """A ledger kept here names a second backup location on the page: only an existing directory under the shared
    disk directory, synced at once and in the rounds while reachable; an unplugged disk is never made."""

    def setUp(self):
        super().setUp()
        self.media = self.root / "Volumes"
        (self.media / "Disk" / "trade").mkdir(parents=True)
        self.page.backup_root, self.page.media = self.backups / service.LEDGER, self.media

    def head(self) -> str:
        with db.read_as_of(self.profile()) as conn:
            return db.head_commit(conn)

    def backed_up(self) -> dict:
        for _ in range(600):
            second = self.call()[1]["backups"]["second"]
            if second and second["synced_at"]:
                return second
            time.sleep(0.05)
        self.fail("the second location never synced")

    def test_only_an_existing_directory_under_the_shared_disks_is_taken(self):
        self.page.media = None
        status, answer = self.call("POST", running_page.BACKUP, {"path": str(self.media / "Disk" / "trade")})
        self.assertEqual((status, answer["code"]), (400, "BACKUP_LOCATION_INVALID"))
        self.page.media = self.media
        for path in ("relative/path", str(self.media / "Missing" / "trade"), str(self.root), str(self.media),
                     str(self.backups / service.LEDGER / "inside")):
            with self.subTest(path):
                status, answer = self.call("POST", running_page.BACKUP, {"path": path})
                self.assertEqual((status, answer["code"]), (400, "BACKUP_LOCATION_INVALID"))
        self.assertFalse((self.media / "Missing").exists(), "an unplugged disk's directory is never made")
        self.assertIsNone(self.call()[1]["backups"]["second"])

    def test_a_named_location_syncs_at_once_and_an_unplugged_disk_keeps_its_last_sync(self):
        location = self.media / "Disk" / "trade"
        status, answer = self.call("POST", running_page.BACKUP, {"path": str(location)})
        self.assertEqual(status, 200)
        self.assertEqual(answer["backups"]["second"]["path"], str(location))
        second = self.backed_up()
        self.assertTrue(second["available"])
        self.assertEqual(admin.backup_head(location / "backup"), self.head())
        unplugged = self.root / "unplugged"
        (self.media / "Disk").rename(unplugged)
        answer = self.call()[1]["backups"]
        self.assertEqual((answer["second"]["available"], answer["second"]["synced_at"]), (False, second["synced_at"]))
        strategies.publish_candidate(self.profile(), source("later"), "later", "Fixture", "while the disk is out")
        second_backup.keep(service.LEDGER)
        self.assertFalse((self.media / "Disk").exists(), "nothing is made where the disk was")
        (unplugged).rename(self.media / "Disk")
        second_backup.keep(service.LEDGER)
        self.assertEqual(admin.backup_head(location / "backup"), self.head(), "plugged in again, it catches up")

    def test_a_failing_location_says_why_and_a_removed_backup_is_made_again(self):
        location = self.media / "Disk" / "trade"
        self.call("POST", running_page.BACKUP, {"path": str(location)})
        second = self.backed_up()
        shutil.rmtree(location / "backup")
        location.chmod(0o555)
        self.addCleanup(location.chmod, 0o755)
        second_backup.keep(service.LEDGER)
        failing = self.call()[1]["backups"]["second"]
        self.assertTrue(failing["error"], "a sync that fails is not shown as fine")
        self.assertEqual(failing["synced_at"], second["synced_at"])
        location.chmod(0o755)
        second_backup.keep(service.LEDGER)
        self.assertIsNone(self.call()[1]["backups"]["second"]["error"])
        self.assertEqual(admin.backup_head(location / "backup"), self.head(), "a removed backup is made again")

    def test_a_published_ledger_shows_no_backups_and_takes_no_location(self):
        self.call("POST", running_page.KEY)
        self.connect(self.remote)
        self.connected()
        self.assertIsNone(self.call()[1]["backups"])
        status, answer = self.call("POST", running_page.BACKUP, {"path": str(self.media / "Disk" / "trade")})
        self.assertEqual((status, answer["code"]), (400, "REMOTE_MISMATCH"))


@unittest.skipUnless(BINARY, SKIP)
class CutoverConfirmationTests(RunningLedger):
    """The move to a later line is only written down on the page, for the setup container, and only for a later line."""

    def test_a_later_line_s_version_is_written_down_and_can_be_taken_back(self):
        later = "0.99.0" if publish.LINE.startswith("v0.") else f"{int(publish.LINE[1:]) + 1}.0.0"
        status, answer = self.call("POST", running_page.CUTOVER, {"version": later})
        self.assertEqual(status, 200)
        self.assertEqual((answer["cutover"]["version"], answer["cutover"]["from_line"]), (later, publish.LINE))
        written = json.loads((self.service_root / running_page.CONFIRMED).read_text(encoding="utf-8"))
        self.assertEqual(written["line"], answer["cutover"]["line"])
        self.assertEqual(self.call()[1]["cutover"], answer["cutover"])
        status, answer = self.call("POST", running_page.CUTOVER, {"withdraw": True})
        self.assertEqual((status, answer["cutover"]), (200, None))
        self.assertFalse((self.service_root / running_page.CONFIRMED).exists())

    def test_this_line_an_earlier_one_or_no_version_is_refused(self):
        version = product_version()
        for body, code in (({"version": version}, "CUTOVER_NOT_LATER"), ({"version": "0.0.1"}, "CUTOVER_NOT_LATER"),
                           ({"version": "next"}, "USAGE_ERROR")):
            with self.subTest(body):
                status, answer = self.call("POST", running_page.CUTOVER, body)
                self.assertEqual((status, answer["code"]), (400, code))
        self.assertEqual(self.call("POST", running_page.CUTOVER, {})[0], 400)
        self.assertFalse((self.service_root / running_page.CONFIRMED).exists())


if __name__ == "__main__":
    unittest.main()
