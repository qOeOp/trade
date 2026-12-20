"""An execution-only Live control (docs/plans/remote-execution-ssh-20261220.zh.md §4, §6; case matrix §9 A*, P*):
it stages the workstation's material without a ledger or market, checks a first start's passphrase and Paper
reconciliation, and refuses its socket's key saves."""

from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from deploy.live_configuration import EXECUTION
from live import control, dossier, passphrase, runs, serve, state
from live import host as host_runtime
from tests.live.authority_fixture import inject_cli, install
from tests.live.test_web_control import RUNTIME_CONTRACT, UnixClient

SOURCE = "class Example: pass\n"
SHA = hashlib.sha256(SOURCE.encode()).hexdigest()
CODE = {"source_files_sha256": "1" * 64, "audit_source_sha256": "2" * 64, "dependency_lock_sha256": "3" * 64}
SECRET = "correct horse battery staple"


def material(image: str, **changes) -> dict:
    today = datetime.now(UTC).date().isoformat()
    value = {"research_at": "a" * 32, "candidate": {"strategy_id": "example", "revision": 1},
             "source": {"source_sha256": SHA, "entry_class": "Example"}, "source_text": SOURCE,
             "universe": {"universe_rule": "fixed", "membership": {"BTCUSDT": [[1, 2]]}},
             "market": {"market_day": today, "terms": {"BTCUSDT": {"tick_size": "0.1"}}}, "runtime": image,
             "leverage": "3", "evidence": [{"trial_id": 7, "starting_balance_usdt": "1000", "image_ref": image}],
             "history": {"state": "passed", "line": "line", "judged_on": "2026-12-01"}}
    return {**value, **changes}


def write_passphrase(directory: Path, given: str = SECRET) -> Path:
    salt = b"s" * 16
    path = directory / "passphrase.json"
    path.write_text(json.dumps({"format": 1, "kdf": "scrypt", **passphrase.SCRYPT, "salt": salt.hex(),
                                "hash": passphrase.digest(given, salt).hex()}))
    return path


class ExecutionOnlyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lx-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.root = self.directory / "live-root"
        self.authority = install(self, self.root, kind=EXECUTION)
        self.config, self.binding = self.authority.config, self.authority.binding
        self.assertTrue(self.config.execution_only)
        inject_cli(self, self.authority.state)
        stack = ExitStack()
        self.addCleanup(stack.close)
        # Nothing of the research ledger or the market directory is read.
        stack.enter_context(patch.object(runs.db, "read_as_of", side_effect=AssertionError("ledger read")))
        stack.enter_context(patch.object(dossier, "market_terms", side_effect=AssertionError("market read")))
        self.file = write_passphrase(self.directory)
        stack.enter_context(patch.object(passphrase, "FILE", self.file))
        identity = {"image_ref": self.config.runtime, "image_digest": "sha256:" + "b" * 64,
                    "platform": "linux/amd64", "runtime_contract": RUNTIME_CONTRACT}
        stack.enter_context(patch.object(runs.image, "resolve", return_value=identity))
        stack.enter_context(patch.object(runs.image, "inspect_runtime", return_value=CODE))
        stack.enter_context(patch.object(runs.image, "require_main_build"))
        self.code = stack.enter_context(patch.object(control.admission, "replay_code", return_value=CODE))
        stack.enter_context(patch.object(runs, "_network", return_value={"network": "fake-network"}))
        self.runner = stack.enter_context(patch.object(runs, "inspect_runner", return_value={
            "Id": "c" * 64, "State": {"Running": False, "Status": "exited", "ExitCode": 0}}))
        stack.enter_context(patch.object(host_runtime, "container_identity", return_value={"Id": "c" * 64}))
        stack.enter_context(patch.object(runs, "_recycle_others"))
        self.docker = stack.enter_context(patch.object(host_runtime, "checked", return_value="c" * 64))
        stack.enter_context(patch.object(runs.key, "require_limits"))
        # A key typed on the host: `live web-command`, never the socket (deploy/remote/live-key).
        _, saved = self.execute("credential_save", None, {
            "request_id": "save-host-one", "environment": "live", "api_key": "fake-key", "api_secret": "fake-secret"})
        self.ref = saved["data"]["credential_ref"]

    def execute(self, *args, **kwargs):
        return control.execute(self.config, *args, binding=self.binding, **kwargs)

    def prepare(self, run_id="exec", **changes):
        body = {"request_id": f"prepare-{run_id}-one", "run_id": run_id, "candidate": "example@1",
                "symbols": ["BTCUSDT"], "credential_ref": self.ref,
                "config": {"environment": "live", "duration_seconds": None, "leverage": "3", "drawdown_brake": "0.15"},
                "dossier": material(self.config.runtime)}
        return self.execute("prepare", None, {**body, **changes})

    def paper(self, **changes):
        return {"paper_id": 4, "state": "reconciled", "source_sha256": SHA, "symbols": ["BTCUSDT"],
                "replay_code": CODE, **changes}

    def start(self, run_id="exec", request_id="start-exec-one", given=SECRET, paper=None):
        return self.execute("start", run_id, {"request_id": request_id, "confirm_real_orders": SHA,
                                              "passphrase": given, "paper": self.paper() if paper is None else paper})

    def launched(self, run_id="exec"):
        return [row for row in runs.host_events(state.directory(self.root, run_id)) if row["event"] == "launch_requested"]

    def test_the_workstations_material_is_staged_whole_without_a_ledger_or_market(self):
        status, body = self.prepare()
        self.assertEqual(status, 200, body)
        inputs = state.directory(self.root, "exec") / "inputs"
        self.assertEqual((inputs / "dossier.json").read_bytes(), state.encode(material(self.config.runtime)))
        self.assertEqual((inputs / "strategy.py").read_text(), SOURCE)
        manifest = json.loads((inputs / "manifest.json").read_bytes())
        self.assertEqual((manifest["research_at"], manifest["source"]["source_sha256"], manifest["evidence"]),
                         ("a" * 32, SHA, material(self.config.runtime)["evidence"]))
        self.assertEqual(manifest["universe_sha256"], hashlib.sha256((inputs / "universe.json").read_bytes()).hexdigest())
        status, view = 200, control.run_view(self.config, "exec")
        self.assertEqual(view["review"]["source_sha256"], SHA)  # its own inputs, no ledger (review)

    def test_material_this_control_cannot_back_is_refused_and_stages_nothing(self):
        runtime = self.config.runtime
        old = (datetime.now(UTC) - timedelta(days=3)).date().isoformat()
        cases = {  # A1, A2, A3, A11, A12, and a request the material is not of (LIVE_CONFIG)
            "LIVE_IDENTITY_CHANGED": [{"source_text": SOURCE + "# changed\n"}, {"runtime": runtime[:-1] + "c"}],
            "LIVE_SOURCE_MISSING": [{"source_text": "class Other: pass\n", "source": {
                "source_sha256": hashlib.sha256(b"class Other: pass\n").hexdigest(), "entry_class": "Example"}},
                                    {"source_text": "\ud800"}],
            "LIVE_CANDIDATE_FALSIFIED": [{"history": {"state": "falsified", "line": "line", "judged_on": "d"}}],
            "LIVE_HISTORY_UNDECIDED": [{"history": {"state": "undecided", "line": None, "judged_on": None}}],
            "LIVE_UNIVERSE": [{"universe": {"membership": {"ETHUSDT": [[1, 2]]}}}],
            "LIVE_MARKET_TERMS": [{"market": {"market_day": day, "terms": {"BTCUSDT": {}}}}
                                  for day in (old, "2026-99-99", (datetime.now(UTC) + timedelta(days=1)).date().isoformat())],
            "LIVE_CONFIG": [{"leverage": "5"}, {"candidate": {"strategy_id": "example", "revision": 2}},
                            {"evidence": [{"trial_id": 7}]}, {"extra": True}],
        }
        for code, changes in cases.items():
            for change in changes:
                with self.subTest(code=code, change=change):
                    status, body = self.prepare(dossier=material(runtime, **change))
                    self.assertEqual((status, body["error"]["code"]), (400, code))
        status, body = self.prepare(dossier=None)
        self.assertEqual(body["error"]["code"], "LIVE_CONFIG")
        body = {"request_id": "prepare-none-one", "run_id": "none", "candidate": "example@1", "symbols": ["BTCUSDT"],
                "credential_ref": self.ref, "config": {"environment": "live", "duration_seconds": None,
                                                       "leverage": "3", "drawdown_brake": "0.15"}}
        self.assertEqual(self.execute("prepare", None, body)[1]["error"]["code"], "LIVE_CONFIG")  # A8
        self.assertEqual(state.listed(self.root), [])
        self.assertEqual(list((self.root / "staging").glob("*")), [])

    def test_evidence_on_other_replay_code_backs_nothing_as_on_a_full_control(self):
        other = self.config.runtime[:-1] + "e"
        self.code.side_effect = lambda ref, _describe: CODE if ref == self.config.runtime else {**CODE, "audit_source_sha256": "9" * 64}
        rows = [{"trial_id": 7, "starting_balance_usdt": "1000", "image_ref": self.config.runtime},
                {"trial_id": 8, "starting_balance_usdt": "1000", "image_ref": other}]
        self.assertEqual(self.prepare(dossier=material(self.config.runtime, evidence=rows))[0], 200)
        manifest = json.loads((state.directory(self.root, "exec") / "inputs" / "manifest.json").read_bytes())
        self.assertEqual(manifest["evidence"], rows[:1])

    def test_a_first_start_names_the_passphrase_and_the_reconciled_paper_run(self):
        self.prepare()
        status, body = self.execute("preflight", "exec", {"request_id": "preflight-exec-one"})  # no passphrase (P5)
        self.assertEqual(status, 202, body)
        for code, kwargs in (("LIVE_PASSPHRASE_WRONG", {"given": "wrong passphrase"}),
                             ("LIVE_PASSPHRASE_WRONG", {"given": None}),
                             ("LIVE_PAPER_UNRECONCILED", {"paper": {}}),  # A6
                             ("LIVE_PAPER_UNRECONCILED", {"paper": self.paper(source_sha256="d" * 64)}),
                             ("LIVE_PAPER_UNRECONCILED", {"paper": self.paper(symbols=["ETHUSDT"])}),
                             ("LIVE_PAPER_UNRECONCILED", {"paper": self.paper(replay_code={**CODE, "audit_source_sha256": "9" * 64})}),
                             ("LIVE_PAPER_UNRECONCILED", {"paper": self.paper(state="unreconciled")})):
            with self.subTest(code=code, **{name: str(value) for name, value in kwargs.items()}):
                status, body = self.start(request_id="start-refused-" + hashlib.sha256(repr(kwargs).encode()).hexdigest()[:8], **kwargs)
                self.assertEqual((status, body["error"]["code"]), (400, code))
        self.assertEqual([row["mode"] for row in self.launched()], ["preflight"])
        self.assertEqual(len(state.events(self.root / passphrase.FAILURES)), 1)  # one guess; None is no guess
        status, body = self.start()
        self.assertEqual(status, 202, body)
        [run] = [row for row in self.launched() if row["mode"] == "run"]
        self.assertEqual(run["paper"], self.paper())
        # Sent again, even with a wrong passphrase: no check, no second runner (P6).
        calls = self.docker.call_count
        self.assertEqual(self.start(given="wrong passphrase")[0], 202)
        self.assertEqual(self.docker.call_count, calls)
        # The passphrase is written nowhere (P7).
        written = [path for path in self.root.rglob("*") if path.is_file() and SECRET.encode() in path.read_bytes()]
        self.assertEqual(written, [])

    def test_a_restart_names_neither_passphrase_nor_paper(self):
        # A14: once a run has started, a later start of it (an interrupted run's) is not a first start.
        self.prepare()
        self.assertEqual(self.start()[0], 202)
        self.runner.return_value = {"Id": "c" * 64, "State": {"Running": True, "Status": "running"}}
        with patch.object(passphrase, "require_locked", side_effect=AssertionError("passphrase asked")):
            status, body = self.start(request_id="start-exec-two", given=None, paper={})
        self.assertEqual(status, 202, body)

    def test_an_unset_or_unreadable_passphrase_refuses_and_counts_nothing(self):
        self.prepare()
        self.file.unlink()
        self.assertEqual(self.start()[1]["error"]["code"], "LIVE_PASSPHRASE_UNSET")  # P1
        self.file.write_text('{"format": 1}')
        self.assertEqual(self.start(request_id="start-exec-two")[1]["error"]["code"], "LIVE_PASSPHRASE_UNAVAILABLE")
        write_passphrase(self.directory)
        with patch.object(passphrase, "digest", side_effect=ValueError("memory limit exceeded")):  # P11
            self.assertEqual(self.start(request_id="start-exec-three")[1]["error"]["code"],
                             "LIVE_PASSPHRASE_UNAVAILABLE")
        self.assertFalse((self.root / passphrase.FAILURES).exists())
        self.assertEqual(self.launched(), [])

    def test_concurrent_wrong_passphrases_are_counted_one_by_one_and_lock_starts(self):
        # P3, P4, P10: under the account lock each guess is counted; past ATTEMPTS even the right one is refused.
        self.prepare()
        codes = []

        def guess(index):
            codes.append(self.start(request_id=f"start-guess-{index:04d}", given=f"wrong {index}")[1]["error"]["code"])

        threads = [threading.Thread(target=guess, args=(index,)) for index in range(passphrase.ATTEMPTS + 3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(codes), ["LIVE_PASSPHRASE_LOCKED"] * 3 + ["LIVE_PASSPHRASE_WRONG"] * passphrase.ATTEMPTS)
        self.assertEqual(self.start()[1]["error"]["code"], "LIVE_PASSPHRASE_LOCKED")
        # Kept in the custody root: a control started again counts them (P4); they leave the window after it.
        last = max(row["observed_ns"] for row in state.events(self.root / passphrase.FAILURES))
        with state.serialized(self.root) as root, self.assertRaises(Exception) as paused:
            passphrase.require_locked(root, "exec", SECRET, now_ns=last + passphrase.WINDOW_NS - 1)
        self.assertEqual(paused.exception.code, "LIVE_PASSPHRASE_LOCKED")  # the whole pause after the last failure
        later = last + passphrase.WINDOW_NS
        with state.serialized(self.root) as root:
            passphrase.require_locked(root, "exec", SECRET, now_ns=later)
        self.assertEqual(self.launched(), [])

    def test_research_reads_are_refused_not_failed(self):
        # A13: the candidate, its history, evidence and Paper reads have nothing to read here.
        listener = serve.listener(self.config, self.authority.file, binding=self.binding)
        server = listener.__enter__()
        self.addCleanup(listener.__exit__, None, None, None)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)

        def call(method, path, body=None):
            connection = UnixClient(self.config.socket)
            self.addCleanup(connection.close)
            connection.request(method, path, body=None if body is None else state.encode(body),
                               headers={"Host": "live-control"})
            response = connection.getresponse()
            return response.status, json.loads(response.read())

        base = "/api/live/candidates/example/1"
        for path in (base, base + "/history", base + "/evidence/3/BTCUSDT", base + "/paper/BTCUSDT"):
            with self.subTest(path=path):
                status, body = call("GET", path)
                self.assertEqual((status, body["error"]["code"]), (400, "LIVE_EXECUTION_ONLY"))
        status, listing = call("GET", "/api/live")
        self.assertEqual((listing["data"]["execution_only"], listing["data"]["runtime"]), (True, self.config.runtime))
        # Keys are typed on the host (LIVE_KEY_ON_HOST): the socket saves and removes none.
        before = sorted(self.root.rglob("*"))
        status, body = call("POST", "/api/live/credentials", {
            "request_id": "save-socket-one", "environment": "live", "api_key": "k", "api_secret": "s"})
        self.assertEqual((status, body["error"]["code"]), (403, "LIVE_KEY_ON_HOST"))
        status, body = call("POST", f"/api/live/credentials/{self.ref}/remove",
                            {"request_id": "remove-socket-one", "environment": "live"})
        self.assertEqual((status, body["error"]["code"]), (403, "LIVE_KEY_ON_HOST"))
        self.assertEqual(sorted(self.root.rglob("*")), before)

    def test_a_notification_change_names_the_passphrase_and_a_test_does_not(self):
        # P9
        with patch.object(control.notify, "execute", return_value={"configured": True}) as settings:
            self.assertEqual(self.execute("notify_save", None, {"bot_token": "t"})[1]["error"]["code"], "LIVE_CONFIG")
            self.assertEqual(self.execute("notify_remove", None, {"passphrase": "wrong passphrase"})[1]["error"]["code"],
                             "LIVE_PASSPHRASE_WRONG")
            self.assertEqual(settings.call_count, 0)
            status, _ = self.execute("notify_remove", None, {"passphrase": SECRET})
            self.assertEqual(status, 200)
            self.assertEqual(settings.call_args.args[2], {})  # the passphrase is not passed on
            status, _ = self.execute("notify_test", None, {})
            self.assertEqual(status, 200)


