"""What a workstation update recreates, refuses and removes, with Docker faked."""
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timedelta, UTC
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.parse

from deploy import generation, update
from deploy.paper_host import CONTROLLER_PROBE, CONTROLLER_STOP, PaperHost, open_runs
from deploy.release_host import Config
from tests.deploy._fakes import version_image
from deploy.update import (ARCHIVES_KEPT, FIRST_START, LEDGER, PAPER, Cutover, Docker, main, paper_busy, plan, read_env, relation, removable,
                           clean, stale_replays)


NOW = datetime(2026, 11, 22, 12, tzinfo=UTC)
ADMITTED, OLD, AHEAD = "a" * 40, "b" * 40, "c" * 40


class Fake(Docker):
    """Answers by the first arguments; records every call."""

    def __init__(self, answers: dict[tuple, str]):
        super().__init__()
        self.answers = answers
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        for prefix, answer in self.answers.items():
            if args[:len(prefix)] == prefix:
                return answer
        return ""


def replay(name: str, finished: datetime, **labels) -> dict:
    return {"Name": f"/{name}", "Config": {"Labels": {"trade.runtime.contract": "replay-contract@v8", **labels}},
            "State": {"FinishedAt": finished.strftime("%Y-%m-%dT%H:%M:%S.123456789Z")}}


class PlanTests(unittest.TestCase):
    def test_only_a_changed_service_is_recreated_and_a_stopped_one_started(self):
        running = {"ledger": {"hash": "l", "state": "running"}, "paper": {"hash": "old", "state": "running"},
                   "ide": {"hash": "i", "state": "exited"}}
        env = Path("/data/deploy/.env")
        for item in running.values():
            item["env"] = str(env)
        self.assertEqual(plan({"ledger": "l", "paper": "p", "ide": "i", "docker-api": "d"}, running, env),
                         {"ledger": "keep", "paper": "recreate", "ide": "start", "docker-api": "recreate"})
        running["ledger"]["env"] = "/checkout/deploy/.env"
        self.assertEqual(plan({"ledger": "l"}, running, env), {"ledger": update.MOVED},
                         "a service another env file started is recreated though its hash is the same (#5914)")

    def test_a_build_the_version_does_not_contain_is_flagged(self):
        def ancestor(before, after):
            return before == OLD and after == ADMITTED

        self.assertEqual(relation(ADMITTED, ADMITTED, ancestor), "admitted")
        self.assertEqual(relation(OLD, ADMITTED, ancestor), "older")
        self.assertEqual(relation(AHEAD, ADMITTED, ancestor), "NOT IN THE ADMITTED VERSION")
        self.assertEqual(relation(None, ADMITTED, ancestor), "NOT IN THE ADMITTED VERSION")


class PaperTests(unittest.TestCase):
    def test_a_runner_or_a_comparison_is_busy(self):
        idle = Fake({("ps", "-q"): "paper1\n", ("top",): "UID PID CMD\n1 1 python -m cli.main paper serve\n"})
        self.assertEqual(paper_busy(idle), [])
        runs = Fake({("ps", "--filter"): "trade-paper-x-runner\n"})
        self.assertEqual(paper_busy(runs), ["Paper runner trade-paper-x-runner"])
        comparing = Fake({("ps", "-q"): "paper1\n", ("top",): "1 2 python -m cli.main paper compare 7\n"})
        self.assertEqual(paper_busy(comparing), ["a Paper comparison"])

    def test_a_deployment_the_setup_container_installed_is_never_moved_here(self):
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text(f'TRADE_DATA="{directory}"\n')
            (Path(directory) / "deploy" / "r").mkdir(parents=True)
            (Path(directory) / "deploy" / "r" / "release.json").write_text("{}")
            (Path(directory) / "deploy" / "current").symlink_to("r")
            docker = Fake({})
            with self.assertRaisesRegex(RuntimeError, "installed by the setup container"):
                main(["--env", str(env), "--arch", "arm64"], docker)
            self.assertEqual(docker.calls, [])

    def test_update_refuses_while_paper_runs_and_changes_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text(f'TRADE_DATA="{directory}"\nTRADE_IDE_IMAGE=old\n')
            docker = Fake({("ps", "--filter"): "trade-paper-x-runner\n"})
            source = Mock()
            source.git.return_value = "services: {}\n"
            # Not a new data generation (no ledger yet): the runner cannot keep running and refuses the update.
            with patch("deploy.update.services", return_value={}), \
                    patch("deploy.update.channel_source", return_value=(source, "deploy")), \
                    patch("deploy.update.records", return_value=iter(())), patch("deploy.update.hand_off", return_value=None), \
                    patch("deploy.update.resolve", return_value=(ADMITTED, {"TRADE_SERVICE_IMAGE": SERVICE,
                                                                             "TRADE_RUNTIME_IMAGE": RUNTIME})), \
                    redirect_stdout(io.StringIO()), self.assertRaisesRegex(
                        RuntimeError, "cannot keep running .* there is no ledger to compare.* stop them on the Paper page"):
                main(["--env", str(env), "--arch", "arm64"], docker)
            self.assertEqual(env.read_text(), f'TRADE_DATA="{directory}"\nTRADE_IDE_IMAGE=old\n')
            self.assertFalse((Path(directory) / "deploy").exists())
            self.assertFalse([call for call in docker.calls if call[0] in ("compose", "rm", "image", "volume")])

    def test_a_withheld_running_version_holds_rather_than_moving_back(self):
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text(f'TRADE_DATA="{directory}"\nTRADE_IDE_IMAGE=old\n')
            docker = Fake({})
            # A newer version's null record above the one withholding what runs: still a hold, not a move back.
            history = [{"revision": "f" * 40, "image": None}, {"revision": ADMITTED, "image": None},
                       {"revision": ADMITTED, "image": "i", "service": "s", "runtime": "r"},
                       {"revision": OLD, "image": "i", "service": "s", "runtime": "r"}]
            resolve = Mock(return_value=(OLD, {"TRADE_SERVICE_IMAGE": SERVICE}))
            with patch("deploy.update.services", return_value={"ide": {"revision": ADMITTED}}), \
                    patch("deploy.update.channel_source", return_value=(Mock(), "deploy-ready")), \
                    patch("deploy.update.records", side_effect=lambda *_: iter(history)), \
                    patch("deploy.update.resolve", resolve), redirect_stdout(io.StringIO()) as said:
                self.assertEqual(main(["--env", str(env), "--arch", "arm64"], docker), 0)
            self.assertIn(f"deploy-ready withholds {ADMITTED}", said.getvalue())
            resolve.assert_not_called()
            self.assertEqual(env.read_text(), f'TRADE_DATA="{directory}"\nTRADE_IDE_IMAGE=old\n')
            self.assertFalse([call for call in docker.calls if call[0] in ("compose", "rm", "image", "volume")])

    def test_another_versions_update_code_decides_its_move(self):
        """#4936: the checkout's deploy/*.py decide a move only when they are the admitted version's own."""
        code = Path(update.__file__).resolve().parent
        files = {path.name: path.read_text() for path in code.glob("*.py")}
        args = Mock(env=Path("deploy/.env"), channel="deploy", revision=ADMITTED, arch=None, check=True)
        for changed in (False, True):
            theirs = {**files, "update.py": files["update.py"] + "# newer\n"} if changed else files
            source = Mock()
            source.git.side_effect = lambda *argv, raw=False: (" ".join([*theirs, "compose.yaml"]) if argv[0] == "ls-tree"
                                                                 else theirs[argv[1].rsplit("/", 1)[1]])
            seen = {}

            def run(command, cwd, env, check):
                seen.update(command=command, env=env[update.HANDED],
                            code={path.name: path.read_text() for path in (Path(cwd) / "deploy").iterdir()})
                return Mock(returncode=4)

            with self.subTest(changed=changed), patch("deploy.update.subprocess.run", run), redirect_stdout(io.StringIO()):
                self.assertEqual(update.hand_off(source, "deploy-ready", args), 4 if changed else None)
                if changed:
                    self.assertEqual(seen["code"], theirs, "the version's own deploy/*.py, nothing else")
                    self.assertEqual(seen["env"], ADMITTED)
                    self.assertEqual(seen["command"][-5:], ["--channel", "deploy", "--revision", ADMITTED, "--check"])
                    self.assertEqual(seen["command"][seen["command"].index("--env") + 1], str(Path("deploy/.env").resolve()))
                else:
                    self.assertEqual(seen, {})

    def test_the_controller_lists_its_open_runs_and_stops_each_through_its_own_route(self):
        listing = {"runs": [{"paper_id": 7, "candidate": "c7", "state": "running"},
                            {"paper_id": 8, "candidate": "c8", "state": "ended"},
                            {"paper_id": 6, "candidate": "c6", "state": "sealed"}]}
        requests = []

        def urlopen(request, timeout):
            requests.append(request)
            if request.full_url.endswith("/8/stop"):
                raise urllib.error.HTTPError(request.full_url, 409, "", {}, io.BytesIO(b"{}"))
            return io.BytesIO(json.dumps(listing if request.data is None else {"state": "stopping"}).encode())

        def docker(*args):
            self.assertEqual(args[:4], ("exec", PAPER, "python", "-c"))
            output = io.StringIO()
            with patch("urllib.request.urlopen", urlopen), patch("sys.argv", ["-c", *args[5:]]), \
                    redirect_stdout(output):
                exec(args[4], {})
            return output.getvalue()

        self.assertEqual(open_runs(docker, PAPER), [{"id": 7, "candidate": "c7", "state": "running", "stop": 202},
                                                    {"id": 8, "candidate": "c8", "state": "ended", "stop": 409}])
        self.assertEqual([(request.get_method(), request.full_url) for request in requests[1:]],
                         [("POST", "http://127.0.0.1:8767/api/paper/runs/7/stop"),
                          ("POST", "http://127.0.0.1:8767/api/paper/runs/8/stop")])
        self.assertEqual({request.get_header("Host") for request in requests}, {"paper:8767"})
        listing = {}  # a listing of another shape names only its error class
        with self.assertRaisesRegex(RuntimeError, f"Paper controller {PAPER} did not list its runs \\(KeyError\\)"):
            open_runs(docker, PAPER)

    def test_env_values_are_read_as_compose_reads_them(self):
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            # #5019: an `export` prefix and an unquoted value's comment, as compose accepts them
            env.write_text("# TRADE_DATA=/no\nexport TRADE_DATA='/d' # data\nTRADE_MARKET_ARGS=\"--bars-from 2020-01\"\n"
                           "TRADE_UID=501 # me\nTRADE_DOMAIN=a#b\n")
            self.assertEqual(read_env(env), {"TRADE_DATA": "/d", "TRADE_MARKET_ARGS": "--bars-from 2020-01",
                                             "TRADE_UID": "501", "TRADE_DOMAIN": "a#b"})


