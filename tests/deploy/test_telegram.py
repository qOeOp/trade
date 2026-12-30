"""The shared Telegram call and settings read, and the release tick's failure notices.

Every Telegram call is injected; no test reaches the network or Docker.
"""

import contextlib
from datetime import UTC, datetime
import http.client
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

from deploy import notices as notices_module, release, release_host, telegram
from deploy.refusals import ReleaseRefusal


TOKEN = "123456789:" + "A" * 35
NOW = 1_763_700_000 * 10**9  # the tick's clock, in ns
HOUR = 3600 * 10**9
HEALTHY = {path: {"status": 200, "ok": True} for path, _ in notices_module.WEB_HEALTH}


def router_changed() -> ReleaseRefusal:
    """A release refusal as deploy/release.py raises it."""
    return ReleaseRefusal("router changed before commit; preserve independent routing", "router identity changed")


class Telegram:
    """Records sends; `failures` makes the next sends fail."""

    def __init__(self, failures=()):
        self.failures, self.calls = list(failures), []

    def __call__(self, token, method, payload):
        self.calls.append((token, method, payload))
        if self.failures:
            raise self.failures.pop(0)
        return {"ok": True, "result": {}}

    def texts(self):
        return [payload["text"] for _, _, payload in self.calls]


class Call(unittest.TestCase):
    def test_a_failure_names_only_a_status_class_or_network(self):
        error = telegram.urllib.error.HTTPError("https://api.telegram.org/bot" + TOKEN, 401, "Unauthorized", {}, None)
        with patch.object(telegram.urllib.request, "urlopen", side_effect=error):
            with self.assertRaises(telegram.Failure) as caught:
                telegram.telegram(TOKEN, "sendMessage", {})
        self.assertEqual((caught.exception.code, caught.exception.status), ("http_4xx", 401))
        self.assertIsNone(caught.exception.__cause__)
        self.assertTrue(caught.exception.__suppress_context__)
        with patch.object(telegram.urllib.request, "urlopen", side_effect=telegram.urllib.error.URLError("x")):
            with self.assertRaises(telegram.Failure) as caught:
                telegram.telegram(TOKEN, "sendMessage", {})
        self.assertEqual(caught.exception.code, "network")
        self.assertNotIn(TOKEN, repr(caught.exception))
        with patch.object(telegram.urllib.request, "urlopen", side_effect=http.client.IncompleteRead(b"")):
            with self.assertRaises(telegram.Failure) as caught:
                telegram.telegram(TOKEN, "sendMessage", {})
        self.assertEqual(caught.exception.code, "network")

    def test_an_answer_is_returned_only_when_telegram_says_ok(self):
        def answer(value):
            return patch.object(telegram.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(value).encode()))
        with answer({"ok": True, "result": {"message_id": 1}}):
            self.assertEqual(telegram.telegram(TOKEN, "sendMessage", {}), {"ok": True, "result": {"message_id": 1}})
        for value in ({"ok": False, "description": "Bad Request"}, {"ok": "true"}, {}, [True]):
            with answer(value), self.assertRaises(telegram.Failure) as caught:
                telegram.telegram(TOKEN, "sendMessage", {})
            self.assertEqual((caught.exception.code, caught.exception.status), ("response", None), value)


