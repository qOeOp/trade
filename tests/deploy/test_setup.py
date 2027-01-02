"""If this fails, the setup container (deploy/setup.py) could install over another manager's deployment, move a
machine backwards or across a version line without the user, interrupt Paper or a replay, or report a move
that did not happen. Docker is a stand-in; nothing here reaches a host."""

from contextlib import contextmanager, redirect_stdout
from functools import partial
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from deploy import generation, setup
from deploy.images import write_env
from deploy.names import EARLIER, PROJECT, container
from deploy.paper_host import CONTROLLER_PROBE
from deploy.release_host import IDENTITY
from deploy.update import FIRST_START, HELPER, read_env
from engine.config import RUNTIME_CONTRACT
from engine.paper_checkpoint import FORMAT
from entry import docker_api

DIGEST = "@sha256:" + "a" * 64
REVISION, NEWER = "1" * 40, "2" * 40
RUNNER = "trade-paper-7-runner"
STARTED = ["docker-api", "ide", "ledger", "live", "mcp", "paper"]  # what `definition` names beside market-import
MOUNTED = ("dolt", "dolt/paper", "market-scope", "mcp-tmp", "workspace")


def definition(*more: str, mounts: tuple[str, ...] = MOUNTED) -> str:
    """A compose.yaml of STARTED, market-import and `more`, whose mcp mounts `mounts`, a child before its parent."""
    binds = [{"type": "bind", "source": source} for source in (
        "/var/run/docker.sock", *(f"${{TRADE_DATA}}/{name}" for name in reversed(mounts)))]
    return json.dumps({"services": {**{name: {} for name in ("market-import", *STARTED, *more)},
                                    "mcp": {"volumes": [{"type": "volume", "source": "trade-market-import"}, *binds]}}})


