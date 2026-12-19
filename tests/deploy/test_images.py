"""Which admitted images a compose env file gets, with the channel and the registry faked."""
from pathlib import Path
import json
import tempfile
import unittest
import unittest.mock
from unittest.mock import Mock

from deploy.images import admitted, channel_source, native, replay_of, resolve, write_env
from deploy.release_host import IMAGE_REF, SOURCE


OLD, NEW, LATEST = "a" * 40, "b" * 40, "c" * 40
AMD, ARM, OTHER = "sha256:" + "1" * 64, "sha256:" + "2" * 64, "sha256:" + "3" * 64
IDE = "ghcr.io/qoeop/trade-ide"


def record(revision, image=True):
    return {"revision": revision, "image": f"{IDE}@{AMD}" if image else None,
            "service": f"svc-{revision}" if image else None, "runtime": "runtime"}


class Registry:
    """One build per digest; `index` is what the sha tag of each revision publishes."""

    def __init__(self, configs, index):
        self.configs, self.index = configs, index

    def config(self, _repository, digest):
        architecture, revision, source = self.configs[digest]
        return {"architecture": architecture, "config": {"Labels": {
            "org.opencontainers.image.revision": revision, "org.opencontainers.image.source": source}}}

    def manifest(self, _repository, reference):
        return {"manifests": [{"digest": digest, "platform": {"architecture": architecture}}
                              for architecture, digest in self.index[reference].items()]}


def built(index=None, configs=None):
    return Registry(configs or {AMD: ("amd64", NEW, SOURCE), ARM: ("arm64", NEW, SOURCE)},
                    {f"sha-{NEW}": index or {"amd64": AMD, "arm64": ARM}})


class AdmittedTests(unittest.TestCase):
    def test_a_newer_revision_still_in_checks_leaves_the_newest_admitted(self):
        history = [record(LATEST, image=False), record(NEW), record(NEW, image=False), record(OLD)]
        self.assertEqual(admitted(history)["revision"], NEW)

    def test_a_later_null_withdraws_that_revision_only(self):
        history = [record(NEW, image=False), record(NEW), record(OLD)]
        self.assertEqual(admitted(history)["revision"], OLD)
        with self.assertRaises(RuntimeError):
            admitted(history, NEW)

    def test_a_revision_can_be_named(self):
        self.assertEqual(admitted([record(NEW), record(OLD)], OLD)["revision"], OLD)

    def test_a_record_that_names_only_the_ide_is_never_chosen(self):
        with self.assertRaises(RuntimeError):
            admitted([{"revision": OLD, "image": f"{IDE}@{AMD}"}])


class NativeTests(unittest.TestCase):
    def test_this_cpu_gets_its_image_of_the_admitted_build(self):
        self.assertEqual(native(built(), f"{IDE}@{AMD}", IMAGE_REF, "arm64", NEW), (f"{IDE}@{ARM}", NEW))
        self.assertEqual(native(built(), f"{IDE}@{AMD}", IMAGE_REF, "amd64", NEW), (f"{IDE}@{AMD}", NEW))

    def test_refuses_a_build_that_cannot_be_bound_to_the_admission(self):
        cases = {
            "another revision": (built(), f"{IDE}@{AMD}", OLD),
            "the tag moved to another build": (built(index={"amd64": OTHER, "arm64": ARM},
                                                     configs={AMD: ("amd64", NEW, SOURCE)}), f"{IDE}@{AMD}", NEW),
            "no image for this CPU": (built(index={"amd64": AMD}), f"{IDE}@{AMD}", NEW),
            "the sibling is another revision": (built(configs={AMD: ("amd64", NEW, SOURCE), ARM: ("arm64", OLD, SOURCE)}),
                                                f"{IDE}@{AMD}", NEW),
            "the sibling is another CPU": (built(configs={AMD: ("amd64", NEW, SOURCE), ARM: ("amd64", NEW, SOURCE)}),
                                           f"{IDE}@{AMD}", NEW),
            "another repository's source": (built(configs={AMD: ("amd64", NEW, "https://example.invalid/x")}),
                                            f"{IDE}@{AMD}", NEW),
            "a moving tag": (built(), f"{IDE}:main", NEW),
            "another package": (built(), f"ghcr.io/qoeop/other@{AMD}", NEW),
        }
        for name, (registry, reference, revision) in cases.items():
            with self.subTest(name), self.assertRaises(RuntimeError):
                native(registry, reference, IMAGE_REF, "arm64", revision)


