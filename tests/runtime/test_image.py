"""Runtime identity with synthetic images: digest pinning, the in-image probe, main builds and the
isolated container; no native economics claimed."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from engine import config as engine_config
from runtime import container, image
from runtime.identity import LAYOUT, validate_identity
from tests.helpers import assert_refused, refused


CONTRACT = engine_config.RUNTIME_CONTRACT
SOURCE_PATHS = LAYOUT["source_paths"]
IDENTITY = {"image_ref": "registry.invalid/research/native@sha256:" + "a" * 64, "image_digest": "sha256:" + "a" * 64,
            "platform": "linux/arm64", "runtime_contract": CONTRACT}


class IdentityTests(unittest.TestCase):
    def test_mutable_tags_conflicting_digests_and_unknown_fields_are_refused(self):
        for value in ({**IDENTITY, "image_ref": "registry.invalid/native:latest"},
                      {**IDENTITY, "image_digest": "sha256:" + "b" * 64},
                      {**IDENTITY, "extra": 1}, {key: IDENTITY[key] for key in ("image_ref", "image_digest")},
                      {**IDENTITY, "build_revision": "short"}, {**IDENTITY, "image_ref": 5}):
            with self.subTest(value=value):
                assert_refused(self, "RUNTIME_IDENTITY_INVALID", validate_identity, value)
        assert_refused(self, "RUNTIME_UNSUPPORTED", validate_identity, {**IDENTITY, "platform": "windows/amd64"})
        assert_refused(self, "RUNTIME_UNSUPPORTED", validate_identity,
                       {**IDENTITY, "runtime_contract": "replay-contract@v5"})
        self.assertEqual(validate_identity({**IDENTITY, "build_revision": "1" * 40})["build_revision"], "1" * 40)


class ProbeTests(unittest.TestCase):
    def probe(self, **changes):
        value = {"runtime_contract": CONTRACT, "engine_version": "fixture", "python_version": "fixture",
                 "dependency_lock_sha256": "b" * 64, "audit_source_sha256": "c" * 64,
                 "effective_config": {"fixture": True}, "source_files_sha256": {field: "d" * 64 for field in SOURCE_PATHS},
                 "effective_config_sha256": hashlib.sha256(b'{"fixture":true}').hexdigest()}
        return {**value, **changes}

    def inspect(self, probe=None, mounts=(), declared=SOURCE_PATHS, held=None):
        """`declared`: the RUNTIME_SOURCE_PATHS the image's own engine.config holds."""
        actual = {"RepoDigests": [IDENTITY["image_ref"]], "Os": "linux", "Architecture": "arm64",
                  "Id": "sha256:" + "e" * 64}
        outputs = [subprocess.CompletedProcess([], 0, json.dumps([actual]), ""),
                   subprocess.CompletedProcess([], 0, f"{json.dumps(declared)}\n{json.dumps(probe or self.probe())}\n", "")]
        with patch("runtime.image.subprocess.run", side_effect=outputs) as calls:
            result = image.inspect_runtime(IDENTITY, ["--symbols", "BTCUSDT"], list(mounts), None, held)
        return result, calls

    def test_the_probe_runs_the_runner_describing_itself_in_the_isolated_image(self):
        result, calls = self.inspect()
        self.assertEqual(result["image_config_digest"], "sha256:" + "e" * 64)
        command = calls.call_args_list[1].args[0]
        self.assertEqual(command[-6:], ["-c", container.DECLARED_THEN_RUN, "engine.run", "--describe", "--symbols", "BTCUSDT"])
        self.assertEqual(calls.call_count, 2, "#6193: one inspection and one container, the layout read in the probe's own")
        for flag in ("--read-only", "no-new-privileges", "never", "--rm"):
            self.assertIn(flag, command)
        self.assertEqual(command[command.index("--network") + 1], "none")
        self.assertNotIn("--mount", command)
        self.assertFalse({container.ROOM, container.RESERVED} & {label.split("=")[0] for label in command})
        # #6265: a probe inside a replay's reservation says its place and that reservation, as the stages do, so
        # another place on the engine counts the room while it probes
        _, held = self.inspect(held=("0" * 16, 4 * 2**30))
        said = held.call_args_list[1].args[0]
        self.assertEqual([said[at + 1] for at, flag in enumerate(said) if flag == "--label"][1:],
                         [f"{container.ROOM}={'0' * 16}", f"{container.RESERVED}={4 * 2**30}"])
        # #5128: a preliminary comparison reads the source's WARMUP periods on the run's image, isolated as the probe
        source = b"class S: pass\n"
        with patch("runtime.image.subprocess.run",
                   return_value=subprocess.CompletedProcess([], 0, '{"1-MINUTE": 0, "1-HOUR": 2}', "")) as calls:
            self.assertEqual(image.declared_warmup(IDENTITY, source, "S"), {"1-MINUTE": 0, "1-HOUR": 2})
        command = calls.call_args.args[0]
        self.assertEqual(command[-5:], ["-c", container.DECLARED_WARMUP, "/strategy/strategy.py", "S",
                                        hashlib.sha256(source).hexdigest()])
        for flag in ("--read-only", "no-new-privileges", "never", "--rm"):
            self.assertIn(flag, command)
        self.assertEqual(command[command.index("--network") + 1], "none")
        [mount] = [command[index + 1] for index, value in enumerate(command) if value == "--mount"]
        self.assertTrue(mount.endswith(",target=/strategy,readonly"))
        with (tempfile.TemporaryDirectory() as staging,
              patch("runtime.image.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "{}", "")) as calls):
            image.declared_warmup(IDENTITY, source, "S", held=Path(staging).resolve())
            self.assertIn(f"source={Path(staging).resolve()},", " ".join(calls.call_args.args[0]),
                          "a caller in a container names a directory the Docker host sees (#6712)")
        with patch("runtime.image.subprocess.run", return_value=subprocess.CompletedProcess([], 0, '["1-HOUR"]', "")):
            self.assertEqual(refused(image.declared_warmup, IDENTITY, source, "S").code, "RUNTIME_PROBE_INVALID")

    def test_a_probe_docker_failed_blames_docker_not_the_image(self):
        """#6300: a restart of docker-api ends the probe's client with 125."""
        for code, told in ((125, "RUNTIME_UNAVAILABLE"), (1, "RUNTIME_PROBE_INVALID")):
            with patch("runtime.image.subprocess.run",
                       return_value=subprocess.CompletedProcess([], code, "", "unexpected EOF")):
                self.assertEqual(refused(image.declared_warmup, IDENTITY, b"", "S").code, told)

    def test_an_image_is_checked_against_the_layout_it_declares(self):
        # The closure v8 images built before #4598 declare and hash: three more paths than the checkout's.
        earlier = (*SOURCE_PATHS, "engine/rest_pace.py", "engine/klines.py", "engine/binance_ban.py")
        result, _ = self.inspect(probe=self.probe(source_files_sha256={path: "d" * 64 for path in earlier}),
                                 declared=list(earlier))
        self.assertEqual(sorted(result["source_files_sha256"]), sorted(earlier))
        for hashed, declared in ((earlier, SOURCE_PATHS), (SOURCE_PATHS, earlier), (earlier[:-1], earlier)):
            with self.subTest(hashed=len(hashed), declared=len(declared)):
                probe = self.probe(source_files_sha256={path: "d" * 64 for path in hashed})
                caught = refused(self.inspect, probe=probe, declared=list(declared))
            self.assertEqual(caught.code, "RUNTIME_MISMATCH")
        without_config = tuple(path for path in SOURCE_PATHS if path != "engine/config.py")
        for declared in ("not a list", [], without_config, [*SOURCE_PATHS, SOURCE_PATHS[0]],
                         [*SOURCE_PATHS, "../outside.py"], [*SOURCE_PATHS, "/abs.py"],
                         [*SOURCE_PATHS, ["engine/fill.py"]]):
            with self.subTest(declared=declared):
                caught = refused(self.inspect, declared=declared)
            self.assertEqual(caught.code, "RUNTIME_PROBE_INVALID")

    def test_the_image_declares_the_checkouts_layout(self):
        argv = ["engine.run", "--describe", "--market-root", "/m", "--market-day", "c" * 32, "--symbols", "BTCUSDT",
                "--start", "2025-01-01T00:00:00Z", "--end", "2025-01-02T00:00:00Z"]
        printed, plain = (subprocess.run([sys.executable, *start, *argv], capture_output=True, text=True, check=True,
                                         cwd=Path(__file__).resolve().parents[2]).stdout
                          for start in (("-c", container.DECLARED_THEN_RUN), ("-m",)))
        declared, _, rest = printed.partition("\n")
        self.assertEqual(json.loads(declared), list(SOURCE_PATHS))
        self.assertEqual(rest, plain, "the runner describes itself as it does alone")
        # The WARMUP as the loader reads it, a period declared with no history included; what the source
        # prints while it loads is not the answer (#5128).
        from tests.engine.test_warmup import WARMED
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "strategy.py"
            path.write_text("print('loaded')\n" + WARMED.replace("DECLARED", repr({"1-HOUR": 0, "15-MINUTE": 4, "FUNDING": 2}))
                            .replace("ORDER_IN_HISTORY", "False").replace("ON_START", "pass"))
            found = subprocess.run([sys.executable, "-c", container.DECLARED_WARMUP, str(path), "Warmed",
                                    hashlib.sha256(path.read_bytes()).hexdigest()], capture_output=True, text=True,
                                   check=True)
        self.assertEqual((json.loads(found.stdout), found.stderr), ({"15-MINUTE": 4, "1-HOUR": 0, "FUNDING": 2, "METRICS": "5-MINUTE"}, "loaded\n"))

    def test_a_source_the_loader_refuses_is_not_the_images_fault(self):
        """#6736: `paper start` said to use a runtime image built by CI."""
        source = b"import os\n"

        def loads(command, **options):  # the container's command, on this checkout
            path = Path(folder) / "strategy.py"
            if source:
                path.write_bytes(source)
            return run([sys.executable, *command[-5:-3], str(path), *command[-2:]], **options)
        run = subprocess.run
        with tempfile.TemporaryDirectory() as folder, patch("runtime.image.subprocess.run", side_effect=loads):
            caught = refused(image.declared_warmup, IDENTITY, source, "S")
        self.assertEqual(caught.code, "SOURCE_REFUSED")
        self.assertRegex(caught.message, "SOURCE_REACH: .*import os")
        self.assertIn("candidate publish", caught.next_actions[0])
        source = b""  # the container does not see the file
        with tempfile.TemporaryDirectory() as folder, patch("runtime.image.subprocess.run", side_effect=loads):
            self.assertEqual(refused(image.declared_warmup, IDENTITY, source, "S").code, "RUNTIME_PROBE_INVALID")

    def test_a_disagreeing_probe_is_refused(self):
        for probe, code in ((self.probe(source_files_sha256={}), "RUNTIME_PROBE_INVALID"),
                            (self.probe(source_files_sha256={field: "x" * 64 for field in SOURCE_PATHS}),
                             "RUNTIME_PROBE_INVALID"),
                            (self.probe(effective_config_sha256="0" * 64), "RUNTIME_MISMATCH"),
                            (self.probe(runtime_contract="other"), "RUNTIME_MISMATCH")):
            with self.subTest(code=code):
                caught = refused(self.inspect, probe=probe)
            self.assertEqual(caught.code, code)
        with tempfile.TemporaryDirectory() as folder:
            caught = refused(self.inspect, mounts=[(Path(folder), "/reports", False)])
        self.assertEqual(caught.code, "RUNTIME_PROBE_INVALID")

    def test_the_runner_describes_the_paths_the_layout_declares(self):
        argv = ["--describe", "--market-root", "/m", "--market-day", "c" * 32, "--symbols", "BTCUSDT",
                "--start", "2025-01-01T00:00:00Z", "--end", "2025-01-02T00:00:00Z"]
        described = json.loads(subprocess.run([sys.executable, "-m", "engine.run", *argv], capture_output=True,
                                              text=True, check=True).stdout)
        self.assertEqual(described["runtime_contract"], "replay-contract@v8")
        self.assertEqual(CONTRACT, described["runtime_contract"])
        dockerfile = Path(__file__).resolve().parents[2] / "engine/runtime/Dockerfile"
        self.assertIn(f'{image.CONTRACT_LABEL}="{described["runtime_contract"]}"', dockerfile.read_text())
        root = Path(__file__).resolve().parents[2]
        self.assertEqual(described["source_files_sha256"],
                         {path: hashlib.sha256((root / path).read_bytes()).hexdigest() for path in SOURCE_PATHS})
        self.assertEqual(described["audit_source_sha256"],
                         hashlib.sha256((root / LAYOUT["audit_path"]).read_bytes()).hexdigest())

    def test_the_host_hashes_a_described_configuration_as_the_runner_does(self):
        def described(*extra):
            argv = ["--describe", "--market-day", "c" * 32, "--symbols", "BTCUSDT", "ETHUSDT",
                    "--start", "2025-01-01T00:00:00Z", "--trade-start", "2025-01-01T12:00:00Z",
                    "--end", "2025-01-02T00:00:00Z", *extra]
            return json.loads(subprocess.run([sys.executable, "-m", "engine.run", *argv], capture_output=True,
                                             text=True, check=True).stdout)
        with tempfile.TemporaryDirectory() as folder:
            for name in ("a", "b"):
                (Path(folder) / name).mkdir()
                (Path(folder) / name / "universe.json").write_text('{"members": ["BTCUSDT", "ETHUSDT"]}')
            # Unmounted market roots (as Live's probe): an existing one is read (test_describe_reads_market).
            runs = [described("--market-root", f"{folder}/a/market"), described("--market-root", f"{folder}/b/market"),
                    described("--market-root", f"{folder}/a/market", "--universe", f"{folder}/a/universe.json"),
                    described("--market-root", f"{folder}/b/market", "--universe", f"{folder}/b/universe.json")]
        for run in runs:  # as the start receipt seals it and ingest reads it back
            receipt = json.loads(json.dumps({"effective_config": run["effective_config"]}).encode())
            self.assertEqual(engine_config.config_sha256(receipt["effective_config"]), run["effective_config_sha256"])
        hashes = [run["effective_config_sha256"] for run in runs]
        self.assertEqual((hashes[0] == hashes[1], hashes[2] == hashes[3], hashes[0] == hashes[2]), (True, True, False))


class ResolveTests(unittest.TestCase):
    DIGEST = "sha256:" + "f" * 64
    REVISION = "1" * 40

    def image(self, repository=image.REPOSITORY, revision=REVISION, contract=CONTRACT):
        labels = {image.REVISION_LABEL: revision, **({image.CONTRACT_LABEL: contract} if contract else {})}
        return {"RepoDigests": [f"{repository}@{self.DIGEST}"], "Os": "linux", "Architecture": "arm64",
                "Config": {"Labels": labels}}

    def docker(self, found):
        def run(command, **kwargs):
            if command[1] == "pull":
                return subprocess.CompletedProcess(command, 0, "", "")
            return subprocess.CompletedProcess(command, 0, json.dumps([found]), "")
        return run

    def test_the_default_reference_pulls_the_main_tag_and_reads_the_identity_from_the_image(self):
        with patch("runtime.image.subprocess.run", side_effect=self.docker(self.image())) as calls:
            identity = image.resolve()
        pulled = [call.args[0] for call in calls.call_args_list if call.args[0][1] == "pull"]
        self.assertEqual(pulled, [["docker", "pull", "--quiet", image.CURRENT],  # then by digest, or moving the tag
                                  ["docker", "pull", "--quiet", f"{image.REPOSITORY}@{self.DIGEST}"]])  # orphans it
        self.assertEqual(identity, {"image_ref": f"{image.REPOSITORY}@{self.DIGEST}", "image_digest": self.DIGEST,
                                    "platform": "linux/arm64", "runtime_contract": CONTRACT,
                                    "build_revision": self.REVISION})

    def test_a_local_digest_reference_is_not_pulled(self):
        reference = f"{image.REPOSITORY}@{self.DIGEST}"
        with patch("runtime.image.subprocess.run", side_effect=self.docker(self.image())) as calls:
            self.assertEqual(image.resolve(reference)["image_ref"], reference)
        self.assertNotIn("pull", [call.args[0][1] for call in calls.call_args_list])

    def test_a_missing_or_malformed_revision_label_resolves_without_a_build_revision(self):
        reference = f"{image.REPOSITORY}@{self.DIGEST}"
        for revision in (None, "short"):
            with self.subTest(revision=revision), \
                    patch("runtime.image.subprocess.run", side_effect=self.docker(self.image(revision=revision))):
                self.assertIsNone(image.resolve(reference)["build_revision"])

    def test_unpullable_unlabelled_and_ambiguous_images_are_refused(self):
        def fails(command, **kwargs):
            return subprocess.CompletedProcess(command, 1, "", "no such image")
        with patch("runtime.image.subprocess.run", side_effect=fails):
            assert_refused(self, "RUNTIME_UNAVAILABLE", image.resolve, "registry.invalid/x:main")
        with patch("runtime.image.subprocess.run", side_effect=self.docker(self.image(contract=None))):
            assert_refused(self, "RUNTIME_IDENTITY_INVALID", image.resolve)
        twice = {**self.image(), "RepoDigests": [f"{image.REPOSITORY}@{self.DIGEST}",
                                                 f"{image.REPOSITORY}@sha256:" + "0" * 64]}
        with patch("runtime.image.subprocess.run", side_effect=self.docker(twice)):
            assert_refused(self, "RUNTIME_DIGEST_AMBIGUOUS", image.resolve)
            # #4955: a digest reference names one of them, as RUNTIME_DIGEST_AMBIGUOUS's next action says
            for digest in sorted(twice["RepoDigests"]):
                self.assertEqual(image.resolve(digest)["image_ref"], digest)
            assert_refused(self, "RUNTIME_MISMATCH", image.resolve, f"{image.REPOSITORY}@sha256:" + "9" * 64)

    def test_paper_and_live_refuse_an_image_that_is_not_the_execution_image(self):
        reference = f"{image.REPOSITORY}@{self.DIGEST}"
        execution = self.image()
        execution["Config"]["Labels"][image.TITLE_LABEL] = image.EXECUTION_TITLE
        with patch("runtime.image.subprocess.run", side_effect=self.docker(execution)):
            self.assertEqual(image.resolve(reference, execution=True)["image_ref"], reference)
        replay = self.image()
        replay["Config"]["Labels"][image.TITLE_LABEL] = "Trade native replay runtime"
        with patch("runtime.image.subprocess.run", side_effect=self.docker(replay)):
            self.assertEqual(image.resolve(reference)["image_ref"], reference, "research takes either image")
            assert_refused(self, "RUNTIME_NOT_EXECUTION", image.resolve, reference, execution=True)
        root = Path(engine_config.ROOT) / "engine" / "runtime"
        labels = {name: (root / name).read_text() for name in ("Dockerfile", "replay.Dockerfile")}
        self.assertIn(f'{image.TITLE_LABEL}="{image.EXECUTION_TITLE}"', labels["Dockerfile"])
        self.assertNotIn(image.EXECUTION_TITLE, labels["replay.Dockerfile"])

    def test_a_docker_call_gets_the_docker_clients_variables_alone(self):
        seen = []

        def run(command, **kwargs):
            seen.append(kwargs.get("env"))
            return self.docker(self.image())(command, **kwargs)
        with patch.dict("os.environ", {"TRADE_SECRET_PROBE": "x", "DOCKER_HOST": "unix:///x"}), \
                patch("runtime.image.subprocess.run", side_effect=run):
            image.resolve(f"{image.REPOSITORY}@{self.DIGEST}")
            image._in_image(["docker", "version"], "probe", "x")
        self.assertTrue(seen)
        for env in seen:
            self.assertIsNotNone(env, "never the whole host environment")
            self.assertNotIn("TRADE_SECRET_PROBE", env)
            self.assertEqual(env["DOCKER_HOST"], "unix:///x")

    def test_no_docker_client_is_refused_as_unavailable(self):
        with patch("runtime.image.subprocess.run", side_effect=FileNotFoundError("docker")):
            caught = refused(image._docker, "image", "inspect", "x", timeout=1, reference="x")
        self.assertEqual(caught.code, "RUNTIME_UNAVAILABLE")
        self.assertIn("Docker must be installed", str(caught))

    def test_a_hung_docker_call_is_refused_as_unavailable_within_its_timeout(self):
        def hangs(command, **kwargs):  # a credential helper that never answers
            if command[1] == "pull":
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
            return subprocess.CompletedProcess(command, 1, "", "no such image")
        with patch("runtime.image.subprocess.run", side_effect=hangs) as calls:
            refusal = assert_refused(self, "RUNTIME_UNAVAILABLE", image.resolve)
        self.assertEqual([call.kwargs["timeout"] for call in calls.call_args_list], [image.PULL_TIMEOUT])
        self.assertIn(f"docker pull {image.CURRENT} did not finish within {image.PULL_TIMEOUT} s", refusal.message)
        self.assertIn("credential helper", refusal.message)
        killed = []

        def probe_hangs(command, **kwargs):
            if command[:2] == ["docker", "kill"]:
                killed.append(command[2])
                return subprocess.CompletedProcess(command, 0, "", "")
            if "--describe" in command:
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
            return subprocess.CompletedProcess(command, 0, json.dumps([{
                "RepoDigests": [IDENTITY["image_ref"]], "Os": "linux", "Architecture": "arm64"}]), "")
        with patch("runtime.image.subprocess.run", side_effect=probe_hangs) as calls:
            assert_refused(self, "RUNTIME_UNAVAILABLE", image.inspect_runtime, IDENTITY, ["--symbols", "BTCUSDT"])
        probe = next(call.args[0] for call in calls.call_args_list if "--describe" in call.args[0])
        self.assertEqual(killed, [probe[probe.index("--name") + 1]], "the hung probe container is killed by name")
        killed.clear()

        def interrupted(command, **kwargs):  # #4791: an interrupt, not only a timeout, leaves the container running
            if "--describe" in command:
                raise KeyboardInterrupt
            return probe_hangs(command, **kwargs)
        with patch("runtime.image.subprocess.run", side_effect=interrupted), self.assertRaises(KeyboardInterrupt):
            image.inspect_runtime(IDENTITY, ["--symbols", "BTCUSDT"])
        self.assertEqual(len(killed), 1, "the interrupted probe container is killed by name")


# A revision's runtime files: its declared source paths, auditor and lock (runtime.image._require_build reads them).
FILES = {path: path.encode() for path in [*SOURCE_PATHS, LAYOUT["audit_path"], LAYOUT["lock_path"]]}
FILES["engine/config.py"] = ("RUNTIME_SOURCE_PATHS = " + repr(SOURCE_PATHS) + "\n").encode()


def lock(pin: str = "1.0") -> bytes:
    """A `uv.lock` pinning dependency `a` of the project's own editable package."""
    return (f'version = 1\n\n[[package]]\nname = "a"\nversion = "{pin}"\nsource = {{ registry = "https://pypi.org/simple" }}\n\n'
            f'[[package]]\nname = "trade-research"\nversion = "0.4.2"\nsource = {{ editable = "." }}\n'
            'dependencies = [{ name = "a" }]\n').encode()


FILES[LAYOUT["lock_path"]] = lock()


def build_inspection(files: dict) -> dict:
    """The probe's source, auditor and lock hashes of an image holding `files`."""
    return {"source_files_sha256": {path: hashlib.sha256(files[path]).hexdigest() for path in SOURCE_PATHS},
            "audit_source_sha256": hashlib.sha256(files[LAYOUT["audit_path"]]).hexdigest(),
            "dependency_lock_sha256": engine_config.dependency_lock_sha256(files[LAYOUT["lock_path"]])}


def _git(*argv: str, cwd) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *argv], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def branch_build(root: Path) -> tuple[Path, str]:
    """An origin whose main holds FILES, then one later commit, and whose branch `side` adds a commit not on main,
    and a full clone of origin's main alone, so the side commit is not local; returns (the clone, the side commit)."""
    origin, checkout = root / "origin", root / "checkout"
    _git("init", "--quiet", "--initial-branch", "main", str(origin), cwd=root)
    _git("config", "uploadpack.allowFilter", "true", cwd=origin)
    for path, data in FILES.items():
        (origin / path).parent.mkdir(parents=True, exist_ok=True)
        (origin / path).write_bytes(data)
    _git("add", ".", cwd=origin)
    _git("commit", "--quiet", "-m", "runtime", cwd=origin)
    _git("checkout", "--quiet", "-b", "side", cwd=origin)
    (origin / "notes.txt").write_text("a branch change outside the runtime files\n")
    _git("add", ".", cwd=origin)
    _git("commit", "--quiet", "-m", "side", cwd=origin)
    side = _git("rev-parse", "HEAD", cwd=origin)
    _git("checkout", "--quiet", "main", cwd=origin)
    _git("commit", "--quiet", "--allow-empty", "-m", "service", cwd=origin)
    _git("clone", "--quiet", "--single-branch", "--branch", "main", f"file://{origin}", str(checkout), cwd=root)
    return checkout, side


class MainBuildTests(unittest.TestCase):
    DIGEST = "sha256:" + "f" * 64
    REVISION = "1" * 40
    FILES = FILES

    def inspection(self, files):
        return build_inspection(files)

    def check(self, repository=image.REPOSITORY, revision=REVISION, on_main=True, inspection=None):
        def git(*argv, cwd=None):
            if argv[0] == "merge-base":
                return subprocess.CompletedProcess(argv, 0 if on_main else 1, b"", b"")
            if argv[0] == "show":
                return subprocess.CompletedProcess(argv, 0, self.FILES[argv[1].split(":", 1)[1]], b"")
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        identity = {"image_ref": f"{repository}@{self.DIGEST}", "image_digest": self.DIGEST, "platform": "linux/arm64",
                    "runtime_contract": CONTRACT, **({"build_revision": revision} if revision else {})}
        found = {"RepoDigests": [identity["image_ref"]], "Config": {"Labels": {}}}
        with patch("runtime.image._git", side_effect=git), \
                patch("runtime.image.subprocess.run",
                      return_value=subprocess.CompletedProcess([], 0, json.dumps([found]), "")):
            return image.require_main_build(identity, inspection or self.inspection(self.FILES))

    def test_a_fetch_of_main_that_never_finishes_leaves_the_runtime_unavailable(self):
        def fetch_hangs(command, **kwargs):
            if command[:2] == ["git", "fetch"]:
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
            return subprocess.CompletedProcess(command, 1, b"", b"")  # the revision is not known locally yet
        identity = {"image_ref": f"{image.REPOSITORY}@{self.DIGEST}", "image_digest": self.DIGEST,
                    "platform": "linux/arm64", "runtime_contract": CONTRACT, "build_revision": self.REVISION}
        with patch("runtime.image.subprocess.run", side_effect=fetch_hangs) as calls:
            refusal = assert_refused(self, "RUNTIME_UNAVAILABLE", image.require_main_build, identity,
                                     self.inspection(self.FILES))
        self.assertEqual({call.kwargs["timeout"] for call in calls.call_args_list}, {image.GIT_TIMEOUT})
        self.assertIn(f"git fetch --quiet origin main did not finish within {image.GIT_TIMEOUT} s", refusal.message)

    def test_live_also_checks_every_engine_file_of_an_execution_image(self):
        files = {**self.FILES, "engine/live.py": b"live code"}
        listing = "\n".join(sorted({path.split("/", 1)[1] for path in files if path.startswith("engine/")}))

        def check(held: dict):
            def git(*argv, cwd=None):
                if argv[0] == "merge-base":
                    return subprocess.CompletedProcess(argv, 0, b"", b"")
                if argv[0] == "ls-tree":
                    return subprocess.CompletedProcess(argv, 0, (listing + "\n").encode(), b"")
                if argv[0] == "show":
                    return subprocess.CompletedProcess(argv, 0, files[argv[1].split(":", 1)[1]], b"")
                return subprocess.CompletedProcess(argv, 0, b"", b"")
            sources = {path: hashlib.sha256(data).hexdigest() for path, data in held.items()
                       if path.startswith("engine/") and path.endswith(".py")}
            identity = {"image_ref": f"{image.REPOSITORY}@{self.DIGEST}", "image_digest": self.DIGEST,
                        "platform": "linux/arm64", "runtime_contract": CONTRACT, "build_revision": self.REVISION}
            with patch("runtime.image._git", side_effect=git), \
                    patch("runtime.image._in_image", return_value=sources) as probe:
                found = image.require_main_build(identity, self.inspection(self.FILES), execution=True)
            self.assertIn("--rm", probe.call_args.args[0])
            return found

        self.assertEqual(check(files), self.REVISION)
        replay_only = {path: data for path, data in files.items() if path != "engine/live.py"}
        caught = refused(check, replay_only)
        self.assertEqual((caught.code, caught.missing), ("RUNTIME_NOT_MAIN", ("engine/live.py",)))
        caught = refused(check, {**files, "engine/live.py": b"changed live code"})
        self.assertIn("engine/live.py", caught.message)

    def test_other_builds_are_refused(self):
        for options in ({"repository": "localhost:15000/trade"}, {"revision": None}):
            with self.subTest(options=options):
                caught = refused(lambda: self.check(**options))
            self.assertEqual(caught.code, "RUNTIME_NOT_MAIN")


class CiBuildTests(unittest.TestCase):
    """Explorations and prechecks take a CI image of this repository from any branch (runtime.require_ci_build)."""
    DIGEST = "sha256:" + "f" * 64

    def identity(self, revision: str | None, repository: str = image.REPOSITORY) -> dict:
        return {"image_ref": f"{repository}@{self.DIGEST}", "image_digest": self.DIGEST, "platform": "linux/arm64",
                "runtime_contract": CONTRACT, **({"build_revision": revision} if revision else {})}

    def test_a_branch_build_passes_but_stays_out_of_validation(self):
        with tempfile.TemporaryDirectory() as scratch:
            checkout, side = branch_build(Path(scratch))
            with patch("runtime.image.CHECKOUT", checkout):
                self.assertEqual(image.require_ci_build(self.identity(side), build_inspection(FILES)), side)
                assert_refused(self, "RUNTIME_NOT_MAIN", image.require_main_build, self.identity(side),
                               build_inspection(FILES))
                # Ceremony audit A1: the registry is the trust, so a research build runs no git at all
                with patch("runtime.image._git", side_effect=AssertionError("git ran")):
                    self.assertEqual(image.require_ci_build(self.identity("e" * 40), build_inspection(FILES)), "e" * 40)
            # A CI image ships a one-commit .git: main's history is read from origin for a main build.
            shallow, runtime = Path(scratch) / "shallow", _git("rev-parse", "main~1", cwd=Path(scratch) / "origin")
            _git("clone", "--quiet", "--depth", "1", f"file://{Path(scratch) / 'origin'}", str(shallow), cwd=scratch)
            with patch("runtime.image.CHECKOUT", shallow):
                self.assertEqual(image.require_ci_build(self.identity(side), build_inspection(FILES)), side)
                self.assertEqual(image.require_main_build(self.identity(runtime), build_inspection(FILES)), runtime)
                assert_refused(self, "RUNTIME_NOT_MAIN", image.require_main_build, self.identity(side),
                               build_inspection(FILES))

    def test_other_registries_and_unlabelled_images_are_no_ci_build(self):
        with tempfile.TemporaryDirectory() as scratch:
            checkout, side = branch_build(Path(scratch))
            unlabelled = {"RepoDigests": [self.identity(None)["image_ref"]], "Config": {"Labels": {}}}
            cases = {"another registry": self.identity(side, "localhost:15000/trade-runtime"),
                     "no revision label": self.identity(None)}
            with patch("runtime.image.CHECKOUT", checkout), patch("runtime.image._image", return_value=unlabelled):
                for case, identity in cases.items():
                    with self.subTest(case=case):
                        assert_refused(self, "RUNTIME_NOT_CI_BUILT", image.require_ci_build, identity,
                                       build_inspection(FILES))
                # Ceremony audit A1: a CI build's code is not hashed against its revision's files
                changed = {**FILES, "engine/run.py": b"changed code", LAYOUT["lock_path"]: lock(pin="1.1")}
                self.assertEqual(image.require_ci_build(self.identity(side), build_inspection(changed)), side)


class ContainerTests(unittest.TestCase):
    def test_only_reports_are_writable_and_the_name_is_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            command = container.container_command(IDENTITY, [(path, "/inputs/catalog", True), (path, "/reports", False)],
                                                  "engine.audit", [], "replay-x")
            self.assertEqual(command[:4], ["docker", "run", "--name", "replay-x"])
            self.assertIn(f"type=bind,source={path.resolve()},target=/inputs/catalog,readonly", command)
            self.assertIn(f"type=bind,source={path.resolve()},target=/reports", command)
            self.assertEqual(command[command.index("--memory"):command.index("--memory") + 4],
                             ["--memory", "16g", "--memory-swap", "16g"], "the stage limit by default")
            limited = container.container_command(IDENTITY, [(path, "/reports", False)], "engine.audit", [], "replay-x",
                                                  memory=6 * 2**30 + 1)
            self.assertEqual(limited[limited.index("--memory"):limited.index("--memory") + 4],
                             ["--memory", "6145m", "--memory-swap", "6145m"], "a history segment's lower limit, MiB up")
            # #4958 M1: Docker reads a zero limit as none, and a name may not be read as an option
            for memory in (0, -1, True):
                with self.subTest(memory=memory):
                    with self.assertRaisesRegex(ValueError, "memory limit"):
                        container.container_command(IDENTITY, [(path, "/reports", False)], "engine.audit", [],
                                                    "replay-x", memory=memory)
            # #6203: a probe reserves no room among the replays, so it never has the stage limit: its own small one,
            # or for the identity probe that reads an export the one its caller sized (container.probe_memory)
            for probe in (container.command(IDENTITY, [], "engine.run", [], name="probe"),
                          container.declared_warmup_command(IDENTITY, path, "S", "a" * 64, name="probe"),
                          container.execution_sources_command(IDENTITY, name="probe")):
                self.assertEqual(probe[probe.index("--memory"):probe.index("--memory") + 4],
                                 ["--memory", "256m", "--memory-swap", "256m"])
            sized = container.command(IDENTITY, [(path, "/inputs/market", True)], "engine.run", [], name="probe",
                                      memory=container.probe_memory(50))
            self.assertEqual(sized[sized.index("--memory"):sized.index("--memory") + 4],
                             ["--memory", "1598m", "--memory-swap", "1598m"])
            self.assertEqual([container.probe_memory(10_000), container.probe_memory(1, 10**9)],
                             [container.STAGE_MEMORY_BYTES] * 2, "at most the stage limit")
            for build in (lambda name: container.container_command(IDENTITY, [(path, "/reports", False)], "engine.audit",
                                                                   [], name),
                          lambda name: container.command(IDENTITY, [], "engine.run", [], name=name),
                          lambda name: container.declared_warmup_command(IDENTITY, path, "S", "a" * 64, name=name),
                          lambda name: container.execution_sources_command(IDENTITY, name=name)):
                for name in ("--bad", "", "a b", None):
                    with self.subTest(name=name):
                        with self.assertRaisesRegex(ValueError, "container name"):
                            build(name)
