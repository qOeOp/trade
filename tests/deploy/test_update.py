"""What a move removes and how it starts a new data generation, with Docker faked."""
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timedelta, UTC
import io
import itertools
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.parse

from deploy import generation, names, update
from deploy.paper_host import CONTROLLER_STOP, PaperHost, open_runs
from deploy.release_host import Config
from tests.deploy._fakes import Answers, version_image
from deploy.update import (ARCHIVES_KEPT, FIRST_START, HELPER, LEDGER, UNSEALED, Cutover, Docker,
                           Refused, clean, kept_references, paper_busy, read_env, removable, stale_replays)


NOW = datetime(2026, 11, 22, 12, tzinfo=UTC)
ADMITTED, OLD, AHEAD = "a" * 40, "b" * 40, "c" * 40


def replay(name: str, finished: datetime, **labels) -> dict:
    return {"Name": f"/{name}", "Config": {"Labels": {"trade.runtime.contract": "replay-contract@v8", **labels}},
            "State": {"FinishedAt": finished.strftime("%Y-%m-%dT%H:%M:%S.123456789Z")}}


class PaperTests(unittest.TestCase):
    def test_a_runner_or_a_comparison_is_busy(self):
        for runner, top, busy in (("", "serve", []), ("trade-paper-x-runner\n", "serve", ["Paper runner trade-paper-x-runner"]),
                                  ("", "compare 7", ["a Paper comparison"])):
            with self.subTest(busy=busy):
                self.assertEqual(paper_busy(Answers({("ps", "--filter"): runner, ("ps", "-q"): "paper1\n", (
                    "top",): f"UID PID CMD\n1 1 python -m cli.main paper {top}\n"})), busy)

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
            self.assertEqual(args[:4], ("exec", names.container("paper"), "python", "-c"))
            output = io.StringIO()
            with patch("urllib.request.urlopen", urlopen), patch("sys.argv", ["-c", *args[5:]]), \
                    redirect_stdout(output):
                exec(args[4], {})
            return output.getvalue()

        self.assertEqual(open_runs(docker, names.container("paper")), [{"id": 7, "candidate": "c7", "state": "running", "stop": 202},
                                                    {"id": 8, "candidate": "c8", "state": "ended", "stop": 409}])
        self.assertEqual([(request.get_method(), request.full_url) for request in requests[1:]],
                         [("POST", "http://127.0.0.1:8767/api/paper/runs/7/stop"),
                          ("POST", "http://127.0.0.1:8767/api/paper/runs/8/stop")])
        self.assertEqual({request.get_header("Host") for request in requests}, {"paper:8767"})
        listing = {}  # a listing of another shape names only its error class
        with self.assertRaisesRegex(RuntimeError, f"Paper controller {names.container("paper")} did not list its runs \\(KeyError\\)"):
            open_runs(docker, names.container("paper"))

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
        ]
        self.assertEqual([item["Id"] for item in removable(images, {"used", "pinned"})], ["pr", "old"],
                         "a nameless image may be another project's")

    def test_it_removes_a_stale_replay_its_own_volumes_and_null_named_images(self):
        old, held = (f"ghcr.io/qoeop/trade-service@sha256:{digit}" for digit in "23")
        images = [{"Id": "sha256:dangling", "RepoTags": None, "RepoDigests": None},
                  {"Id": "sha256:pr", "RepoTags": ["ghcr.io/qoeop/trade-runtime:pr-7"],
                   "RepoDigests": ["ghcr.io/qoeop/trade-runtime@sha256:7"]},
                  {"Id": "sha256:old", "RepoTags": None, "RepoDigests": [old]},
                  {"Id": "sha256:held", "RepoTags": None, "RepoDigests": [held]},
                  {"Id": "sha256:other", "RepoTags": None, "RepoDigests": ["redis@sha256:1"]}]
        there = [image["Id"] for image in images]

        def remove(*args):
            """A tagged image goes at its tag, and its digest then fails the command; one a container took stays."""
            image = next(image["Id"] for image in images if args[2] in (image["RepoDigests"] or []) + (image["RepoTags"] or []))
            if image != "sha256:held":
                there.remove(image)
            return "Deleted" if image == "sha256:old" else ""

        stale = {**replay("replay-temp-trial-4-native", NOW - timedelta(hours=2)), "Image": "sha256:runtime"}
        docker = Answers({("image", "ls"): lambda *_: " ".join(there), ("image", "inspect"): json.dumps(images),
                          ("ps", "-aq"): lambda *args: "helper" if f"label={HELPER}" in args else "stale",
                          ("container", "inspect"): json.dumps([stale]), ("rm",): lambda *args: args[-1], ("volume", "ls"): "v1 foreign",
                          ("volume", "rm"): "v1", ("image", "rm"): remove})
        self.assertEqual(clean(docker, [], NOW, {"v1"}), [
            "container replay-temp-trial-4-native", "container helper", "volume v1",
            "image sha256:pr (ghcr.io/qoeop/trade-runtime:pr-7, ghcr.io/qoeop/trade-runtime@sha256:7)",
            f"image sha256:old ({old})"])
        self.assertEqual([call for call in docker.calls if "rm" in call[:2]],
                         [("rm", "-v", "replay-temp-trial-4-native"), ("rm", "-v", "helper"), ("volume", "rm", "v1"),
                          ("image", "rm", "ghcr.io/qoeop/trade-runtime:pr-7", "ghcr.io/qoeop/trade-runtime@sha256:7"),
                          ("image", "rm", old), ("image", "rm", held)])
        self.assertEqual(there, ["sha256:dangling", "sha256:held", "sha256:other"])

    def test_the_replay_runtime_this_release_pairs_with_is_kept(self):
        """No tag or service names it once `main` moved on, so each update removed it and the next replay pulled it."""
        pair = "ghcr.io/qoeop/trade-runtime@sha256:" + "7" * 64
        file = Path(tempfile.mkdtemp()) / "replay-runtime"
        self.addCleanup(shutil.rmtree, file.parent)
        docker = Answers({("compose",): "ghcr.io/qoeop/trade-service@sha256:1\n"})
        with patch("deploy.update.REPLAY_RUNTIME", file):
            self.assertNotIn(pair, kept_references(docker, ["compose"], {}))
            for held, kept in (("", False), (pair, True)):
                file.write_text(held)
                self.assertEqual(pair in kept_references(docker, ["compose"], {}), kept)

    def test_every_container_a_move_starts_beside_the_deployment_can_be_found_again(self):
        ran = []
        docker = Docker(lambda command, **_: ran.append(command) or SimpleNamespace(returncode=0, stdout="", stderr=""))
        docker("run", "--rm", "image")
        docker.result("run", "--rm", "image")
        docker("rm", "image")
        labelled = ["docker", "run", "--label", HELPER, "--rm", "image"]
        self.assertEqual(ran, [labelled, labelled, ["docker", "rm", "image"]])

    def test_a_replay_container_goes_only_once_its_replay_is_surely_over(self):
        containers = [replay("replay-temp-trial-4-native", NOW - timedelta(hours=2)),
                      replay("replay-temp-trial-5-native", NOW - timedelta(minutes=5)),
                      replay("trade-paper-1-runner", NOW - timedelta(days=2), **{"trade.paper.role": "runner"}),
                      replay("replay-compose", NOW - timedelta(days=2), **{"com.docker.compose.project": "x"})]
        docker = Answers({("ps",): "a b c d", ("container", "inspect"): json.dumps(containers)})
        self.assertEqual(stale_replays(docker, NOW), ["replay-temp-trial-4-native"])