class ResolveTests(unittest.TestCase):
    def test_actual_registry_runtime_revision_must_match_service_inputs(self):
        class OlderRuntime(Registry):
            def config(self, repository, digest):
                value = super().config(repository, digest)
                if repository.endswith("/trade-runtime"):
                    value["config"]["Labels"]["org.opencontainers.image.revision"] = OLD
                return value

            def manifest(self, repository, reference):
                # The release's runtime is the execution image, whose index is exec-sha-REV; sha-REV is the replay
                # image's, which holds other digests.
                if repository.endswith("/trade-runtime"):
                    if not reference.startswith("exec-"):
                        raise KeyError(reference)
                    reference = reference.removeprefix("exec-")
                return super().manifest(repository, reference)

        registry = OlderRuntime({AMD: ("amd64", NEW, SOURCE), ARM: ("arm64", NEW, SOURCE)},
                                {f"sha-{sha}": {"amd64": AMD, "arm64": ARM} for sha in (OLD, NEW)})
        source = Mock()
        source.ancestor.return_value = True
        admission = {"revision": NEW, "image": f"{IDE}@{AMD}",
                     "service": f"ghcr.io/qoeop/trade-service@{AMD}",
                     "runtime": f"ghcr.io/qoeop/trade-runtime@{AMD}"}
        source.git.side_effect = lambda *args: {"log": "commit", "show": json.dumps(admission),
                                                "rev-parse": LATEST}[args[0]]
        revision, values = resolve(source, registry, "arm64", None)
        self.assertEqual(revision, NEW)
        self.assertEqual(values["TRADE_RUNTIME_IMAGE"], f"ghcr.io/qoeop/trade-runtime@{ARM}")
        self.assertEqual(values["TRADE_REPLAY_IMAGE"], "")  # the record, staged too, recorded no pair
        admission["replay"] = f"ghcr.io/qoeop/trade-runtime@{OTHER}"  # the index digest, for every CPU
        self.assertEqual(resolve(source, registry, "arm64", None)[1]["TRADE_REPLAY_IMAGE"], admission["replay"])

    def test_a_build_off_main_is_refused(self):
        class Source:
            def git(self, *args):
                if args[0] == "log":
                    return "commit"
                if args[0] == "show":
                    return json.dumps({"revision": NEW, "image": f"{IDE}@{AMD}",
                                       "service": f"ghcr.io/qoeop/trade-service@{AMD}",
                                       "runtime": f"ghcr.io/qoeop/trade-runtime@{AMD}"}, separators=(",", ":"))
                return LATEST

            def ancestor(self, before, after):
                return False

        with self.assertRaisesRegex(RuntimeError, "not on main"):
            resolve(Source(), built(), "arm64", None)

    def test_versions_by_default_and_every_main_build_only_when_asked(self):
        for arguments, branch in (((), "refs/heads/deploy-ready"), (("main-ready",), "refs/heads/main-ready")):
            source = Mock()
            source.ancestor.return_value = True
            source.git.side_effect = lambda *args: {"log": "", "rev-parse": LATEST}[args[0]]
            with self.subTest(branch), self.assertRaisesRegex(RuntimeError, "no admitted record"):
                resolve(source, built(), "arm64", None, *arguments)
            source.git.assert_called_once_with("log", "--format=%H", branch, "--", "release.json")


class ReplayTests(unittest.TestCase):
    PAIR = "ghcr.io/qoeop/trade-runtime@sha256:" + "9" * 64

    def source(self, *staged):
        """A channel source whose main-ready holds `staged`, newest first; deploy-ready holds nothing."""
        source = Mock()
        commits = [f"c{index}" for index in range(len(staged))]

        def git(*args):
            if args[0] == "log":
                return "\n".join(commits) if args[2] == "refs/heads/main-ready" else ""
            return json.dumps(staged[commits.index(args[1].split(":")[0])])
        source.git.side_effect = git
        return source

    def test_a_main_ready_record_names_its_own_pair_or_none(self):
        for value, expected in ((self.PAIR, self.PAIR), (None, "")):
            with self.subTest(value=value):
                self.assertEqual(replay_of(self.source(), {**record(NEW), "replay": value}), expected)

    def test_a_deploy_ready_record_takes_the_pair_main_ready_recorded_for_its_revision(self):
        version = record(NEW)  # deploy-ready keeps the four fields earlier hosts read
        cases = {
            "the newest record of the revision": ((record(LATEST), {**record(NEW), "replay": self.PAIR},
                                                   {**record(NEW), "replay": None}), self.PAIR),
            "a record from before pairing": ((record(NEW),), ""),
            "withheld since": (({**record(NEW, image=False), "replay": None}, {**record(NEW), "replay": self.PAIR}),
                               ""),
            "never staged": ((record(LATEST),), ""),
        }
        for case, (staged, expected) in cases.items():
            with self.subTest(case):
                self.assertEqual(replay_of(self.source(*staged), version), expected)

    def test_only_an_exact_replay_runtime_reference_is_written(self):
        for value in ("ghcr.io/qoeop/trade-runtime:main", "ghcr.io/qoeop/trade-service@sha256:" + "9" * 64, 7):
            with self.subTest(value=value), self.assertRaisesRegex(RuntimeError, "replay runtime"):
                replay_of(self.source(), {**record(NEW), "replay": value})

    def test_every_channel_fetches_main_ready_for_the_pair(self):
        for channel, branch in (("deploy", "deploy-ready"), ("main", "main-ready")):
            with self.subTest(channel), tempfile.TemporaryDirectory() as state, \
                    unittest.mock.patch("deploy.images.GitSource") as made:
                self.assertEqual(channel_source(Path(state), channel), (made.return_value, branch))
                made.return_value.git.assert_called_once_with(
                    "fetch", "--filter=blob:none", "origin", "refs/heads/main-ready:refs/heads/main-ready")


class WriteEnvTests(unittest.TestCase):
    def test_replaces_its_keys_and_keeps_every_other_line(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text("TRADE_UID=1\n# a note\nexport TRADE_IDE_IMAGE=old # pinned\nTRADE_DATA=/x\n")
            path.chmod(0o640)
            write_env(path, {"TRADE_IDE_IMAGE": "new", "TRADE_SERVICE_IMAGE": "svc"})
            self.assertEqual(path.read_text(),  # #5019: an `export` line is the same key, not left beside the new one
                             "TRADE_UID=1\n# a note\nTRADE_DATA=/x\nTRADE_IDE_IMAGE=new\nTRADE_SERVICE_IMAGE=svc\n")
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            self.assertEqual([item.name for item in Path(directory).iterdir()], [".env"])