class CleanTests(unittest.TestCase):
    def test_only_this_repositorys_unused_unpinned_images_go(self):
        def image(identity, tags=(), digests=()):
            return {"Id": identity, "RepoTags": list(tags), "RepoDigests": list(digests)}

        images = [
            image("used", digests=["ghcr.io/qoeop/trade-service@sha256:1"]),
            image("pr", tags=["ghcr.io/qoeop/trade-runtime:pr-3441"]),
            image("old", digests=["ghcr.io/qoeop/trade-ide@sha256:2"]),
            image("main", tags=["ghcr.io/qoeop/trade-runtime:main", "ghcr.io/qoeop/trade-runtime:pr-9"]),
            # The containerd store lists digest names among the tags.
            image("pinned", tags=["ghcr.io/qoeop/trade-runtime@sha256:3"]),
            image("other", tags=["redis:7"]),
            image("dangling"),
            image("dangling-used"),
        ]
        self.assertEqual([item["Id"] for item in removable(images, {"used", "pinned", "dangling-used"})],
                         ["pr", "old", "dangling"])

    def test_check_lists_and_an_update_removes_a_stale_replay_and_null_named_images(self):
        images = [{"Id": "sha256:dangling", "RepoTags": None, "RepoDigests": None},
                  {"Id": "sha256:pr", "RepoTags": ["ghcr.io/qoeop/trade-runtime:pr-7"], "RepoDigests": None},
                  {"Id": "sha256:other", "RepoTags": None, "RepoDigests": ["redis@sha256:1"]}]
        stale = {**replay("replay-temp-trial-4-native", NOW - timedelta(hours=2)), "Image": "sha256:runtime"}
        listed = ["container replay-temp-trial-4-native", "volume v1", "image sha256:dangling (sha256:dangling)",
                  "image sha256:pr (ghcr.io/qoeop/trade-runtime:pr-7)"]
        for remove in (False, True):
            docker = Fake({("image", "ls"): "sha256:dangling sha256:pr sha256:other",
                           ("image", "inspect"): json.dumps(images), ("ps", "-aq"): "stale",
                           ("container", "inspect"): json.dumps([stale]), ("rm",): "replay-temp-trial-4-native",
                           ("volume", "ls"): "v1", ("volume", "rm"): "v1", ("image", "rm"): "Deleted"})
            self.assertEqual(clean(docker, [], NOW, remove=remove), listed)
            # `update --check` (remove false) only lists; an update removes them.
            self.assertEqual([call for call in docker.calls if "rm" in call[:2]],
                             [("rm", "-v", "replay-temp-trial-4-native"), ("volume", "rm", "v1"),
                              ("image", "rm", "sha256:dangling"),
                              ("image", "rm", "ghcr.io/qoeop/trade-runtime:pr-7")] if remove else [])

    def test_a_replay_container_goes_only_once_its_replay_is_surely_over(self):
        containers = [replay("replay-temp-trial-4-native", NOW - timedelta(hours=2)),
                      replay("replay-temp-trial-5-native", NOW - timedelta(minutes=5)),
                      replay("trade-paper-1-runner", NOW - timedelta(days=2), **{"trade.paper.role": "runner"}),
                      replay("replay-compose", NOW - timedelta(days=2), **{"com.docker.compose.project": "x"})]
        docker = Fake({("ps",): "a b c d", ("container", "inspect"): json.dumps(containers)})
        self.assertEqual(stale_replays(docker, NOW), ["replay-temp-trial-4-native"])