class SameMaterialTests(unittest.TestCase):
    def test_a_full_control_stages_the_material_an_execution_only_one_stages(self):
        # A7: one builder (dossier.build); the same material gives the same inputs, read or received.
        temporary = tempfile.TemporaryDirectory(prefix="lm-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name).resolve()
        runtime = "ghcr.io/qoeop/trade-runtime@sha256:" + "b" * 64
        found = material(runtime)
        identity = {"image_ref": runtime, "image_digest": "sha256:" + "b" * 64, "platform": "linux/amd64",
                    "runtime_contract": RUNTIME_CONTRACT}
        origin = {"strategy_id": "example", "revision": 1, "entry_class": "Example", "source": SOURCE.encode(),
                  "source_sha256": SHA}
        staged = {}
        with ExitStack() as stack:
            stack.enter_context(patch.object(runs, "_credentials", return_value="binding"))
            stack.enter_context(patch.object(runs.image, "resolve", return_value=identity))
            stack.enter_context(patch.object(runs.image, "inspect_runtime", return_value={}))
            stack.enter_context(patch.object(runs.image, "require_main_build"))
            stack.enter_context(patch.object(dossier, "candidate", return_value=origin))
            stack.enter_context(patch.object(dossier.admission, "unfalsified", return_value=found["history"]))
            stack.enter_context(patch.object(dossier, "evidence", return_value=found["evidence"]))
            stack.enter_context(patch.object(dossier, "market_terms", return_value=found["market"]))
            settings = {"environment": "live", "drawdown_brake": "0.15", "duration_seconds": None, "memory": "2g",
                        "leverage": "3", "credential_ref": "c" * 32, "request_id": "prepare-same-one"}
            for name in ("full", "execution"):
                root = home / name / "live-root"
                root.mkdir(parents=True, mode=0o700)
                universe = state.encode(found["universe"])
                if name == "full":
                    path = runs.stage(root, "same", object(), "a" * 32, "example@1", ["BTCUSDT"], universe, root / "c",
                                      runtime, market_root=root, **settings)
                else:
                    checked = dossier.check(json.loads((staged["full"] / "dossier.json").read_bytes()), "example@1",
                                            ["BTCUSDT"], "3", runtime, datetime.now(UTC))
                    path = runs.staged(root, "same", state.encode(checked["universe"]), ["BTCUSDT"], root / "c",
                                       runtime, lambda *_: checked, **settings)
                staged[name] = path / "inputs"
        for file in ("dossier.json", "strategy.py", "universe.json"):
            self.assertEqual((staged["full"] / file).read_bytes(), (staged["execution"] / file).read_bytes(), file)
        self.assertEqual((staged["full"] / "dossier.json").read_bytes(), state.encode(found))
        manifests = [json.loads((staged[name] / "manifest.json").read_bytes()) for name in ("full", "execution")]
        for manifest in manifests:
            manifest["config"].pop("proxy_url")  # each custody root names its own egress
        self.assertEqual(*manifests)


if __name__ == "__main__":
    unittest.main()
