"""If this fails, a deployment's first start no longer finishes from the IDE's page: `ledger service run --setup`
must wait past what it lacks or fails on, keep a directory holding someone's key unwritten, leave nothing behind when
a bootstrap fails or is stopped, and take only one bootstrap at a time. Throwaway services and file remotes only."""

from __future__ import annotations

from collections.abc import Callable
import http.client
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import threading
import time
import unittest
from unittest.mock import Mock, patch

from deploy import generation
from ledger import db, first_run, publish, running_page, second_backup, server, service
from shared import paths, profiles, version
from shared.refusals import refuse
from tests.ledger.dolt import BINARY, SKIP, service_port
from tests.helpers import refused, scratch, tempdir


class RepositoryTests(unittest.TestCase):
    def test_a_name_or_either_address_names_one_remote(self):
        for text in ("o-1/r_2", " o-1/r_2 ", "o-1/r_2/", "https://doltremoteapi.dolthub.com/o-1/r_2",
                     "https://www.dolthub.com/repositories/o-1/r_2", "dolthub.com/repositories/o-1/r_2/data/main"):
            self.assertEqual(first_run.origin_of(text), "https://doltremoteapi.dolthub.com/o-1/r_2", text)
        self.assertTrue(publish.DOLTHUB.fullmatch(first_run.origin_of("o/r")))

    def test_the_ledger_on_main_names_this_version_s_line_by_its_tag(self):
        self.assertEqual(publish.LINE, generation.line(version.product_version()))
        self.assertEqual((publish.PUSHED, publish.BRANCHES, publish.TAG, db.line_tag()),
                         ("main:main", "refs/heads/main:refs/remotes/origin/main", f"line/{publish.LINE}",
                          f"line/{publish.LINE}"))
        self.assertLess(generation.order("v0.9"), generation.order("v0.10"))
        self.assertLess(generation.order("v0.10"), generation.order("v1"))
        self.assertLess(generation.order("v1"), generation.order("v2"))
        for name in ("v0", "v0.5.1", "0.5", "v01", "main", ""):
            with self.subTest(name=name), self.assertRaises(ValueError):
                generation.order(name)
        for number, line in (("0.5.2", "v0.5"), ("0.5.3", "v0.5"), ("0.6.0", "v0.6"), ("0.10.1", "v0.10"),
                             ("1.0.0", "v1"), ("1.4.2", "v1"), ("2.0.0", "v2")):
            self.assertEqual(generation.line(number), line, number)
        for number in ("0.5", "v0.5.2", "0.5.2-rc1", ""):
            with self.subTest(number=number), self.assertRaises(ValueError):
                generation.line(number)

    def test_anything_else_is_refused(self):
        for text in ("", "name", "o/r/more", "https://example.com/o/r", "file:///tmp/o/r", "o/r;drop",
                     "https://www.dolthub.com/users/o/r"):
            self.assertEqual(refused(first_run.origin_of, text).code, "REMOTE_INVALID", text)


class PageTests(unittest.TestCase):
    def test_a_key_that_cannot_be_made_refuses_only_a_dolthub_choice(self):
        page = first_run._Page(None)
        page.key_refusal = refuse("DOLTHUB_CREDENTIALS", "the key directory cannot be written")
        self.assertEqual(refused(page.ask, "owner/name").code, "DOLTHUB_CREDENTIALS")
        self.assertEqual(page.answer()["state"], "waiting", "nothing started")
        self.assertEqual(page.answer()["key_refusal"]["code"], "DOLTHUB_CREDENTIALS", "the key question says why")
        answer = page.ask(None, local=True)
        self.assertEqual((answer["state"], answer["local"], answer["repository"]), ("running", True, None))
        self.assertEqual(page.take(), first_run.LOCAL)
        page.failed(refuse("BOOTSTRAP_FAILED", "the local start failed"))
        self.assertEqual(page.ask(None)["state"], "running", "asking again retries the local start, which needs no key")

    def test_a_named_repository_reads_as_its_name_and_not_local(self):
        page = first_run._Page(None)
        page.public_key = "k"
        answer = page.ask("owner/name")
        self.assertEqual((answer["repository"], answer["local"]), ("owner/name", False))


