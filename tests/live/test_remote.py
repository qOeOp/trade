"""If this fails, the workstation's daily comparison of a remote machine's Live run (live.remote) compares a copy that is not
the host's record, misses a day, fills this computer, reads a whole run again every hour, sends the key's fingerprint or another file of the host
over the execution interface, lets one machine that does not answer keep the others from their comparison, or never shows its result."""

from __future__ import annotations

import base64
from datetime import date
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest import mock

from live import compare, configuration, daily, remote, serve, state
from shared import clock
from tests.live.test_compare import Pack, restart
from tests.live.test_daily import TODAY, measures

NEXT = "2026-11-13"


class RemoteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.host, self.root, self.machines = base / "host", base / "root", base / "machines"
        for path in (self.host, self.root):
            path.mkdir(mode=0o700)
            (path / "account.lock").touch(mode=0o600)
        self.pack = Pack(self.host)
        restart(self.pack)
        self.run = self.host / "runs" / self.pack.run_id
        for name in ("manifest.json", "strategy.py"):
            self.assertTrue((self.run / "inputs" / name).is_file())
        (self.run / "inputs" / "universe.json").write_text('{"b": 1, "a": 2}')
        manifest = self.run / "inputs" / "manifest.json"
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "credential_binding": "f" * 64}))
        self.register("vultr")
        self.status = {"state": "running", "mode": "run"}
        self.asked: list[str] = []
        self.compared: list[dict] = []
        config = mock.Mock(spec=configuration.Configuration, root=self.host, admission_only=False)
        self.listed = {"execution_only": True, "runs": [{"run_id": self.pack.run_id}]}

        def send(machine, method, path, body, **_):
            self.asked.append(path)
            data = self.listed if path == "/api/live" else serve.read(config, path, mock.Mock())
            return 200, json.loads(json.dumps({"ok": True, "data": data}))
        self.enterContext(mock.patch.dict(os.environ))  # daily.working makes its directory the process's TMPDIR
        self.enterContext(mock.patch.object(tempfile, "tempdir", tempfile.gettempdir()))
        for target, name, value in (
                (remote, "SPARE", 0),  # the disk of a CI runner has less free
                (remote.exec_ssh, "send", send), (remote.admission, "market", lambda root: {}), (remote.daily, "clean", lambda prefix: None),
                (remote.runs, "observe", lambda root, run_id: dict(self.status)),
                (remote.runs, "identified", lambda root, run_id: (state.directory(root, run_id), {})),
                (remote.runs, "read_manifest", lambda root, run_id: None), (compare, "compare", self.compare)):
            self.enterContext(mock.patch.object(target, name, value))

    def register(self, name: str, key: str = "a machine's key") -> None:
        directory = self.machines / name
        directory.mkdir(parents=True)
        (directory / "host.json").write_text(json.dumps({"host": "10.0.0.1", "port": 22, "user": "trade-exec"}))
        (directory / "known_hosts").write_text(f"10.0.0.1 ssh-ed25519 {base64.b64encode(key.encode()).decode()}\n")
        (directory / "id_ed25519").write_text("-")

    def compare(self, root, run_id, market, at, output, timeout, number, since, until, held=None, stages=None):
        pack = compare.read_pack(state.directory(root, run_id))
        self.compared.append({"stages": stages, "held": held, "rows": len(list(pack["market"])), "orders": len(pack["orders"]),
                              "wallet": compare.wallet(compare.segment(pack, number)[0])[0], "manifest": pack["manifest"]})
        return {"segment": {"number": number, "of": 2}, "window": {"start": "s", "end": "e"}, "market_day": "2026-11-11",
                "summary": {"look_ahead_suspects": 0}, "replay": {"status": "passed"}, "measures": measures(), "unexplained": []}

    def look(self, today: str = TODAY, machine: str = "vultr") -> dict:
        self.asked.clear()
        found = remote.run(self.root, self.root, self.machines, machine, today)
        return {**found["compared"], **found["unread"]}

    def write(self, name: str, *rows: dict) -> None:
        with (self.run / name).open("a") as stream:
            stream.writelines(json.dumps(row) + "\n" for row in rows)

    def rename(self) -> None:
        """Another run under the same name, as after the machine's Live root was set up again."""
        manifest = self.run / "inputs" / "manifest.json"
        value = json.loads(manifest.read_text())
        value["config"]["leverage"] = "9"
        manifest.write_text(json.dumps(value))

    def copied(self) -> Path:
        [found] = (self.root / remote.COPIES).glob("*/runs/*")
        return found

    def test_the_hosts_record_is_compared_here_once_a_day_and_shown(self):
        self.assertEqual(self.look(), {"trial-1": "done"})
        here, there = (compare.read_pack(path) for path in (self.copied(), self.run))
        self.assertEqual((here["events"], list(here["market"]), here["orders"]), (there["events"], list(there["market"]), there["orders"]))
        for name in ("strategy.py", "universe.json"):  # their digests are in the manifest
            self.assertEqual((self.copied() / "inputs" / name).read_bytes(), (self.run / "inputs" / name).read_bytes())
        self.assertEqual([item["wallet"] for item in self.compared], ["57.5", "58"])
        self.assertTrue(all(item["stages"].startswith("trade-paper-live-day-") for item in self.compared))
        self.assertEqual([item["held"] for item in self.compared], [None, None])  # no container stays up on this computer
        self.assertNotIn("credential_binding", self.compared[0]["manifest"])
        found = remote.read_record(self.root, self.machines, "vultr", "trial-1")
        self.assertEqual((found["state"], found["day"]), ("done", "2026-11-11"))
        self.assertIsNone(remote.read_record(self.root, self.machines, "another", "trial-1"))
        self.assertEqual(self.look(), {})
        self.assertEqual(len(self.asked), 2)  # the list, and the run's: none of its files again
        self.assertEqual(len(self.compared), 2)

    def test_the_next_day_reads_only_what_was_written_since_and_no_cut_line(self):
        self.look()
        market = self.copied() / "out/evidence/market.jsonl"
        before = market.stat().st_size
        at = clock.day_ns(date.fromisoformat(NEXT)) - 3600 * 10**9
        self.write("out/events.jsonl", {"event": "minute_result", "minute_ns": at, "observed_ns": at, "result": "1"})
        with (self.run / "out/events.jsonl").open("a") as stream:
            stream.write('{"ev')
        self.write("out/evidence/market.jsonl", {"kind": "bar", "wall_ns": at, "ts_event": at, "instrument_id": "BTCUSDT-PERP.BINANCE"})
        self.assertEqual(self.look(NEXT), {"trial-1": "done"})
        [read] = [path for path in self.asked if path.endswith("market.jsonl")]
        self.assertEqual(int(read.split("/")[6]), max(0, before - remote.TAIL))
        self.assertEqual(market.read_bytes(), (self.run / "out/evidence/market.jsonl").read_bytes())
        self.assertTrue((self.copied() / "out/events.jsonl").read_bytes().endswith(b"}\n"))

    def test_an_ended_runs_copy_goes_once_its_last_day_is_compared_and_not_before(self):
        """A run that ends the day after the one being compared has one more."""
        self.write("out/events.jsonl", {"event": "stopped", "observed_ns": clock.day_ns(date.fromisoformat(TODAY)) + 4 * 3600 * 10**9})
        self.status["state"] = "clean_stopped"
        with mock.patch.object(compare, "ended_ns", lambda events: events[-1]["observed_ns"]):
            self.assertEqual(self.look(), {"trial-1": "done"})
            self.assertTrue((self.copied() / "out/events.jsonl").is_file())
            self.assertEqual(self.look(NEXT), {"trial-1": "done"})
        self.assertEqual(remote.read_record(self.root, self.machines, "vultr", "trial-1")["day"], TODAY)
        self.assertEqual({path.name for path in self.copied().iterdir()}, {"inputs", daily.RECORD})
        self.assertEqual(self.look(NEXT), {})
        self.assertFalse([path for path in self.asked if "/out/" in path])
        self.rename()  # another run of that name, which ended too
        self.assertEqual(self.look(NEXT), {"trial-1": "done"})
        self.assertEqual(self.compared[-1]["manifest"]["config"]["leverage"], "9")

    def test_an_ended_runs_last_day_that_failed_is_tried_again_the_next_day_for_a_week(self):
        self.status["state"] = "clean_stopped"
        now = time.time_ns()
        with mock.patch.object(compare, "ended_ns", lambda events: clock.day_ns(date.fromisoformat(TODAY)) - 1), \
                mock.patch.object(remote.time, "time_ns", lambda: now):
            for failure, state_then in ((OSError("no Docker"), {"trial-1": "failed"}), (KeyboardInterrupt(), None)):
                with self.subTest(repr(failure)), mock.patch.object(compare, "compare", side_effect=failure):
                    if state_then is None:
                        with self.assertRaises(KeyboardInterrupt):
                            self.look(NEXT)
                        self.assertEqual(self.look(NEXT), {"trial-1": "failed"})
                    else:
                        self.assertEqual(self.look(), state_then)
                    self.assertEqual(self.look(NEXT), {})  # not every hour
                    self.assertTrue((self.copied() / "out/events.jsonl").is_file())
                now += daily.DAY_NS
            self.assertEqual(self.look(NEXT), {"trial-1": "done"})
            self.assertFalse((self.copied() / "out").exists())

    def test_a_failed_last_days_copy_goes_after_a_week(self):
        self.status["state"] = "clean_stopped"
        with mock.patch.object(compare, "ended_ns", lambda events: clock.day_ns(date.fromisoformat(TODAY)) - 1):
            with mock.patch.object(compare, "compare", side_effect=OSError()):
                self.look()
            self.look("2026-12-30")
        self.assertFalse((self.copied() / "out").exists())

    def test_a_file_the_host_lost_the_end_of_and_wrote_on_is_read_from_its_start(self):
        self.look()
        file, copied = (path / "out/evidence/market.jsonl" for path in (self.run, self.copied()))
        rows = file.read_bytes().splitlines(True)
        at = clock.day_ns(date.fromisoformat(NEXT)) - 3600 * 10**9
        for name, lost, added in (("shorter", 2, 0), ("longer", 2, 6)):
            file.write_bytes(b"".join(rows[:-lost]))
            self.write("out/evidence/market.jsonl", *({"kind": "bar", "wall_ns": at + n, "ts_event": at + n, "instrument_id": "B"} for n in range(added)))
            (self.copied() / daily.RECORD).unlink(missing_ok=True)
            with self.subTest(name):
                self.assertEqual(self.look(NEXT), {"trial-1": "done"})
                self.assertEqual(copied.read_bytes(), file.read_bytes())
            rows = file.read_bytes().splitlines(True)

    def test_a_manifest_that_is_not_the_runs_deletes_nothing(self):
        self.look()
        part = remote.part
        for name, data in (("empty", b""), ("another's", b'{"run_id": "trial-2"}')):
            packed = base64.b64encode(remote.gzip.compress(data)).decode()

            def answer(root, run_id, file, offset, data=data, packed=packed):
                return part(root, run_id, file, offset) if file != remote.WHOLE[0] else {
                    "offset": offset, "size": 0 if offset else len(data), "data": packed if not offset else base64.b64encode(remote.gzip.compress(b"")).decode()}
            with self.subTest(name), mock.patch.object(remote, "part", answer):
                self.assertIn("LIVE_RECORD_UNAVAILABLE", self.look(NEXT)["trial-1"])
                self.assertTrue((self.copied() / daily.RECORD).is_file())

    def test_a_run_over_for_more_than_a_week_has_its_market_rows_never_read(self):
        self.status["state"] = "clean_stopped"
        self.assertEqual(self.look("2026-12-30"), {})
        self.assertFalse([path for path in self.asked if "market.jsonl" in path])
        self.assertFalse((self.copied() / "out").exists())
        self.assertEqual(self.look("2026-12-30"), {})
        self.assertFalse([path for path in self.asked if "/out/" in path])

    def test_copies_go_with_their_machine_and_their_run(self):
        self.look()
        self.listed = {"execution_only": True, "runs": [{"run_id": "another-run"}]}
        self.look()
        self.assertEqual(list((self.root / remote.COPIES).glob("*/runs/trial-1")), [])
        self.register("another", "another key")
        gone = remote.copies(self.root, remote.exec_ssh.Remote.load(self.machines, "vultr"))
        self.assertTrue(gone.is_dir())
        shutil.rmtree(self.machines / "vultr")
        self.look(machine="another")
        self.assertFalse(gone.exists())

    def test_nothing_is_deleted_on_a_doubt(self):
        """Registrations that cannot be read, a file of the Finder's, a machine whose Live root is not there."""
        self.look()
        kept = self.copied() / daily.RECORD
        for path in (self.root / remote.COPIES, kept.parents[1]):
            (path / ".DS_Store").touch()
        names = remote.exec_ssh.names
        with mock.patch.object(remote.exec_ssh, "names", lambda root: []):
            self.look()
        self.assertEqual(names(self.machines), ["vultr"])
        self.listed = {"execution_only": True, "runs": []}
        self.look()
        self.assertTrue(kept.is_file())

    def test_a_result_stays_shown_when_its_run_has_no_later_day(self):
        self.look()
        with mock.patch.dict(remote.UNREAD, {("vultr", None): ("stopped", time.time_ns())}, clear=True):
            self.assertEqual(remote.read_record(self.root, self.machines, "vultr", "trial-1")["state"], "done")
            self.assertIsNone(remote.read_record(self.root, self.machines, "vultr", "never-started"))
            at = clock.day_ns(date.fromisoformat(NEXT))
            with (self.copied() / "out/events.jsonl").open("a") as stream:
                stream.write(json.dumps({"event": "minute_result", "observed_ns": at}) + "\n")
            self.assertEqual(remote.read_record(self.root, self.machines, "vultr", "trial-1")["code"], "stopped")

    def test_another_run_under_the_same_name_is_compared_on_its_own_inputs(self):
        self.look()
        self.rename()
        self.look(NEXT)
        self.assertEqual(self.compared[-1]["manifest"]["config"]["leverage"], "9")

    def test_a_part_cut_short_is_no_record_and_is_read_again_at_the_next_look(self):
        part = remote.part
        with mock.patch.object(remote, "part", lambda *args: {**part(*args), "size": 1}):
            self.assertIn("did not arrive whole", self.look()["trial-1"])
        self.assertIsNone(remote.read_record(self.root, self.machines, "vultr", "trial-1"))
        self.assertEqual(self.look(), {"trial-1": "done"})

    def test_a_machine_that_compares_its_runs_itself_is_left_to_it(self):
        self.listed["execution_only"] = False
        self.assertEqual(self.look(), {})
        self.assertEqual(self.asked, ["/api/live"])

    def test_a_machine_cannot_fill_this_computer(self):
        part = remote.part
        for name, patch in (("a file that never ends", mock.patch.multiple(remote, LARGEST=5000, part=lambda *args: {**part(*args[:3], 0), "offset": args[3]})),
                            ("a file larger than the disk", mock.patch.object(remote, "SPARE", 1 << 60)),
                            ("a line that never ends", mock.patch.object(remote, "LARGEST", -1))):
            with self.subTest(name), patch:
                self.assertIn("LIVE_RECORD_UNAVAILABLE", self.look()["trial-1"])
        for rows in ({}, [{"run_id": ["x"]}], [{"run_id": "../x"}], ["x"]):
            self.listed = {"execution_only": True, "runs": rows}
            with self.subTest(rows), self.assertRaises(state.LiveRefusal):
                self.look()

    def test_a_comparison_larger_than_its_container_says_so_and_one_without_room_now_waits(self):
        group = self.root / "cgroup"
        group.mkdir()
        with mock.patch.object(remote, "CGROUP", group):
            (group / "memory.max").write_text(str(2 << 30))
            (group / "memory.stat").write_text(f"file 1\nanon {1500 << 20}\n")
            self.assertIn("LIVE_MEMORY", self.look()["trial-1"])
            (group / "memory.max").write_text(str(1 << 30))
            self.assertEqual(self.look(), {"trial-1": "failed"})
        self.assertEqual(self.compared, [])
        self.assertEqual(remote.read_record(self.root, self.machines, "vultr", "trial-1")["code"], "LIVE_COMPARE_MEMORY")

    def test_the_host_gives_a_comparisons_files_and_no_other(self):
        secret = self.host / "secret.json"
        secret.write_text('{"api_key": "k"}')
        (self.run / "out" / "linked-1.json").symlink_to(secret)
        for name in ("armed.json", "final-account-5.json"):
            (self.run / "out" / name).write_text("{}")
        names = remote.listing(self.host, "trial-1")["files"]
        self.assertTrue({"inputs/strategy.py", "out/events.jsonl", "out/evidence/market.jsonl", "out/connected-account-1.json",
                         "out/evidence/reports-9/order_events.jsonl.gz"} <= set(names))
        self.assertFalse({"out/linked-1.json", "out/armed.json", "out/final-account-5.json"} & set(names))
        for name in ("out/linked-1.json", "out/armed.json", "out/final-account-5.json", "lifecycle.jsonl", "out/../../../secret.json", "../trial-1/out/events.jsonl"):
            with self.subTest(name), self.assertRaises(state.LiveRefusal):
                remote.part(self.host, "trial-1", name, 0)

    def test_a_long_file_arrives_whole_in_parts_that_fit_an_answer(self):
        with mock.patch.multiple(remote, RAW=700, PACKED=250):
            self.assertEqual(self.look(), {"trial-1": "done"})
        self.assertGreater(len([path for path in self.asked if path.endswith("market.jsonl")]), 2)
        self.assertEqual((self.copied() / "out/evidence/market.jsonl").read_bytes(), (self.run / "out/evidence/market.jsonl").read_bytes())

    def test_it_looks_once_an_hour_from_half_past_midnight_and_never_without_a_machine(self):
        half = clock.day_ns(date.fromisoformat(TODAY)) + daily.WAKE_NS
        with mock.patch.object(daily, "local_child", return_value=mock.Mock(returncode=0, stdout='{"unread": {}}')) as child:
            self.assertIsNone(remote.tick(self.root, self.root, self.machines, half - 1, None))
            self.assertEqual(remote.tick(self.root, self.root, None, half, None), half)
            child.assert_not_called()
            self.assertEqual(remote.tick(self.root, self.root, self.machines, half, None), half)
            self.assertEqual(remote.tick(self.root, self.root, self.machines, half + 1, half), half)
            child.assert_called_once()
            self.assertEqual(child.call_args[0][0][:2], ["live", "compare-remote"])

    def test_why_a_run_was_not_read_is_shown_until_it_is_and_no_machine_waits_for_another(self):
        self.register("another", "another key")  # before vultr by name
        now = time.time_ns()
        now += daily.WAKE_NS if now % daily.DAY_NS < daily.WAKE_NS else 0
        answers = {"another": OSError("no process"), "vultr": mock.Mock(returncode=0, stdout='{"unread": {"trial-1": "LIVE_MEMORY: no room"}}')}

        def child(command):
            found = answers[command[command.index("--machine") + 1]]
            if isinstance(found, Exception):
                raise found
            return found

        def shown(machine):
            found = remote.read_record(self.root, self.machines, machine, "trial-1")
            return found and (found["state"], found["code"], found["failures"])
        with mock.patch.object(daily, "local_child", child), mock.patch.dict(remote.UNREAD, clear=True), \
                mock.patch.object(remote.time, "time_ns", lambda: now):
            remote.tick(self.root, self.root, self.machines, now, None)
            self.assertEqual((shown("another"), shown("vultr")), (None, ("failed", "LIVE_MEMORY", 1)))  # nothing says it traded
            remote.copies(self.root, remote.exec_ssh.Remote.load(self.machines, "another")).joinpath("runs/trial-1").mkdir(parents=True)
            self.assertEqual(shown("another"), ("failed", "stopped", 1))
            answers["another"] = mock.Mock(returncode=2, stdout="", stderr="EXEC_REMOTE_HOST_KEY: changed")
            answers["vultr"] = mock.Mock(returncode=0, stdout='{"unread": {}}')
            quiet, answers["vultr"] = answers["vultr"], mock.Mock(returncode=0, stdout='{"state": "busy", "unread": {}}')
            remote.tick(self.root, self.root, self.machines, now, None)  # a pass started by hand is at it
            self.assertEqual(shown("vultr"), ("failed", "LIVE_MEMORY", 1))
            answers["vultr"] = quiet
            now += daily.DAY_NS
            remote.tick(self.root, self.root, self.machines, now, None)
            self.assertEqual((shown("another"), shown("vultr")), (("failed", "EXEC_REMOTE_HOST_KEY", 2), None))


if __name__ == "__main__":
    unittest.main()
