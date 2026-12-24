"""If this fails, the setup container (deploy/setup.py) could install over another manager's deployment, move a
machine backwards or across a version line without the user, interrupt Paper or a replay, or report a move
that did not happen. Docker is a stand-in; nothing here reaches a host."""

from contextlib import contextmanager, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from deploy import generation, setup
from deploy.images import write_env
from deploy.paper_host import CONTROLLER_PROBE
from deploy.release_host import IDENTITY
from deploy.update import PAPER, PROJECT, read_env
from engine.config import RUNTIME_CONTRACT
from engine.paper_checkpoint import FORMAT

DIGEST = "@sha256:" + "a" * 64
REVISION, NEWER = "1" * 40, "2" * 40
RUNNER = "trade-paper-7-runner"


def release(version: str = "0.8.5", revision: str = REVISION, **changed) -> dict:
    return {"version": version, "revision": revision, "line": generation.line(version),
            "TRADE_IDE_IMAGE": "ghcr.io/qoeop/trade-ide" + DIGEST,
            "TRADE_SERVICE_IMAGE": "ghcr.io/qoeop/trade-service" + DIGEST,
            "TRADE_RUNTIME_IMAGE": "ghcr.io/qoeop/trade-runtime" + DIGEST, **changed}


class Engine:
    """Docker answering what setup asks: the engine, the project's containers (made by `up`), their definition
    hashes, the ledger's health, Paper's runners and what its controller lists, running replays and the images."""

    def __init__(self, env: Path):
        self.env = env
        self.calls: list[tuple] = []
        self.containers: dict[str, dict] = {}  # service: state, env file, hash
        self.architecture, self.health, self.hash = "aarch64", "healthy", "h1"
        self.system = "Ubuntu 24.04 LTS"
        self.memory = 8 << 30
        self.runners: list[str] = []  # Paper's runner containers
        self.writes: str | None = f"{RUNTIME_CONTRACT} {FORMAT}"  # what an open run's own runtime image says it writes
        self.listing: dict = {"status": 200, "runs": True, "starting": 0, "states": []}  # what its controller answers
        self.comparing = self.restarts = False  # a `paper compare` in it; whether `up` restarts a runner
        self.replays: list[str] = []
        self.images: list[dict] = []
        self.volumes: list[str] = []  # dangling anonymous ones
        self.mounted: list[str] = []  # the ledger container's anonymous volumes
        self.barriers: list[int] = []  # the calls made before each take of Paper's lifecycle lock
        self.after_barrier = lambda: None

    @contextmanager
    def barrier(self, command: list[str]):
        self.barriers.append(len(self.calls))
        yield lambda: None
        self.after_barrier()

    def inspect(self, kind: str, ids: list[str]) -> list[dict]:
        if kind == "image":
            return self.images
        return [{"Name": f"/{PROJECT}-{name}-1", "State": {"Status": item["state"]}, "Image": f"sha256:{name}",
                 "Mounts": [{"Type": "volume", "Name": volume} for volume in self.mounted if name == "ledger"],
                 "Config": {"Labels": {"com.docker.compose.project": PROJECT, "com.docker.compose.service": name,
                                       "com.docker.compose.config-hash": item["hash"],
                                       "com.docker.compose.project.environment_file": item["env"]}}}
                for name, item in self.containers.items() if name in ids]

    def result(self, *args: str) -> SimpleNamespace:
        """An open run's own image, asked what it writes; Docker fails while `writes` is None."""
        return SimpleNamespace(returncode=125 if self.writes is None else int(not self.writes),
                               stdout=self.writes or "", stderr="no such container")

    def __call__(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        if args[:1] == ("info",):
            return json.dumps({"OSType": "linux", "Architecture": self.architecture, "MemTotal": self.memory, "NCPU": 4,
                               "OperatingSystem": self.system})
        if args[:2] == ("ps", "-aq"):
            return "" if "label=trade.runtime.contract" in args else "\n".join(self.containers)
        if args[0] == "ps" and "label=trade.runtime.contract" in args:
            return "\n".join(self.replays)
        if args[0] == "ps" and ("label=trade.paper.role=runner" in args or "label=trade.paper.ledger" in args):
            return "\n".join(self.runners)
        if args[0] == "ps" and "label=com.docker.compose.service=paper" in args:
            return "paper"
        if args[0] == "top":
            return "1 2 python -m cli.main paper compare 7\n" if self.comparing else "1 1 paper serve\n"
        if args[0] == "exec" and CONTROLLER_PROBE in args:
            if self.containers["paper"]["state"] != "running":
                return ""
            return json.dumps(self.listing)
        if args[:3] == ("inspect", "--format", IDENTITY):
            return json.dumps({"id": args[3], "restarts": int(self.restarts and any("up" in call for call in self.calls))})
        if args == ("inspect", "--format", "{{.State.Status}}", PAPER):
            return self.containers.get("paper", {}).get("state", "")
        if args == ("inspect", "--format", "{{.Config.Image}}", RUNNER):
            return "ghcr.io/qoeop/trade-runtime" + DIGEST + "\n"
        if args[:2] == ("image", "ls"):
            return "\n".join(image["Id"] for image in self.images)
        if args[:2] == ("volume", "ls"):
            return "\n".join(self.volumes)
        if args[:2] in (("image", "rm"), ("volume", "rm")):
            return "removed"
        if args[0] == "compose" and "config" in args:
            return "".join(f"{name} {self.hash}\n" for name in (*setup.FIRST, setup.MARKET_IMPORT))
        if args[0] == "compose" and "up" in args:
            for name in (arg for arg in args[args.index("up") + 1:] if not arg.startswith("-") and arg != "1800"):
                self.containers[name] = {"state": "running", "env": str(self.env.resolve()), "hash": self.hash}
        if args[:2] == ("inspect", "--format"):
            return f"{self.health}\n"
        return ""


class Stale(Engine):
    """An `up` after which paper still runs an earlier definition."""

    def __call__(self, *args: str, check: bool = True) -> str:
        out = super().__call__(*args, check=check)
        if args[0] == "compose" and "up" in args:
            self.containers["paper"]["hash"] = "old"
        return out


class Missing(Engine):
    """A definition whose hashes leave out mcp."""

    def __call__(self, *args: str, check: bool = True) -> str:
        out = super().__call__(*args, check=check)
        if args[0] == "compose" and "config" in args:
            return "".join(line for line in out.splitlines(keepends=True) if not line.startswith("mcp "))
        return out


class Unpulled(Engine):
    """A registry that does not answer."""

    def __call__(self, *args: str, check: bool = True) -> str:
        if args[0] == "pull":
            raise RuntimeError("docker pull failed: connection refused")
        return super().__call__(*args, check=check)


class Dead(Engine):
    """A ledger that exits again whatever starts it, or only the first `deaths` times."""

    def __init__(self, env: Path, deaths: int = -1):
        super().__init__(env)
        self.deaths = deaths

    def __call__(self, *args: str, check: bool = True) -> str:
        out = super().__call__(*args, check=check)
        if args[0] == "compose" and "up" in args and "ledger" in self.containers and self.deaths != 0:
            self.containers["ledger"]["state"] = "exited"
            self.deaths -= 1
            if check:  # `up --wait` exits 1 for it
                raise RuntimeError("docker compose up failed: container trade-ide-ledger-1 exited (1)")
        return out


class SetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        images = tempfile.TemporaryDirectory()  # the image's files, apart from the data directory; unique per run
        self.addCleanup(images.cleanup)
        self.images = Path(images.name)
        self.env = self.data / "deploy" / ".env"
        self.docker = Engine(self.env)
        for patcher in (patch("deploy.update.lifecycle_barrier", lambda command: self.docker.barrier(command)),
                        patch("deploy.update.time.sleep")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def prepare(self, value: dict | None = None, check: bool = False, task: str = "t1") -> tuple[int, dict]:
        image = self.images / task
        image.mkdir(exist_ok=True)
        (image / "compose.yaml").write_text("services: {}\n")
        with redirect_stdout(io.StringIO()) as printed:
            code = setup.main(["check" if check else "prepare", "--data", str(self.data), "--task", task,
                               "--release", json.dumps(value or release()), "--definition", str(image / "compose.yaml")],
                              self.docker)
        return code, json.loads(printed.getvalue().splitlines()[-1])  # what the entry's `prepare` reads

    def ups(self, every: bool = False) -> list[tuple]:
        """The `up` calls that start services and wait on them; with `every`, market-import's unwaited one too."""
        return [call for call in self.docker.calls if call[0] == "compose" and "up" in call
                and (every or call[-1] != setup.MARKET_IMPORT)]

    def test_a_first_install_starts_every_service_with_the_ledger_kept_here(self):
        code, state = self.prepare()
        self.assertEqual((code, state["state"], state["message"]), (0, "done", "first"))
        values = read_env(self.env)
        self.assertEqual((values["TRADE_DATA"], values["TRADE_RESEARCH_ORIGIN"], values["TRADE_UID"]),
                         (str(self.data.resolve()), generation.LOCAL, str(os.getuid())))
        self.assertEqual(values["TRADE_SERVICE_IMAGE"], release()["TRADE_SERVICE_IMAGE"])
        self.assertNotIn("TRADE_BACKUP_MEDIA", values, "not a Mac: the IDE says no disk directory is shared")
        for name in setup.DIRECTORIES:
            self.assertTrue((self.data / name).is_dir(), name)
        self.assertLessEqual({"workspace", "market-scope", "mcp-tmp"}, set(setup.DIRECTORIES),
                             "mcp's, which dockerd would otherwise make as root")
        up, later = self.ups(every=True)
        self.assertEqual(up[-len(setup.FIRST):], setup.FIRST)
        self.assertNotIn(setup.MARKET_IMPORT, up)
        self.assertEqual(later[-3:], ("-d", "--no-deps", setup.MARKET_IMPORT), "it waits for a range: no wait")
        self.assertIn("--profile", up)
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), REVISION)
        self.assertEqual(json.loads((self.data / "deploy" / REVISION / setup.RELEASE).read_text()), release())
        self.assertEqual([step["step"] for step in state["steps"]],
                         ["engine", "disk", "plan", "pull", "start", "ready"])

    def test_a_mac_names_its_disks_as_the_backup_locations_choices_unless_one_is_named(self):
        self.docker.system = "Docker Desktop"
        self.prepare()
        self.assertNotIn("TRADE_BACKUP_MEDIA", read_env(self.env), "Docker Desktop off /Users is no Mac")
        for named, media in (("", "/Volumes"), ("TRADE_BACKUP_MEDIA=/mnt/disks\n", "/mnt/disks")):
            with self.subTest(named=named), patch.object(setup.Path, "is_relative_to", return_value=True):
                shutil.rmtree(self.data / "deploy")
                self.docker.containers.clear()
                self.env.parent.mkdir(parents=True)
                self.env.write_text(named)
                self.assertEqual(self.prepare(task=f"mac-{len(named)}")[1]["message"], "first")
                self.assertEqual(read_env(self.env)["TRADE_BACKUP_MEDIA"], media)

    def test_a_repository_already_named_is_kept(self):
        self.env.parent.mkdir(parents=True)
        self.env.write_text("TRADE_RESEARCH_ORIGIN=https://doltremoteapi.dolthub.com/o/r\n")
        self.prepare()
        self.assertEqual(read_env(self.env)["TRADE_RESEARCH_ORIGIN"], "https://doltremoteapi.dolthub.com/o/r")

    def test_the_same_release_again_starts_what_stopped_even_the_ledger_and_while_paper_runs(self):
        self.prepare()
        self.docker.containers["ledger"]["state"] = "exited"
        self.docker.runners = [RUNNER]
        with patch.object(setup, "Cutover") as cutover:
            code, state = self.prepare(task="t2")
        self.assertEqual((code, state["message"]), (0, "same"))
        cutover.assert_not_called()
        self.assertEqual(len(self.ups()), 2)

    def test_an_update_starts_a_stopped_ledger_on_the_installed_definition_to_compare_its_line(self):
        self.prepare()
        self.docker.containers["ledger"]["state"] = "exited"
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            code, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual((code, state["message"]), (0, "update"))
        first = self.ups()[1]
        self.assertIn(str((self.data / "deploy" / REVISION / "compose.yaml").resolve()), first)
        self.assertEqual(first[-1], "ledger")
        cutover.return_value.assess.assert_called_once()

    def test_a_ledger_that_does_not_start_as_it_stands_is_moved_on_from_never_held_on(self):
        """A broken version's ledger must not hold the machine on it: the next release of the line moves forward
        without reading it, and the one after that still moves when that one's ledger fails too."""
        self.prepare()
        engine, self.docker = self.docker, Dead(self.env)
        self.docker.containers = {"ledger": {"state": "exited", "env": str(self.env.resolve()), "hash": "h1"}}
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            _, state = self.prepare(release("0.8.6", NEWER), task="t2")
            self.assertEqual(state["code"], "SETUP_FAILED", "its own ledger says why")
            self.assertIn("ledger", [step["step"] for step in state["steps"]])
            self.assertEqual(self.ups()[-1][-len(setup.FIRST):], setup.FIRST, "it moved forward to its own definition")
            cutover.return_value.assess.assert_not_called()
            engine.containers = self.docker.containers
            self.docker = engine
            code, state = self.prepare(release("0.8.7", "3" * 40), task="t3")
        self.assertEqual((code, state["message"]), (0, "update"))
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), "3" * 40)

    def test_a_first_install_that_failed_after_writing_its_release_is_resumed(self):
        self.docker = Stale(self.env)
        self.assertEqual(self.prepare()[1]["code"], "SERVICES_FAILED")
        self.docker.__class__ = Engine
        code, state = self.prepare(task="t2")
        self.assertEqual((code, state["message"]), (0, "first"))
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), REVISION)

    def test_an_update_within_the_line_moves_every_service_and_makes_what_it_mounts(self):
        self.prepare()
        self.docker.containers[setup.MARKET_IMPORT] = {"state": "running", "env": str(self.env.resolve()),
                                                       "hash": "h0"}
        self.docker.hash = "h2"
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            code, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual((code, state["message"]), (0, "update"))
        for name in ("market-scope", "mcp-tmp"):  # an install from before a version that mounts them
            (self.data / name).rmdir()
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.assertEqual(self.prepare(release("0.8.7", "3" * 40), task="t3")[0], 0)
        self.assertTrue((self.data / "market-scope").is_dir() and (self.data / "mcp-tmp").is_dir())
        waited, later = self.ups(every=True)[-2:]
        self.assertNotIn(setup.MARKET_IMPORT, waited)
        self.assertEqual(later[-3:], ("-d", "--no-deps", setup.MARKET_IMPORT), "its health may take hours: no wait")
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), "3" * 40)

    def test_nothing_moves_backwards_or_across_a_line(self):
        self.prepare(release("0.8.6", NEWER))
        for value, code in ((release("0.8.5"), "NEWER_INSTALLED"), (release("0.9.0"), "CONFIRM_IN_IDE")):
            with self.subTest(version=value["version"]):
                exit_code, state = self.prepare(value, task=f"t-{value['version']}")
                self.assertEqual((exit_code, state["state"], state["code"]), (2, "refused", code))
                self.assertEqual(os.readlink(self.data / "deploy" / "current"), NEWER)
        self.assertEqual(len(self.ups()), 1)

    def test_a_ledger_of_an_earlier_line_than_the_release_is_the_user_s_to_confirm(self):
        self.prepare()
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "cutover")
            _, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual(state["code"], "CONFIRM_IN_IDE")

    def test_a_later_line_moves_only_on_the_users_confirmation_of_this_very_release(self):
        self.prepare()  # 0.8.5, line v0.8
        later = release("0.9.0", NEWER)
        with self.env.open("a") as file:
            file.write("TRADE_IDE_PORT=8800\n")
        confirmation = self.data / setup.CONFIRMED
        confirmation.parent.mkdir(parents=True, exist_ok=True)
        self.docker.runners = [RUNNER]  # an open Paper run, which only the confirmation ends
        for name, value in (("none", None), ("another version", {"version": "0.9.1", "line": "v0.9", "from_line": "v0.8"}),
                            ("from another line", {"version": "0.9.0", "line": "v0.9", "from_line": "v0.7"})):
            with self.subTest(name), patch.object(setup, "Cutover") as cutover:
                cutover.return_value.pending.return_value = None
                confirmation.unlink(missing_ok=True)
                if value:
                    confirmation.write_text(json.dumps(value))
                _, state = self.prepare(later, task=f"c-{len(name)}")
                self.assertEqual(state["code"], "CONFIRM_IN_IDE")
                self.assertIn("http://127.0.0.1:8800/?confirm=cutover&version=0.9.0", state["message"])
                cutover.return_value.begin.assert_not_called()
                cutover.return_value.run.assert_not_called()
        journal = {"line": "v0.9", "archive": "a"}
        confirmation.write_text(json.dumps({"version": "0.9.0", "line": "v0.9", "from_line": "v0.8",
                                            "confirmed_at": "2026-12-20T00:00:00Z"}))
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.pending.return_value = None
            cutover.return_value.assess.return_value = ({}, "cutover")
            cutover.return_value.begin.return_value = journal
            # Confirmed, it ends open Paper runs (Cutover.seal_paper), and nothing else that works.
            quiet = self.docker.listing
            for number, busy in enumerate(({"replays": ["replay-x"]}, {"comparing": True},
                                           {"listing": {**quiet, "starting": 1}},
                                           {"listing": {**quiet, "states": ["running", "stopping"]}},
                                           {"listing": {"status": 503}})):
                with self.subTest(busy=busy), patch.multiple(self.docker, **busy):
                    self.assertEqual(self.prepare(later, task=f"c-busy-{number}")[1]["code"], "BUSY")
            # A replay begun while the ledger was read.
            cutover.return_value.assess.side_effect = lambda _: setattr(self.docker, "replays", ["replay-x"]) or (
                {}, "cutover")
            self.assertEqual(self.prepare(later, task="c-late")[1]["code"], "BUSY")
            cutover.return_value.begin.assert_not_called()
            cutover.return_value.assess.side_effect, self.docker.replays = None, []
            # A confirmed later line whose ledger is no cutover ends no run, so it waits for them.
            cutover.return_value.assess.return_value = ({}, "same")
            self.assertEqual(self.prepare(later, task="c-same")[1]["code"], "BUSY")
            cutover.return_value.assess.return_value = ({}, "cutover")
            # Taken back in the IDE while the ledger was read.
            given = confirmation.read_text()
            cutover.return_value.assess.side_effect = lambda _: confirmation.unlink() or ({}, "cutover")
            self.assertEqual(self.prepare(later, task="c-back")[1]["code"], "CONFIRM_IN_IDE")
            confirmation.write_text(given)
            cutover.return_value.assess.side_effect = None
            cutover.return_value.begin.assert_not_called()
            # A run that does not seal: the refusal's own code, and the earlier line stays.
            cutover.return_value.begin.side_effect = setup.Refused("PAPER_NOT_SEALED", "run 7")
            self.assertEqual(self.prepare(later, task="c-stuck")[1]["code"], "PAPER_NOT_SEALED")
            self.assertNotEqual(os.readlink(self.data / "deploy" / "current"), NEWER)
            # Resumed from its journal: a run begun since ends only while the confirmation stands.
            cutover.return_value.pending.return_value = {**journal, "phase": "archiving"}
            confirmation.unlink()
            self.assertEqual(self.prepare(later, task="c-resumed")[1]["code"], "BUSY")
            cutover.return_value.run.assert_not_called()
            confirmation.write_text(given)
            cutover.return_value.pending.return_value = None
            cutover.return_value.begin.reset_mock(side_effect=True)
            # A run that ended and cannot resume stays so until it is stopped, as the move does.
            with patch.dict(self.docker.listing, states=["ended"]):
                _, state = self.prepare(later, task="c-yes")
            self.assertTrue(cutover.call_args.kwargs["agreed"]())
            confirmation.unlink()
            self.assertFalse(cutover.call_args.kwargs["agreed"]())
        self.assertEqual((state["state"], state["message"]), ("done", "update"), state)
        cutover.return_value.begin.assert_called_once_with({})
        self.assertEqual(cutover.return_value.run.call_args.args[0], journal)
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), NEWER)

    def test_a_cutover_goes_on_after_an_interruption_with_the_confirmation_archived(self):
        self.prepare()
        journal = {"line": "v0.9", "archive": "a", "phase": "archived"}
        self.docker.health = "unhealthy"  # the new line's ledger as an interrupted cutover left it
        self.docker.calls.clear()
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.pending.return_value = journal
            self.prepare(release("0.9.0", NEWER), task="t2")
        self.assertEqual(cutover.return_value.run.call_args.args[0], journal)
        # The cutover ended (no journal, its confirmation archived), then a later step failed before `current` moved:
        # any release of the new line goes on from there, on a ledger healthy or not, never on the earlier definition.
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), REVISION)
        for health in ("unhealthy", "healthy"):
            self.docker.health = health
            with self.subTest(health), patch.object(setup, "Cutover") as cutover:
                cutover.return_value.pending.return_value = None
                cutover.return_value.assess.return_value = ({}, "same")  # the ledger is of the release's line now
                _, state = self.prepare(release("0.9.1", "3" * 40), task=f"t-{health}")
                self.assertEqual(cutover.return_value.assess.called, health == "healthy", "read where it runs healthy")
                cutover.return_value.run.assert_not_called()
            self.assertNotEqual(state.get("code"), "CONFIRM_IN_IDE")
        self.assertEqual(state["message"], "update", state)
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), "3" * 40)
        self.assertFalse([call for call in self.docker.calls if "up" in call and any(REVISION in arg for arg in call)],
                         "the earlier line's ledger never starts again over the new generation")

    def test_a_further_line_after_a_cutover_that_ended_before_current_moved_reads_the_ledgers_own_line(self):
        self.prepare()
        (self.data / setup.CONFIRMED).write_text(json.dumps({"version": "0.9.0", "line": "v0.9", "from_line": "v0.8"}))
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.pending.return_value = None
            cutover.return_value.assess.return_value = ({}, "cutover")
            cutover.return_value.run.side_effect = lambda journal, base: (self.data / setup.CONFIRMED).unlink()
            cutover.return_value.begin.return_value = {"line": "v0.9", "archive": "a"}
            with patch.object(setup, "compose", side_effect=RuntimeError("stopped after the cutover")):
                self.prepare(release("0.9.0", NEWER), task="t2")
        # The cutover to v0.9 ended (its journal gone, its confirmation archived), `current` still 0.8's: the IDE, on
        # v0.9's ledger, confirms a move to v0.10 from v0.9.
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), REVISION)
        further, revision = release("0.10.0", "4" * 40), "4" * 40
        for confirmation, health, code in ((None, "healthy", "CONFIRM_IN_IDE"),
                                           ({"from_line": "v0.8"}, "healthy", "CONFIRM_IN_IDE"),
                                           ({"from_line": "v0.9"}, "unhealthy", "LEDGER_UNCHECKED"),
                                           ({"from_line": "v0.9"}, "healthy", None)):
            with self.subTest(confirmation=confirmation, health=health), patch.object(setup, "Cutover") as cutover:
                if confirmation:
                    (self.data / setup.CONFIRMED).write_text(json.dumps(
                        {"version": "0.10.0", "line": "v0.10", **confirmation}))
                self.docker.health = health
                self.docker.calls.clear()
                cutover.return_value.pending.return_value = None
                cutover.return_value.assess.return_value = ({}, "cutover")  # the ledger is of v0.9
                cutover.return_value.begin.return_value = {"line": "v0.10", "archive": "b"}
                _, state = self.prepare(further, task=f"t-{health}-{bool(confirmation)}-{len(str(confirmation))}")
                self.assertEqual(state.get("code"), code, state)
                if confirmation is None:
                    self.assertIn("ends the ledger of line v0.9 in use", state["message"], "the line it is on")
                self.assertFalse([call for call in self.docker.calls if "up" in call
                                  and any(REVISION in arg for arg in call)], "never on the earlier line's definition")
                if health == "unhealthy":
                    self.assertTrue([call for call in self.docker.calls if "up" in call and "ledger" in call
                                     and any(NEWER in arg for arg in call)], "started on the ledger's own line's")
        cutover.return_value.begin.assert_called_once()
        cutover.return_value.run.assert_called_once()
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), revision)

    def test_a_cutover_whose_journal_is_left_has_not_crossed_to_its_line(self):
        self.prepare()
        with patch.object(setup, "Cutover") as cutover, \
                patch.object(setup, "compose", side_effect=RuntimeError("its run failed: the journal is kept")):
            cutover.return_value.pending.return_value = None
            cutover.return_value.assess.return_value = ({}, "cutover")
            (self.data / setup.CONFIRMED).write_text(json.dumps({"version": "0.9.0", "line": "v0.9", "from_line": "v0.8"}))
            self.prepare(release("0.9.0", NEWER), task="t2")
        (self.data / "deploy" / setup.generation.JOURNAL).write_text("{}")  # what its `begin` wrote, never run out
        self.docker.health = "unhealthy"
        self.docker.calls.clear()
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.prepare(release("0.8.6", "5" * 40), task="t3")  # of `current`'s line: the journal is not read
        self.assertFalse([call for call in self.docker.calls if "up" in call and any(NEWER in arg for arg in call)],
                         "never the half-moved line's definition outside its cutover")

    def test_a_later_line_is_never_moved_to_on_a_ledger_that_cannot_be_read(self):
        self.prepare()
        (self.data / setup.CONFIRMED).write_text(json.dumps({"version": "0.9.0", "line": "v0.9", "from_line": "v0.8"}))
        self.docker.health = "unhealthy"
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.pending.return_value = None
            _, state = self.prepare(release("0.9.0", NEWER), task="t2")
        self.assertEqual(state["code"], "LEDGER_UNCHECKED")
        cutover.return_value.run.assert_not_called()

    def test_another_manager_s_deployment_is_never_taken_over(self):
        self.docker.containers["ledger"] = {"state": "running", "env": "/Users/me/trade/deploy/.env", "hash": "h"}
        _, state = self.prepare()
        self.assertEqual(state["code"], "NOT_MANAGED_HERE")
        self.assertIn("only the user's to remove", state["message"], "the ledger is in their volume (#6056)")
        self.assertFalse(self.env.exists())
        self.docker.containers["ledger"]["env"] = str(self.env.resolve())  # its directory lost and made again empty
        self.assertIn("is to be restored", self.prepare(task="t1b")[1]["message"])
        self.docker.containers.clear()
        (self.data / "deploy" / "x").mkdir(parents=True)
        (self.data / "deploy" / "current").symlink_to("x")  # a definition the setup container did not install
        _, state = self.prepare(task="t2")
        self.assertEqual(state["code"], "NOT_MANAGED_HERE")
        (self.data / "deploy" / REVISION).mkdir()  # a first install that failed here before it
        (self.data / "deploy" / REVISION / setup.RELEASE).write_text(json.dumps(release()))
        self.assertEqual(self.prepare(release("0.8.6", NEWER), task="t3")[1]["code"], "NOT_MANAGED_HERE")
        self.assertEqual(self.ups(), [])

    def test_a_refused_cutover_leaves_the_env_file_and_the_definition_as_they_were(self):
        self.prepare()
        before = self.env.read_text()
        (self.data / setup.CONFIRMED).write_text(json.dumps({"version": "0.9.0", "line": "v0.9", "from_line": "v0.8"}))
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.pending.return_value = None
            cutover.return_value.assess.return_value = ({}, "cutover")
            cutover.return_value.begin.side_effect = RuntimeError("its repository does not exist on DoltHub")
            _, state = self.prepare(release("0.9.0", NEWER, TRADE_SERVICE_IMAGE="ghcr.io/qoeop/trade-service@sha256:"
                                         + "b" * 64), task="t2")
        cutover.return_value.begin.assert_called_once()
        self.assertEqual(state["code"], "LEDGER_UNCHECKED")
        self.assertEqual(self.env.read_text(), before)
        self.assertFalse((self.data / "deploy" / NEWER).exists())
        self.assertEqual(len(self.ups()), 1)

    def test_a_move_within_the_line_goes_ahead_around_an_open_paper_run(self):
        """The owner, 2026-12-12 (#5290), 「同线内升级不停运行」: on an update, and on one resumed; to a release
        with another runtime image too, as each of v0.9 so far had: the run stays on its own."""
        self.prepare()
        self.docker.runners, self.docker.listing["states"] = [RUNNER], ["running", "sealed"]
        newer = release("0.8.6", NEWER, TRADE_RUNTIME_IMAGE="ghcr.io/qoeop/trade-runtime@sha256:" + "b" * 64)
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.docker.restarts = True
            self.docker.calls.clear()
            _, state = self.prepare(newer, task="t2")
            self.assertEqual(state["code"], "SERVICES_FAILED")
            self.assertIn(RUNNER, state["message"], "a run container that changed is told, never passed over")
            self.docker.restarts = False
            self.docker.calls.clear()
            self.docker.barriers.clear()
            code, state = self.prepare(newer, task="t3")
        self.assertEqual((code, state["message"]), (0, "update"), state)
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), NEWER)
        up = next(index for index, call in enumerate(self.docker.calls) if "up" in call)
        self.assertEqual(len(self.docker.barriers), 1)
        self.assertLess(self.docker.barriers[0], up, "an operation admitted before has finished")
        self.assertFalse([call for call in self.docker.calls if RUNNER in call and "inspect" not in call])

    def test_a_move_interrupted_before_paper_started_again_goes_on_around_its_open_run(self):
        """`up` replaced the controller and waits for the ledger to start it: it lists nothing until a move does."""
        self.prepare()
        self.docker.runners = [RUNNER]
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            for health in ("unhealthy", "healthy"):
                with self.subTest(ledger=health):
                    self.docker.health, self.docker.containers["paper"]["state"] = health, "created"
                    _, state = self.prepare(release("0.8.6", NEWER), task=f"t-{health}")
                    self.assertEqual(state["code"], None if health == "healthy" else "SERVICES_FAILED", state)
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), NEWER)

    def test_a_first_install_resumed_goes_ahead_around_an_open_paper_run(self):
        self.docker.health = "unhealthy"
        self.assertEqual(self.prepare()[1]["code"], "SERVICES_FAILED")
        self.docker.health, self.docker.runners = "healthy", [RUNNER]
        self.assertEqual(self.prepare(task="t2")[1]["message"], "first")

    def test_a_move_waits_for_what_it_would_interrupt(self):
        self.prepare()
        before = self.env.read_text()
        quiet = self.docker.listing
        cases = {
            "a replay": {"replays": ["replay-x-native"]},
            "a comparison": {"comparing": True},
            "a run of another runtime contract": {"runners": [RUNNER], "writes": f"replay-contract@v7 {FORMAT}"},
            "a run of another checkpoint format": {"runners": [RUNNER], "writes": f"{RUNTIME_CONTRACT} other-v1"},
            "a run whose image does not say": {"runners": [RUNNER], "writes": ""},
            "a run starting": {"runners": [RUNNER], "listing": {**quiet, "starting": 1}},
            "a run stopping": {"runners": [RUNNER], "listing": {**quiet, "states": ["running", "stopping"]}},
            "a controller that does not list": {"runners": [RUNNER], "listing": {"status": 502}},
            "a run and a replay": {"runners": [RUNNER], "replays": ["replay-x-native"]},
            "a run Docker cannot ask": {"runners": [RUNNER], "writes": None},
            "a run of another format and a replay": {"runners": [RUNNER], "replays": ["replay-x-native"],
                                                     "writes": f"{RUNTIME_CONTRACT} other-v1"},
            "a run and a comparison": {"runners": [RUNNER], "comparing": True},
            "an ended run being sealed": {"listing": {**quiet, "states": ["ended"]}},
        }
        for number, (name, change) in enumerate(cases.items()):
            with self.subTest(name), patch.multiple(self.docker, **change), patch.object(setup, "Cutover"):
                _, state = self.prepare(release("0.8.6", NEWER), task=f"t-{number}")
                self.assertEqual(state["code"], "BUSY", state)
                # An open run is named only when it holds the move, and then as the user's to stop: one without an
                # end never ends by itself, and what does is waited for.
                message, held = state["message"], change.get("writes") is not None
                self.assertEqual((RUNNER in message, "ask the user to stop them" in message), (held, held), message)
                self.assertEqual("one that stays so did not resume" in message, bool({"starting", "states"} & {
                    key for key, value in change.get("listing", {}).items() if value != quiet.get(key)}), message)
                self.assertEqual("prepare again once they end" in message, not held or "replays" in change)
        # One that began while the ledger was read, or by the time the lifecycle lock was free.
        with self.subTest("a replay meanwhile"), patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.side_effect = lambda _: setattr(self.docker, "replays", ["replay-x"]) or (
                {}, "same")
            self.assertEqual(self.prepare(release("0.8.6", NEWER), task="late-1")[1]["code"], "BUSY")
            self.docker.replays = []
        for number, (first, late) in enumerate((
                ({"runners": [RUNNER]}, {"listing": {**quiet, "states": ["stopping"]}}),
                ({}, {"listing": {**quiet, "starting": 1}}),
                ({"writes": "other"}, {"runners": [RUNNER]}),
                ({}, {"replays": ["replay-x-native"]}))):
            with self.subTest("by the lock", late=late), patch.object(setup, "Cutover") as cutover, \
                    patch.multiple(self.docker, **{"runners": [], "replays": [], "listing": quiet, **first}):
                cutover.return_value.assess.return_value = ({}, "same")
                self.docker.after_barrier = lambda late=late: self.docker.__dict__.update(late)
                self.assertEqual(self.prepare(release("0.8.6", NEWER), task=f"late-{number + 2}")[1]["code"], "BUSY")
        with self.subTest("a controller that restarts"), patch.object(setup, "Cutover"):
            self.docker.after_barrier = lambda: None
            self.docker.containers["paper"]["state"] = "restarting"
            self.assertEqual(self.prepare(release("0.8.6", NEWER), task="late-9")[1]["code"], "BUSY")
        self.assertEqual(len(self.ups()), 1)
        self.assertEqual(self.env.read_text(), before)

    def test_a_move_removes_the_images_it_moved_off_and_nothing_of_another_project(self):
        self.prepare()
        old = "ghcr.io/qoeop/trade-service@sha256:" + "0" * 64
        self.docker.images = [{"Id": "sha256:old", "RepoTags": [], "RepoDigests": [old]},
                              {"Id": "sha256:ledger", "RepoTags": [], "RepoDigests": [old]},
                              {"Id": "sha256:other", "RepoTags": ["postgres:17"], "RepoDigests": []},
                              {"Id": "sha256:unnamed", "RepoTags": [], "RepoDigests": []}]
        self.docker.mounted, self.docker.volumes = ["ours"], ["ours", "another-project-s"]
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            _, state = self.prepare(release("0.8.6", NEWER), task="t2")
            removed = [call for call in self.docker.calls if call[1:2] == ("rm",) or call[0] == "rm"]
            self.assertEqual(removed, [("volume", "rm", "ours"), ("image", "rm", old)])
            self.assertEqual([step["step"] for step in state["steps"]][-2:], ["clean", "ready"])
            with patch.object(setup, "clean", side_effect=RuntimeError("a container went meanwhile")):
                self.assertEqual(self.prepare(release("0.8.7", "3" * 40), task="t3")[1]["message"], "update",
                                 "the release is installed whatever is left to remove")

    def test_check_changes_nothing(self):
        code, state = self.prepare(check=True)
        self.assertEqual((code, state["message"]), (0, "first"))
        self.assertFalse(self.env.exists())
        self.assertFalse((self.data / "deploy" / "current").exists())
        self.assertEqual(self.ups(), [])

    def test_a_service_that_did_not_take_the_definition_leaves_current_as_it_was(self):
        self.docker = Stale(self.env)
        code, state = self.prepare()
        self.assertEqual((code, state["code"]), (2, "SERVICES_FAILED"))
        self.assertFalse((self.data / "deploy" / "current").exists())

    def test_a_service_the_definition_does_not_name_or_that_is_not_running_is_not_ready(self):
        self.docker = Missing(self.env)
        self.assertEqual(self.prepare()[1]["code"], "SERVICES_FAILED")
        self.assertFalse((self.data / "deploy" / "current").exists())

    def test_an_unreadable_release_still_says_why(self):
        image = self.images / "broken"
        image.mkdir()
        (image / "compose.yaml").write_text("services: {}\n")
        with redirect_stdout(io.StringIO()) as printed:
            code = setup.main(["prepare", "--data", str(self.data), "--task", "t1", "--release", "{}",
                               "--definition", str(image / "compose.yaml")], self.docker)
        state = json.loads(printed.getvalue().splitlines()[-1])
        self.assertEqual((code, state["state"], state["code"]), (2, "refused", "RELEASE_UNREADABLE"))

    def test_the_same_release_never_moves_services_an_unfinished_newer_update_left(self):
        self.prepare()
        self.docker.containers["paper"]["hash"] = "newer"  # a newer session's update stopped partway
        _, state = self.prepare(task="t2")
        self.assertEqual(state["code"], "UPDATE_UNFINISHED")
        self.assertEqual(len(self.ups()), 1, "nothing moved back")

    def test_the_same_release_never_moves_back_an_unfinished_update_of_the_same_definition(self):
        """A patch release often keeps compose.yaml: only the env file's images tell the two apart."""
        self.prepare()
        for key in ("TRADE_IDE_IMAGE", "TRADE_SERVICE_IMAGE", "TRADE_RUNTIME_IMAGE"):
            with self.subTest(key):
                installed = read_env(self.env)[key]
                write_env(self.env, {key: installed.replace("a" * 64, "b" * 64)})
                _, state = self.prepare(task=f"t-{key}")
                self.assertEqual(state["code"], "UPDATE_UNFINISHED")
                self.assertIn(key, state["message"])
                self.assertEqual(len(self.ups()), 1, "nothing moved back")
                write_env(self.env, {key: installed})

    def test_an_update_whose_ledger_did_not_start_on_the_new_definition_goes_on_from_that_release(self):
        """It wrote the env file after its checks passed; the next session of that release starts it, and one of
        the release before refuses rather than move it back."""
        self.prepare()
        self.docker.hash = "h2"
        newer = release("0.8.6", NEWER, TRADE_SERVICE_IMAGE="ghcr.io/qoeop/trade-service@sha256:" + "b" * 64)
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.docker.health = "unhealthy"  # the new ledger keeps restarting
            self.assertEqual(self.prepare(newer, task="t2")[1]["code"], "SERVICES_FAILED")
            self.docker.containers["ledger"]["state"] = "restarting"
            self.assertEqual(self.prepare(task="t3")[1]["code"], "UPDATE_UNFINISHED")
            self.docker.health = "healthy"
            cutover.reset_mock()
            code, state = self.prepare(newer, task="t4")
        self.assertEqual((code, state["message"]), (0, "update"))
        cutover.assert_not_called()  # its line was compared before the env file moved
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), NEWER)

    def test_a_later_release_goes_on_from_an_earlier_update_that_did_not_finish(self):
        """N to N+1 failed after writing the env file and the N+1 ledger keeps restarting; N+2 is out. Its session
        must move forward, not refuse for a ledger only that update stopped, and still run its own
        checks of the ledger, where it stands: nothing moves back to N first."""
        self.prepare()
        self.docker.hash = "h2"
        middle = release("0.8.6", NEWER, TRADE_SERVICE_IMAGE="ghcr.io/qoeop/trade-service@sha256:" + "b" * 64)
        latest = release("0.8.7", "3" * 40, TRADE_SERVICE_IMAGE="ghcr.io/qoeop/trade-service@sha256:" + "c" * 64)
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.docker.health = "unhealthy"
            self.assertEqual(self.prepare(middle, task="t2")[1]["code"], "SERVICES_FAILED")
            self.docker.containers["ledger"]["state"] = "restarting"
            self.docker.health = "healthy"
            cutover.reset_mock()
            seen = []
            cutover.return_value.assess.side_effect = lambda running: seen.append(
                (running["ledger"]["state"], read_env(self.env)["TRADE_SERVICE_IMAGE"])) or ({}, "same")
            code, state = self.prepare(latest, task="t3")
        self.assertEqual((code, state["message"]), (0, "update"))
        self.assertEqual(seen, [("running", middle["TRADE_SERVICE_IMAGE"])], "its own checks, the ledger as it stands")
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), "3" * 40)
        self.assertEqual(read_env(self.env)["TRADE_SERVICE_IMAGE"], latest["TRADE_SERVICE_IMAGE"])

    def test_a_later_release_refuses_what_its_own_checks_refuse_after_an_unfinished_update(self):
        self.prepare()
        middle = release("0.8.6", NEWER, TRADE_SERVICE_IMAGE="ghcr.io/qoeop/trade-service@sha256:" + "b" * 64)
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.docker.health = "unhealthy"
            self.assertEqual(self.prepare(middle, task="t2")[1]["code"], "SERVICES_FAILED")
            self.docker.health = "healthy"
            cutover.return_value.assess.side_effect = RuntimeError("the ledger's schema generation changes")
            _, state = self.prepare(release("0.8.7", "3" * 40), task="t3")
        self.assertEqual(state["code"], "LEDGER_UNCHECKED")
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), REVISION)

    def test_after_an_unfinished_update_whose_ledger_does_not_start_a_later_release_still_moves_and_none_back(self):
        """N to N+1 failed after writing the env file and the ledger does not start on N+1's definition (say N+1 is
        withdrawn): N+2 moves forward from it, N refuses to move it back."""
        self.prepare()
        self.docker.hash = "h2"
        middle = release("0.8.6", NEWER, TRADE_SERVICE_IMAGE="ghcr.io/qoeop/trade-service@sha256:" + "b" * 64)
        latest = release("0.8.7", "3" * 40, TRADE_SERVICE_IMAGE="ghcr.io/qoeop/trade-service@sha256:" + "c" * 64)
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.docker.health = "unhealthy"
            self.assertEqual(self.prepare(middle, task="t2")[1]["code"], "SERVICES_FAILED")
            self.docker.health = "healthy"
            engine = self.docker
            self.docker = Dead(self.env)
            self.docker.containers, self.docker.hash = engine.containers, "h2"
            self.docker.containers["ledger"]["state"] = "exited"
            self.assertEqual(self.prepare(task="t3")[1]["code"], "UPDATE_UNFINISHED")
            self.assertEqual(read_env(self.env)["TRADE_SERVICE_IMAGE"], middle["TRADE_SERVICE_IMAGE"])
            cutover.reset_mock()
            # Its ledger, on N+1's definition, does not start; N+2 moves on and its own ledger runs.
            self.docker = Dead(self.env, deaths=1)
            self.docker.containers, self.docker.hash = engine.containers, "h3"
            code, state = self.prepare(latest, task="t4")
        self.assertEqual((code, state["message"]), (0, "update"))
        cutover.return_value.assess.assert_not_called()
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), "3" * 40)

    def test_no_ledger_is_made_only_to_be_read(self):
        """Without a ledger container or its data there is nothing to read: its first start is this release's own."""
        self.prepare()
        del self.docker.containers["ledger"]
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "first")
            self.assertEqual(self.prepare(release("0.8.6", NEWER), task="t2")[0], 0)
        self.assertNotEqual(self.ups()[1][-1], "ledger")

    def test_a_missing_ledger_container_is_started_as_the_env_file_names_it(self):
        self.prepare()
        del self.docker.containers["ledger"]
        (self.data / "dolt").mkdir(exist_ok=True)
        (self.data / "dolt" / "service.json").write_text("{}")  # its data is kept
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            code, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual((code, state["message"]), (0, "update"))
        self.assertEqual(self.ups()[1][-1], "ledger")

    def test_a_first_install_that_did_not_finish_is_moved_on_from_only_forward_and_within_its_line(self):
        self.docker.health = "unhealthy"
        self.assertEqual(self.prepare(release("0.8.6", NEWER))[1]["code"], "SERVICES_FAILED")
        self.docker.health = "healthy"
        (self.data / "dolt").mkdir(exist_ok=True)
        (self.data / "dolt" / "service.json").write_text("{}")  # the ledger it started
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.assertEqual(self.prepare(release("0.9.0", "3" * 40), task="t2")[1]["code"], "CONFIRM_IN_IDE")
            cutover.return_value.assess.assert_not_called()
            code, state = self.prepare(release("0.8.7", "3" * 40), task="t4")
        self.assertEqual((code, state["message"]), (0, "update"))
        cutover.return_value.assess.assert_called_once()
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), "3" * 40)

    def test_a_resumed_update_still_checks_a_ledger_that_runs_healthy(self):
        """Its first try may have moved on from a ledger it could not read: a healthy one is read before the move."""
        self.prepare()
        newer = release("0.8.6", NEWER, TRADE_SERVICE_IMAGE="ghcr.io/qoeop/trade-service@sha256:" + "b" * 64)
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.docker.health = "unhealthy"
            self.assertEqual(self.prepare(newer, task="t2")[1]["code"], "SERVICES_FAILED")
            self.docker.health = "healthy"
            cutover.reset_mock()
            cutover.return_value.assess.side_effect = RuntimeError("a schema change within the line")
            _, state = self.prepare(newer, task="t3")
        self.assertTrue(any(step.get("resumed") for step in state["steps"]) or state["code"] == "LEDGER_UNCHECKED")
        self.assertEqual(state["code"], "LEDGER_UNCHECKED")

    def test_an_older_release_of_the_line_takes_on_a_first_install_that_did_not_finish(self):
        """The release whose first install failed may be withdrawn: nothing was installed, so the release the entry
        does start, of the same line, takes it on."""
        self.docker.health = "unhealthy"
        self.assertEqual(self.prepare(release("0.8.6", NEWER))[1]["code"], "SERVICES_FAILED")
        self.docker.health = "healthy"
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            code, state = self.prepare(release("0.8.5"), task="t2")
        self.assertEqual((code, state["message"]), (0, "update"))
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), REVISION)

    def test_a_ledger_that_runs_but_never_turns_healthy_is_moved_on_from(self):
        self.prepare()
        self.docker.health = "unhealthy"  # hung: it keeps running, and compose's wait gives up
        with patch.object(setup, "Cutover") as cutover:
            _, state = self.prepare(release("0.8.6", NEWER), task="t2")
        cutover.return_value.assess.assert_not_called()
        self.assertIn("ledger", [step["step"] for step in state["steps"]])
        self.assertEqual(state["code"], "SERVICES_FAILED", "its own ledger says why")

    def test_an_update_never_moves_back_a_newer_unfinished_one(self):
        self.prepare()
        newest = release("0.8.7", "3" * 40, TRADE_SERVICE_IMAGE="ghcr.io/qoeop/trade-service@sha256:" + "c" * 64)
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.docker.health = "unhealthy"
            self.assertEqual(self.prepare(newest, task="t2")[1]["code"], "SERVICES_FAILED")
            self.docker.health = "healthy"
            _, state = self.prepare(release("0.8.6", NEWER), task="t3")
        self.assertEqual(state["code"], "UPDATE_UNFINISHED")
        self.assertEqual(read_env(self.env)["TRADE_SERVICE_IMAGE"], newest["TRADE_SERVICE_IMAGE"])

    def test_an_update_whose_ledger_line_cannot_be_read_is_refused(self):
        self.prepare()
        del self.docker.containers["ledger"]
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.side_effect = RuntimeError("the ledger has data but no container")
            _, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual((state["state"], state["code"]), ("refused", "LEDGER_UNCHECKED"))

    def test_a_ledger_this_setup_did_not_install_is_not_taken_over(self):
        (self.data / "dolt").mkdir()
        (self.data / "dolt" / "service.json").write_text("{}")
        _, state = self.prepare()
        self.assertEqual(state["code"], "NOT_MANAGED_HERE")
        self.assertFalse(self.env.exists())

    def test_an_update_whose_images_do_not_pull_leaves_the_env_file_as_it_was(self):
        self.prepare()
        before = self.env.read_text()
        self.docker = Unpulled(self.env)
        self.docker.containers = {name: {"state": "running", "env": str(self.env.resolve()), "hash": "h1"}
                                  for name in setup.FIRST}
        _, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual(state["state"], "failed")
        self.assertEqual(self.env.read_text(), before)
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), REVISION)

    def test_a_failed_start_keeps_the_error_after_its_progress_lines(self):
        class Unstarted(Engine):
            def __call__(self, *args: str, check: bool = True) -> str:
                if args[0] == "compose" and "up" in args:
                    raise RuntimeError("docker compose up failed: " + " Container x Started \n" * 200
                                       + "Error response from daemon: the cause")
                return super().__call__(*args, check=check)

        self.docker = Unstarted(self.env)
        _, state = self.prepare()
        self.assertEqual(state["code"], "SETUP_FAILED")
        self.assertLessEqual(len(state["message"]), 2000)
        self.assertTrue(state["message"].startswith("RuntimeError: docker compose up failed"))
        self.assertTrue(state["message"].endswith("the cause"), "the error that says why is kept")

    def test_the_services_memory_limits_follow_the_engine_and_the_users_own_variable_wins(self):
        gib = 2**30
        sized = {engine: [int(size[:-1]) / 1024 for size in setup.limits(int(engine * gib)).values()]
                 for engine in (8, 15.6, 32, 64, 98.05)}  # ledger, mcp, market-import in GiB
        self.assertEqual(sized, {8: [2, 4, 3], 15.6: [3.75, 4, 3], 32: [8, 8, 4], 64: [16, 16, 8],
                                 98.05: [24.5, 24.5, 12.25]})
        self.assertLessEqual(sum(sized[15.6]) + 0.25 + 1, 15.6 - 3.5, "beside Docker's own and an exploration's stage")
        self.assertEqual(setup.limits(None), {}, "an engine that names no memory: the definition's own sizes")
        self.docker.memory = 32 * gib
        _, state = self.prepare()
        self.assertEqual(read_env(self.env)["TRADE_SIZED_LEDGER_MEMORY"], "8192m")
        self.assertNotIn("note", state["steps"][0])
        with self.env.open("a") as env:
            env.write("TRADE_MCP_MEMORY=6g\n")
        self.docker.memory, self.docker.hash = 12 * gib, "h2"
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            code, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual(code, 0)
        self.assertIn("under the smallest supported 15 GiB", state["steps"][0]["note"])
        values = read_env(self.env)
        self.assertEqual((values["TRADE_SIZED_LEDGER_MEMORY"], values["TRADE_SIZED_MCP_MEMORY"],
                          values["TRADE_MCP_MEMORY"]), ("3072m", "4096m", "6g"), "the engine shrank; the user's stays")

    def test_a_task_id_is_checked_before_anything(self):
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()), \
                patch("sys.stderr", new_callable=io.StringIO):
            setup.main(["prepare", "--data", str(self.data), "--task", "../x"], self.docker)

    def test_an_engine_the_images_are_not_built_for_is_refused(self):
        self.docker.architecture = "armv7l"
        _, state = self.prepare()
        self.assertEqual(state["code"], "ENGINE_UNSUPPORTED")

    def test_only_a_whole_release_of_three_images_by_digest_is_read(self):
        for value in (release(line="v0.9"), {**release(), "extra": 1}, release(TRADE_IDE_IMAGE="ide:latest"),
                      release(TRADE_IDE_IMAGE="ghcr.io/qoeop/trade-service" + DIGEST), release(revision="main")):
            with self.subTest(value=value), tempfile.NamedTemporaryFile("w", suffix=".json") as file:
                file.write(json.dumps(value))
                file.flush()
                with self.assertRaises(setup.Refused):
                    setup.release_of(Path(file.name))


if __name__ == "__main__":
    unittest.main()