SERVICE = "ghcr.io/qoeop/trade-service@sha256:" + "e" * 64
RUNTIME = "ghcr.io/qoeop/trade-runtime@sha256:" + "f" * 64
BASE = "https://doltremoteapi.dolthub.com/owner/research"
HEAD = "h" * 32
REFUSAL = '{"code": "SCHEMA_MISMATCH", "message": "research schema version 1, this code expects 2", "expected": "2"}'
PUBLISH = ("exec", LEDGER, "python", "-m", "cli.main", "ledger", "publish", "--ledger", "research")
LOOKS = ("exec", LEDGER, "python", "-m", "cli.main", "ledger", "looks", "--ledger", "research")


def look(line: str, trials: int = 3, **changed) -> dict:
    return {"line": line, "trade_start": "2024-10-01T00:00:00", "trade_end": "2026-10-01T00:00:00",
            "symbols": ["BTCUSDT", "ETHUSDT"], "trials": trials, **changed}


class Workstation(Answers):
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
        self.kept_here, self.refused = False, None  # whether that ledger is kept here, and its refusal
        self.restarts = itertools.repeat(0)  # how often Docker started it again, at each look
        self.before = "healthy"  # the health of the ledger container an `up` finds
        self.refusal = REFUSAL  # what the version's ledger check of an unread database prints
        self.open: dict[int, int] = {}  # the Paper controller's unsealed runs: how many more looks each stays open
        self.stops: list[int] = []  # the runs asked to stop
        self.paper = "running"  # its controller's state
        self.replays = self.foreign = ""  # a replay; another ledger's runner
        self.looks: object = {"ledger_commit": HEAD, "looks": [look("v0.5")]}  # None: a version without the command
        self.told: list[dict] | None = None
        self.fetched: list[dict] | None = None  # the count of a ledger of the new line that main already held
        self.held = lambda: None
        self.after_barrier = lambda: None  # what happens while Paper's lifecycle lock is waited for

    @contextmanager
    def barrier(self, command: list[str]):
        self.after_barrier()
        self.calls.append(("locked",))
        yield self.held
        self.calls.append(("released",))

    def __call__(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        if args[:2] == ("exec", names.container("paper")) and CONTROLLER_STOP in args:
            runs = [{"id": paper_id, "candidate": f"c{paper_id}", "state": "running"} for paper_id in self.open]
            if self.paper != "running":
                raise RuntimeError("docker exec failed: the container is not running")
            self.stops += list(self.open)
            self.open = {paper_id: left - 1 for paper_id, left in self.open.items() if left > 1}
            return json.dumps({"status": 200, "runs": runs})
        if UNSEALED in args:
            return json.dumps({"runs": [{"id": paper_id, "candidate": f"c{paper_id}"} for paper_id in self.open],
                               "prefix": "trade-paper-"})
        if args == ("stop", LEDGER):
            self.first_start = ""
        if args[0] in ("stop", "start") and args[-1] == names.container("paper"):
            self.paper = "exited" if args[0] == "stop" else "running"
        if args == ("inspect", "--format", "{{.State.Status}}", names.container("paper")):
            return self.paper
        if args[0] == "ps" and "label=trade.runtime.contract" in args:
            return self.replays
        if args[:2] == ("ps", "--filter"):
            return "".join(f"trade-paper-{paper_id}-runner\n" for paper_id in self.open) + self.foreign
        if args[:2] == ("volume", "ls"):
            return "\n".join(sorted(self.volumes))
        if args[:2] == ("volume", "rm"):
            self.volumes.discard(args[2])
        if args == ("inspect", "--format", "{{.RestartCount}}", LEDGER):
            return f"{next(self.restarts)}\n"
        if args[0] == "inspect":
            health = self.health if self.started else self.before
            return f"{health}\n" if any("State.Health" in arg for arg in args) else "1000:1000\n"
        if (printed := version_image(args, self.volume, self.line)) is not None:
            return printed
        if args[0] == "compose" and args[-1] == "ledger" and "up" in args:
            self.started = True
            told = self.data / "dolt-backups" / generation.EARLIER_LOOKS  # what its first start reads
            self.told = json.loads(told.read_text())["looks"] if told.exists() else None
        return ""

    def result(self, *args: str):
        self.calls.append(args)
        if generation.WHERE in args:
            return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps(
                {"remote": self.stored, "tracked": self.tracked, "line": self.ledger_line, "head": HEAD}))
        if FIRST_START in args:
            return SimpleNamespace(returncode=0 if self.first_start else 1, stderr="", stdout=json.dumps(
                {"state": self.first_start, "local": self.kept_here, "refusal": self.refused}))
        if args == LOOKS and self.started:  # the new ledger: what its first start read, or main's own count
            return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps(
                {"looks": (self.told or []) if self.fetched is None else self.fetched}))
        if args == LOOKS:
            return SimpleNamespace(returncode=2 if self.looks is None else 0, stdout=json.dumps(self.looks),
                                   stderr="invalid choice: 'looks'" if self.looks is None else "")
        if args[0] == "exec":
            if self.published and not self.tracked:
                self.tracked = ["main"]
            return SimpleNamespace(returncode=0 if self.published else 1, stderr="PUBLISH_FAILED",
                                   stdout=json.dumps({"remote": self.stored}) if self.published else "")
        database = args[-1]
        refused = database in self.unread
        return SimpleNamespace(returncode=1 if refused else 0, stdout="", stderr=self.refusal if refused else "")