SERVICE = "ghcr.io/qoeop/trade-service@sha256:" + "e" * 64
RUNTIME = "ghcr.io/qoeop/trade-runtime@sha256:" + "f" * 64
BASE = "https://doltremoteapi.dolthub.com/owner/research"
HEAD = "h" * 32
REFUSAL = '{"code": "SCHEMA_MISMATCH", "message": "research schema version 1, this code expects 2", "expected": "2"}'
PUBLISH = ("exec", LEDGER, "python", "-m", "cli.main", "ledger", "publish", "--ledger", "research")


class Workstation(Fake):
    """Docker on a workstation whose ledger is of line v0.5 on main of the research repository, the version (v0.6
    unless a test says otherwise) being admitted: the version's checks, where the ledger publishes, its publish, the
    archive (run on the temporary data with the version's own code) and compose."""

    def __init__(self, data: Path, volume: Path):
        super().__init__({})
        self.data, self.volume = data, volume
        self.unread: set[str] = set()
        self.published = True
        self.line = "v0.6"  # the version's line
        self.stored, self.tracked, self.ledger_line = BASE, ["main"], "v0.5"  # where and what the running ledger is
        self.volumes = {generation.VOLUME}
        self.started = False  # whether the version's ledger runs
        self.health = "healthy"  # the version's ledger container's health, "" without a check
        self.first_start = ""  # the state its first-start port answers, "" without one
        self.before = "healthy"  # the health of the ledger container an `up` finds
        self.started_up = False  # whether the whole-project `up -d` ran
        self.refusal = REFUSAL  # what the version's ledger check of an unread database prints
        self.open: dict[int, int] = {}  # the Paper controller's unsealed runs: how many more looks each stays open
        self.stops: list[int] = []  # the runs asked to stop
        self.controller = True  # whether the Paper controller runs
        self.runtime = RUNTIME  # the runtime image the Paper controller starts new runs on
        self.starting, self.states = 0, ["running"]  # its listing: runs starting, each run's state
        self.listing: dict | None = None  # another listing answer
        self.restart = False  # whether `up -d` restarts a run container
        self.drained: int | None = None  # the index of the call before the lifecycle lock was taken and released

    @contextmanager
    def barrier(self, command):
        self.barrier_command = command
        self.drained = len(self.calls)
        yield lambda: None

    def __call__(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        if args[:2] == ("exec", PAPER) and CONTROLLER_STOP in args:
            runs = [{"id": paper_id, "candidate": f"c{paper_id}", "state": "running"} for paper_id in self.open]
            self.stops += list(self.open)
            self.open = {paper_id: left - 1 for paper_id, left in self.open.items() if left > 1}
            return json.dumps({"status": 200, "runs": runs})
        if args[:2] == ("ps", "--filter"):
            return "".join(f"trade-paper-{paper_id}-runner\n" for paper_id in self.open)
        if args[:2] == ("container", "inspect"):
            return json.dumps([{"Name": f"/{name}", "Id": f"{name}-{self.restart and self.started_up}",
                                "RestartCount": 0, "State": {"Running": True, "StartedAt": "t", "OOMKilled": False}}
                               for name in args[2:]])
        if args[:2] == ("inspect", "--format") and args[2] == "{{.State.Running}}":
            return f"{str(self.controller).lower()}\n"
        if args[:2] == ("inspect", "--format") and args[2] == "{{json .Config.Cmd}}":
            return json.dumps(["python", "-m", "cli.main", "paper", "serve", f"--runtime={self.runtime}"])
        if args[:2] == ("exec", PAPER) and CONTROLLER_PROBE in args:
            return json.dumps(self.listing or {"status": 200, "runs": True, "starting": self.starting,
                                               "states": self.states})
        if args[0] == "compose" and "up" in args and "-d" in args:
            self.started_up = True
        if args[:2] == ("volume", "ls"):
            return "\n".join(sorted(self.volumes))
        if args[:2] == ("volume", "rm"):
            self.volumes.discard(args[2])
        if args[0] == "inspect":
            health = self.health if self.started else self.before
            return f"{health}\n" if any("State.Health" in arg for arg in args) else "1000:1000\n"
        if (printed := version_image(args, self.volume, self.line)) is not None:
            return printed
        if args[0] == "compose" and args[-1] == "ledger" and "up" in args:
            self.started = True
        return ""

    def result(self, *args: str):
        self.calls.append(args)
        if generation.WHERE in args:
            return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps(
                {"remote": self.stored, "tracked": self.tracked, "line": self.ledger_line, "head": HEAD}))
        if FIRST_START in args:
            return SimpleNamespace(returncode=0 if self.first_start else 1, stderr="", stdout=f"{self.first_start}\n")
        if args[0] == "exec":
            if self.published and not self.tracked:
                self.tracked = ["main"]
            return SimpleNamespace(returncode=0 if self.published else 1, stderr="PUBLISH_FAILED",
                                   stdout=json.dumps({"remote": self.stored}) if self.published else "")
        database = args[-1]
        refused = database in self.unread
        return SimpleNamespace(returncode=1 if refused else 0, stdout="", stderr=self.refusal if refused else "")


class DoltHub:
    """DoltHub's API on the research repository's main: its state, the line tag on its history, every request."""

    def __init__(self, state: str, line: str | None = "v0.5", schema: str = "2"):
        self.state, self.line, self.schema, self.requests = state, line, schema, []

    def __call__(self, request, timeout):
        self.requests.append(request)
        query = urllib.parse.unquote(request.full_url.split("?q=", 1)[1])
        if self.state == "data":
            rows = ([{"tag_name": f"line/{self.line}", "tag_hash": "t" * 32}] if self.line else []) \
                if "dolt_tags" in query else [{"n": "1"}] if "dolt_log" in query else [{"version": self.schema}]
            return io.BytesIO(json.dumps({"query_execution_status": "Success", "rows": rows}).encode())
        message = {"absent": "no such repository", "empty": generation.NO_BRANCH, "other": generation.NO_TABLE}.get(
            self.state, "query error: something else")
        raise urllib.error.HTTPError(request.full_url, 400, "", {}, io.BytesIO(json.dumps(
            {"query_execution_status": "Error", "query_execution_message": message}).encode()))


