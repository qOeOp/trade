"""An execution-only Live control (docs/plans/remote-execution-ssh-20261220.zh.md §4, §6; case matrix §9 A*, P*):
it stages the workstation's material without a ledger or market, checks a first start's passphrase and Paper
reconciliation, and refuses its socket's key saves."""

from datetime import UTC, datetime, timedelta
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from deploy.live_configuration import EXECUTION
from engine.membership import RETRY_SECONDS, Tries
from live import control, dossier, passphrase, runs, serve, state
from shared.errors import Refusal
from tests.live.authority_fixture import (ask, fake_host, fake_image, inject_cli, install, runner, serve_control,
                                          stage)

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
        # Nothing of the research ledger or the market directory is read.
        self.enterContext(patch.object(runs.db, "read_as_of", side_effect=AssertionError("ledger read")))
        self.enterContext(patch.object(dossier, "market_terms", side_effect=AssertionError("market read")))
        self.file = write_passphrase(self.directory)
        self.enterContext(patch.object(passphrase, "FILE", self.file))
        fake_image(self, self.config.runtime, CODE)
        self.code = self.enterContext(patch.object(control.admission, "replay_code", return_value=CODE))
        self.docker, self.runner = fake_host(self)
        self.runner.return_value = runner(0)
        self.enterContext(patch.object(runs.key, "require_limits"))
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
            "LIVE_IDENTITY_CHANGED": [{"source_text": SOURCE + "# changed\n"}],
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

    def test_material_read_for_this_image_under_its_index_is_staged_and_for_any_other_is_refused(self):
        """A2: a workstation names its version's platform index, the host the image it holds for its CPU."""
        host, index = self.config.runtime, self.config.runtime[:-1] + "c"
        identity = runs.image.resolve(host)
        shown = {host: {"RootFS": {"Layers": ["one"]}, "Config": {"Labels": {}}, "Created": "now"}}
        self.enterContext(patch.object(runs.image, "_image", side_effect=lambda reference: shown[reference]))
        self.enterContext(patch.object(runs.image, "resolve", side_effect=self.resolved(identity, shown)))

        def prepared(run_id, named):
            status, body = self.prepare(run_id, dossier=material(named, evidence=material(host)["evidence"]))
            return status, (body.get("error") or {}).get("code")

        shown[index] = dict(shown[host])
        self.assertEqual(prepared("index", index), (200, None))
        manifest = json.loads((state.directory(self.root, "index") / "inputs" / "manifest.json").read_bytes())
        self.assertEqual(manifest["runtime"]["image_ref"], host)  # the run is the host's own image's
        repository, digest = host.split("@")
        others = {"rebuilt": host[:-1] + "d", "relabelled": host[:-1] + "f", "tag": repository + ":exec-main",
                  "elsewhere": "ghcr.io/other/trade-runtime@" + digest}
        shown[others["rebuilt"]] = {**shown[host], "RootFS": {"Layers": ["two"]}}  # the same labels, another image
        shown[others["relabelled"]] = {**shown[host], "Config": {"Labels": {"revision": "other"}}}  # the same layers
        shown[others["tag"]] = shown[others["elsewhere"]] = shown[host]
        for name, named in others.items():
            with self.subTest(name):
                self.assertEqual(prepared(name, named), (400, "LIVE_IDENTITY_CHANGED"))
        self.assertEqual(prepared("unread", host[:-1] + "e"), (400, "LIVE_DOCKER_UNAVAILABLE"))  # another try may read it
        self.assertEqual(state.listed(self.root), ["index"])
        self.assertEqual(list((self.root / "staging").glob("*")), [])

    def test_evidence_on_an_image_that_is_not_this_repositorys_runtime_is_refused_before_any_image_is_read(self):
        """#6570: whoever may ask for a preparation chooses no image for the host to pull and run."""
        host = self.config.runtime
        repository, digest = host.split("@")
        self.enterContext(patch.object(runs.image, "resolve", side_effect=AssertionError("image read")))
        for named in ("docker.io/evil/x@" + digest, "ghcr.io/other/trade-runtime@" + digest, repository + "-x@" + digest,
                      repository + ":exec-main", repository + ":main@" + digest, repository, digest, host + "\n", host[:-1],
                      "--privileged", ""):
            rows = [*material(host)["evidence"], {"trial_id": 8, "starting_balance_usdt": "1000", "image_ref": named}]
            with self.subTest(named):
                status, body = self.prepare(dossier=material(host, evidence=rows))
                self.assertEqual((status, body["error"]["code"]), (400, "LIVE_CONFIG"))
        self.code.assert_not_called()
        self.assertEqual(state.listed(self.root), [])

    def test_evidence_under_a_versions_index_or_one_cpus_image_is_probed_and_kept(self):
        host = self.config.runtime
        rows = [{"trial_id": number, "starting_balance_usdt": "1000", "image_ref": ref}
                for number, ref in ((7, host), (8, host[:-1] + "c"))]
        self.assertEqual(self.prepare(dossier=material(host, evidence=rows))[0], 200)
        self.assertEqual({call.args[0] for call in self.code.call_args_list}, {row["image_ref"] for row in rows})
        manifest = json.loads((state.directory(self.root, "exec") / "inputs" / "manifest.json").read_bytes())
        self.assertEqual(manifest["evidence"], rows)

    @staticmethod
    def resolved(identity, shown):
        def resolve(reference, **_):
            if reference not in shown:
                raise Refusal("RUNTIME_UNAVAILABLE", "not pulled")
            return {**identity, "image_ref": reference}
        return resolve

    def test_evidence_on_other_replay_code_backs_nothing_as_on_a_full_control(self):
        other = self.config.runtime[:-1] + "e"
        self.code.side_effect = lambda ref, _describe: CODE if ref == self.config.runtime else {**CODE, "audit_source_sha256": "9" * 64}
        rows = [{"trial_id": 7, "starting_balance_usdt": "1000", "image_ref": self.config.runtime},
                {"trial_id": 8, "starting_balance_usdt": "1000", "image_ref": other}]
        self.assertEqual(self.prepare(dossier=material(self.config.runtime, evidence=rows))[0], 200)
        manifest = json.loads((state.directory(self.root, "exec") / "inputs" / "manifest.json").read_bytes())
        self.assertEqual(manifest["evidence"], rows[:1])

    def test_the_host_computes_a_running_runs_next_month_itself(self):
        """A15: with no market, off the account lock, and again RETRY_SECONDS later while it is not known."""
        self.prepare()
        observed = {"state": "running", "mode": "run"}
        months = state.directory(self.root, "exec") / "inputs" / "membership"

        def computed(symbols, month, _now):
            self.assertEqual((symbols, month), (["BTCUSDT"], "2027-01"))
            with state.lock(self.root / "account.lock", blocking=False) as held:
                self.assertTrue(held, "a STOP would wait for Binance")
            return answers.pop(0)
        answers, clock = [None, b"{}"], [10_000.0]
        with patch.object(serve.runs, "month_due_locked", side_effect=lambda root, run_id, _: None if months.exists() else ("2027-01", ["BTCUSDT"])), \
                patch.object(serve.universe, "month_file", side_effect=computed) as asked, \
                patch.object(serve.runs, "observe_locked", return_value=observed), \
                patch.object(serve, "_MONTHS", Tries()), \
                patch.object(serve.time, "monotonic", side_effect=lambda: clock[0]):
            for calls, after in ((1, 0), (1, RETRY_SECONDS - 1), (2, 1), (2, RETRY_SECONDS)):
                clock[0] += after
                serve.write_months(self.config, binding=self.binding)
                self.assertEqual(asked.call_count, calls)
        self.assertEqual((months / "2027-01.json").read_bytes(), b"{}")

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
        self.assertEqual([row["mode"] for row in self.launched()], ["preflight", "run"])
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
        self.runner.return_value = runner()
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
        serve_control(self, self.config, self.authority.file, serve.Background(), self.binding)
        base = "/api/live/candidates/example/1"
        for path in (base, base + "/history", base + "/evidence/3/BTCUSDT", base + "/paper/BTCUSDT"):
            with self.subTest(path=path):
                status, body = ask(self, self.config, "GET", path)
                self.assertEqual((status, body["error"]["code"]), (400, "LIVE_EXECUTION_ONLY"))
        status, listing = ask(self, self.config, "GET", "/api/live")
        self.assertEqual((listing["data"]["execution_only"], listing["data"]["runtime"]), (True, self.config.runtime))
        # Keys are typed on the host (LIVE_KEY_ON_HOST): the socket saves and removes none.
        before = sorted(self.root.rglob("*"))
        status, body = ask(self, self.config, "POST", "/api/live/credentials", {
            "request_id": "save-socket-one", "environment": "live", "api_key": "k", "api_secret": "s"})
        self.assertEqual((status, body["error"]["code"]), (403, "LIVE_KEY_ON_HOST"))
        status, body = ask(self, self.config, "POST", f"/api/live/credentials/{self.ref}/remove",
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
        origin = {"strategy_id": "example", "revision": 1, "entry_class": "Example", "source": SOURCE.encode(),
                  "source_sha256": SHA}
        staged, built = {}, []
        build = dossier.build
        self.enterContext(patch.object(dossier, "build", side_effect=lambda *a, **k: built.append(build(*a, **k))
                                         or built[-1]))
        self.enterContext(patch.object(runs, "_credentials", return_value="binding"))
        fake_image(self, runtime)
        self.enterContext(patch.object(dossier, "candidate", return_value=origin))
        self.enterContext(patch.object(dossier.admission, "unfalsified", return_value=found["history"]))
        self.enterContext(patch.object(dossier, "evidence", return_value=found["evidence"]))
        self.enterContext(patch.object(dossier, "market_terms", return_value=found["market"]))
        settings = {"environment": "live", "drawdown_brake": "0.15", "duration_seconds": None, "memory": "2g",
                    "leverage": "3", "credential_ref": "c" * 32, "request_id": "prepare-same-one"}
        for name in ("full", "execution"):
            root = home / name / "live-root"
            root.mkdir(parents=True, mode=0o700)
            universe = state.encode(found["universe"])
            if name == "full":
                path = stage(root, "same", object(), "a" * 32, "example@1", ["BTCUSDT"], universe, root / "c",
                             runtime, market_root=root, **settings)
            else:
                checked = dossier.check(built[0], "example@1", ["BTCUSDT"], "3", datetime.now(UTC))
                path = runs.stage(root, "same", state.encode(checked["universe"]), ["BTCUSDT"], root / "c",
                                  runtime, lambda _: checked, **settings)
            staged[name] = path / "inputs"
        self.assertEqual(built, [found])  # what the workstation sends an execution-only control
        for file in ("strategy.py", "universe.json"):
            self.assertEqual((staged["full"] / file).read_bytes(), (staged["execution"] / file).read_bytes(), file)
        manifests = [json.loads((staged[name] / "manifest.json").read_bytes()) for name in ("full", "execution")]
        for manifest in manifests:
            manifest["config"].pop("proxy_url")  # each custody root names its own egress
        self.assertEqual(*manifests)


if __name__ == "__main__":
    unittest.main()