class EarlierWorkstation(Workstation):
    """The same with the old deployment under the names of before 0.10. Until the look for a first start under way, the
    first step once the archive is made, a call that uses a new name fails: there is nothing of that name yet. The calls are
    recorded by the new names, which the tests ask for."""
    archived = False
    names = {**{names.container(key, names.EARLIER): names.container(key) for key in ("ledger", "paper", "docker-api")},
             names.volume("dolt-data", names.EARLIER): generation.VOLUME,
             f"label=com.docker.compose.project={names.EARLIER}": f"label=com.docker.compose.project={names.PROJECT}"}

    def said(self, args: tuple[str, ...]) -> tuple[str, ...]:
        self.archived = self.archived or FIRST_START in args
        new = {*self.names.values(), names.network("default")}
        if not self.archived and (wrong := new & {*args} or "src=" + names.volume("paper-controller") in ",".join(args)):
            raise AssertionError(f"docker {' '.join(args)[:200]}: {wrong} before the archive")
        return tuple(self.names.get(arg, arg) for arg in args)

    def __call__(self, *args: str, check: bool = True) -> str:
        out = super().__call__(*self.said(args), check=check)
        return out.replace(generation.VOLUME, names.volume("dolt-data", names.EARLIER)) if args[:2] == ("volume", "ls") else out

    def result(self, *args: str):
        return super().result(*self.said(args))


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
    workstation, project = Workstation, names.PROJECT

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.volume = fill(self.data)
        self.env = self.data / ".env"
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={BASE}\n")
        self.docker = self.workstation(self.data, self.volume)
        self.hub = DoltHub("data")
        self.now = 0.0
        self.cutover = Cutover(self.docker, self.env, self.data, ADMITTED, SERVICE, opener=self.hub,
                               sleep=self.sleep, clock=lambda: self.now, agreed=lambda: self.agreed, project=self.project)
        self.agreed = True
        self.running = {"ledger": {"state": "running"}}
        patcher = patch("deploy.update.lifecycle_barrier", lambda command: self.docker.barrier(command))
        patcher.start()
        self.addCleanup(patcher.stop)

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def stopped(self) -> bool:
        return any(call[0] != "exec" and call[-1:] == ("stop",) for call in self.docker.calls)

    def test_a_new_generation_seals_the_old_paper_runs_before_its_journal(self):
        self.docker.open = {7: 3, 8: 1}
        self.cutover.assess(self.running)
        output = io.StringIO()
        with redirect_stdout(output):
            journal = self.cutover.begin({})
        self.assertEqual(journal["phase"], "archiving")
        self.assertEqual(self.docker.open, {}, "every run is sealed before the journal")
        self.assertEqual(sorted(set(self.docker.stops)), [7, 8])
        self.assertIn("Ending Paper run 7 (c7) of the old data generation", output.getvalue())
        self.assertFalse(self.stopped(), "no other service stops before the journal")
        at = self.docker.calls.index
        self.assertLess(at(("locked",)), at(("stop", names.container("paper"))), "nothing starts a run from the last look on")
        self.assertLess(at(("stop", names.container("paper"))), at(("released",)))

    def refused(self, code: str, text: str) -> None:
        with self.assertRaisesRegex(Refused, text) as refused, redirect_stdout(io.StringIO()):
            self.cutover.begin({})
        self.assertEqual(refused.exception.code, code)
        self.assertFalse(self.cutover.journal.exists())
        self.assertTrue((self.data / "dolt/service.json").is_file())
        self.assertFalse(self.stopped())
        self.assertEqual(self.docker.paper, "running", "the earlier line goes on")

    def test_a_run_that_does_not_seal_leaves_the_old_line_and_is_named(self):
        self.cutover.assess(self.running)
        self.docker.open = {9: 10**6}
        self.refused("PAPER_NOT_SEALED", r"did not stop and seal run 9 \(c9\) within .*Nothing was archived.*prepare again")

    def test_a_run_started_before_the_lock_is_sealed_too(self):
        self.cutover.assess(self.running)

        def begun():
            self.docker.open, self.docker.after_barrier = {11: 2}, lambda: None
        self.docker.after_barrier = begun
        with redirect_stdout(io.StringIO()):
            self.cutover.begin({})
        self.assertEqual((set(self.docker.stops), self.docker.open), ({11}, {}))
        self.assertEqual(self.docker.calls.count(("locked",)), 2)

    def test_a_replay_begun_while_the_runs_were_sealed_refuses_the_move(self):
        self.cutover.assess(self.running)
        self.docker.open = {7: 2}
        self.docker.after_barrier = lambda: setattr(self.docker, "replays", "replay-x")
        self.refused("BUSY", "a replay.*nothing was archived")

    def test_a_lifecycle_lock_not_taken_or_lost_refuses_the_move_with_paper_running(self):
        self.cutover.assess(self.running)
        self.docker.after_barrier = Mock(side_effect=RuntimeError("Paper lifecycle barrier did not become ready"))
        self.refused("BUSY", "did not become ready")
        self.docker.after_barrier = lambda: None
        self.docker.held = Mock(side_effect=[None, RuntimeError("Paper lifecycle barrier process exited")])
        self.refused("BUSY", "process exited")

    def test_a_controller_that_is_down_is_started_to_seal_its_runs(self):
        self.cutover.assess(self.running)
        self.docker.open, self.docker.paper = {7: 1}, "exited"
        with redirect_stdout(io.StringIO()):
            self.cutover.begin({})
        self.assertEqual((self.docker.stops, self.docker.open), ([7], {}))
        self.assertIn(("start", names.container("docker-api"), names.container("paper")), self.docker.calls)

    def test_no_run_ends_without_the_confirmation_and_one_taken_back_stops_the_move(self):
        self.cutover.assess(self.running)
        self.agreed, self.docker.open = False, {7: 1}
        self.refused("BUSY", "confirmation of this version")
        self.assertEqual(self.docker.stops, [])
        self.agreed = True
        self.docker.after_barrier = lambda: setattr(self, "agreed", False)  # taken back while its runs were sealed
        self.refused("CONFIRM_IN_IDE", "took the confirmation .* back")

    def test_another_ledgers_runner_refuses_before_any_run_ends(self):
        self.cutover.assess(self.running)
        self.docker.open, self.docker.foreign = {7: 1}, "other-runner\n"
        self.refused("BUSY", "another ledger's Paper runner other-runner")
        self.assertEqual(self.docker.stops, [])

    def test_a_journal_that_cannot_be_written_starts_paper_again(self):
        self.cutover.assess(self.running)
        with patch("deploy.update.write_file", side_effect=OSError("no space left")), self.assertRaises(OSError), \
                redirect_stdout(io.StringIO()):
            self.cutover.begin({})
        self.assertEqual(self.docker.paper, "running")

    def test_a_resumed_cutover_seals_a_run_begun_since_its_journal_before_it_archives(self):
        self.cutover.assess(self.running)
        with redirect_stdout(io.StringIO()):
            journal = self.cutover.begin({})
            self.docker.paper, self.docker.open = "running", {12: 10**6}  # the services started again meanwhile
            with patch("deploy.update.services", return_value=self.running):
                self.agreed = False
                with self.assertRaisesRegex(Refused, "run 12 .*confirmation"):
                    self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
                self.agreed = True
                with self.assertRaisesRegex(Refused, "seal run 12"):
                    self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
                self.assertFalse(self.stopped())
                self.assertTrue((self.data / "dolt/service.json").is_file(), "nothing archived")
                self.docker.open = {12: 2}
                self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
        self.assertEqual(self.docker.open, {})
        self.assertFalse(self.cutover.journal.exists())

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
        checks = [tuple(arg.replace(names.network("default", self.project), names.network("default"))
                        .replace(names.volume("paper-controller", self.project), names.volume("paper-controller")) for arg in call)
                  for call in self.docker.calls if "check" in call and call[0] == "run"]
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
            self.assertIn(f"docker compose -p {self.project} --env-file {self.env.resolve()} -f {definition.resolve()} "
                          "--profile mcp up -d ledger", str(refused.exception))
            current.parent.mkdir(parents=True, exist_ok=True)
            current.write_text("services: {}\n")
        with self.assertRaisesRegex(RuntimeError, "not running"):
            self.cutover.assess({"ledger": {"state": "exited"}})

    def test_a_ledger_with_no_repository_is_one_kept_here_named_once(self):
        """A first start leaves no ledger without a remote but one kept on this computer (ledger/service.py LOCAL)."""
        self.env.write_text(f"TRADE_DATA={self.data}\n")
        self.docker.stored, self.docker.tracked, self.docker.line = None, [], "v0.5"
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
            journal = self.cutover.begin({})
        self.assertIn("the old line's ledger stays in the archive", output.getvalue())
        self.assertEqual(self.hub.requests, [], "no repository is read")
        with patch("deploy.update.services", return_value=self.running), redirect_stdout(output):
            self.cutover.run(journal, ["compose", "-p", "atelier"], ["compose", "-p", "atelier"], lambda: None)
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
            self.cutover.begin({})
        self.assertTrue((self.data / "deploy" / ARCHIVES_KEPT).exists())
        self.cutover.journal.unlink()  # say it ended; the repository is connected, .env names it
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={BASE}\n")
        self.docker.stored, self.docker.tracked = BASE, ["main"]
        self.cutover.assess(self.running)
        with redirect_stdout(io.StringIO()):
            journal = self.cutover.begin({})
        with patch("deploy.update.services", return_value=self.running), redirect_stdout(io.StringIO()):
            self.cutover.run(journal, ["compose", "-p", "atelier"], ["compose", "-p", "atelier"], lambda: None)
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
            journal = self.cutover.begin({})
        self.assertEqual(journal["origin"], generation.LOCAL)
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={BASE}\n")  # edited mid-cutover
        with self.assertRaisesRegex(RuntimeError, "pending for TRADE_RESEARCH_ORIGIN=local, but .* now names"):
            self.cutover.pending()
        self.env.write_text(f"TRADE_DATA={self.data}\nTRADE_RESEARCH_ORIGIN={generation.LOCAL}\n")
        resumed = self.cutover.pending()
        assert resumed is not None
        with patch("deploy.update.services", return_value=self.running), redirect_stdout(io.StringIO()):
            self.cutover.run(resumed, ["compose", "-p", "atelier"], ["compose", "-p", "atelier"], lambda: None)
        self.assertNotIn(PUBLISH, self.docker.calls)
        self.assertTrue((older / "dolt").is_dir(), "kept on resume too")
        prunes = [call for call in self.docker.calls if "prune" in call]
        self.assertEqual([call[-1] for call in prunes], ["ledgers"])

    def test_an_unnamed_repository_is_the_one_the_ledger_publishes_to_named_once_checked(self):
        self.env.write_text(f"TRADE_DATA={self.data}\n")
        self.docker.line = "v0.5"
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
        self.assertEqual(self.cutover.assess(self.running), ({}, "same"))
        self.assertIn(PUBLISH, self.docker.calls)
        self.docker.tracked, self.docker.published = [], False
        with self.assertRaisesRegex(RuntimeError, "has not published to main"):
            self.cutover.assess(self.running)

    def test_a_new_generation_archives_the_ledger_and_starts_it_alone_first(self):
        older = self.data / generation.ARCHIVE / ("20260101T000000Z-" + "c" * 12)
        older.mkdir(parents=True)
        journal = self.cutover.begin(self.cutover.assess(self.running)[0])
        self.assertEqual(journal["phase"], "archiving")
        self.assertFalse(self.stopped(), "nothing changes before the journal")
        self.assertTrue(all(request.full_url.startswith(generation.API + "owner/research/main?q=")
                            for request in self.hub.requests), "main is asked about, read-only")
        self.assertEqual({request.get_method() for request in self.hub.requests}, {"GET"})
        self.docker.calls.clear()
        stood = []
        # "gone": a container of a service the earlier line's definition no longer has, which Compose would refuse to stop
        with patch("deploy.update.services", return_value={**self.running, "paper": {}, "ide": {}, "gone": {}}), \
                patch("deploy.update.hashes", return_value={"ledger": "h", "paper": "h", "ide": "h", "live": "h"}):
            self.cutover.run(journal, ["compose", "-p", "atelier"], ["compose", "-p", "atelier"],
                             lambda: stood.append((update.left(self.data)["phase"], [*self.docker.calls])))
        [(phase, done)] = stood  # the env file names the line once the archive is made, before its ledger starts
        self.assertEqual((phase, [call for call in done if "up" in call]), ("archived", []))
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
        others = self.docker.calls.index(("compose", "-p", "atelier", "stop", "ide", "paper"))
        self.assertLess(others, self.docker.calls.index(PUBLISH), "nothing else writes when it publishes last")
        self.assertLess(self.docker.calls.index(PUBLISH), self.docker.calls.index(("compose", "-p", "atelier",
                                                                                   "stop")),
                        "the old ledger publishes before it stops")

    def begun(self) -> dict:
        found, how = self.cutover.assess(self.running)
        self.assertEqual(how, "cutover")
        return self.cutover.begin(found)

    def counted(self, journal: dict) -> dict:
        """`journal`, written with the old ledger's count beside it."""
        self.cutover.journal.write_text(json.dumps(journal))
        (self.data / "deploy" / update.COUNTED).write_text(json.dumps(
            {"archive": journal["archive"], "looks": [look("v0.5")]}))
        return journal

    def test_the_old_ledger_counts_its_looks_and_the_new_ones_first_start_finds_them(self):
        """Counted by the old version's code once nothing else writes, kept beside the journal before the ledger goes, and put
        where the new ledger's first start reads them, after the archive took what that directory held (#6378)."""
        seed = self.data / "deploy" / update.SEED
        seed.parent.mkdir(exist_ok=True)
        seed.write_text(json.dumps({"looks": [look("v0.4", 9)]}))
        journal = self.begun()
        self.assertEqual(set(update.left(self.data)), {"revision", "line", "archive", "phase", "market", "origin"},
                         "the keys an earlier line's version takes, which may drop this cutover")
        self.docker.looks = {"looks": [look("v0.5", 5)]}  # it looked again since the trial run
        with patch("deploy.update.services", return_value=self.running):
            self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
        self.assertEqual(self.docker.told, [look("v0.4", 9), look("v0.5", 5)])
        calls = self.docker.calls[:self.docker.calls.index(("rm", "--force", LEDGER)) + 1]
        last = len(calls) - 1 - calls[::-1].index(LOOKS)
        self.assertLess(len(calls) - 1 - calls[::-1].index(PUBLISH), last)
        self.assertLess(last, calls.index(("rm", "--force", LEDGER)))
        self.assertFalse(seed.exists(), "the new ledger counts them itself: the next cutover would find them twice")

    def test_a_version_that_cannot_count_its_looks_is_refused_with_paper_running(self):
        for looks in (None, {}, {"looks": [look("v0.6")]}, {"looks": [look("v0.5"), look("v0.5", 4)]},
                      {"looks": [look("v0.5", 0)]}, {"looks": [look("v0.5", symbols=["ETHUSDT", "BTCUSDT"])]},
                      {"looks": [look("v0.5", trade_end="2024-10-01T00:00:00")]}, {"looks": [{"line": "v0.5"}]},
                      {"looks": [look("v0.5"), look("v0.5", trade_start="2024-10-01")]},  # one window, spelled twice
                      {"looks": [look("v0.5", 2 ** 31)]}, {"looks": [look("v0.5", trade_start=1)]},
                      {"looks": [look("v0.5", trade_end="2026-10-01T00:00:00+00:00")]},
                      {"looks": [look("v0.5", symbols=[1])]}):
            with self.subTest(looks=looks):
                self.docker.looks, self.docker.calls = looks, []
                with self.assertRaisesRegex(RuntimeError, "did not count its looks.*last version of its own line"):
                    self.begun()
                self.assertNotIn(("stop", names.container("paper")), self.docker.calls)
                self.assertFalse(self.cutover.journal.exists())

    def test_a_seed_that_names_a_line_the_old_ledger_counts_is_refused(self):
        seed = self.data / "deploy" / update.SEED
        seed.parent.mkdir(exist_ok=True)
        for text, why in ((json.dumps({"looks": [look("v0.5")]}), "counts line v0.5"), ("{", "does not give the looks")):
            with self.subTest(why):
                seed.write_text(text)
                with self.assertRaisesRegex(RuntimeError, why):
                    self.begun()
                self.assertFalse(self.cutover.journal.exists())

    def test_an_interruption_at_any_step_neither_loses_nor_doubles_the_looks(self):
        seed = self.data / "deploy" / update.SEED
        seed.parent.mkdir(exist_ok=True)
        seed.write_text(json.dumps({"looks": [look("v0.4", 9)]}))
        journal, whole = self.begun(), [look("v0.4", 9), look("v0.5")]
        for target, present in (("deploy.update.generation.archive_data", True),
                                ("deploy.update.Cutover.settle_first_start", False)):
            with patch("deploy.update.services", return_value=self.running if present else {}), \
                    patch(target, side_effect=RuntimeError("interrupted")), self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
            journal = update.left(self.data)
            self.assertEqual(self.cutover.counted(journal), whole)
        with patch("deploy.update.services", return_value={}):
            self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
        self.assertEqual(self.docker.told, whole)

    def test_a_seed_put_there_once_the_cutover_began_counts(self):
        journal, seed = self.begun(), self.data / "deploy" / update.SEED
        seed.write_text(json.dumps({"looks": [look("v0.4", 9)]}))
        with patch("deploy.update.services", return_value=self.running):
            self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
        self.assertEqual(self.docker.told, [look("v0.4", 9), look("v0.5")])
        self.assertFalse(seed.exists())

    def test_a_seed_put_there_after_the_archive_is_kept_and_named(self):
        seed, said = self.data / "deploy" / update.SEED, io.StringIO()
        archived = self.counted({**self.begun(), "phase": "archived"})
        seed.write_text(json.dumps({"looks": [look("v0.4", 9)]}))
        with patch("deploy.update.services", return_value={}), redirect_stdout(said):
            self.cutover.run(archived, ["compose"], ["compose"], lambda: None)
        self.assertIn("WARNING: it does not count 9 looks of lines v0.4", said.getvalue())
        self.assertTrue(seed.exists())

    def test_the_lines_no_ledger_counts_are_named_before_paper_stops_and_at_the_end(self):
        """A forgotten SEED, or a count an earlier cutover lost, is not refused: other installations never had one."""
        said = io.StringIO()
        with patch("deploy.update.services", return_value=self.running), redirect_stdout(said):
            journal = self.begun()
            self.assertIn("NOTE: no looks at the market of v0.4 are counted here", said.getvalue())
            self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
        self.assertEqual(said.getvalue().count("NOTE: no looks at the market of v0.4"), 2)
        self.assertIsNone(generation.uncounted("v0.6", ["v0.4", "v0.5"]))
        self.assertIn("of v0.4, v0.9 are", generation.uncounted("v0.10", ["v0.5", "v0.6", "v0.7", "v0.8"]) or "")
        self.assertIn("of v1 are", generation.uncounted("v3", ["v0.9", "v2"]) or "")
        self.assertIn("of every v0 line are", generation.uncounted("v1", []) or "")

    def test_a_ledger_main_already_held_keeps_its_count_and_the_update_says_what_it_lacks(self):
        seed, said = self.data / "deploy" / update.SEED, io.StringIO()
        seed.parent.mkdir(exist_ok=True)
        seed.write_text(json.dumps({"looks": [look("v0.4", 9)]}))
        self.docker.fetched = [look("v0.5")]
        with patch("deploy.update.services", return_value=self.running), redirect_stdout(said):
            self.cutover.run(self.begun(), ["compose"], ["compose"], lambda: None)
        self.assertIn("The new ledger counts 3 looks at the market of lines v0.5", said.getvalue())
        self.assertIn("WARNING: it does not count 9 looks of lines v0.4", said.getvalue())
        self.assertTrue(seed.exists())

    def test_a_ledger_gone_with_no_count_of_this_cutover_stops_it(self):
        journal = self.begun()
        self.counted({**journal, "archive": "20261201T000000Z-" + "b" * 12})  # one that was dropped
        with patch("deploy.update.services", return_value={}), \
                self.assertRaisesRegex(RuntimeError, "holds no count of the old ledger's looks"):
            self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
        self.assertIn(generation.VOLUME, self.docker.volumes, "nothing was archived")

    def test_a_ledger_of_the_earlier_names_is_archived_and_its_leavings_go_once_the_new_one_runs(self):
        """0.9 → 0.10 (#5928): interrupted anywhere, the next run ends it, and the old volume goes only archived."""
        old, agent = names.volume("dolt-data", names.EARLIER), "trade-ide_trade-ide-agent"
        renamed = {names.container(key, names.EARLIER): names.container(key) for key in ("ledger", "paper", "docker-api")}

        class Earlier(Workstation):
            broken = ""

            def known(self, args: tuple[str, ...]) -> None:
                """Until the old volume is archived, the new project's names find nothing."""
                if old in self.volumes and (wrong := {*renamed.values()} & {*args}):
                    raise AssertionError(f"docker {' '.join(args)[:200]}: {wrong} before the archive")

            def __call__(self, *args: str, check: bool = True) -> str:
                self.known(args)
                if args[:2] == ("ps", "-aq"):
                    return "c1 c2"
                out = super().__call__(*(renamed.get(arg, arg) for arg in args), check=check)
                self.calls[-1] = args
                if (self.broken == "archive" and generation.ARCHIVER_SCRIPT in args) or (
                        self.broken == "up" and "up" in args) or (
                        self.broken == "volume rm" and args == ("volume", "rm", agent)):
                    self.broken = ""
                    raise RuntimeError("interrupted")  # once done, before what follows it
                return out

            def result(self, *args: str):
                self.known(args)
                answer = super().result(*(renamed.get(arg, arg) for arg in args))
                self.calls[-1] = args
                return answer

        now, before = ["compose", "-p", names.PROJECT], ["compose", "-p", names.EARLIER]
        for broken in ("", "archive", "up", "volume rm"):
            with self.subTest(interrupted=broken):
                self.setUp()
                docker = Earlier(self.data, self.volume)
                docker.volumes = {old, agent, "someone-elses"}
                cutover = Cutover(docker, self.env, self.data, ADMITTED, SERVICE, opener=self.hub, sleep=self.sleep,
                                  clock=lambda: self.now, project=names.EARLIER, agreed=lambda: True)
                docker.open = {7: 2}
                cutover.assess(self.running)
                with redirect_stdout(io.StringIO()):
                    journal = cutover.begin({})
                self.assertEqual((docker.stops[:1], docker.open), ([7], {}), "the old project's Paper sealed its run")
                self.assertIn(("stop", names.container("paper", names.EARLIER)), docker.calls)
                docker.calls.clear()
                docker.broken = broken
                in_place = {names.EARLIER: self.running}
                with patch("deploy.update.services", side_effect=lambda _, project: in_place.get(project, {})), \
                        redirect_stdout(io.StringIO()):
                    if broken:
                        with self.assertRaisesRegex(RuntimeError, "interrupted"):
                            cutover.run(journal, now, before, lambda: None)
                        resumed = cutover.pending()
                        assert resumed is not None
                        self.assertEqual(resumed["phase"], "archiving" if broken == "archive" else "archived")
                        self.assertEqual(old in docker.volumes, broken == "archive", "it goes once archived")
                        journal = resumed
                    cutover.run(journal, now, before, lambda: None)
                archive = self.data / generation.ARCHIVE / journal["archive"]
                self.assertTrue((archive / generation.VOLUME_TGZ).is_file())
                self.assertTrue((archive / "dolt/service.json").is_file())
                self.assertEqual(docker.volumes, {"someone-elses"})
                self.assertFalse(cutover.journal.exists())
                stops = [call for call in docker.calls if "stop" in call]
                self.assertTrue(all(call[:3] == tuple(before) for call in stops), "the old project's are stopped")
                self.assertIn(("exec", names.container("ledger", names.EARLIER), *PUBLISH[2:]), docker.calls)
                self.assertIn(("exec", names.container("ledger", names.EARLIER), *LOOKS[2:]), docker.calls)
                self.assertEqual((docker.told, docker.calls.count(LOOKS)), ([look("v0.5")], 1), "the new one says them")
                self.assertLess(docker.calls.index((*now, "up", "--detach", "ledger")),
                                docker.calls.index((*now, "create")))
                self.assertLess(docker.calls.index((*now, "create")), docker.calls.index(("rm", "--force", "c1", "c2")),
                                "an entry finds the data directory by the mcp container, the old one or the new")

    def test_only_a_cutover_touches_a_deployment_of_the_earlier_names(self):
        for how in ("first", "same", "update"):
            self.assertIn("compose project trade-ide's", update.only_by_cutover(names.EARLIER, how) or "")
            self.assertIsNone(update.only_by_cutover(names.PROJECT, how))
        self.assertIsNone(update.only_by_cutover(names.EARLIER, "cutover"))

    def test_a_failed_last_publish_stops_the_cutover_before_the_ledger_stops(self):
        self.cutover.assess(self.running)
        journal = self.cutover.begin({})
        self.docker.published = False
        with patch("deploy.update.services", return_value=self.running), \
                self.assertRaisesRegex(RuntimeError, "after the other services stopped failed"):
            self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
        self.assertFalse(self.stopped(), "the ledger still runs")
        self.assertTrue((self.data / "dolt/service.json").is_file(), "nothing archived")
        self.docker.published = True
        with patch("deploy.update.services", return_value={}):  # a ledger this step removed after publishing and counting
            self.cutover.run(self.counted(journal), ["compose"], ["compose"], lambda: None)
        self.assertFalse(self.cutover.journal.exists())

    def test_a_resumed_cutover_starts_a_stopped_old_ledger_to_publish_before_archiving(self):
        self.cutover.assess(self.running)
        journal = self.cutover.begin({})
        self.docker.calls.clear()
        self.docker.before, self.docker.first_start = "starting", "done"
        self.cutover.sleep = lambda seconds: self.sleep(seconds) or setattr(self.docker, "before", "healthy")
        with patch("deploy.update.services", return_value={"ledger": {"state": "exited"}}):
            self.cutover.run(journal, ["compose"], ["compose"], lambda: None)
        self.assertEqual(self.now, 20, "it waits until the ledger is healthy")
        start = self.docker.calls.index(("start", LEDGER))
        self.assertLess(start, self.docker.calls.index(PUBLISH))
        self.assertLess(self.docker.calls.index(PUBLISH), self.docker.calls.index(("compose", "stop")))
        self.cutover.journal.write_text(json.dumps(journal))
        self.docker.published = False
        with patch("deploy.update.services", return_value={"ledger": {"state": "exited"}}), \
                self.assertRaisesRegex(RuntimeError, "after the other services stopped failed"):
            self.cutover.run(journal, ["compose"], ["compose"], lambda: None)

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
                    self.cutover.begin({})
        self.cutover.opener = DoltHub("unknown")
        with self.assertRaises(generation.OriginUnreadable):
            self.cutover.begin({})
        for hub in (DoltHub("data", "v0.5"), DoltHub("data", "v0.6"), DoltHub("empty")):
            with self.subTest(fine=hub.state, line=hub.line):
                self.cutover.opener = hub
                self.assertEqual(self.cutover.begin({})["phase"], "archiving")
                self.cutover.journal.unlink()
        self.docker.published = False
        requests = len(self.hub.requests)
        for found in ({}, {"paper": "2"}, {"research": "2"}):
            with self.subTest(found=found), self.assertRaisesRegex(RuntimeError, "publish failed"):
                self.cutover.begin(found)
        self.assertEqual(len(self.hub.requests), requests, "a failed publish refuses before anything else")
        self.assertFalse(self.cutover.journal.exists())
        self.assertFalse(self.stopped())

    def test_an_interrupted_cutover_goes_on_from_its_step(self):
        self.cutover.assess(self.running)
        journal = self.cutover.begin({})
        self.docker.calls.clear()
        archived = self.counted({**journal, "phase": "archived"})
        self.counted(archived)
        later = {**archived, "looks": [look("v0.5")]}  # as a later line's version writes it
        self.cutover.journal.write_text(json.dumps(later))
        self.assertEqual(self.cutover.pending(), later)
        self.counted(archived)
        self.assertEqual(self.cutover.pending(), archived)
        self.cutover.run(self.cutover.pending(), ["compose"], ["compose"], lambda: None)
        self.assertFalse(self.stopped(), "an archived ledger is not archived again")
        self.assertFalse(self.cutover.journal.exists())
        self.cutover.journal.write_text('{"phase": "done"}')
        with self.assertRaisesRegex(RuntimeError, "not a cutover journal"):
            self.cutover.pending()

    def test_a_first_start_that_failed_is_started_again_by_the_next_update(self):
        self.cutover.assess(self.running)
        archived = self.counted({**self.cutover.begin({}), "phase": "archived"})
        for state, again in (("waiting", True), ("blocked", True), ("done", False), ("", False)):
            with self.subTest(state=state):
                self.counted(archived)
                self.docker.first_start = state
                self.docker.calls.clear()
                self.cutover.run(archived, ["compose"], ["compose"], lambda: None)
                stops = [index for index, call in enumerate(self.docker.calls) if call == ("stop", LEDGER)]
                self.assertEqual(len(stops), int(again))
                if again:
                    self.assertLess(stops[0], next(index for index, call in enumerate(self.docker.calls)
                                                      if "up" in call))

    def test_a_ledger_not_healthy_after_compose_s_wait_keeps_the_cutover_pending(self):
        # Compose's wait can time out and exit 0.
        self.cutover.assess(self.running)
        archived = self.counted({**self.cutover.begin({}), "phase": "archived"})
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
                self.counted(archived)
                self.docker.health = health
                with self.assertRaisesRegex(RuntimeError, f"ledger is {health} after its wait"):
                    self.cutover.run(archived, ["compose"], ["compose"], lambda: None)
                self.assertEqual(self.cutover.pending(), archived)
                self.assertFalse(market.exists(), "a first start refuses a directory holding any profile")
        self.docker.health = ""  # no health check
        self.cutover.run(archived, ["compose"], ["compose"], lambda: None)
        self.assertFalse(self.cutover.journal.exists())
        self.assertEqual(market.read_text(), "{}")

    def test_a_ledger_whose_health_cannot_be_read_keeps_the_cutover_pending(self):
        self.cutover.assess(self.running)
        archived = self.counted({**self.cutover.begin({}), "phase": "archived"})
        self.counted(archived)

        def gone(docker: object, check: bool = True, ledger: str = LEDGER) -> str:
            if check:
                raise RuntimeError("Cannot connect to the Docker daemon")
            return ""
        with patch.object(update, "ledger_health", gone), self.assertRaisesRegex(RuntimeError, "Cannot connect"):
            self.cutover.run(archived, ["compose"], ["compose"], lambda: None)
        self.assertEqual(self.cutover.pending(), archived)

    def test_a_ledger_that_exits_again_and_again_ends_the_wait(self):
        """Docker starts it again at once, so each look meets it starting."""
        self.cutover.assess(self.running)
        archived = self.counted({**self.cutover.begin({}), "phase": "archived"})
        self.docker.health, self.docker.restarts = "starting", itertools.count(3)
        with self.assertRaisesRegex(RuntimeError, "ledger is restarting after its wait"):
            self.cutover.run(archived, ["compose"], ["compose"], lambda: None)
        self.assertEqual(self.now, 10)
        self.counted(archived)
        self.docker.restarts, self.docker.started = itertools.chain([0], itertools.repeat(1)), False

        def sleep(seconds: float) -> None:
            self.sleep(seconds)
            self.docker.health = "healthy" if self.now >= 30 else "starting"
        self.cutover.sleep = sleep
        self.cutover.run(archived, ["compose"], ["compose"], lambda: None)
        self.assertFalse(self.cutover.journal.exists(), "one exit does not end it")

    def test_a_first_start_that_is_refused_ends_the_wait_and_says_why(self):
        self.cutover.assess(self.running)
        archived = self.counted({**self.cutover.begin({}), "phase": "archived"})
        self.docker.health = "starting"
        for state, refusal, why in (("blocked", {"code": "BOOTSTRAP_REFUSED", "message": "files"}, "BOOTSTRAP_REFUSED: files"),
                                    ("waiting", None, "its log says why")):
            with self.subTest(state):
                self.counted(archived)
                self.docker.started, self.now, self.docker.refused = False, 0.0, refusal
                self.docker.first_start = "blocked"  # the earlier try's

                def sleep(seconds: float, state=state) -> None:
                    self.sleep(seconds)
                    self.docker.first_start = state
                self.cutover.sleep = sleep
                with self.assertRaisesRegex(Refused, why) as refused:
                    self.cutover.run(archived, ["compose"], ["compose"], lambda: None)
                self.assertEqual((refused.exception.code, self.now), ("FIRST_START_REFUSED", 5))
                self.assertEqual(self.cutover.pending(), archived, "the next move resumes it")

    def test_a_first_start_under_way_ends_before_another_definition_starts(self):
        self.cutover.assess(self.running)
        archived = self.counted({**self.cutover.begin({}), "phase": "archived"})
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
            self.counted(archived)
            self.docker.first_start, self.docker.before = answers[first], "starting"
            self.docker.started = False
            self.docker.calls.clear()
            self.now = 0.0
            self.cutover.run(archived, ["compose"], ["compose"], lambda: None)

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
        with self.assertRaisesRegex(RuntimeError, "still under way after 1800 s.*prepare again once it ends"):
            resume([])
        self.assertEqual(self.now, 1800)
        self.assertFalse(ups())
        self.assertNotIn(("stop", LEDGER), self.docker.calls)
        self.assertTrue(self.cutover.journal.exists())

    def test_a_cutover_pending_for_another_line_is_left_to_the_operator(self):
        self.cutover.assess(self.running)
        journal = self.cutover.begin({})
        self.assertEqual(journal["line"], "v0.6")
        older = {key: value for key, value in journal.items() if key != "origin"}  # one from before it named its origin
        self.cutover.journal.write_text(json.dumps(older))
        self.assertEqual(self.cutover.pending(), older)
        self.cutover.journal.write_text(json.dumps(journal))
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


class EarlierNamesCutoverTests(CutoverTests):
    """The same moves of a deployment of before 0.10: each step names the containers and volume of the right side."""
    workstation, project = EarlierWorkstation, names.EARLIER


def fill(data: Path) -> Path:
    for path, text in (("dolt/service.json", "{}"), ("dolt/paper/7/run.json", "{}"), ("ledgers/research.json", "{}"),
                       ("ledgers/market.json", "{}"), ("dolt-backups/research/b", "b"), ("volume/research/x", "x")):
        (data / path).parent.mkdir(parents=True, exist_ok=True)
        (data / path).write_text(text)
    return data / "volume"


if __name__ == "__main__":
    unittest.main()