class CutoverTests(unittest.TestCase):
    """A version of a later line starts a new data generation on the workstation (deploy/update.py Cutover)."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.volume = fill(self.data)
        self.env = self.data / ".env"
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={BASE}\n")
        self.docker = Workstation(self.data, self.volume)
        self.hub = DoltHub("data")
        self.now = 0.0
        self.cutover = Cutover(self.docker, self.env, self.data, ADMITTED, SERVICE, opener=self.hub,
                               sleep=self.sleep, clock=lambda: self.now)
        self.running = {"ledger": {"state": "running"}}

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def stopped(self) -> bool:
        return any(call[0] != "exec" and call[-1:] == ("stop",) for call in self.docker.calls)

    def test_a_new_generation_seals_the_old_paper_runs_before_its_journal(self):
        self.docker.open = {7: 3, 8: 1}
        self.cutover.assess(self.running)
        output = io.StringIO()
        with redirect_stdout(output):
            journal = self.cutover.begin({}, check=False)
        self.assertEqual(journal["phase"], "archiving")
        self.assertEqual(self.docker.open, {}, "every run is sealed before the journal")
        self.assertEqual(sorted(set(self.docker.stops)), [7, 8])
        self.assertIn("Ending Paper run 7 (c7) of the old data generation", output.getvalue())
        self.assertFalse(self.stopped(), "no service stops before the journal")
        self.cutover.journal.unlink()
        self.docker.open, self.now = {9: 10**6}, 0.0
        with self.assertRaisesRegex(RuntimeError, "did not seal the old generation's runs .*nothing was archived"), \
                redirect_stdout(io.StringIO()):
            self.cutover.begin({}, check=False)
        self.assertFalse(self.cutover.journal.exists())
        self.assertTrue((self.data / "dolt/service.json").is_file())

    def test_a_later_line_is_a_new_generation_even_with_the_same_schema(self):
        self.assertEqual(self.cutover.assess(self.running), ({}, "cutover"))
        self.docker.unread = {"research"}
        self.assertEqual(self.cutover.assess(self.running), ({"research": "2"}, "cutover"))
        self.docker.unread, self.docker.line = set(), "v0.5"
        self.assertEqual(self.cutover.assess(self.running), ({}, "same"))
        self.docker.line = "v0.4"
        with self.assertRaisesRegex(RuntimeError, "does not go back a line"):
            self.cutover.assess(self.running)
        self.assertFalse(self.stopped())

    def test_a_schema_change_within_a_line_is_refused(self):
        self.docker.unread, self.docker.line = {"research"}, "v0.5"
        with self.assertRaisesRegex(RuntimeError, "within this ledger's line v0.5; a schema change needs a new line"):
            self.cutover.assess(self.running)
        self.assertFalse([call for call in self.docker.calls if call[0] == "exec"], "not even a publish")

    def test_the_schema_check_is_the_release_host_s_and_any_other_failure_names_its_database(self):
        self.docker.unread = {"research"}
        self.cutover.assess(self.running)
        checks = [call for call in self.docker.calls if "check" in call and call[0] == "run"]
        self.assertEqual([call[-1] for call in checks], ["research", "paper"])
        host = PaperHost(Config(state=Path("/nonexistent"), data=self.data))
        host.docker = Mock(side_effect=lambda *args, **_: "1000:1000" if args[0] == "inspect" else "")
        host.generations(SERVICE)
        self.assertEqual(checks, [call.args for call in host.docker.call_args_list if call.args[0] == "run"])
        self.docker.unread, self.docker.refusal = {"paper"}, '{"code": "LEDGER_UNREACHABLE", "message": "no answer"}'
        with self.assertRaisesRegex(RuntimeError, "the version's ledger check of paper failed: .*LEDGER_UNREACHABLE"):
            self.cutover.assess(self.running)

    def test_what_cannot_be_compared_is_refused(self):
        (self.data / "dolt/service.json").unlink()
        self.assertEqual(self.cutover.assess({}), ({}, "first"), "a first start has nothing to compare")
        (self.data / "dolt/service.json").write_text("{}")
        # The command it gives works as printed, from any directory: the current definition, else (before a first
        # update) the checkout's (#5540).
        current = self.data / "deploy/current/compose.yaml"
        for definition in (Path(__file__).resolve().parents[2] / "deploy/compose.yaml", current):
            with self.assertRaisesRegex(RuntimeError, "has data .* but no container") as refused:
                self.cutover.assess({"other": {"state": "running"}})
            self.assertIn(f"docker compose -p trade-ide --env-file {self.env.resolve()} -f {definition.resolve()} "
                          "up -d ledger", str(refused.exception))
            current.parent.mkdir(parents=True, exist_ok=True)
            current.write_text("services: {}\n")
        with self.assertRaisesRegex(RuntimeError, "not running"):
            self.cutover.assess({"ledger": {"state": "exited"}})

    def test_a_ledger_with_no_repository_is_one_kept_here_named_once(self):
        """A first start leaves no ledger without a remote but one kept on this computer (ledger/service.py LOCAL)."""
        self.env.write_text(f"TRADE_DATA={self.data}\n")
        self.docker.stored, self.docker.tracked, self.docker.line = None, [], "v0.5"
        self.assertEqual(self.cutover.assess(self.running, check=True), ({}, "same"))
        self.assertNotIn("TRADE_RESEARCH_ORIGIN", read_env(self.env), "--check changes nothing")
        self.assertEqual(self.cutover.assess(self.running), ({}, "same"))
        self.assertEqual(read_env(self.env)["TRADE_RESEARCH_ORIGIN"], generation.LOCAL)
        self.assertNotIn(PUBLISH, self.docker.calls, "nothing to publish to")
        self.docker.stored = BASE  # connected later, but .env still says local
        with self.assertRaisesRegex(RuntimeError, "publishes to .*but TRADE_RESEARCH_ORIGIN is local"):
            self.cutover.assess(self.running)

    def test_a_ledger_kept_here_starts_a_new_line_publishing_nothing_and_keeps_its_archives(self):
        older = self.data / generation.ARCHIVE / ("20260101T000000Z-" + "c" * 12)
        for part in ("dolt", generation.MARKET, generation.RETIRED):
            (older / part).mkdir(parents=True)
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={generation.LOCAL}\n")
        self.docker.stored, self.docker.tracked = None, []
        self.assertEqual(self.cutover.assess(self.running), ({}, "cutover"))
        output = io.StringIO()
        with redirect_stdout(output):
            journal = self.cutover.begin({}, check=False)
        self.assertIn("the old line's ledger stays in the archive", output.getvalue())
        self.assertEqual(self.hub.requests, [], "no repository is read")
        with patch("deploy.update.services", return_value=self.running), redirect_stdout(output):
            self.cutover.run(journal, ["compose", "-p", "trade-ide"])
        self.assertNotIn(PUBLISH, self.docker.calls, "nothing is published, before or after the other services stop")
        archive = self.data / generation.ARCHIVE / journal["archive"]
        self.assertTrue((archive / "dolt/service.json").is_file())
        self.assertTrue((older / "dolt").is_dir(), "an earlier line's ledger is kept: it has no other copy")
        self.assertFalse((older / generation.MARKET).exists() or (older / generation.RETIRED).exists(),
                         "its market data goes, as Binance gives it back")
        self.assertFalse(self.cutover.journal.exists())

    def test_archives_made_while_local_are_kept_after_a_repository_is_connected(self):
        """A local ledger's archives are the only copy of its earlier lines; connecting DoltHub later publishes only the
        ledger then in use (plan §4.5), so a later cutover with a repository keeps them too."""
        older = self.data / generation.ARCHIVE / ("20260101T000000Z-" + "c" * 12)
        (older / "dolt").mkdir(parents=True)
        (older / generation.MARKET).mkdir()
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={generation.LOCAL}\n")
        self.docker.stored, self.docker.tracked = None, []
        self.cutover.assess(self.running)
        with redirect_stdout(io.StringIO()):
            self.cutover.begin({}, check=False)
        self.assertTrue((self.data / "deploy" / ARCHIVES_KEPT).exists())
        self.cutover.journal.unlink()  # say it ended; the repository is connected, .env names it
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={BASE}\n")
        self.docker.stored, self.docker.tracked = BASE, ["main"]
        self.cutover.assess(self.running)
        with redirect_stdout(io.StringIO()):
            journal = self.cutover.begin({}, check=False)
        with patch("deploy.update.services", return_value=self.running), redirect_stdout(io.StringIO()):
            self.cutover.run(journal, ["compose", "-p", "trade-ide"])
        self.assertIn(PUBLISH, self.docker.calls, "with a repository it publishes as before")
        self.assertTrue((older / "dolt").is_dir(), "the archive made while local is kept")
        self.assertFalse((older / generation.MARKET).exists())

    def test_a_local_cutover_resumes_from_its_journal_and_an_env_file_changed_meanwhile_is_refused(self):
        older = self.data / generation.ARCHIVE / ("20260101T000000Z-" + "c" * 12)
        (older / "dolt").mkdir(parents=True)
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={generation.LOCAL}\n")
        self.docker.stored, self.docker.tracked = None, []
        self.cutover.assess(self.running)
        with redirect_stdout(io.StringIO()):
            journal = self.cutover.begin({}, check=False)
        self.assertEqual(journal["origin"], generation.LOCAL)
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={BASE}\n")  # edited mid-cutover
        with self.assertRaisesRegex(RuntimeError, "pending for TRADE_RESEARCH_ORIGIN=local, but .* now names"):
            self.cutover.pending()
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={generation.LOCAL}\n")
        resumed = self.cutover.pending()
        assert resumed is not None
        with patch("deploy.update.services", return_value=self.running), redirect_stdout(io.StringIO()):
            self.cutover.run(resumed, ["compose", "-p", "trade-ide"])
        self.assertNotIn(PUBLISH, self.docker.calls)
        self.assertTrue((older / "dolt").is_dir(), "kept on resume too")
        prunes = [call for call in self.docker.calls if "prune" in call]
        self.assertEqual([call[-1] for call in prunes], ["ledgers"])

    def test_an_unnamed_repository_is_the_one_the_ledger_publishes_to_named_once_checked(self):
        self.env.write_text(f"TRADE_DATA={self.data}\n")
        self.docker.line = "v0.5"
        self.assertEqual(self.cutover.assess(self.running, check=True), ({}, "same"))
        self.assertNotIn("TRADE_RESEARCH_ORIGIN", read_env(self.env), "--check changes nothing")
        self.assertEqual(self.cutover.wanted["origin"], BASE)
        self.assertEqual(self.cutover.assess(self.running), ({}, "same"))
        self.assertEqual(read_env(self.env)["TRADE_RESEARCH_ORIGIN"], BASE)
        self.env.write_text(f"TRADE_DATA={self.data}\n")
        self.docker.unread = {"research"}  # refused: nothing named
        with self.assertRaisesRegex(RuntimeError, "another schema generation"):
            self.cutover.assess(self.running)
        self.assertNotIn("TRADE_RESEARCH_ORIGIN", read_env(self.env))

    def test_a_ledger_publishing_elsewhere_tracking_other_branches_or_without_a_line_is_refused(self):
        for stored, tracked, line, text in ((f"{BASE}-other", ["main"], "v0.5", "publishes to .*-other, not to"),
                                            (f"{BASE}-g2", ["main"], "v0.5", "not to"),
                                            (BASE, ["main", "v0.4"], "v0.5", "not only main"),
                                            (BASE, ["v0.5"], None, "not only main"),
                                            (BASE, ["main"], None, "no line tag")):
            with self.subTest(stored=stored, tracked=tracked, line=line):
                self.docker.stored, self.docker.tracked, self.docker.ledger_line = stored, tracked, line
                with self.assertRaisesRegex(RuntimeError, text):
                    self.cutover.assess(self.running)
        self.assertFalse(self.stopped())

    def test_a_ledger_not_yet_published_publishes_first(self):
        self.docker.line, self.docker.tracked = "v0.5", []
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(self.cutover.assess(self.running, check=True)[1], "unpublished")
        self.assertNotIn(PUBLISH, self.docker.calls, "--check publishes nothing")
        self.docker.unread = {"research"}
        with redirect_stdout(output):  # #5018: no schema change is called one within the line before it is known
            self.assertEqual(self.cutover.assess(self.running, check=True), ({"research": "2"}, "unpublished"))
        self.docker.unread = set()
        self.assertIn("checked once the ledger has published", output.getvalue())
        self.assertEqual(self.cutover.assess(self.running), ({}, "same"))
        self.assertIn(PUBLISH, self.docker.calls)
        self.docker.tracked, self.docker.published = [], False
        with self.assertRaisesRegex(RuntimeError, "has not published to main"):
            self.cutover.assess(self.running)

    def test_a_new_generation_archives_the_ledger_and_starts_it_alone_first(self):
        older = self.data / generation.ARCHIVE / ("20260101T000000Z-" + "c" * 12)
        older.mkdir(parents=True)
        journal = self.cutover.begin(self.cutover.assess(self.running)[0], check=False)
        self.assertEqual(journal["phase"], "archiving")
        self.assertFalse(self.stopped(), "nothing changes before the journal")
        self.assertTrue(all(request.full_url.startswith(generation.API + "owner/research/main?q=")
                            for request in self.hub.requests), "main is asked about, read-only")
        self.assertEqual({request.get_method() for request in self.hub.requests}, {"GET"})
        self.docker.calls.clear()
        with patch("deploy.update.services", return_value=self.running):
            self.cutover.run(journal, ["compose", "-p", "trade-ide"])
        archive = self.data / generation.ARCHIVE / journal["archive"]
        self.assertTrue((archive / "dolt/service.json").is_file())
        self.assertTrue((archive / generation.VOLUME_TGZ).is_file())
        self.assertEqual(sorted(path.name for path in (self.data / "dolt").iterdir()), ["paper"])
        self.assertEqual([path.name for path in (self.data / "ledgers").iterdir()], ["market.json"],
                         "market.json is put back once the ledger started; nothing else")
        self.assertEqual((self.data / "ledgers/market.json").read_text(), "{}")
        self.assertNotIn(generation.VOLUME, self.docker.volumes)
        self.assertFalse(older.exists())
        self.assertFalse(self.cutover.journal.exists())
        ups = [call for call in self.docker.calls if "up" in call]
        self.assertEqual([call[-1] for call in ups], ["ledger"], "the ledger alone, before market.json is back")
        others = self.docker.calls.index(("compose", "-p", "trade-ide", "stop", "ide", "market-import", "paper",
                                          "docker-api"))
        self.assertLess(others, self.docker.calls.index(PUBLISH), "nothing else writes when it publishes last")
        self.assertLess(self.docker.calls.index(PUBLISH), self.docker.calls.index(("compose", "-p", "trade-ide",
                                                                                   "stop")),
                        "the old ledger publishes before it stops")

    def test_a_failed_last_publish_stops_the_cutover_before_the_ledger_stops(self):
        self.cutover.assess(self.running)
        journal = self.cutover.begin({}, check=False)
        self.docker.published = False
        with patch("deploy.update.services", return_value=self.running), \
                self.assertRaisesRegex(RuntimeError, "after the other services stopped failed"):
            self.cutover.run(journal, ["compose"])
        self.assertFalse(self.stopped(), "the ledger still runs")
        self.assertTrue((self.data / "dolt/service.json").is_file(), "nothing archived")
        self.docker.published = True
        with patch("deploy.update.services", return_value={}):  # a ledger this step removed after publishing
            self.cutover.run(journal, ["compose"])
        self.assertFalse(self.cutover.journal.exists())

    def test_a_resumed_cutover_starts_a_stopped_old_ledger_to_publish_before_archiving(self):
        self.cutover.assess(self.running)
        journal = self.cutover.begin({}, check=False)
        self.docker.calls.clear()
        with patch("deploy.update.services", return_value={"ledger": {"state": "exited"}}):
            self.cutover.run(journal, ["compose"])
        start = self.docker.calls.index(("start", LEDGER))
        self.assertLess(start, self.docker.calls.index(PUBLISH))
        self.assertLess(self.docker.calls.index(PUBLISH), self.docker.calls.index(("compose", "stop")))
        self.cutover.journal.write_text(json.dumps(journal))
        self.docker.published = False
        with patch("deploy.update.services", return_value={"ledger": {"state": "exited"}}), \
                self.assertRaisesRegex(RuntimeError, "after the other services stopped failed"):
            self.cutover.run(journal, ["compose"])

    def test_what_main_holds_decides_before_anything_changes(self):
        self.cutover.assess(self.running)
        for hub, text in ((DoltHub("absent"), "does not exist on DoltHub; create it once"),
                          (DoltHub("other"), "holds no research ledger"),
                          (DoltHub("data", "v0.4"), "neither this ledger's v0.5 nor the version's v0.6"),
                          (DoltHub("data", None), "unknown \\(no line tag\\)"),
                          (DoltHub("data", "v0.6", "3"), "schema generation 3, not 2")):
            with self.subTest(state=hub.state, line=hub.line):
                self.cutover.opener = hub
                with self.assertRaisesRegex(RuntimeError, text):
                    self.cutover.begin({}, check=False)
        self.cutover.opener = DoltHub("unknown")
        with self.assertRaises(generation.OriginUnreadable):
            self.cutover.begin({}, check=False)
        for hub in (DoltHub("data", "v0.5"), DoltHub("data", "v0.6"), DoltHub("empty")):
            with self.subTest(fine=hub.state, line=hub.line):
                self.cutover.opener = hub
                self.assertEqual(self.cutover.begin({}, check=False)["phase"], "archiving")
                self.cutover.journal.unlink()
        self.docker.published = False
        requests = len(self.hub.requests)
        for found in ({}, {"paper": "2"}, {"research": "2"}):
            with self.subTest(found=found), self.assertRaisesRegex(RuntimeError, "publish failed"):
                self.cutover.begin(found, check=False)
        self.assertEqual(len(self.hub.requests), requests, "a failed publish refuses before anything else")
        self.assertIsNone(self.cutover.begin({}, check=True))
        self.assertFalse(self.cutover.journal.exists())
        self.assertFalse(self.stopped())

    def test_an_interrupted_cutover_goes_on_from_its_step(self):
        self.cutover.assess(self.running)
        journal = self.cutover.begin({}, check=False)
        self.docker.calls.clear()
        archived = {**journal, "phase": "archived"}
        self.cutover.journal.write_text(json.dumps(archived))
        self.assertEqual(self.cutover.pending(), archived)
        self.cutover.run(self.cutover.pending(), ["compose"])
        self.assertFalse(self.stopped(), "an archived ledger is not archived again")
        self.assertFalse(self.cutover.journal.exists())
        self.cutover.journal.write_text('{"phase": "done"}')
        with self.assertRaisesRegex(RuntimeError, "not a cutover journal"):
            self.cutover.pending()

    def test_a_first_start_that_failed_is_started_again_by_the_next_update(self):
        self.cutover.assess(self.running)
        archived = {**self.cutover.begin({}, check=False), "phase": "archived"}
        for state, again in (("waiting", True), ("blocked", True), ("done", False), ("", False)):
            with self.subTest(state=state):
                self.cutover.journal.write_text(json.dumps(archived))
                self.docker.first_start = state
                self.docker.calls.clear()
                self.cutover.run(archived, ["compose"])
                stops = [index for index, call in enumerate(self.docker.calls) if call == ("stop", LEDGER)]
                self.assertEqual(len(stops), int(again))
                if again:
                    self.assertLess(stops[0], next(index for index, call in enumerate(self.docker.calls)
                                                      if "up" in call))

    def test_a_ledger_not_healthy_after_compose_s_wait_keeps_the_cutover_pending(self):
        # Compose's wait can time out and exit 0.
        self.cutover.assess(self.running)
        archived = {**self.cutover.begin({}, check=False), "phase": "archived"}
        # On Linux the archive is root's: this user cannot read into it.
        closed = self.data / generation.ARCHIVE / archived["archive"]
        (closed / "ledgers").mkdir(parents=True)
        (closed / "ledgers/market.json").write_text("{}")
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o700)
        market = self.data / "ledgers" / "market.json"
        market.unlink(missing_ok=True)
        for health in ("starting", "unhealthy"):
            with self.subTest(health=health):
                self.cutover.journal.write_text(json.dumps(archived))
                self.docker.health = health
                with self.assertRaisesRegex(RuntimeError, f"ledger is {health} after its wait"):
                    self.cutover.run(archived, ["compose"])
                self.assertEqual(self.cutover.pending(), archived)
                self.assertFalse(market.exists(), "a first start refuses a directory holding any profile")
        self.docker.health = ""  # no health check
        self.cutover.run(archived, ["compose"])
        self.assertFalse(self.cutover.journal.exists())
        self.assertEqual(market.read_text(), "{}")

    def test_a_first_start_under_way_ends_before_another_definition_starts(self):
        self.cutover.assess(self.running)
        archived = {**self.cutover.begin({}, check=False), "phase": "archived"}
        answers = {"running": "running", "failed": "waiting", "served": "done", "unanswered": ""}

        def ups() -> list:
            return [call for call in self.docker.calls if "up" in call]

        def resume(then: list[tuple[str, str]], first: str = "running") -> None:
            """Run from `archived` over a ledger in state `first`; `then`: its state and health at each later look."""
            steps = iter(then)

            def sleep(seconds: float) -> None:
                self.sleep(seconds)
                self.assertFalse(ups(), "not while it is under way")
                step, self.docker.before = next(steps, ("running", "starting"))
                self.docker.first_start = answers[step]

            self.cutover.sleep = sleep
            self.cutover.journal.write_text(json.dumps(archived))
            self.docker.first_start, self.docker.before = answers[first], "starting"
            self.docker.started = False
            self.docker.calls.clear()
            self.now = 0.0
            self.cutover.run(archived, ["compose"])

        for name, then, stopped in (
                ("it succeeds", [("running", "starting"), ("served", "starting")], False),
                ("it fails", [("failed", "starting")], True),
                ("a look fails", [("unanswered", "starting"), ("served", "starting")], False),
                ("it restarted and serves", [("unanswered", "healthy")], False),
                ("its container is gone", [("unanswered", "")], False)):
            with self.subTest(name):
                resume(then)
                self.assertEqual(self.now, 20 * len(then))
                self.assertEqual(("stop", LEDGER) in self.docker.calls, stopped)
                self.assertTrue(ups())
        with self.subTest("its port opens after the first look"):
            resume([("running", "starting"), ("served", "healthy")], "unanswered")
            self.assertEqual(self.now, 40)
        with self.subTest("it never answers and is no first start seen under way"):
            resume([("unanswered", "starting")] * 5, "unanswered")
            self.assertEqual(self.now, 60)
        with self.assertRaisesRegex(RuntimeError, "still under way after 1800 s.*update again once it ends"):
            resume([])
        self.assertEqual(self.now, 1800)
        self.assertFalse(ups())
        self.assertNotIn(("stop", LEDGER), self.docker.calls)
        self.assertTrue(self.cutover.journal.exists())

    def test_a_cutover_pending_for_another_line_is_left_to_the_operator(self):
        self.cutover.assess(self.running)
        journal = self.cutover.begin({}, check=False)
        self.assertEqual(journal["line"], "v0.6")
        self.docker.line = "v0.7"  # a newer version of the next line admitted before the cutover finished
        with self.assertRaisesRegex(RuntimeError, "cutover to v0.6 is pending, but version .* publishes its ledger "
                                                  "as v0.7"):
            self.cutover.pending()
        self.assertEqual(json.loads(self.cutover.journal.read_text()), journal, "left as it is")
        for value in ({key: value for key, value in journal.items() if key != "line"}, {**journal, "market": 1}):
            with self.subTest(value=value):
                self.cutover.journal.write_text(json.dumps(value))
                with self.assertRaisesRegex(RuntimeError, "not a cutover journal"):
                    self.cutover.pending()


class MainTests(unittest.TestCase):
    def update(self, data: Path, docker: Workstation, hub: DoltHub, busy: tuple[str, ...] = (),
               more: tuple[str, ...] = (), found=None) -> Path:
        """`found` answers deploy.update.services: by default, the ledger and `more` running."""
        env = data / ".env"
        running = {name: {"state": "running", "revision": None, "hash": None, "definition": "compose.yaml"}
                   for name in ("ledger", *more)}
        source = Mock()
        source.git.return_value = "services: {}\n"
        with patch("deploy.update.paper_busy", return_value=list(busy)), patch("deploy.update.MOVE_POLL", 0), \
                patch("deploy.update.services", side_effect=found or (lambda _docker: running)), \
                patch("deploy.update.channel_source", return_value=(source, "deploy")), \
                patch("deploy.update.records", return_value=iter(())), patch("deploy.update.hand_off", return_value=None), \
                patch("deploy.update.resolve", return_value=(ADMITTED, {"TRADE_SERVICE_IMAGE": SERVICE,
                                                                         "TRADE_RUNTIME_IMAGE": RUNTIME})), \
                patch("deploy.update.lifecycle_barrier", docker.barrier), patch("deploy.update.time.sleep"), \
                patch("deploy.update.urllib.request.urlopen", hub), redirect_stdout(io.StringIO()):
            main(["--env", str(env), "--arch", "arm64"], docker)
        return env

    def test_a_running_paper_run_keeps_running_through_its_line_and_is_sealed_by_a_cutover(self):
        for line in ("v0.5", "v0.6"):
            with self.subTest(line=line), tempfile.TemporaryDirectory() as directory:
                data = Path(directory)
                docker = Workstation(data, fill(data))
                docker.line, docker.open = line, {7: 2}
                (data / ".env").write_text(f"TRADE_DATA={data}\nTRADE_RESEARCH_ORIGIN={BASE}\nTRADE_SERVICE_IMAGE=old\n")
                busy = ("Paper runner trade-paper-7-runner",)
                if line == "v0.5":
                    self.update(data, docker, DoltHub("data"), busy)
                    self.assertEqual(docker.stops, [], "a version of the same line leaves Paper runs alone")
                    self.assertEqual(docker.open, {7: 2})
                    up = docker.calls.index(next(call for call in docker.calls if call[0] == "compose" and "up" in call))
                    self.assertLess(docker.drained, up, "the lifecycle lock is taken and released before the move")
                    self.assertLess(docker.calls.index(("pull", "--quiet", SERVICE)), docker.drained,
                                    "the images are pulled before the check, so the move follows it within seconds")
                    self.assertEqual(docker.barrier_command[:2] + docker.barrier_command[-4:],
                                     ["docker", "run", "-m", "paper.release", "barrier", "--ledger=paper"])
                else:
                    with patch("deploy.update.generation.probe", return_value=("data", "2", "v0.5")):
                        self.update(data, docker, DoltHub("data"), busy)
                    self.assertEqual(docker.open, {})
                    stop = docker.calls.index(("exec", PAPER, "python", "-c", CONTROLLER_STOP))
                    archive = next(index for index, call in enumerate(docker.calls)
                                   if generation.ARCHIVER_SCRIPT in call)
                    self.assertLess(stop, archive, "the runs are sealed before the archive")

    def test_an_update_moves_mcp_where_it_was_created_and_starts_it_nowhere_else(self):
        for more, profile in (((), False), (("mcp",), True)):
            with self.subTest(more=more), tempfile.TemporaryDirectory() as directory:
                data = Path(directory)
                docker = Workstation(data, fill(data))
                docker.line = "v0.5"
                (data / ".env").write_text(f"TRADE_DATA={data}\nTRADE_RESEARCH_ORIGIN={BASE}\nTRADE_SERVICE_IMAGE=old\n")
                self.update(data, docker, DoltHub("data"), more=more)
                moves = [call for call in docker.calls if call[0] == "compose" and ("up" in call or "pull" in call
                                                                                    or "config" in call)]
                self.assertTrue(moves)
                self.assertEqual({"--profile" in call and "mcp" in call for call in moves}, {profile})

    def test_services_another_env_file_started_are_recreated_from_this_one(self):
        """#5914: the env file moved, its content and so each hash unchanged; `up -d` alone would keep them."""
        for takes in (True, False):
            with self.subTest(takes=takes), tempfile.TemporaryDirectory() as directory:
                data = Path(directory)
                docker = Workstation(data, fill(data))
                docker.line = "v0.5"
                env = data / ".env"
                env.write_text(f"TRADE_DATA={data}\nTRADE_RESEARCH_ORIGIN={BASE}\nTRADE_SERVICE_IMAGE=old\n")
                here, there = str(env.resolve()), "/checkout/deploy/.env"
                running = {"ledger": {"state": "running", "revision": None, "hash": "l", "env": here, "definition": "c"},
                           "ide": {"state": "running", "revision": None, "hash": "i", "env": there, "definition": "c"}}

                def found(_docker):
                    forced = any("--force-recreate" in call for call in docker.calls)
                    return {name: {**item, "env": here if forced and takes else item["env"]}
                            for name, item in running.items()}

                with patch("deploy.update.hashes", return_value={"ledger": "l", "ide": "i"}):
                    if takes:
                        self.update(data, docker, DoltHub("data"), found=found)
                    else:
                        with self.assertRaisesRegex(RuntimeError, "ide did not take the definition"):
                            self.update(data, docker, DoltHub("data"), found=found)
                forced = [call for call in docker.calls if "--force-recreate" in call]
                self.assertEqual([call[-4:] for call in forced], [("-d", "--no-deps", "--force-recreate", "ide")])
                self.assertFalse((data / "deploy" / "current").exists() and not takes,
                                 "a service left on another env file installs nothing")

    def test_an_ended_run_with_no_runner_refuses_an_update_of_the_same_line(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            docker = Workstation(data, fill(data))
            docker.line, docker.states = "v0.5", ["ended"]
            before = f"TRADE_DATA={data}\nTRADE_RESEARCH_ORIGIN={BASE}\nTRADE_SERVICE_IMAGE=old\n"
            (data / ".env").write_text(before)
            with self.assertRaisesRegex(RuntimeError, "Paper is not idle: a Paper operation is in progress"):
                self.update(data, docker, DoltHub("data"))
            self.assertIsNotNone(docker.drained, "the lifecycle lock is taken and released before the listing")
            self.assertFalse([call for call in docker.calls if call[0] == "compose" and "up" in call])
            self.assertEqual((data / ".env").read_text(), before)

    def test_runs_keep_running_only_on_the_runtime_with_no_paper_operation_and_untouched(self):
        busy = ("Paper runner trade-paper-7-runner",)
        for name, change, refusal in (
                ("another runtime", {"runtime": "ghcr.io/qoeop/trade-runtime@sha256:" + "0" * 64},
                 "new runs would start on runtime image .*f{64}, not .*0{64}"),
                ("a run is starting", {"starting": 1}, "a Paper operation is in progress"),
                ("a run is stopping", {"states": ["running", "stopping"]}, "a Paper operation is in progress"),
                ("an unreadable listing", {"listing": {"status": 502}}, "did not list its runs \\(HTTP 502\\)"),
                ("a runner restarted", {"restart": True}, "run containers changed during the update: "
                                                          "trade-paper-7-runner")):
            with self.subTest(name), tempfile.TemporaryDirectory() as directory:
                data = Path(directory)
                docker = Workstation(data, fill(data))
                docker.line, docker.open = "v0.5", {7: 2}
                for key, value in change.items():
                    setattr(docker, key, value)
                before = f"TRADE_DATA={data}\nTRADE_RESEARCH_ORIGIN={BASE}\nTRADE_SERVICE_IMAGE=old\n"
                (data / ".env").write_text(before)
                with self.assertRaisesRegex(RuntimeError, refusal):
                    self.update(data, docker, DoltHub("data"), busy)
                self.assertEqual(docker.stops, [])
                ups = [call for call in docker.calls if call[0] == "compose" and "up" in call]
                if name != "a runner restarted":
                    self.assertEqual(ups, [], "refused before anything moved")
                    self.assertEqual((data / ".env").read_text(), before)

        with tempfile.TemporaryDirectory() as directory:  # a comparison still refuses a cutover
            data = Path(directory)
            docker = Workstation(data, fill(data))
            (data / ".env").write_text(f"TRADE_DATA={data}\nTRADE_RESEARCH_ORIGIN={BASE}\n")
            with patch("deploy.update.paper_busy", return_value=["a Paper comparison"]), \
                    self.assertRaisesRegex(RuntimeError, "Paper is not idle"):
                main(["--env", str(data / ".env"), "--arch", "arm64"], docker)
            self.assertEqual(docker.calls, [])

    def test_a_refused_cutover_leaves_the_env_file_and_the_definition_as_they_were(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            docker = Workstation(data, fill(data))
            before = f"TRADE_DATA={data}\nTRADE_RESEARCH_ORIGIN={BASE}\nTRADE_SERVICE_IMAGE=old\n"
            (data / ".env").write_text(before)
            hub = DoltHub("absent")
            with self.assertRaisesRegex(RuntimeError, "does not exist"):
                self.update(data, docker, hub)
            self.assertTrue(hub.requests, "the refusal comes from the fake DoltHub, not the real one")
            self.assertEqual((data / ".env").read_text(), before)
            self.assertFalse((data / "deploy" / ADMITTED).exists())
            self.assertFalse([call for call in docker.calls if call[0] == "compose"])



def fill(data: Path) -> Path:
    for path, text in (("dolt/service.json", "{}"), ("dolt/paper/7/run.json", "{}"), ("ledgers/research.json", "{}"),
                       ("ledgers/market.json", "{}"), ("dolt-backups/research/b", "b"), ("volume/research/x", "x")):
        (data / path).parent.mkdir(parents=True, exist_ok=True)
        (data / path).write_text(text)
    return data / "volume"


if __name__ == "__main__":
    unittest.main()