@unittest.skipUnless(BINARY, SKIP)
class FirstStartTests(unittest.TestCase):
    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="fr-", dir=scratch())
        self.service_root, self.data, self.backups = self.root / "s", self.root / "data", self.root / "backups"
        self.credentials = self.root / "user" / ".dolt"
        self.credentials.mkdir(parents=True)
        self.empty = self.root / "empty-copy"
        self.empty.mkdir()
        for patcher in (patch.dict(os.environ, {"TRADE_LEDGER_HOME": str(self.root / "profiles")}),
                        patch.object(service, "LISTEN", "127.0.0.1"),
                        patch.object(paths, "is_temporary", return_value=False),  # an active service, in a throwaway root
                        patch.object(server, "binary", return_value=BINARY)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.port = service_port()
        self.address = f"127.0.0.1:{server.free_port()}"
        for signum in (signal.SIGTERM, signal.SIGINT):
            self.addCleanup(signal.signal, signum, signal.getsignal(signum))

    def call(self, method: str = "GET", body: dict | None = None, host: str | None = None,
             path: str = first_run.PATH) -> tuple[int, dict]:
        for _ in range(200):
            conn = http.client.HTTPConnection(self.address, timeout=30)
            try:
                conn.request(method, path, json.dumps(body) if body is not None else None,
                             {"Host": host or self.address})
                response = conn.getresponse()
                return response.status, json.loads(response.read())
            except ConnectionError:
                time.sleep(0.05)
            finally:
                conn.close()
        self.fail("the setup port did not open")

    def until(self, *states: str) -> dict:
        for _ in range(1200):
            _, answer = self.call()
            if answer["state"] in states:
                return answer
            time.sleep(0.05)
        self.fail(f"never {states}: {answer}")

    def first_start(self, origin: str | None, page: Callable[[], None], readers: Path | None = None):
        """The first start on this thread (signals need it), `page` acting on it from another; the server it
        returned, or None when `page` ended it with SIGTERM as `docker stop` would."""
        failures: list[BaseException] = []

        def act() -> None:
            try:
                page()
            except BaseException as exc:
                failures.append(exc)
                os.kill(os.getpid(), signal.SIGTERM)

        client = threading.Thread(target=act)
        client.start()
        process = None
        try:
            process = service._first_start(self.service_root, self.data, self.backups, self.credentials, origin,
                                          self.port, readers, self.address)
            self.addCleanup(server.stop, process)
        except SystemExit as exc:
            self.assertEqual(exc.code, 0)
        client.join(120)
        if failures:
            raise failures[0]
        return process

    def stop(self) -> None:
        os.kill(os.getpid(), signal.SIGTERM)

    def nothing_left(self) -> None:
        self.assertEqual(list(self.data.iterdir()) if self.data.exists() else [], [])
        self.assertEqual(list(profiles.home().glob("*.json")) if profiles.home().exists() else [], [])
        self.assertFalse((self.service_root / "service.json").exists())

    def test_local_in_the_configuration_starts_at_once_with_no_remote_and_makes_no_key(self):
        answers = {}

        def page() -> None:
            answers["done"] = self.until("done")

        process = self.first_start(first_run.LOCAL, page)
        self.assertIsNotNone(process)
        self.assertEqual((answers["done"]["repository"], answers["done"]["local"]), (None, True))
        self.assertEqual(list(self.credentials.iterdir()), [], "a ledger kept here makes no DoltHub key")
        profile = db.load_profile("research")
        self.assertEqual(profile.kind, "active")
        self.assertIsNone(publish.where(profile)["remote"])

    def test_the_page_can_keep_the_ledger_on_this_computer(self):
        answers = {}

        def page() -> None:
            answers["waiting"] = self.until("waiting")
            answers["bad"] = self.call("POST", {"local": "yes"})
            answers["asked"] = self.call("POST", {"local": True})
            answers["done"] = self.until("done")

        process = self.first_start(None, page)
        self.assertIsNotNone(process)
        self.assertFalse(answers["waiting"]["local"])
        self.assertEqual(answers["bad"][0], 400)
        self.assertEqual(answers["asked"][0], 202)
        self.assertTrue(answers["done"]["local"])
        self.assertIsNone(publish.where(db.load_profile("research"))["remote"])
        installed = self.service_root / "home" / ".dolt" / "creds"
        self.assertEqual(list(installed.glob("*.jwk")) if installed.exists() else [], [],
                         "the key the page made for DoltHub is not installed for a ledger kept here")

    def test_an_empty_copy_in_the_configuration_starts_at_once_and_the_page_learns_it_is_done(self):
        answers = {}

        def page() -> None:
            answers["done"] = self.until("done")
            answers["post"] = self.call("POST", {"repository": "someone/else"})

        readers = self.root / "readers"
        process = self.first_start(self.empty.as_uri(), page, readers)
        self.assertIsNone(process.poll())
        self.assertIsNone(answers["done"]["refusal"])
        self.assertEqual(answers["post"][1]["state"], "done", "nothing starts again once the ledger is up")
        self.assertEqual(answers["post"][1]["repository"], self.empty.as_uri())
        profile = db.load_profile("research")
        self.assertEqual(profile.kind, "active")
        self.assertFalse(publish.where_published(profile)["unpublished"], "the new ledger is on its copy")
        self.assertTrue((readers / "service.json").is_file())
        self.assertTrue((self.credentials / "config_global.json").is_file(), "the key it made stays for later starts")

    def test_the_page_waits_past_a_failure_keeps_nothing_and_a_new_answer_starts_again(self):
        answers = {}
        not_a_copy = self.root / "not-a-copy"
        not_a_copy.write_text("not a Dolt remote", encoding="utf-8")

        def page() -> None:
            answers["failed"] = self.until("waiting")
            self.nothing_left()
            answers["bad"] = self.call("POST", {"repository": "not a repository"})
            answers["still"] = self.call()
            not_a_copy.unlink()
            not_a_copy.symlink_to(self.empty, target_is_directory=True)
            answers["asked"] = self.call("POST", {"repository": not_a_copy.as_uri()})
            self.until("done")

        process = self.first_start(not_a_copy.as_uri(), page)
        self.assertIsNone(process.poll())
        self.assertEqual(answers["failed"]["refusal"]["code"], "BOOTSTRAP_FAILED")
        self.assertEqual(answers["failed"]["repository"], not_a_copy.as_uri(), "the answer stays to correct")
        self.assertEqual((answers["bad"][0], answers["bad"][1]["code"]), (400, "REMOTE_INVALID"))
        self.assertEqual(answers["still"][1]["state"], "waiting", "an invalid answer starts nothing")
        self.assertEqual(answers["asked"][0], 202)
        self.assertIsNone(answers["asked"][1]["refusal"], "a new try clears the old failure")

    def test_an_answer_on_the_page_replaces_the_configured_repository(self):
        answers = {}

        def page() -> None:
            self.until("waiting")
            with patch.object(first_run, "origin_of", return_value=self.empty.as_uri()) as parsed:
                answers["asked"] = self.call("POST", {"repository": "owner/name"})
                parsed.assert_called_once_with("owner/name")
            self.until("done")

        not_a_copy = self.root / "not-a-copy"
        not_a_copy.write_text("not a Dolt remote", encoding="utf-8")
        self.assertIsNone(self.first_start(not_a_copy.as_uri(), page).poll())
        self.assertEqual(answers["asked"][0], 202)
        self.assertEqual(publish.set_remote(db.load_profile("research"), self.empty.as_uri())["added"], False)

    def test_with_nothing_configured_it_asks_and_answers_only_the_ide(self):
        answers = {}

        def page() -> None:
            answers["first"] = self.call()
            answers["host"] = self.call(host="elsewhere:1")
            answers["path"] = self.call(path="/other")
            answers["no repository"] = self.call("POST", {})
            self.stop()

        self.assertIsNone(self.first_start(None, page))
        first = answers["first"][1]
        self.assertEqual((first["state"], first["repository"], first["refusal"]), ("waiting", None, None))
        self.assertEqual(answers["host"][0], 403)
        self.assertEqual(answers["path"][0], 404)
        self.assertEqual(answers["no repository"][1]["code"], "REMOTE_INVALID")
        listed = subprocess.run([BINARY, "creds", "ls", "-v"], capture_output=True, text=True, check=True, cwd=self.root,
                                env={**os.environ, "DOLT_ROOT_PATH": str(self.credentials.parent),
                                     "DOLT_DISABLE_EVENT_FLUSH": "true"}).stdout
        self.assertIn(first["public_key"], listed, "the page shows the key it made")
        self.assertNotIn(json.loads((self.credentials / "config_global.json").read_text())["user.creds"], json.dumps(first),
                         "the key's id is not shown")
        self.nothing_left()

    def test_a_key_dolthub_does_not_know_is_asked_for_quietly_then_named_once_someone_pressed(self):
        answers = {}
        origin = "https://doltremoteapi.dolthub.com/owner/name"

        def page() -> None:
            answers["configured"] = self.until("waiting")
            answers["pressed"] = self.call("POST", {"repository": "owner/name"})
            answers["named"] = self.until("waiting")
            self.stop()

        with patch.object(first_run, "check_key", side_effect=refuse("DOLTHUB_CREDENTIALS", "not known")):
            self.assertIsNone(self.first_start(origin, page))
        self.assertIsNone(answers["configured"]["refusal"])
        self.assertEqual(answers["configured"]["repository"], "owner/name")
        self.assertEqual(answers["named"]["refusal"]["code"], "DOLTHUB_CREDENTIALS")
        self.nothing_left()

    def test_a_directory_holding_someones_key_is_not_written(self):
        home = self.root / "login"
        home.mkdir()
        subprocess.run([BINARY, "creds", "new"], check=True, capture_output=True, cwd=home,
                       env={**os.environ, "DOLT_ROOT_PATH": str(home), "DOLT_DISABLE_EVENT_FLUSH": "true"})
        shutil.rmtree(self.credentials)
        shutil.copytree(home / ".dolt", self.credentials)
        before = {path: path.read_bytes() for path in self.credentials.rglob("*") if path.is_file()}
        answers = {}

        def page() -> None:
            answers["first"] = self.call()
            self.stop()

        self.assertIsNone(self.first_start(None, page))
        self.assertTrue(answers["first"][1]["public_key"])
        self.assertEqual({path: path.read_bytes() for path in self.credentials.rglob("*") if path.is_file()}, before)

    def test_what_a_retry_cannot_fix_is_only_reported(self):
        cases = {"BOOTSTRAP_REFUSED": lambda: (self.data.mkdir(), (self.data / "keep").write_text("someone's")),
                 "DOLTHUB_CREDENTIALS": lambda: (self.credentials / "unrelated").write_text("someone's")}
        for code, arrange in cases.items():
            with self.subTest(code):
                answers = {}
                arrange()
                written = sorted(path.name for path in self.credentials.iterdir())

                def page() -> None:
                    answers["first"] = self.call()
                    answers["asked"] = self.call("POST", {"repository": "owner/name"})
                    self.stop()

                self.assertIsNone(self.first_start(self.empty.as_uri(), page))
                self.assertEqual(answers["first"][1]["state"], "blocked")
                self.assertEqual(answers["first"][1]["refusal"]["code"], code)
                self.assertEqual(answers["asked"][1]["state"], "blocked", "a press changes nothing")
                self.assertEqual(sorted(path.name for path in self.credentials.iterdir()), written)
                shutil.rmtree(self.data, True)
                for path in self.credentials.iterdir():
                    path.unlink() if path.is_file() else shutil.rmtree(path)
                self.address = f"127.0.0.1:{server.free_port()}"

    def test_a_signal_during_the_bootstrap_leaves_nothing_it_made(self):
        def signalled(*_arguments):
            self.stop()
            time.sleep(30)  # the handler raises on this thread, here

        with patch.object(publish, "publish", side_effect=signalled):
            self.assertIsNone(self.first_start(self.empty.as_uri(), lambda: None))
        self.nothing_left()
        self.assertEqual(signal.getsignal(signal.SIGTERM), signal.SIG_IGN, "the cleanup cannot be interrupted")

    def test_a_later_start_opens_no_setup_port(self):
        self.first_start(self.empty.as_uri(), lambda: self.until("done"))
        config = server.service_config(self.service_root)
        self.assertIsNotNone(config)
        with patch.object(first_run, "serve", side_effect=AssertionError("a later start asked the page")), \
                patch.object(service, "start", return_value=(subprocess.Popen(["true"]), config)):
            self.assertEqual(service.run(self.service_root, self.data, self.backups, self.credentials, None, self.port,
                                         setup=self.address)[0]["action"], "run")


class SetupPortTests(unittest.TestCase):
    """The one port both pages answer on (first_run.handler), without a ledger: the first start's `ask` and the running
    ledger's four actions, each reached only with what it needs."""

    def setUp(self):
        self.first, self.running = Mock(), Mock()
        for page in (self.first, self.running):
            page.answer.return_value = {"state": "done"}
        self.first.ask.return_value = {"asked": True}
        self.address = f"127.0.0.1:{server.free_port()}"
        self.http = first_run.OPEN[self.address] = first_run.listening(
            self.address, "127.0.0.1", first_run._handler(self.first, self.address))
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.addCleanup(first_run.OPEN.pop, self.address, None)

    def call(self, method: str, path: str, body: str = "{}", host: str | None = None) -> tuple[int, dict]:
        conn = http.client.HTTPConnection(self.address, timeout=10)
        try:
            conn.request(method, path, body if method == "POST" else None, {"Host": host or self.address})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_a_length_that_is_not_plain_digits_answers_400_before_the_page_is_asked(self):
        oversized = b'{"repository": "' + b"a" * first_run.BODY + b'"}'  # -1 would read it all, past BODY
        for length, body in (("-1", oversized), ("abc", b"{}"), ("+2", b"{}"), ("9" * 5000, b"{}")):
            with self.subTest(length), socket.create_connection(self.http.server_address, timeout=5) as raw:
                raw.sendall(f"POST {first_run.PATH} HTTP/1.0\r\nHost: {self.address}\r\nContent-Length: {length}\r\n\r\n"
                            .encode() + body)
                raw.shutdown(socket.SHUT_WR)
                self.assertTrue(raw.makefile("rb").read().startswith(b"HTTP/1.0 400 "))
        self.first.ask.assert_not_called()

    def test_the_first_start_takes_a_repository_or_local_and_nothing_malformed(self):
        big = json.dumps({"repository": "a" * first_run.BODY})
        for method, path, body, host, status in (
                ("GET", first_run.PATH, "", "elsewhere:1", 403), ("POST", first_run.PATH, "{}", "elsewhere:1", 403),
                ("GET", running_page.KEY, "", None, 404), ("POST", running_page.KEY, "{}", None, 404),
                ("POST", first_run.PATH, big, None, 413), ("POST", first_run.PATH, "{", None, 400),
                ("POST", first_run.PATH, "[]", None, 400), ("POST", first_run.PATH, '{"repository": 1}', None, 400),
                ("POST", first_run.PATH, '{"local": "yes"}', None, 400)):
            with self.subTest(method=method, path=path, body=body[:20], host=host):
                self.assertEqual(self.call(method, path, body, host)[0], status)
        self.first.ask.assert_not_called()
        self.assertEqual(self.call("GET", first_run.PATH), (200, {"state": "done"}))
        self.assertEqual(self.call("POST", first_run.PATH, ""), (202, {"asked": True}))
        self.call("POST", first_run.PATH, '{"local": true}')
        self.call("POST", first_run.PATH, '{"repository": "o/r"}')
        self.assertEqual([call.args for call in self.first.ask.call_args_list], [(None, False), (None, True), ("o/r", False)])

    def test_the_running_ledger_takes_the_port_over_and_each_action_what_it_needs(self):
        page = self.running
        self.assertIs(running_page.serve(self.address, page, "127.0.0.1"), self.http, "the page polling it is not refused")
        self.assertNotIn(self.address, first_run.OPEN)
        taken = {running_page.KEY: (page.key, "{}", (), 200), running_page.BACKUP: (page.back_up, '{"path": "/d"}', ("/d",), 200),
                 running_page.CONNECT: (page.ask, '{"repository": "o/r"}', ("o/r",), 202),
                 running_page.CUTOVER: (page.confirm_cutover, '{"version": "1.0.0"}', ("1.0.0", False), 200)}
        for path, (action, body, arguments, status) in taken.items():
            with self.subTest(path):
                action.return_value = {"done": path}
                self.assertEqual(self.call("POST", path, body), (status, {"done": path}))
                action.assert_called_once_with(*arguments)
                action.side_effect = refuse("LEDGER_BUSY", "busy")
                self.assertEqual(self.call("POST", path, body), (409, {"code": "LEDGER_BUSY", "message": "busy"}))
                action.side_effect = refuse("REMOTE_MISMATCH", "another")
                self.assertEqual(self.call("POST", path, body)[0], 400)
        self.assertEqual(self.call("POST", first_run.PATH)[0], 404, "the first start's own action is gone")
        self.assertEqual(self.call("GET", running_page.KEY)[0], 404, "an action is no read")
        calls = page.ask.call_count, page.back_up.call_count, page.confirm_cutover.call_count
        for path, body in ((running_page.CONNECT, "{}"), (running_page.BACKUP, '{"path": 1}'), (running_page.CUTOVER, "{}"),
                           (running_page.CUTOVER, '{"withdraw": "yes"}'), (running_page.CUTOVER, '{"version": 1}')):
            with self.subTest(path=path, body=body):
                self.assertEqual(self.call("POST", path, body)[1]["code"], "BAD_REQUEST")
        self.assertEqual((page.ask.call_count, page.back_up.call_count, page.confirm_cutover.call_count), calls)
        page.confirm_cutover.side_effect, page.confirm_cutover.return_value = None, {}
        self.call("POST", running_page.CUTOVER, '{"withdraw": true}')
        self.assertEqual(page.confirm_cutover.call_args.args, (None, True))
        self.assertEqual(refused(running_page.serve, "no-port", page, "127.0.0.1").code, "USAGE_ERROR")


class RoundTests(unittest.TestCase):
    def test_a_failing_step_of_a_round_is_logged_and_never_raises(self):
        """The server outlives any failure: the next round tries again."""
        with patch.object(first_run, "log") as logged:
            for failure in (refuse("PUBLISH_FAILED", "no answer"), OSError("gone")):
                self.assertIsNone(first_run.attempt("publish retry", Mock(side_effect=failure)))
            self.assertEqual(first_run.attempt("publish retry", lambda: 3), 3)
            second_backup.keep("no-such-ledger")
        self.assertEqual([call.args[0].split(":")[0] for call in logged.call_args_list],
                         ["publish retry refused", "publish retry failed", "second backup refused"])

    def test_only_a_ledger_kept_here_has_a_second_location_to_sync(self):
        for kind, remote, synced in (("active", None, 1), ("active", "https://doltremoteapi.dolthub.com/o/r", 0), (None, None, 0)):
            with self.subTest(kind=kind, remote=remote), \
                    patch.object(second_backup.db, "load_profile", return_value=Mock(kind=kind, service_root="/s")), \
                    patch.object(second_backup.db, "connect"), patch.object(second_backup.db, "head_commit", return_value="h"), \
                    patch.object(publish, "state", return_value={"remote": remote}), \
                    patch.object(second_backup, "sync", return_value=None) as sync:
                second_backup.keep("research")
                self.assertEqual(sync.call_count, synced)


if __name__ == "__main__":
    unittest.main()