def release(version: str = "0.8.5", revision: str = REVISION, **changed) -> dict:
    """A release whose images are its own, as every version's are: each carries its revision."""
    digest = "@sha256:" + (revision * 2)[:64]
    return {"version": version, "revision": revision, "line": generation.line(version),
            "TRADE_IDE_IMAGE": "ghcr.io/qoeop/trade-ide" + digest,
            "TRADE_SERVICE_IMAGE": "ghcr.io/qoeop/trade-service" + digest,
            "TRADE_RUNTIME_IMAGE": "ghcr.io/qoeop/trade-runtime" + digest, **changed}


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
        self.project = PROJECT  # whose the containers are
        self.barriers: list[int] = []  # the calls made before each take of Paper's lifecycle lock
        self.after_barrier = lambda: None
        self.broken = ""  # the revision whose definition's ledger exits again when it is started
        self.lines: dict[str, str] = {}  # service image: the line its code names
        self.first: dict | None = None  # what the ledger's first start answers, None once it serves
        self.proxy = "running"  # docker-api's container
        self.refused = ""  # why Compose takes no definition
        self.helpers: list[str] = []  # a killed move's, made and never started

    @contextmanager
    def barrier(self, command: list[str]):
        self.barriers.append(len(self.calls))
        yield lambda: None
        self.after_barrier()

    def inspect(self, kind: str, ids: list[str]) -> list[dict]:
        if kind == "image":
            return self.images
        return [{"Name": f"/{container(name, self.project)}", "State": {"Status": item["state"]}, "Image": f"sha256:{name}",
                 "Mounts": [{"Type": "volume", "Name": volume} for volume in self.mounted if name == "ledger"],
                 "Config": {"Labels": {"com.docker.compose.project": self.project,
                                       "com.docker.compose.service": name,
                                       "com.docker.compose.config-hash": item["hash"],
                                       "com.docker.compose.project.environment_file": item["env"],
                                       "com.docker.compose.project.config_files": item.get("file", "")}}}
                for name, item in self.containers.items() if name in ids]

    def result(self, *args: str) -> SimpleNamespace:
        """An open run's own image, asked what it writes; Docker fails while `writes` is None."""
        self.known(args)
        if FIRST_START in args:
            return SimpleNamespace(returncode=int(self.first is None), stdout=json.dumps(self.first), stderr="")
        return SimpleNamespace(returncode=int(self.writes is None), stdout=self.writes or "", stderr="Cannot connect to the Docker daemon")

    def known(self, args: tuple[str, ...]) -> None:
        """Only the containers of the project in place are there to be named."""
        if self.project == EARLIER and (wrong := {container(name) for name in STARTED} & {*args}):
            raise AssertionError(f"docker {' '.join(args)[:200]}: {wrong} of the new project, which has none yet")

    def __call__(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        self.known(args)
        if args[:1] == ("info",):
            return json.dumps({"OSType": "linux", "Architecture": self.architecture, "MemTotal": self.memory, "NCPU": 4,
                               "OperatingSystem": self.system})
        if args[:2] == ("ps", "-aq") and f"label={HELPER}" in args:
            return "\n".join(self.helpers)
        if args == ("inspect", "--format", "{{.State.Status}}", container("docker-api", self.project)):
            return self.proxy
        if args[:2] == ("ps", "-aq"):
            return "\n".join(self.containers) if args[-1] in (
                "-aq", f"label=com.docker.compose.project={self.project}") else ""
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
            answers = self.containers.get("ledger", {}).get("state") == "running"  # it reads its runs in the ledger (#6389)
            return json.dumps(self.listing if answers else {"status": None, "error": "TimeoutError"})
        if args[:3] == ("inspect", "--format", IDENTITY):
            return json.dumps({"id": args[3], "restarts": int(self.restarts and any("up" in call for call in self.calls))})
        if args[:3] == ("inspect", "--format", "{{.State.Status}}"):
            return self.containers.get({container(name, self.project): name for name in ("paper", "ledger")}[args[3]], {}).get("state", "")
        if args == ("inspect", "--format", "{{.RestartCount}}", container("ledger", self.project)):
            return "0"
        if args == ("inspect", "--format", "{{.Config.Image}}", RUNNER):
            return "ghcr.io/qoeop/trade-runtime" + DIGEST + "\n"
        if args[:2] == ("image", "ls"):
            return "\n".join(image["Id"] for image in self.images)
        if args[0] == "run" and generation.ORIGIN in args:
            return json.dumps({"line": self.lines[args[args.index(generation.ORIGIN) - 2]]})
        if args[:2] == ("volume", "ls"):
            return "\n".join(self.volumes)
        if args[:2] == ("image", "rm"):
            self.images = [image for image in self.images if not {*args[2:]} & {*image["RepoTags"], *image["RepoDigests"]}]
        if args[0] == "compose" and "config" in args:
            named = read_env(Path(args[4]))
            if self.refused or not {*setup.IMAGES, "TRADE_UID", "TRADE_GID", "TRADE_DATA"} <= named.keys():
                raise RuntimeError(f"docker compose config failed: {self.refused or 'a required variable has no value'}")
            text = Path(args[6]).read_text().replace("${TRADE_DATA}", named["TRADE_DATA"])
            return text if args[-1] == "json" else "".join(f"{name} {self.hash}\n" for name in json.loads(text)["services"])
        if args[0] == "compose" and "up" in args:
            for name in (arg for arg in args[args.index("up") + 1:] if not arg.startswith("-") and arg != "1800"):
                self.containers[name] = {"state": "running", "env": str(self.env.resolve()), "hash": self.hash,
                                         "file": args[args.index("-f") + 1]}
            if self.broken and any(self.broken in arg for arg in args) and "ledger" in args:
                self.containers["ledger"]["state"] = "exited"
                if check:  # `up --wait` exits 1 for it
                    raise RuntimeError("docker compose up failed: container atelier-ledger exited (1)")
        if args[:2] == ("inspect", "--format"):
            return f"{self.health}\n"
        return ""


class Stale(Engine):
    """An `up` after which paper still runs an earlier definition."""

    def __call__(self, *args: str, check: bool = True) -> str:
        out = super().__call__(*args, check=check)
        if args[0] == "compose" and "up" in args and "paper" in args:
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

    def prepare(self, value: dict | None = None, check: bool = False, task: str = "t1",
                text: str = definition()) -> tuple[int, dict]:
        image = self.images / task
        image.mkdir(exist_ok=True)
        (image / "compose.yaml").write_text(text)
        with redirect_stdout(io.StringIO()) as printed:
            code = setup.main(["check" if check else "prepare", "--data", str(self.data), "--task", task,
                               "--release", json.dumps(value or release()), "--definition", str(image / "compose.yaml")],
                              self.docker)
        return code, json.loads(printed.getvalue().splitlines()[-1])  # what the entry's `prepare` reads

    def left(self, line: str, phase: str = "archiving") -> dict:
        """The journal of a cutover to `line` that did not end, as its `begin` writes it."""
        journal = {"revision": NEWER, "line": line, "archive": f"20261224T000000Z-{NEWER[:12]}", "phase": phase,
                   "market": None, "origin": generation.LOCAL}
        (self.data / "deploy" / generation.JOURNAL).write_text(json.dumps(journal))
        return journal

    def ups(self, every: bool = False) -> list[tuple]:
        """The `up` calls that start services and wait on them, the ledger's alone too; with `every`, market-import's unwaited one."""
        return [call for call in self.docker.calls if call[0] == "compose" and "up" in call
                and ("--wait" in call or call[-1] == "ledger" or every and call[-1] == setup.MARKET_IMPORT)]

    def test_a_first_install_starts_every_service_with_the_ledger_kept_here(self):
        code, state = self.prepare()
        self.assertEqual((code, state["state"], state["message"]), (0, "done", "first"))
        values = read_env(self.env)
        self.assertEqual((values["TRADE_DATA"], values["TRADE_RESEARCH_ORIGIN"], values["TRADE_UID"]),
                         (str(self.data.resolve()), generation.LOCAL, str(os.getuid())))
        self.assertEqual(values["TRADE_SERVICE_IMAGE"], release()["TRADE_SERVICE_IMAGE"])
        self.assertNotIn("TRADE_BACKUP_MEDIA", values, "not a Mac: the IDE says no disk directory is shared")
        for name in MOUNTED:
            self.assertEqual((self.data / name).stat().st_mode & 0o777, 0o700, f"{name}: dockerd would make it as root")
        self.assertEqual({path.name for path in self.data.iterdir()}, {"deploy", "dolt", "market-scope", "mcp-tmp", "workspace"})
        up, later = self.ups(every=True)
        self.assertEqual([*up[-len(STARTED):]], STARTED)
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
        cutover.return_value.assess.assert_not_called()
        self.assertEqual(len(self.ups()), 2)

    def test_the_memory_caps_are_sized_by_an_install_and_an_update_alone(self):
        """On the version in use new caps would recreate the ledger and mcp, whose replays run: nothing asked first."""
        def sized(cap: str):
            return patch.object(setup, "limits", lambda memory: {"TRADE_SIZED_LEDGER_MEMORY": cap})
        with sized("2048m"):
            self.prepare()
        with sized("4096m"):
            self.assertEqual(self.prepare(task="t2")[1]["message"], "same")
            self.assertEqual(read_env(self.env)["TRADE_SIZED_LEDGER_MEMORY"], "2048m")
            with patch.object(setup, "Cutover") as cutover:
                cutover.return_value.assess.return_value = ({}, "same")
                self.assertEqual(self.prepare(release("0.8.6", NEWER), task="t3")[1]["message"], "update")
        self.assertEqual(read_env(self.env)["TRADE_SIZED_LEDGER_MEMORY"], "4096m")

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

    def test_an_update_starts_and_mounts_what_its_own_definition_adds(self):
        self.prepare()
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            self.assertEqual(self.prepare(release("0.8.6", NEWER), task="t2", text=definition(
                "added", mounts=(*MOUNTED, "added/deeper")))[1]["message"], "update")
        self.assertIn("added", self.ups()[-1])
        self.assertTrue((self.data / "added" / "deeper").is_dir())

    def test_a_definition_compose_refuses_stops_the_move_before_anything_is_written_or_stopped(self):
        self.docker.refused = "invalid hostPort: abc"
        code, state = self.prepare()
        self.assertEqual((code, state["state"]), (1, "failed"))
        self.assertIn("invalid hostPort: abc", state["message"])
        self.assertEqual([*self.data.iterdir()], [], "a first install")
        self.docker.refused = ""
        self.prepare()
        (self.data / setup.CONFIRMED).write_text(json.dumps({"version": "0.9.0", "line": "v0.9", "from_line": "v0.8"}))
        self.docker.containers["ledger"]["state"] = "exited"  # an update would start it first
        self.docker.refused = "invalid hostPort: abc"
        before = {path: path.read_text() for path in self.data.rglob("*") if path.is_file()}
        for later in (release("0.8.6", NEWER), release("0.9.0", NEWER)):
            with self.subTest(later["version"]), patch.object(setup, "Cutover") as cutover:
                self.docker.calls.clear()
                self.assertIn("invalid hostPort: abc", self.prepare(later, task=later["version"])[1]["message"])
                self.assertFalse({"up", "stop", "start", "rm", "pull"} & {word for call in self.docker.calls for word in call})
                cutover.return_value.begin.assert_not_called()
                self.assertEqual({path: path.read_text() for path in self.data.rglob("*") if path.is_file()}, before)

    def test_a_ledger_of_an_earlier_line_than_the_release_is_the_user_s_to_confirm(self):
        self.prepare()
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "cutover")
            _, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual(state["code"], "CONFIRM_IN_IDE")

    def test_a_refusal_says_which_line_goes_on(self):
        """#6353: with the services down the entry knows the installed line from this alone."""
        self.assertIsNone(self.prepare(check=True)[1]["line"])
        self.prepare()
        self.docker.containers.clear()
        state = self.prepare(release("0.10.0", NEWER), task="t2")[1]
        self.assertEqual((state["code"], state["line"]), ("CONFIRM_IN_IDE", "v0.8"))
        agreed = self.data / setup.CONFIRMED
        agreed.write_text(json.dumps({"version": "0.10.0", "line": "v0.10", "from_line": "v0.8"}))
        with patch.object(self.docker, "replays", ["replay-x"]):
            state = self.prepare(release("0.10.0", NEWER), task="t2b")[1]
        self.assertEqual((state["code"], state["line"]), ("BUSY", "v0.10"), "the user's confirmed move is what goes on")
        agreed.unlink()
        archive = self.left("v0.9")["archive"]
        self.assertEqual(self.prepare(release("0.10.0", NEWER), task="t3")[1]["line"], "v0.8", "nothing archived yet")
        self.left("v0.9")
        (self.data / generation.ARCHIVE / archive).mkdir(parents=True)
        self.docker.lines = {release("0.10.0", NEWER)["TRADE_SERVICE_IMAGE"]: "v0.10"}
        state = self.prepare(release("0.10.0", NEWER), task="t4")[1]
        self.assertEqual((state["code"], state["line"]), ("LEDGER_UNCHECKED", "v0.9"), "a cutover only its line ends")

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
            # Resumed from its journal with nothing archived: only while the confirmation stands.
            cutover.return_value.pending.return_value = self.left("v0.9")
            confirmation.unlink()
            self.assertEqual(self.prepare(later, task="c-resumed")[1]["code"], "CONFIRM_IN_IDE")
            cutover.return_value.run.assert_not_called()
            confirmation.write_text(given)
            (self.data / "deploy" / generation.JOURNAL).unlink()
            cutover.return_value.pending.return_value = None
            cutover.return_value.begin.reset_mock(side_effect=True)
            # A run that ended and cannot resume stays so until it is stopped, as the move does.
            with patch.dict(self.docker.listing, states=["ended"]):
                # What the cutover must tell the user is in the state the entry reads, not only in the container's log.
                cutover.return_value.run.side_effect = lambda *given: cutover.call_args.kwargs["note"]("9 looks lost") or given[-1]()
                _, state = self.prepare(later, task="c-yes")
            self.assertTrue(cutover.call_args.kwargs["agreed"]())
            confirmation.unlink()
            self.assertFalse(cutover.call_args.kwargs["agreed"]())
        self.assertEqual((state["state"], state["message"]), ("done", "update"), state)
        self.assertIn({"step": "looks", "note": "9 looks lost"}, state["steps"])
        cutover.return_value.begin.assert_called_once_with({})
        self.assertEqual(cutover.return_value.run.call_args.args[0], journal)
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), NEWER)

    def test_a_deployment_of_the_earlier_names_moves_by_a_cutover_alone_which_stops_its_own_project(self):
        """#5928: a release of its own line would start an empty ledger beside the one in use."""
        self.prepare()
        self.docker.project = EARLIER
        self.docker.calls.clear()
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.pending.return_value = None
            cutover.return_value.assess.return_value = ({}, "same")
            _, state = self.prepare(release("0.8.6", NEWER), task="t2")
            self.assertEqual(cutover.call_args.kwargs["project"], EARLIER)
        self.assertEqual((state["code"], self.ups(every=True)), ("EARLIER_NAMES", []), state)
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), REVISION)
        self.assertFalse((self.data / "deploy" / NEWER).exists(), "nothing written")
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.pending.return_value = self.left("v0.9")
            (self.data / setup.CONFIRMED).parent.mkdir(exist_ok=True)
            (self.data / setup.CONFIRMED).write_text(json.dumps({"version": "0.9.0", "line": "v0.9", "from_line": "v0.8"}))
            self.docker.listing["starting"] = 1  # asked of the project in place: the new one's Paper is not there yet
            self.assertEqual(self.prepare(release("0.9.0", NEWER), task="t3")[1]["code"], "BUSY")
            cutover.return_value.run.assert_not_called()
            self.docker.listing["starting"] = 0
            self.prepare(release("0.9.0", NEWER), task="t4")
        _, now, before, _ = cutover.return_value.run.call_args.args
        self.assertEqual([call[call.index("-p") + 1] for call in (now, before)], [PROJECT, EARLIER])

    def test_a_plugin_that_would_lose_the_renamed_services_does_not_start_the_confirmed_move(self):
        """A 0.9 entry starts it once the user confirmed, and would answer SERVICES_NOT_READY for good after it."""
        self.prepare()
        self.docker.project = EARLIER
        (self.data / setup.CONFIRMED).parent.mkdir(exist_ok=True)
        (self.data / setup.CONFIRMED).write_text(json.dumps({"version": "0.9.0", "line": "v0.9", "from_line": "v0.8"}))
        self.docker.containers["ledger"]["state"] = "exited"
        self.docker.calls.clear()
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.pending.return_value = None
            cutover.return_value.assess.return_value = ({}, "cutover")
            cutover.return_value.begin.side_effect = lambda _: self.left("v0.9")
            _, state = self.prepare(release("0.9.0", NEWER), task="t2")
            self.assertEqual((state["code"], self.ups(every=True)), ("PLUGIN_UPDATE", []), state)
            self.assertIn("/plugin update atelier@atelier", state["message"])
            self.assertNotIn("pull", {call[0] for call in self.docker.calls})
            cutover.return_value.begin.assert_not_called()
            self.assertTrue((self.data / setup.CONFIRMED).exists(), "the updated plugin goes on with it")
            with patch.dict(os.environ, dict([docker_api.FOLLOWS.split("=")])):
                self.prepare(release("0.9.0", NEWER), task="t3")
            cutover.return_value.run.assert_called_once()
        first = self.ups()[0]
        self.assertEqual((first[2], first[-1]), (EARLIER, "ledger"), "the old ledger starts as the old project's, to be read")

    def test_no_ledger_starts_beside_an_earlier_one_whose_containers_are_gone(self):
        self.docker.volumes = ["trade-ide_trade-dolt-data"]  # `docker compose down`, and another data directory
        _, state = self.prepare(release("0.9.0", NEWER))
        self.assertEqual((state["code"], self.ups(every=True)), ("EARLIER_NAMES", []), state)
        self.assertIn("trade-ide_trade-dolt-data", state["message"])
        self.assertFalse(self.env.exists(), "nothing written")

    def test_a_move_starts_from_the_release_things_stand_on(self):
        """The one the env file names: the installed release, or the one a move that did not finish left. If this fails,
        a release goes back over a newer one's ledger, a broken version holds the machine for good, or a ledger moves
        without its line read."""
        wrong = RuntimeError("the ledger's schema generation changes")
        for installed, stands, ledger, version, agreed, code, start, read in (
                # The ledger runs, starts again on what things stand on ("stopped"), or does not ("broken").
                ("0.8.5", "0.8.5", "runs", "0.8.6", None, None, None, True),
                ("0.8.5", "0.8.5", "runs", "0.8.6", wrong, "LEDGER_UNCHECKED", None, True),
                ("0.8.5", "0.8.5", "stopped", "0.8.6", None, None, "0.8.5", True),
                ("0.8.5", "0.8.5", "broken", "0.8.6", None, None, "0.8.5", False),
                ("0.8.5", "0.8.5", "runs", "0.8.4", None, "NEWER_INSTALLED", None, False),
                ("0.8.5", "0.8.5", "runs", "0.9.0", None, "CONFIRM_IN_IDE", None, False),
                ("0.8.5", "0.8.5", "stopped", "0.9.0", "v0.8", None, "0.8.5", True),
                ("0.8.5", "0.8.5", "broken", "0.9.0", "v0.8", "LEDGER_UNCHECKED", "0.8.5", False),
                # An update of the line that did not finish.
                ("0.8.5", "0.8.7", "runs", "0.8.5", None, "UPDATE_UNFINISHED", None, False),
                ("0.8.5", "0.8.7", "runs", "0.8.6", None, "UPDATE_UNFINISHED", None, False),
                ("0.8.5", "0.8.7", "runs", "0.8.7", None, None, None, True),
                ("0.8.5", "0.8.7", "runs", "0.8.7", wrong, "LEDGER_UNCHECKED", None, True),
                ("0.8.5", "0.8.7", "stopped", "0.8.7", None, None, None, False),
                ("0.8.5", "0.8.7", "stopped", "0.8.8", None, None, "0.8.7", True),
                ("0.8.5", "0.8.7", "broken", "0.8.8", None, None, "0.8.7", False),
                ("0.8.5", "0.8.7", "stopped", "0.8.8", wrong, "LEDGER_UNCHECKED", "0.8.7", True),
                # A cutover that ended before `current` moved: the ledger is of v0.9.
                ("0.8.5", "0.9.1", "runs", "0.8.5", None, "UPDATE_UNFINISHED", None, False),
                ("0.8.5", "0.9.1", "broken", "0.8.6", None, "UPDATE_UNFINISHED", None, False),
                ("0.8.5", "0.9.1", "runs", "0.9.0", None, "UPDATE_UNFINISHED", None, False),
                ("0.8.5", "0.9.1", "runs", "0.9.1", None, None, None, True),
                ("0.8.5", "0.9.1", "runs", "0.9.2", None, None, None, True),
                ("0.8.5", "0.9.1", "broken", "0.9.2", None, None, "0.9.1", False),
                ("0.8.5", "0.9.1", "runs", "0.10.0", None, "CONFIRM_IN_IDE", None, False),
                ("0.8.5", "0.9.1", "runs", "0.10.0", "v0.8", "CONFIRM_IN_IDE", None, False),
                ("0.8.5", "0.9.1", "runs", "0.10.0", "v0.9", None, None, True),
                ("0.8.5", "0.9.1", "broken", "0.10.0", "v0.9", "LEDGER_UNCHECKED", "0.9.1", False),
                # A first install that did not finish installed nothing: any release of its line takes it on.
                (None, "0.8.6", "stopped", "0.8.6", None, None, None, False),
                (None, "0.8.6", "runs", "0.8.5", None, None, None, True),
                (None, "0.8.6", "stopped", "0.8.7", None, None, "0.8.6", True),
                (None, "0.8.6", "runs", "0.9.0", None, "CONFIRM_IN_IDE", None, False),
                (None, "0.8.6", "runs", "0.7.9", None, "NEWER_INSTALLED", None, False)):
            with self.subTest(installed=installed, stands=stands, ledger=ledger, version=version, agreed=agreed), \
                    patch.object(setup, "Cutover") as cutover:
                self.doCleanups()
                self.setUp()
                of = {name: release(name, hashlib.sha1(name.encode()).hexdigest()) for name in {installed or stands, stands, version}}
                move, kept = cutover.return_value, self.data / setup.CONFIRMED
                move.pending.return_value, move.begin.return_value = None, {"line": "v0.9", "archive": "a"}
                kept.parent.mkdir()
                (self.data / "deploy" / "damaged").mkdir(parents=True)
                (self.data / "deploy" / "damaged" / setup.RELEASE).write_text("{}")
                if installed:
                    self.assertEqual(self.prepare(of[installed])[0], 0)
                if stands != installed:  # its services did not all start
                    move.assess.return_value = ({}, "cutover" if stands == "0.9.1" else "same")
                    move.run.side_effect = lambda journal, base, before, stand: kept.unlink() or stand()
                    kept.write_text(json.dumps({"version": stands, "line": "v0.9", "from_line": "v0.8"}))
                    self.docker.broken = of[stands]["revision"]
                    self.assertEqual(self.prepare(of[stands], task="t2")[1]["code"], "SETUP_FAILED")
                current, env = self.data / "deploy" / "current", self.env.read_text()
                before = os.readlink(current) if installed else None
                self.docker.broken = of[stands]["revision"] if ledger == "broken" else ""
                self.docker.containers["ledger"]["state"] = "running" if ledger == "runs" else "exited"
                self.docker.calls.clear()
                move.reset_mock(side_effect=True)
                move.run.side_effect = lambda journal, base, before, stand: stand()
                further = generation.line(stands) != generation.line(version)
                move.assess.return_value = ({}, "cutover" if further else "same")
                if agreed is wrong:
                    move.assess.side_effect = wrong
                elif agreed:
                    kept.write_text(json.dumps({"version": version, "line": generation.line(version), "from_line": agreed}))
                _, state = self.prepare(of[version], task="t3")
                self.assertEqual((state["code"], move.assess.called), (code, read), state)
                alone = [call for call in self.ups() if call[-1] == "ledger"]
                self.assertEqual([(self.data / "deploy" / of[start]["revision"] / "compose.yaml").resolve()] if start else [],
                                 [Path(call[call.index("-f") + 1]) for call in alone])
                self.assertEqual(os.readlink(current) if current.exists() else None,
                                 before if code else of[version]["revision"])
                self.assertLessEqual({step["installed"] for step in state["steps"] if step["step"] == "plan"},
                                     {installed or stands})
                if code:
                    self.assertEqual(self.env.read_text(), env, "nothing written")
                    self.assertEqual(len(self.ups()), len(alone), "nothing else started")
                if code == "CONFIRM_IN_IDE":
                    self.assertIn(f"ends the ledger of line {generation.line(stands)} in use", state["message"])

    def test_a_cutover_that_did_not_end_is_its_line_s_to_finish_and_no_others_once_it_archives(self):
        """Its journal is real here, and what reads it. If this fails, no release can finish the cutover, or one of
        another line makes a new, empty ledger beside the archive, or goes back over a newer one's."""
        ends, moves, refused, older = "ends", "moves", "LEDGER_UNCHECKED", "UPDATE_UNFINISHED"
        for installed, stood, named, phase, ledger, line, wanted in (
                # Until its archive exists nothing is archived: another line moves from what stood before.
                ("0.8.5", "0.8.5", "0.8.5", "archiving", "runs", "v0.9",
                 {"0.8.6": moves, "0.9.0": ends, "0.9.1": ends, "0.9.2": ends, "0.10.0": "CONFIRM_IN_IDE"}),
                ("0.8.5", "0.8.5", "0.8.5", "archiving", "runs", "v0.9",
                 {"0.8.5": moves, "0.8.6": moves, "0.9.0": ends, "0.9.1": ends, "0.9.2": ends, "0.10.0": "CONFIRM_IN_IDE"}),
                # Left by 0.10.0 or earlier, which named its images first: what stood before is put back.
                ("0.8.5", "0.8.5", "0.9.1", "archiving", "runs", "v0.9",
                 {"0.8.6": moves, "0.9.0": ends, "0.9.1": ends, "0.9.2": ends, "0.10.0": "CONFIRM_IN_IDE"}),
                ("0.8.5", "0.8.7", "0.9.1", "archiving", "stopped", "v0.9", {"0.8.6": older, "0.8.7": moves, "0.9.1": ends}),
                (None, "0.8.5", "0.9.1", "archiving", None, "v0.9", {"0.8.6": moves, "0.9.1": ends}),
                ("0.8.5", "0.8.5", "0.9.1", "archive begun", None, "v0.9",
                 {"0.8.6": refused, "0.9.1": ends, "0.9.2": ends, "0.10.0": refused}),
                ("0.8.5", "0.8.5", "0.8.5", "archiving", "stopped", "v0.9", {"0.8.6": moves, "0.9.1": ends}),
                ("0.8.5", "0.8.5", "0.8.5", "archiving", None, "v0.9", {"0.8.6": moves, "0.9.1": ends}),
                # Its archive began, or is done.
                ("0.8.5", "0.8.5", "0.8.5", "archive begun", None, "v0.9",
                 {"0.8.5": refused, "0.8.6": refused, "0.9.1": ends, "0.9.2": ends, "0.10.0": refused}),
                ("0.8.5", "0.8.5", "0.8.5", "archived", None, "v0.9",
                 {"0.8.6": refused, "0.9.0": ends, "0.9.2": ends, "0.10.0": refused}),
                ("0.8.5", "0.8.5", "0.9.1", "archived", "runs", "v0.9",
                 {"0.8.6": refused, "0.9.0": ends, "0.9.1": ends, "0.9.2": ends, "0.10.0": refused}),
                # Over a first install that did not finish.
                (None, "0.8.5", "0.8.5", "archiving", "runs", "v0.9",
                 {"0.8.5": moves, "0.8.6": moves, "0.9.1": ends, "0.9.2": ends, "0.10.0": "CONFIRM_IN_IDE"}),
                (None, "0.8.5", "0.8.5", "archive begun", None, "v0.9", {"0.8.6": refused, "0.9.1": ends, "0.9.2": ends}),
                (None, "0.8.5", "0.9.1", "archived", "stopped", "v0.9", {"0.8.6": refused, "0.9.1": ends, "0.9.2": ends}),
                # With an update of the line that did not finish, before the cutover or after it.
                ("0.8.5", "0.8.7", "0.8.7", "archiving", "runs", "v0.9",
                 {"0.8.5": older, "0.8.6": older, "0.8.7": moves, "0.8.8": moves, "0.9.1": ends}),
                # A second cutover, from a line whose own cutover ended before `current` moved.
                ("0.8.5", "0.9.1", "0.9.1", "archiving", "runs", "v0.10",
                 {"0.8.6": older, "0.9.0": older, "0.9.2": moves, "0.10.0": ends})):
            for version, code in wanted.items():
                with self.subTest(installed=installed, stood=stood, named=named, phase=phase, ledger=ledger, version=version), \
                        patch.multiple(setup.Cutover, assess=Mock(return_value=({}, "same")), run=Mock(
                            side_effect=lambda *given: named_then.append(read_env(self.env)) or given[-1]())):
                    named_then: list[dict] = []
                    self.doCleanups()
                    self.setUp()
                    of = {name: release(name, hashlib.sha1(name.encode()).hexdigest())
                          for name in {installed or stood, stood, named, version}}
                    self.docker.lines = {value["TRADE_SERVICE_IMAGE"]: value["line"] for value in of.values()}
                    deploy = self.data / "deploy"
                    for name in {installed or stood, stood, named}:
                        (deploy / of[name]["revision"]).mkdir(parents=True)
                        (deploy / of[name]["revision"] / setup.RELEASE).write_text(json.dumps(of[name]))
                        (deploy / of[name]["revision"] / "compose.yaml").write_text(definition())
                    if installed:
                        (deploy / "current").symlink_to(of[installed]["revision"])
                    own = setup.first_env(self.env, self.data.resolve(), False)
                    write_env(self.env, {**own, **{key: of[named][key] for key in setup.IMAGES}})
                    journal = self.left(line, "archived" if phase == "archived" else "archiving")
                    if phase != "archiving":
                        (self.data / generation.ARCHIVE / journal["archive"]).mkdir(parents=True)
                    if phase == "archiving":  # the archive takes the confirmation along
                        (self.data / setup.CONFIRMED).parent.mkdir()
                        (self.data / setup.CONFIRMED).write_text(json.dumps(
                            {"version": named, "line": line, "from_line": generation.line(stood)}))
                    env = self.env.read_text()
                    self.docker.containers = {name: {"state": "exited", "env": str(self.env.resolve()), "hash": "h1"}
                                              for name in ("ledger", "ide", "paper")}
                    if ledger is None:
                        del self.docker.containers["ledger"]
                    elif ledger == "runs":
                        self.docker.containers["ledger"]["state"] = "running"
                    _, asked = self.prepare(of[version], check=True)
                    self.assertEqual(self.env.read_text(), env, "a check writes nothing")
                    _, state = self.prepare(of[version])
                    self.assertEqual((asked["state"], asked["code"]), (state["state"], state["code"]), "and answers alike")
                    done = code in (ends, moves)
                    self.assertEqual((state["state"], state["code"]), ("done", None) if done else ("refused", code), state)
                    self.assertEqual([call.args[0] for call in setup.Cutover.run.call_args_list],
                                     [journal] if code == ends else [])
                    if phase == "archiving":  # until the archive is made
                        self.assertEqual([found[key] for found in named_then for key in setup.IMAGES],
                                         [of[stood][key] for _ in named_then for key in setup.IMAGES])
                    alone = [Path(call[call.index("-f") + 1]).parent.name for call in self.ups() if call[-1] == "ledger"]
                    self.assertLessEqual(set(alone), {of[stood]["revision"]}, "never the half-moved line's outside it")
                    if code == ends:
                        self.assertFalse(alone or setup.Cutover.assess.called, "from its journal's step, not asked again")
                    current = deploy / "current"
                    self.assertEqual(os.readlink(current) if current.is_symlink() else None,
                                     of[version]["revision"] if done else installed and of[installed]["revision"])
                    if not done:
                        kept = of[named if phase != "archiving" else stood]
                        self.assertEqual(read_env(self.env), {**own, **{key: kept[key] for key in setup.IMAGES}})

    def test_a_confirmation_taken_back_ends_a_cutover_that_archived_nothing(self):
        """The user keeps the earlier line: no later release of the new one goes on with the cutover, and the installed
        release starts its services again, which the cutover may have stopped."""
        self.prepare()
        later, newer = release("0.9.0", NEWER), release("0.8.6", "4" * 40)
        env = read_env(self.env)
        journal = self.left("v0.9")
        for item in self.docker.containers.values():
            item["state"] = "exited"
        with patch.object(setup.Cutover, "run") as run:
            self.assertEqual(self.prepare(check=True, task="t3")[1]["message"], "same")
            self.assertTrue((self.data / "deploy" / generation.JOURNAL).exists(), "a check writes nothing")
            state = self.prepare(later, task="t2")[1]
            self.assertEqual((state["code"], state["line"]), ("CONFIRM_IN_IDE", "v0.8"))
            self.assertTrue((self.data / "deploy" / generation.JOURNAL).exists(), "nor does a refusal drop the cutover")
            self.assertEqual(self.prepare(task="t4")[1]["message"], "same")
            self.assertFalse((self.data / "deploy" / generation.JOURNAL).exists(), "a new confirmation begins a new cutover")
            run.assert_not_called()
        self.assertEqual({item["state"] for item in self.docker.containers.values()}, {"running"})
        self.assertEqual(read_env(self.env), env)
        with self.subTest("once its archive exists only the new line goes on"):
            (self.data / generation.ARCHIVE / self.left("v0.9")["archive"]).mkdir(parents=True)
            self.docker.lines = {newer["TRADE_SERVICE_IMAGE"]: "v0.8"}
            self.assertEqual(self.prepare(newer, task="t5")[1]["code"], "LEDGER_UNCHECKED", journal)

    def test_a_newer_release_says_why_an_earlier_ones_first_start_was_refused(self):
        self.prepare()
        (self.data / "deploy" / "current").unlink()  # it never finished
        self.docker.health = "starting"
        self.docker.first = {"state": "blocked", "local": False, "refusal": {"code": "BOOTSTRAP_REFUSED", "message": "files"}}
        state = self.prepare(release("0.8.6", NEWER), task="t2")[1]
        self.assertEqual(state["code"], "FIRST_START_REFUSED")
        self.assertIn("BOOTSTRAP_REFUSED: files", state["message"])

    def test_a_first_start_that_cannot_go_on_ends_the_install_and_one_the_user_answers_does_not(self):
        self.docker.health = "starting"
        refusal = {"code": "BOOTSTRAP_REFUSED", "message": "it holds files"}
        for name, first, ends in (("blocked", {"state": "blocked", "local": False, "refusal": refusal}, True),
                                  ("kept here", {"state": "waiting", "local": True, "refusal": refusal}, True),
                                  ("asks for a repository", {"state": "waiting", "local": False, "refusal": None}, False),
                                  ("its key is not known yet", {"state": "waiting", "local": False, "refusal": refusal}, False),
                                  ("under way", {"state": "running", "local": True, "refusal": None}, False)):
            with self.subTest(name):
                self.docker.first, self.docker.health = first, "starting"
                looks = []

                def sleep(_: float) -> None:
                    looks.append(1)
                    self.docker.first, self.docker.health = None, "healthy"
                with patch.object(setup, "start_ledger", partial(setup.start_ledger, sleep=sleep)):
                    state = self.prepare(task=f"t-{len(name)}")[1]
                self.assertEqual((state["code"], len(looks)), ("FIRST_START_REFUSED", 0) if ends else (None, 1), state)
                self.assertEqual("BOOTSTRAP_REFUSED: it holds files" in (state["message"] or ""), ends)
                shutil.rmtree(self.data / "deploy")
                self.docker.containers.clear()

    def test_a_first_install_for_root_is_refused_before_anything_is_made(self):
        """docker-api takes only an unprivileged user (docker-api/check.go nonRoot)."""
        owned = os.stat_result((0o40755, 0, 0, 2, 0, 0, 0, 0, 0, 0))
        with patch.object(setup.Path, "stat", lambda path, **_: owned if path == self.data.resolve() else os.stat(path)):
            for check in (True, False):
                self.assertEqual(self.prepare(check=check, task=f"t-{check}")[1]["code"], "OWNER_IS_ROOT")
        self.assertEqual((list(self.data.iterdir()), self.docker.containers), ([], {}))

    def test_a_docker_api_that_is_down_is_named_as_what_holds_the_move(self):
        self.prepare()
        self.docker.listing = {"status": 502}
        for proxy, said in (("exited", "docker start atelier-docker-api"), ("", "is gone"), ("running", None)):
            with self.subTest(proxy=proxy):
                self.docker.proxy = proxy
                state = self.prepare(release("0.8.6", NEWER), task=f"t-{proxy}")[1]
                self.assertEqual(state["code"], "BUSY")
                self.assertEqual(said is not None and said in state["message"], "docker-api" in state["message"], state)

    def test_a_journal_this_version_does_not_write_is_left_as_it_is(self):
        self.prepare()
        journal = self.data / "deploy" / generation.JOURNAL
        journal.write_text('{"phase": "archiving"}')
        _, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual((state["code"], journal.read_text()), ("LEDGER_UNCHECKED", '{"phase": "archiving"}'))

    def test_a_release_written_and_never_started_holds_nothing(self):
        """The env file still names what things stand on; and where nothing runs, nothing stands."""
        with patch.object(setup.Cutover, "assess", return_value=({}, "same")):
            with patch.object(setup, "write_env", side_effect=[None, OSError("no space left")]):
                self.assertEqual(self.prepare()[1]["code"], "SETUP_FAILED")
            self.assertEqual(self.prepare(release("0.9.0", "4" * 40), task="t2")[1]["message"], "first")
            with patch.object(setup, "write_env", side_effect=OSError("no space left")):
                self.assertEqual(self.prepare(release("0.9.3", "5" * 40), task="t3")[1]["code"], "SETUP_FAILED")
            self.assertEqual(self.prepare(release("0.9.0", "4" * 40), task="t4")[1]["message"], "same")
            self.assertEqual(self.prepare(release("0.9.1", "6" * 40), task="t5")[1]["message"], "update")

    def test_where_the_env_file_names_no_release_things_stand_on_the_newest_written(self):
        """An env file changed by hand after a move that did not finish: neither a way back nor a machine held."""
        for installed, version, code in ((None, "0.8.7", None), (None, "0.9.0", "CONFIRM_IN_IDE"),
                                         ("0.8.5", "0.8.5", "UPDATE_UNFINISHED"), ("0.8.5", "0.8.7", None)):
            with self.subTest(installed=installed, version=version), \
                    patch.object(setup.Cutover, "assess", return_value=({}, "same")):
                self.doCleanups()
                self.setUp()
                if installed:
                    self.prepare()
                self.docker.broken = NEWER
                self.assertEqual(self.prepare(release("0.8.6", NEWER), task="t2")[1]["code"], "SETUP_FAILED")
                self.docker.broken = ""
                write_env(self.env, {"TRADE_IDE_IMAGE": "ghcr.io/qoeop/trade-ide" + DIGEST})
                revision = REVISION if version == "0.8.5" else "3" * 40
                self.assertEqual(self.prepare(release(version, revision), task="t3")[1]["code"], code)

    def test_another_manager_s_deployment_is_never_taken_over(self):
        self.docker.containers["ledger"] = {"state": "running", "env": "/Users/me/trade/deploy/.env", "hash": "h"}
        _, state = self.prepare()
        self.assertEqual(state["code"], "NOT_MANAGED_HERE")
        self.assertIn("only the user's to remove", state["message"], "the ledger is in their volume (#6056)")
        self.assertIn("were started from /Users/me/trade/deploy/.env", state["message"])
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

    def test_names_an_interrupted_compose_left_changed_are_given_back(self):
        """As Compose leaves them: the new container beside the old one, or alone, still under its first name."""
        ledger, ide, paper = (container(name) for name in ("ledger", "ide", "paper"))
        old = container("ledger", EARLIER)
        for held, wanted in (({ledger: "exited", f"0a1b_{ledger}": "created", paper: "running"}, [("rm", f"0a1b_{ledger}")]),
                             ({f"0a1b_{ledger}": "running", f"2c3d_{ide}": "exited"},
                              [("rename", f"0a1b_{ledger}", ledger), ("rename", f"2c3d_{ide}", ide)]),
                             ({f"0a1b_{ledger}": "created", f"2c3d_{ledger}": "exited"},
                              [("rename", f"2c3d_{ledger}", ledger), ("rm", f"0a1b_{ledger}")]),
                             ({f"0a1b_{old}": "running"}, [("rename", f"0a1b_{old}", old)]),
                             ({ledger: "running", ide: "running"}, [])):
            with self.subTest(held=held):
                docker = Mock(side_effect=lambda *args, **_: "id" if args[-1].endswith(f"={PROJECT}") else "")
                docker.inspect.side_effect = lambda kind, ids: ids and [{"Name": f"/{name}", "State": {"Status": state}} for name, state in held.items()]
                self.assertEqual(setup.renamed(docker, EARLIER if f"0a1b_{old}" in held else PROJECT), bool(wanted))
                self.assertEqual([call.args for call in docker.call_args_list if call.args[0] != "ps"], wanted)
        with patch.object(setup, "renamed", return_value=False) as renamed:
            self.prepare(check=True)
            renamed.assert_not_called()
            self.prepare()
            renamed.assert_called_once()

    def test_a_cutover_without_a_ledger_container_waits_while_paper_runs(self):
        """It could not seal the open runs in the ledger it archives."""
        self.prepare()
        del self.docker.containers["ledger"]
        self.docker.runners = [RUNNER]
        self.left("v0.9")
        self.docker.lines = {release("0.9.0", NEWER)["TRADE_SERVICE_IMAGE"]: "v0.9"}
        (self.data / setup.CONFIRMED).write_text(json.dumps({"version": "0.9.0", "line": "v0.9", "from_line": "v0.8"}))
        with patch.object(setup.Cutover, "run") as run:
            state = self.prepare(release("0.9.0", NEWER), task="t2")[1]
        self.assertEqual(state["code"], "BUSY", state)
        run.assert_not_called()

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
        newer = self.data / "deploy" / NEWER
        newer.mkdir()
        (newer / setup.RELEASE).write_text(json.dumps(release("0.8.6", NEWER)))
        for file in (str(newer / "compose.yaml"), str(self.data / "deploy" / ("9" * 40) / "compose.yaml"), ""):
            with self.subTest(file):  # a newer session's update stopped partway, its release written here or not
                self.docker.containers["paper"].update(hash="newer", file=file)
                with patch.object(setup, "standing", return_value=release()):  # the env file put back by hand
                    _, state = self.prepare(task="t2")
                self.assertEqual(state["code"], "UPDATE_UNFINISHED")
        self.docker.containers["paper"]["file"] = str(self.data / "deploy" / REVISION / "compose.yaml")
        self.docker.project = setup.EARLIER  # a command for today's project would start a second set beside these
        with patch.object(setup, "standing", return_value=release()):
            _, state = self.prepare(task="t3")
        self.assertEqual(state["code"], "UPDATE_UNFINISHED")
        self.assertEqual(len(self.ups()), 1, "nothing moved back")

    def test_an_edit_of_the_env_file_is_named_as_one_with_the_command_that_applies_it(self):
        """#7091: a memory limit the user raised, as a refusal asks. Services an earlier release made are known too."""
        self.prepare()
        with patch.object(setup.Cutover, "assess", return_value=({}, "same")):
            self.assertEqual(self.prepare(release("0.8.6", NEWER), task="t2")[1]["message"], "update")
        earlier = self.data / "deploy" / REVISION / "compose.yaml"
        self.docker.containers["mcp"].update(hash="before", file=str(earlier))
        self.docker.containers["ide"].update(hash="before", file=str(self.data / "deploy" / "current" / "compose.yaml"))
        write_env(self.env, {"TRADE_MCP_MEMORY": "8g"})
        calls = len(self.ups(every=True))
        for check in (True, False):
            _, state = self.prepare(release("0.8.6", NEWER), check=check, task="t3")
            self.assertEqual(state["code"], "SETTINGS_CHANGED")
            self.assertIn(f"{NEWER}/compose.yaml --profile mcp up -d --no-deps ide mcp", state["message"])
        for edit in ({"TRADE_DATA": "/elsewhere"}, {"TRADE_DATA": str(self.data), "TRADE_UID": "4242"}):
            with self.subTest(edit):
                write_env(self.env, edit)
                _, state = self.prepare(release("0.8.6", NEWER), task="t4")
                self.assertEqual(state["code"], "SETTINGS_CHANGED")
                self.assertNotIn("docker compose", state["message"], "it would start them on other data, or as another user")
        self.assertEqual(len(self.ups(every=True)), calls, "nothing started")

    def test_the_same_release_never_moves_back_an_unfinished_update_of_the_same_definition(self):
        """A patch release often keeps compose.yaml: only the env file's images tell the two apart."""
        self.prepare()
        for key in ("TRADE_IDE_IMAGE", "TRADE_SERVICE_IMAGE", "TRADE_RUNTIME_IMAGE"):
            with self.subTest(key):
                installed = read_env(self.env)[key]
                write_env(self.env, {key: installed[:-64] + "b" * 64})
                _, state = self.prepare(task=f"t-{key}")
                self.assertEqual(state["code"], "UPDATE_UNFINISHED")
                self.assertIn(key, state["message"])
                self.assertEqual(len(self.ups()), 1, "nothing moved back")
                write_env(self.env, {key: installed})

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
        self.docker.volumes = ["atelier-dolt-data"]
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            code, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual((code, state["message"]), (0, "update"))
        self.assertEqual(self.ups()[1][-1], "ledger")

    def test_a_ledger_whose_volume_is_gone_starts_nothing_and_is_named(self):
        """Docker was reset and the data directory kept (#5928): a start would leave a container of the new name on an
        empty volume, and the refusal would send the user to its log."""
        self.prepare()
        self.docker.containers.clear()
        (self.data / "dolt").mkdir(exist_ok=True)
        (self.data / "dolt" / "service.json").write_text("{}")
        (self.data / setup.CONFIRMED).parent.mkdir(exist_ok=True)
        (self.data / setup.CONFIRMED).write_text(json.dumps({"version": "0.10.0", "line": "v0.10", "from_line": "v0.8"}))
        for version in ("0.8.6", "0.10.0"):
            self.docker.calls.clear()
            _, state = self.prepare(release(version, NEWER), task=f"t-{version}")
            self.assertEqual((state["code"], self.ups(every=True)), ("LEDGER_UNCHECKED", []), state)
            self.assertIn("no volume trade-ide_trade-dolt-data", state["message"])
        self.assertFalse((self.data / "deploy" / NEWER).exists(), "nothing written")

    def test_a_ledger_that_runs_but_never_turns_healthy_is_moved_on_from(self):
        self.prepare()
        self.docker.health = "unhealthy"  # hung: it keeps running, and compose's wait gives up
        with patch.object(setup, "Cutover") as cutover:
            _, state = self.prepare(release("0.8.6", NEWER), task="t2")
        cutover.return_value.assess.assert_not_called()
        self.assertIn("ledger", [step["step"] for step in state["steps"]])
        self.assertEqual(state["code"], "SERVICES_FAILED", "its own ledger says why")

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
                                  for name in STARTED}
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
