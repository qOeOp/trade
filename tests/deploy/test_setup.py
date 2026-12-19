"""If this fails, the setup container (deploy/setup.py) could install over another manager's deployment, move a
machine backwards or across a version line without the user, interrupt Paper or a replay, start market-import on a
first install, or report a move that did not happen. Docker is a stand-in; nothing here reaches a host."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy import generation, setup
from deploy.update import PROJECT, read_env

DIGEST = "@sha256:" + "a" * 64
REVISION, NEWER = "1" * 40, "2" * 40


def release(version: str = "0.8.5", revision: str = REVISION, **changed) -> dict:
    return {"version": version, "revision": revision, "line": generation.line(version),
            "TRADE_IDE_IMAGE": "ghcr.io/qoeop/trade-ide" + DIGEST,
            "TRADE_SERVICE_IMAGE": "ghcr.io/qoeop/trade-service" + DIGEST,
            "TRADE_RUNTIME_IMAGE": "ghcr.io/qoeop/trade-runtime" + DIGEST, **changed}


class Engine:
    """Docker answering what setup asks: the engine, the project's containers (made by `up`), their definition
    hashes and the ledger's health."""

    def __init__(self, env: Path):
        self.env = env
        self.calls: list[tuple] = []
        self.containers: dict[str, dict] = {}  # service: state, env file, hash
        self.architecture, self.health, self.hash = "aarch64", "healthy", "h1"

    def inspect(self, kind: str, ids: list[str]) -> list[dict]:
        return [{"Name": f"/{PROJECT}-{name}-1", "State": {"Status": item["state"]},
                 "Config": {"Labels": {"com.docker.compose.project": PROJECT, "com.docker.compose.service": name,
                                       "com.docker.compose.config-hash": item["hash"],
                                       "com.docker.compose.project.environment_file": item["env"]}}}
                for name, item in self.containers.items() if name in ids]

    def __call__(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        if args[:1] == ("info",):
            return json.dumps({"OSType": "linux", "Architecture": self.architecture, "MemTotal": 8 << 30, "NCPU": 4})
        if args[:2] == ("ps", "-aq"):
            return "\n".join(self.containers)
        if args[0] == "compose" and "config" in args:
            return "".join(f"{name} {self.hash}\n" for name in (*setup.FIRST, setup.MARKET_IMPORT))
        if args[0] == "compose" and "up" in args:
            for name in args[args.index("1800") + 1:]:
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


class SetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.env = self.data / "deploy" / ".env"
        self.docker = Engine(self.env)
        for target, value in (("paper_busy", []), ("in_progress", None)):
            patcher = patch.object(setup, target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def prepare(self, value: dict | None = None, check: bool = False, task: str = "t1") -> tuple[int, dict]:
        image = self.data.parent / f"image-{self.id().rsplit('.', 1)[1]}-{task}"
        image.mkdir(exist_ok=True)
        self.addCleanup(lambda: [path.unlink() for path in image.iterdir()] and image.rmdir())
        (image / setup.RELEASE).write_text(json.dumps(value or release()))
        (image / "compose.yaml").write_text("services: {}\n")
        with redirect_stdout(io.StringIO()):
            code = setup.main(["check" if check else "prepare", "--data", str(self.data), "--task", task,
                               "--release", str(image / setup.RELEASE), "--definition", str(image / "compose.yaml")],
                              self.docker)
        return code, json.loads((self.data / "deploy" / "setup" / f"{task}.json").read_text())

    def ups(self) -> list[tuple]:
        return [call for call in self.docker.calls if call[0] == "compose" and "up" in call]

    def test_a_first_install_starts_all_but_market_import_with_the_ledger_kept_here(self):
        code, state = self.prepare()
        self.assertEqual((code, state["state"], state["message"]), (0, "done", "first"))
        values = read_env(self.env)
        self.assertEqual((values["TRADE_DATA"], values["TRADE_RESEARCH_ORIGIN"], values["TRADE_UID"]),
                         (str(self.data.resolve()), generation.LOCAL, str(os.getuid())))
        self.assertEqual(values["TRADE_SERVICE_IMAGE"], release()["TRADE_SERVICE_IMAGE"])
        for name in setup.DIRECTORIES:
            self.assertTrue((self.data / name).is_dir(), name)
        (up,) = self.ups()
        self.assertEqual(up[-len(setup.FIRST):], setup.FIRST)
        self.assertNotIn(setup.MARKET_IMPORT, up)
        self.assertIn("--profile", up)
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), REVISION)
        self.assertEqual(json.loads((self.data / "deploy" / REVISION / setup.RELEASE).read_text()), release())
        self.assertEqual([step["step"] for step in state["steps"]],
                         ["engine", "disk", "plan", "pull", "start", "ready"])

    def test_a_repository_already_named_is_kept(self):
        self.env.parent.mkdir(parents=True)
        self.env.write_text("TRADE_RESEARCH_ORIGIN=https://doltremoteapi.dolthub.com/o/r\n")
        self.prepare()
        self.assertEqual(read_env(self.env)["TRADE_RESEARCH_ORIGIN"], "https://doltremoteapi.dolthub.com/o/r")

    def test_the_same_release_again_starts_what_stopped_and_moves_nothing_else(self):
        self.prepare()
        self.docker.containers["paper"]["state"] = "exited"
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            code, state = self.prepare(task="t2")
        self.assertEqual((code, state["message"]), (0, "same"))
        self.assertEqual(len(self.ups()), 2)

    def test_an_update_within_the_line_moves_every_service_and_market_import_once_it_exists(self):
        self.prepare()
        self.docker.containers[setup.MARKET_IMPORT] = {"state": "running", "env": str(self.env.resolve()),
                                                       "hash": "h0"}
        self.docker.hash = "h2"
        with patch.object(setup, "Cutover") as cutover:
            cutover.return_value.assess.return_value = ({}, "same")
            code, state = self.prepare(release("0.8.6", NEWER), task="t2")
        self.assertEqual((code, state["message"]), (0, "update"))
        self.assertEqual(self.ups()[-1][-1], setup.MARKET_IMPORT)
        self.assertEqual(os.readlink(self.data / "deploy" / "current"), NEWER)

    def test_nothing_moves_backwards_or_across_a_line(self):
        self.prepare(release("0.8.6", NEWER))
        for value, code in ((release("0.8.5"), "RESTART_AGENT"), (release("0.9.0"), "CONFIRM_IN_IDE")):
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

    def test_another_manager_s_deployment_is_never_taken_over(self):
        self.docker.containers["ledger"] = {"state": "running", "env": "/Users/me/trade/deploy/.env", "hash": "h"}
        _, state = self.prepare()
        self.assertEqual(state["code"], "NOT_MANAGED_HERE")
        self.assertFalse(self.env.exists())
        self.docker.containers.clear()
        (self.data / "deploy" / "x").mkdir(parents=True)
        (self.data / "deploy" / "current").symlink_to("x")  # what deploy/update.py leaves
        _, state = self.prepare(task="t2")
        self.assertEqual(state["code"], "NOT_MANAGED_HERE")
        self.assertEqual(self.ups(), [])

    def test_a_move_waits_while_paper_or_a_replay_works(self):
        self.prepare()
        with patch.object(setup, "paper_busy", return_value=["Paper runner trade-paper-7-runner"]):
            _, state = self.prepare(task="t2")
        self.assertEqual(state["code"], "BUSY")
        self.assertEqual(len(self.ups()), 1)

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
        with self.assertRaises(ValueError):
            setup.Progress(self.data, "../x", "prepare", "0.8.5")


if __name__ == "__main__":
    unittest.main()