class Settings(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / "telegram.json"

    def save(self, value, mode=0o600):
        self.path.unlink(missing_ok=True)
        self.path.write_text(json.dumps(value))
        self.path.chmod(mode)

    def test_a_shared_linked_or_malformed_file_is_refused_without_its_content(self):
        cases = [({"bot_token": TOKEN, "chat_id": 42}, 0o644), ({"bot_token": TOKEN}, 0o600),
                 ({"bot_token": TOKEN, "chat_id": "42"}, 0o600), ({"bot_token": "x", "chat_id": 42}, 0o600),
                 ([TOKEN], 0o600), (7, 0o600)]
        for value, mode in cases:
            self.save(value, mode)
            with self.assertRaises(ValueError) as caught:
                telegram.settings(self.directory)
            self.assertNotIn(TOKEN, str(caught.exception))
            self.assertIsNone(caught.exception.__cause__)
        self.save({"bot_token": TOKEN, "chat_id": 42})
        linked = self.directory / "linked"
        linked.mkdir()
        (linked / "telegram.json").symlink_to(self.path)
        with self.assertRaises(ValueError):
            telegram.settings(linked)


class Notices(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.state = base / "release"
        self.root = root = self.state / "live-root"  # the custody root every release host has (deploy/live_host.py)
        (root / "notify").mkdir(parents=True, mode=0o700)
        root.chmod(0o700)
        self.saved = root / "notify/telegram.json"
        self.saved.write_text(json.dumps({"bot_token": TOKEN, "chat_id": 42}))
        self.saved.chmod(0o600)
        self.call = Telegram()
        self.logged: list[str] = []

    def tick(self, error=None, runs=None, ledger=None, call=None, web=HEALTHY, services=None, waits=None,
             new_line=lambda: False):
        """One tick: its own outcome, then what the routed Web showed (None: the probe failed), and the compose
        services' containers by name (absent when not named; None: Docker could not be read)."""
        def probe(path, routed=False):
            if path in dict(notices_module.WEB_HEALTH):
                self.assertTrue(routed)
                if web.get(path) is None:
                    raise RuntimeError("probe failed")
                return web[path]
            self.assertFalse(routed)
            value = runs if path == "/api/paper/runs" else ledger
            if value is None:
                raise RuntimeError("probe failed")
            return {"runs": value} if path == "/api/paper/runs" else {"ledger": value}

        def condition(container):
            if services is None:
                raise RuntimeError("docker inspect failed")
            if isinstance(services.get(container), Exception):
                raise services[container]
            return services.get(container)

        notices = notices_module.Notices(self.state, call or self.call, self.logged.append, lambda: NOW)
        notices.released(None if error is None else release.failure_summary(error), getattr(error, "key", None))
        if waits is not None:
            notices.observe("wait", waits)
        notices.watch(probe, condition, new_line)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            notices.send()
        self.assertNotIn(TOKEN, stderr.getvalue() + "".join(self.logged))
        return stderr.getvalue()

    def test_a_release_failure_is_sent_once_while_it_lasts_and_again_after_it_cleared(self):
        failed = ReleaseRefusal("router has an independent change; preserve transaction and stop",
                                "router identity changed")
        self.tick(failed)
        self.tick(failed)
        self.assertEqual(self.call.texts(), ["Release tick failed on the host: router identity changed. Web and the "
                                             "Paper controller each stay on the route they last committed; see "
                                             "journalctl -u trade-release.service."])
        self.assertEqual(self.call.calls[0][:2], (TOKEN, "sendMessage"))
        self.assertEqual(self.call.calls[0][2]["chat_id"], 42)
        self.assertEqual((self.state / "notices.json").stat().st_mode & 0o777, 0o600)
        self.assertNotIn(TOKEN, (self.state / "notices.json").read_text())
        self.tick(None)
        self.tick(RuntimeError("private payload " + TOKEN))
        self.tick(failed)
        self.assertEqual(len(self.call.texts()), 3)
        self.assertIn("unclassified runtime failure", self.call.texts()[1])
        self.assertNotIn("private payload", "".join(self.call.texts()))
        self.tick(None)
        for reason in ("the disk is full", "Docker's reason is in the log"):  # one failure whose words change
            self.tick(ReleaseRefusal("payload", f"docker pull x failed on every try: {reason}", key="docker pull x"))
        self.assertEqual(len(self.call.texts()), 4)

    def test_a_paper_run_that_could_not_resume_is_named_by_its_code_and_a_failed_probe_resends_nothing(self):
        runs = [{"id": 7, "candidate": "rsi2@3", "state": "ended", "recovery": "PAPER_RECOVERY_UNAVAILABLE"},
                {"id": 8, "candidate": "<b>odd</b>", "state": "unsealed", "recovery": "free text, not a code"},
                {"id": 9, "candidate": "rsi2@4", "state": "running", "recovery": None},
                {"id": 10, "candidate": "rsi2@5", "state": "ended", "recovery": "PAPER_LIFECYCLE_BUSY"}]
        self.tick(runs=runs)
        self.assertEqual(self.call.texts(), [
            "Paper run 7 (rsi2@3) stopped and could not resume: PAPER_RECOVERY_UNAVAILABLE. It stays stopped with "
            "its account and originals; see the Paper page.",
            "Paper run 8 stopped and could not resume: other. It stays stopped with its account and originals; "
            "see the Paper page."])
        self.tick(runs=None)  # the Web did not answer: unknown, not cleared
        self.tick(runs=runs[:1])
        self.assertEqual(len(self.call.texts()), 2)
        self.tick(runs=[])
        self.tick(runs=runs[:1])
        self.assertEqual(len(self.call.texts()), 3)

    def test_a_paper_run_that_ended_by_itself_is_sent_once_and_a_stop_the_user_asked_for_is_not(self):
        """Two runs ended at the same second on PAPER_CACHE_UNAVAILABLE (2026-11-20) and nothing was sent. The runs
        are as the runs probe gives them (deploy/web_host.py PROBE)."""
        def run(paper_id, stop, ended=HOUR, reasons=None, state="sealed"):
            return {"id": paper_id, "candidate": "rsi2@3", "state": state, "containers": 0, "last": None,
                    "recovery": None, "unprotected": [], "stop_reason": stop,
                    "stopped_ns": None if ended is None else NOW - ended,
                    "reasons": [f"STOPPED:{stop}"] if reasons is None else reasons}
        runs = [run(7, "PAPER_CACHE_UNAVAILABLE", reasons=["REFUSED:PAPER_CACHE_UNAVAILABLE",
                                                            "STOPPED:PAPER_CACHE_UNAVAILABLE"]),
                run(8, None, reasons=["RUNNER_EXIT_NONZERO", "SUMMARY_MISSING", "<b>"]),
                run(9, "STOP_FILE", reasons=[]), run(10, "DURATION", reasons=[]),
                run(11, "SIGTERM", ended=25 * HOUR),  # ended before the day this notice looks back over
                run(12, None, reasons=["START_FAILED", "JOURNAL_MISSING"]),
                run(13, None, ended=None, reasons=["JOURNAL_MISSING"]), run(14, None, state="ended", reasons=None)]
        self.tick(runs=runs)
        self.tick(runs=runs)
        self.assertEqual(self.call.texts(), [
            "Paper run 7 (rsi2@3) ended by itself: PAPER_CACHE_UNAVAILABLE. It is sealed with its journal and runner "
            "log (REFUSED:PAPER_CACHE_UNAVAILABLE, STOPPED:PAPER_CACHE_UNAVAILABLE); see the Paper page.",
            "Paper run 8 (rsi2@3) ended by itself: no_summary. It is sealed with its journal and runner log "
            "(RUNNER_EXIT_NONZERO, SUMMARY_MISSING); see the Paper page."])
        self.tick(runs=[run(7, "PAPER_CACHE_UNAVAILABLE", ended=25 * HOUR), runs[1]])  # a day later: cleared
        self.tick(runs=runs[:2])
        self.assertEqual(len(self.call.texts()), 3)

    def test_a_running_paper_run_without_a_bar_for_half_an_hour_is_sent_once_while_it_lasts(self):
        """A runner that is up while its data stopped stayed silent outside the Paper page (#4288)."""
        def run(paper_id, last, state="running", start=None):
            return {"id": paper_id, "candidate": "rsi2@3", "state": state, "recovery": None, "unprotected": [],
                    "last": last, "start": start}
        stalled = run(7, NOW - 45 * 60 * 10**9)
        runs = [stalled, run(8, NOW - 29 * 60 * 10**9), run(9, None),  # fresh enough; no first bar or start known
                run(10, NOW - 2 * HOUR, state="stopping"),
                run(11, None, start=NOW - HOUR),  # its data never started
                run(12, None, start=NOW + HOUR)]  # still warming up
        self.tick(runs=runs)
        self.tick(runs=runs)
        self.assertEqual(self.call.texts(), [
            "Paper run 7 (rsi2@3) is running but has had no bar for 45 minutes. Its runner is up and its data "
            "stopped; see the Paper page and the runner log.",
            "Paper run 11 (rsi2@3) is running but its first bar has not come 60 minutes after its scheduled start. "
            "Its runner is up and its data never started; see the Paper page and the runner log."])
        self.tick(runs=[run(7, NOW - 60 * 10**9)])  # bars arrive again: cleared
        self.tick(runs=[stalled])
        self.assertEqual(len(self.call.texts()), 3, "again only after it cleared")

    def test_a_held_runs_unprotected_position_is_sent_once_while_it_lasts(self):
        """User 2026-11-17: a held position with no working stop stays held and is named at once."""
        runs = [{"id": 7, "candidate": "rsi2@3", "state": "running", "recovery": None, "unprotected": ["P-1", "<b>"]}]
        self.tick(runs=runs)
        self.tick(runs=runs)
        self.assertEqual(self.call.texts(), [
            "Paper run 7 (rsi2@3) is held after an interruption and its position P-1 has no working stop. It stays "
            "held until its other orders or a stop close it; see the Paper page.",
            "Paper run 7 (rsi2@3) is held after an interruption and its position other has no working stop. It "
            "stays held until its other orders or a stop close it; see the Paper page."])
        self.tick(runs=[{**runs[0], "unprotected": ["P-1", "<b>", "P-2"]}])
        self.assertEqual(len(self.call.texts()), 3, "a new unprotected position is its own notice")
        self.tick(runs=[{**runs[0], "unprotected": []}])
        self.tick(runs=[{**runs[0], "unprotected": ["P-1"]}])
        self.assertEqual(len(self.call.texts()), 4, "again only after it cleared")

    def test_the_ledger_is_named_once_its_publish_has_failed_for_half_an_hour_or_its_origin_diverged(self):
        self.tick(ledger={"unpublished": True, "behind_seconds": 600, "diverged": False})
        self.tick(ledger={"unpublished": True, "behind_seconds": None, "diverged": False})
        self.assertEqual(self.call.texts(), [])
        self.tick(ledger={"unpublished": True, "behind_seconds": 1860, "diverged": False})
        self.tick(ledger={"unpublished": True, "behind_seconds": 2400, "diverged": False})
        self.assertEqual(self.call.texts(), ["The research ledger has not been published for 31 minutes: its publish "
                                             "keeps failing (publish_failed)."])
        self.tick(ledger={"unpublished": True, "behind_seconds": None, "diverged": True})
        self.assertIn("origin history changed elsewhere", self.call.texts()[-1])
        self.tick(ledger=None)  # the ledger was not read: nothing clears
        self.tick(ledger={"unpublished": True, "behind_seconds": None, "diverged": True})
        self.assertEqual(len(self.call.texts()), 2)

    def test_a_diverged_origin_is_quiet_while_the_version_waits_for_its_new_data_generation(self):
        diverged = {"unpublished": False, "behind_seconds": None, "diverged": True}
        waiting = {"wait:generation:" + "b" * 40 + ":published": "Version b waits for its new data generation."}
        self.tick(ledger=diverged, waits=waiting)
        self.tick(ledger=diverged, waits={"wait:generation:" + "b" * 40 + ":sealed:7": "Paper run 7 is sealed."})
        sent = len(self.call.texts())
        self.assertFalse([text for text in self.call.texts() if "origin history" in text])
        asked = []
        # The release waits for Live before it asks about the generation: the admitted version's line says it.
        self.tick(ledger=diverged, waits={}, new_line=lambda: asked.append(1) or True)
        self.assertEqual(len(self.call.texts()), sent)
        self.tick(ledger={**diverged, "diverged": False}, waits={}, new_line=lambda: asked.append(2) or True)
        self.assertEqual(asked, [1], "asked only of a diverged ledger")

        def unreadable():
            raise RuntimeError("the release source cannot be read")

        self.tick(ledger=diverged, waits={}, new_line=unreadable)  # unknown: the alarm stands
        self.assertIn("origin history changed elsewhere", self.call.texts()[-1])

    def test_an_unsent_notice_is_retried_in_order_and_one_telegram_refuses_is_not(self):
        failed = router_changed()
        runs = [{"id": 7, "candidate": "rsi2@3", "recovery": "PAPER_FAILED"}]
        self.tick(failed, runs, call=Telegram([telegram.Failure("network")]))
        self.assertEqual([line.split(" ", 3)[2:] for line in self.logged], [
            ["release", "release:router identity changed not sent (network): retried next tick: \"Release tick failed "
                        "on the host: router identity changed. Web and the Paper controller each stay on the route "
                        "they last committed; see journalctl -u trade-release.service.\""],
            ["paper", "paper:7:PAPER_FAILED not sent (network): retried next tick: \"Paper run 7 (rsi2@3) stopped "
                      "and could not resume: PAPER_FAILED. It stays stopped with its account and originals; see the "
                      "Paper page.\""]])
        self.assertRegex(self.logged[0], r"\ANotice \d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00 ")
        self.tick(failed, runs)
        self.assertEqual(len(self.call.texts()), 2)
        self.assertEqual([" sent: " in line for line in self.logged[2:]], [True, True])
        refusing = Telegram([telegram.Failure("http_4xx", 400)])
        self.tick(failed, [], {"unpublished": True, "behind_seconds": 3600, "diverged": False}, call=refusing)
        self.tick(failed, [], {"unpublished": True, "behind_seconds": 3600, "diverged": False}, call=refusing)
        self.assertEqual(len(refusing.calls), 1)
        self.assertIn("ledger:behind refused by Telegram (http_4xx): ", self.logged[-1])
        self.assertEqual(len(self.logged), 5, "a fact marked sent is not logged again")

    def test_a_host_that_cannot_save_what_it_sends_says_so_once(self):
        """#5458: with the disk full, every tick sent the same notices again."""
        self.tick()
        full = patch.object(notices_module, "durable_json", side_effect=OSError(28, "No space left on device"))
        with full:
            self.tick(router_changed(), call=Telegram([telegram.Failure("network")]))  # not delivered: said next tick
            for _ in range(3):
                stderr = self.tick(router_changed())
            self.tick(router_changed(), [{"id": 7, "candidate": "rsi2@3", "recovery": "PAPER_FAILED"}])
        self.assertIn("Failure notices cannot be saved (OSError)", stderr)
        self.assertEqual(len(self.call.texts()), 1)
        self.assertIn("The host cannot save which failure notices it sent", self.call.texts()[0])
        self.assertIn("Release tick failed on the host: router identity changed", self.call.texts()[0])
        self.tick(router_changed())  # saved again: what was held is sent, once
        self.tick(router_changed())
        self.assertEqual(len(self.call.texts()), 2)
        self.assertEqual([path.name for path in self.state.glob("notices*")], ["notices.json"])
        with full:
            self.tick()
            self.tick(web={})
        self.assertEqual(len(self.call.texts()), 3, "a second full disk is said again")

    def test_low_disk_space_is_sent_once_until_there_is_room_again(self):
        free = {}
        def tick(gib):
            free["value"] = gib * 2**30
            notices = notices_module.Notices(self.state, self.call, self.logged.append)
            with patch.object(notices_module.shutil, "disk_usage", lambda path: Mock(free=free["value"])):
                notices.space(self.root, self.state)  # one disk: one notice
            notices.send()
        for gib in (40, 9, 11, 9, 14):
            tick(gib)
        self.assertEqual(self.call.texts(), [
            f"The host's disk that holds {self.root} has 9.0 GiB free. Once it is full, Live and Paper runs stop and "
            "the ledger refuses writes."])
        tick(16)
        tick(9)
        self.assertEqual(len(self.call.texts()), 2)
        with patch.object(notices_module.shutil, "disk_usage", side_effect=OSError("unmounted")):
            notices = notices_module.Notices(self.state, self.call, self.logged.append)
            notices.space(self.root, self.state)
            notices.send()  # unread: what was sent stays sent
        tick(9)
        self.assertEqual(len(self.call.texts()), 2)
        with patch.object(notices_module.shutil, "disk_usage", lambda path: Mock(free=2**30)):
            notices = notices_module.Notices(self.state, self.call, self.logged.append)
            notices.space(self.state / "unmounted", self.state)  # one unread path hides no other disk
            notices.send()
        self.assertIn(f"holds {self.state} has 1.0 GiB free", self.call.texts()[-1])

    def test_a_paper_backup_behind_for_half_an_hour_is_sent_once_and_never_for_the_time_the_service_was_down(self):
        def tick(behind, up=86400, output=None):
            started = datetime.fromtimestamp(NOW / 10**9 - up, UTC).strftime("%Y-%m-%dT%H:%M:%S.123456789Z")
            self.tick(services={"trade-ide-ledger-1": {
                "running": True, "health": "healthy", "oom": False, "restarts": 0, "started": started,
                "output": json.dumps({"paper_backup_behind_seconds": behind}) if output is None else output}})
        for behind, up in ((0, 86400), (None, 86400), (1700, 86400), (7200, 120)):
            tick(behind, up)
        self.assertEqual(self.call.texts(), [])
        tick(3600)
        tick(0, output="")  # a check that printed nothing: unknown, nothing clears
        tick(None)
        tick(3650, up=60)  # a restarted service, still behind
        tick(3700)
        self.assertEqual(self.call.texts(), [
            "The Paper database has not been backed up for 60 minutes: its sync keeps failing. That backup is the only "
            "copy of the Paper runs; see docker logs trade-ide-ledger-1."])

    def test_a_rate_limited_server_failed_or_token_refused_notice_is_retried_next_tick(self):
        # #5021: a revoked token or a blocked chat is settled by a new save on the Live page.
        for failure in (*(telegram.Failure("http_4xx", status) for status in (401, 403, 404, 429)),
                        telegram.Failure("http_5xx", 500)):
            (self.state / "notices.json").unlink(missing_ok=True)
            failed = RuntimeError(f"router changed before commit {failure.status}")
            limited = Telegram([failure])
            self.tick(failed, call=limited)
            self.assertIn(f" not sent ({failure.code}): retried next tick: ", self.logged[-1])
            self.tick(failed, call=limited)
            self.assertEqual(len(limited.calls), 2, failure.status)
            self.assertIn(" sent: ", self.logged[-1])

    def test_without_a_custody_root_or_a_saved_token_nothing_is_sent_or_marked_and_nothing_raises(self):
        failed = OSError("disk")
        self.saved.unlink()
        self.tick(failed)
        self.assertIn(" release release:filesystem or operating-system operation failed not sent: no Telegram chat saved: ",
                      self.logged[-1])
        self.saved.write_text(json.dumps({"bot_token": TOKEN, "chat_id": 42}))
        self.saved.chmod(0o644)
        self.assertIn("Failure notices not sent: ValueError", self.tick(failed))
        self.assertEqual(self.call.calls, [])
        self.saved.chmod(0o600)
        self.tick(failed)  # saved later: a failure still present is sent then
        self.assertEqual(len(self.call.texts()), 1)
        shutil.rmtree(self.root)  # a host whose first paired release has not run yet
        self.tick(router_changed())
        self.assertEqual(len(self.call.texts()), 1)


    def test_a_routed_web_that_does_not_answer_is_one_notice_and_each_unhealthy_part_its_own(self):
        paper = {**HEALTHY, "/api/paper/health": {"status": 502, "ok": True}}
        self.tick(web=paper)
        self.tick(web=paper)
        self.assertEqual(self.call.texts(), ["The Paper controller does not answer healthy through the routed Web "
                                             "(/api/paper/health); its part of the IDE is unavailable."])
        self.tick(web={**HEALTHY, "/api/live": {"status": 503}})
        self.assertIn("The Live control does not answer healthy", self.call.texts()[-1])
        self.tick(web={})  # nothing answers: the Web itself, not three parts
        self.assertEqual(len(self.call.texts()), 3)
        self.assertIn("The routed Web does not answer on the host", self.call.texts()[-1])
        self.tick(web={})
        self.tick()  # answering again clears it
        self.tick(web={})
        self.assertEqual(len(self.call.texts()), 4)

    def test_an_unhealthy_market_import_quotes_what_its_check_printed_and_nothing_else(self):
        ledger, market = "trade-ide-ledger-1", "trade-ide-market-import-1"
        sick = {"running": True, "health": "unhealthy", "oom": False, "restarts": 0}
        self.tick(services={market: {**sick, "output": "status is 27.4 h old, a round running since "
                                                         "2026-11-20T08:30:00+00:00\n"},
                            ledger: {**sick, "output": "the ledger check printed this"}})
        self.tick(services={market: {**sick, "output": "metrics/BTCUSDT lagging"}})  # same fact: not sent again
        self.assertEqual(self.call.texts(), [
            "The ledger service reports unhealthy: its check cannot read the research ledger.",
            "The market-import service reports unhealthy: an import is stopped or lagging, or its status is a day "
            "old (its check: status is 27.4 h old, a round running since 2026-11-20T08:30:00+00:00)."])
        for output in ("token=" + TOKEN + "\n" + "x" * 400, "<b>html</b>", None, ""):
            self.tick(services={})
            self.tick(services={market: {**sick, "output": output}})
            self.assertTrue(self.call.texts()[-1].endswith("or its status is a day old."), output)

    def test_services_a_cutover_s_archive_steps_stopped_are_not_named_until_it_started_them(self):
        market = "trade-ide-market-import-1"
        stopped = {market: {"running": False, "health": "unhealthy", "oom": False, "restarts": 0}}
        journal = self.state / "generation.json"
        for phase in ("archiving", "archived"):
            journal.write_text(json.dumps({"phase": phase}))
            self.tick(services=stopped)
        self.assertEqual(self.call.texts(), [])
        journal.write_text(json.dumps({"phase": "started"}))  # started, yet still down: named
        self.tick(services=stopped)
        self.assertEqual(self.call.texts(), ["The market-import container is not running, and the release does not start "
                                             "a stopped service: see docker logs trade-ide-market-import-1. Unless you "
                                             "stopped it on purpose, start it (docker start)."])

    def test_the_paper_controller_is_not_probed_while_a_cutover_s_archive_steps_stopped_the_ledger(self):
        """#5530: the v0.8.0 cutover stopped the ledger, and the same tick sent the Paper controller's health as an
        outage. The Live control does not read the ledger: its outage is still named, as is Paper's after the cutover."""
        paper = {**HEALTHY, "/api/paper/health": {"status": 503}}
        journal = self.state / "generation.json"
        for phase in ("archiving", "archived"):
            journal.write_text(json.dumps({"phase": phase}))
            self.tick(web=paper)
        self.assertEqual(self.call.texts(), [])
        self.tick(web={**paper, "/api/live": {"status": 503}})
        self.assertEqual(len(self.call.texts()), 1)
        self.assertIn("The Live control does not answer healthy", self.call.texts()[0])
        journal.write_text(json.dumps({"phase": "started"}))
        self.tick(web=paper)
        self.assertEqual(len(self.call.texts()), 2)
        self.assertIn("/api/paper/health", self.call.texts()[1])

    def test_an_unhealthy_out_of_memory_or_restarted_service_is_named_and_restarts_only_as_they_double(self):
        ledger, market = "trade-ide-ledger-1", "trade-ide-market-import-1"
        well = {"running": True, "health": "healthy", "oom": False, "restarts": 0}
        self.tick(services={ledger: well, market: {**well, "health": "starting"}})
        self.tick(services={ledger: {**well, "health": None}})  # market-import is not deployed here
        self.assertEqual(self.call.texts(), [])
        self.tick(services={ledger: {**well, "health": "unhealthy"}, market: {**well, "oom": True, "restarts": 1}})
        self.assertEqual(self.call.texts(), [
            "The ledger service reports unhealthy: its check cannot read the research ledger.",
            "The market-import container was killed out of memory at its last exit.",
            "The market-import container has restarted 1 times since it was created; the next notice comes at 2."])
        for restarts in (2, 3, 3, 4, 7):
            self.tick(services={ledger: {**well, "health": "unhealthy"}, market: {**well, "restarts": restarts}})
        self.assertEqual(len(self.call.texts()), 5)
        self.assertIn("restarted 4 times", self.call.texts()[-1])
        self.tick(services=None)  # Docker was not read: unknown, nothing clears
        self.tick(services={ledger: {**well, "health": "unhealthy"}, market: {**well, "restarts": 7}})
        self.assertEqual(len(self.call.texts()), 5)
        self.tick(services={ledger: well, market: well})  # recreated: cleared
        self.tick(services={ledger: {**well, "health": "unhealthy"}, market: well})
        self.assertEqual(len(self.call.texts()), 6)

    def test_every_compose_service_that_exists_and_does_not_run_is_named_once_until_it_runs_again(self):
        """Nothing told that oauth2 or edge, the sign-in and the public door, had stopped (#6789)."""
        well = {"running": True, "health": None, "oom": False, "restarts": 0}
        for service, container, _ in release_host.SERVICES:
            with self.subTest(service):
                self.tick(services={container: well})
                before = len(self.call.texts())
                self.tick(services={container: {**well, "running": False}})
                self.tick(services={container: {**well, "running": False}})
                self.assertEqual(len(self.call.texts()), before + 1)
                self.assertIn(f"The {service} container is not running", self.call.texts()[-1])
                self.tick(services={container: {**well, "restarts": 1}})
                self.assertIn(f"The {service} container has restarted 1 times", self.call.texts()[-1])
        self.assertEqual({"oauth2", "edge"} - {service for service, _, _ in release_host.SERVICES}, set())

    def test_a_container_docker_cannot_show_hides_no_other_service_and_clears_nothing(self):
        stopped = {"running": False, "health": None, "oom": False, "restarts": 0}
        self.tick(services={release_host.EDGE: stopped})
        gone = RuntimeError("recreated between docker ps and inspect")
        self.tick(services={release_host.EDGE: gone, release_host.LEDGER: stopped})
        self.assertEqual([text.split(" container")[0] for text in self.call.texts()], ["The edge", "The ledger"])
        self.tick(services={release_host.EDGE: stopped, release_host.LEDGER: stopped})
        self.assertEqual(len(self.call.texts()), 2)

    def test_an_unhealthy_service_without_words_of_its_own_hides_no_other_notice(self):
        sick = {"running": True, "health": "unhealthy", "oom": False, "restarts": 0}
        self.tick(services={release_host.EXEC: sick, release_host.EDGE: {**sick, "health": None, "running": False}})
        self.assertEqual(self.call.texts()[0], "The exec service reports unhealthy: its own health check fails.")
        self.assertIn("The edge container is not running", self.call.texts()[1])

    def test_drift_is_sent_once_while_it_lasts_and_an_unreadable_one_clears_nothing(self):
        def tick(read):
            notices = notices_module.Notices(self.state, self.call)
            notices.drifted(read)
            notices.send()

        def unreadable():
            raise RuntimeError("docker inspect failed")

        drifted = {"drift:docker-api:sha256:" + "a" * 64: "docker-api runs another image."}
        tick(lambda: drifted)
        tick(lambda: drifted)
        tick(unreadable)
        tick(lambda: drifted)
        self.assertEqual(self.call.texts(), ["docker-api runs another image."])
        tick(dict)
        tick(lambda: drifted)
        self.assertEqual(len(self.call.texts()), 2)


class UnitFailure(Notices):
    """#5457, the owner 2026-12-19: 「只用 OnFailure=吧」. trade-release-failed.service tells a failure of
    trade-release.service that its tick could not notice itself."""

    def ended(self, result, status):
        notices = notices_module.Notices(self.state, self.call, self.logged.append, lambda: NOW)
        notices.ended(result, status)
        notices.send()

    def test_a_failure_the_tick_did_not_notice_is_sent_once_until_a_tick_succeeds(self):
        self.ended("timeout", None)
        self.ended("exit-code", "1")
        self.assertEqual(self.call.texts(), [
            "The release tick on the host failed without sending its own notice (timeout). Releases and these "
            "notices wait for a tick that succeeds; see journalctl -u trade-release.service."])
        self.tick()
        self.ended("signal", "9")
        self.assertEqual(len(self.call.texts()), 2)
        self.assertIn("(signal, exit status 9)", self.call.texts()[1])

    def test_a_tick_that_failed_after_its_own_notices_is_not_told_again(self):
        self.ended("exit-code", str(release.NOTICED))
        self.assertEqual(self.call.texts(), [])
        self.ended("<b>x</b>", "x;y")
        self.assertIn("(unknown result)", self.call.texts()[0])

    def test_failed_needs_neither_docker_nor_the_env_file(self):
        made = []

        def notices(state):
            made.append(state)
            return notices_module.Notices(state, self.call, self.logged.append, lambda: NOW)

        environment = {"MONITOR_SERVICE_RESULT": "exit-code", "MONITOR_EXIT_STATUS": "1"}
        with patch.object(release.Config, "state", self.state), patch.object(release, "Notices", notices), \
                patch.object(release.Config, "installed", side_effect=AssertionError("reads the env file")), \
                patch.object(release, "WebHost", side_effect=AssertionError("needs Docker")), \
                patch.dict(release.os.environ, environment), patch.object(release.sys, "argv", ["release", "failed"]):
            release.main()
        self.assertEqual(made, [self.state])
        self.assertIn("(exit-code, exit status 1)", self.call.texts()[0])


class Tick(unittest.TestCase):
    def test_a_tick_that_raised_after_its_notices_exits_noticed(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(release.Config, "installed", return_value=release.Config(state=Path(directory))), \
                    patch.object(release, "WebHost"), patch.object(release, "tick", side_effect=router_changed()), \
                    patch.object(release.sys, "argv", ["release", "tick"]), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ended:
                    release.main()
        self.assertEqual(ended.exception.code, release.NOTICED)

    def test_a_failed_fetch_is_named_and_noticed_only_when_the_fetch_before_it_failed_too(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Mock(state=Path(directory))
            notices = Mock()
            source = release.GitSource(Path(directory))
            source.repo.mkdir()
            (source.repo / "FETCH_HEAD").write_text("c" * 40 + "\t\tbranch 'main' of https://github.com/x/y\n")

            def git(*args, raw=False):
                if args[0] == "fetch":
                    (source.repo / "FETCH_HEAD").write_text("")  # as git does when a fetch fails
                    raise release.SourceUnreachable("fetch")
                return ""

            source.git = git
            with patch.object(release, "Release") as made:
                made.return_value.tick.side_effect = lambda: source.refresh()
                with self.assertRaises(RuntimeError):
                    release.tick(host, notices)
                notices.released.assert_not_called()  # the previous fetch succeeded: nothing new is sent
                with self.assertRaises(RuntimeError):
                    release.tick(host, notices)
                notices.released.assert_called_once_with("GitHub source unreachable (public git fetch failed)", None)
                made.return_value.tick.side_effect = release.SourceUnreachable("show")
                with self.assertRaises(RuntimeError):
                    release.tick(host, notices)  # any other git failure is noticed at once
                notices.released.assert_called_with("GitHub source unreachable (public git show failed)", None)

    def test_a_failed_tick_is_noticed_and_still_raises_and_the_routed_web_is_read_either_way(self):
        host = Mock(state=Path("/never"))
        host.disk_route.return_value = "trade-release-web-" + "a" * 40
        host.probe.return_value = {"runs": [], "ledger": None}
        notices = Mock()
        error = router_changed()
        with patch.object(release, "Release") as made, patch.object(release, "GitSource") as source:
            made.return_value.tick.side_effect = error
            with self.assertRaises(RuntimeError):
                release.tick(host, notices)
            notices.released.assert_called_once_with("router identity changed", "router identity changed")
            made.return_value.tick.side_effect = None
            release.tick(host, notices)
            notices.released.assert_called_with(None)
        self.assertEqual(notices.send.call_count, 2)
        probe, condition, new_line = notices.watch.call_args.args
        probe("/api/about")
        host.probe.assert_called_with("trade-release-web-" + "a" * 40, "/api/about", False)
        probe("/api/paper/health", routed=True)
        host.probe.assert_called_with("trade-release-web-" + "a" * 40, "/api/paper/health", True)
        self.assertEqual(condition, host.condition)
        with patch.object(release, "new_line", return_value=True) as lined:
            self.assertTrue(new_line())
        lined.assert_called_once_with(source.return_value, "a" * 40)  # the tick's source, the routed Web's revision
        self.assertEqual(notices.drifted.call_count, 2)
        with patch.object(release, "drift", return_value={}) as drift:
            notices.drifted.call_args.args[0]()
        drift.assert_called_once_with(host, source.return_value, made.return_value.followed.present)
