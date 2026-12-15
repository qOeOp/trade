"""Fixed source layouts are selected by trusted Git, in Live's main check (an execution image's code is its
revision's bytes); a reproduction image is not hashed against its revision (ceremony audit A1)."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from engine import config
from runtime import image
from runtime.identity import LAYOUT
from tests.runtime import test_image as image_tests
from tests.helpers import refused


CONTRACT = config.RUNTIME_CONTRACT
CURRENT = LAYOUT["source_paths"]
# An incomplete map: five of the current files; no image of this contract reports it.
INCOMPLETE = ("engine/config.py", "engine/run.py", "engine/load.py", "engine/report.py", "engine/compare.py")
# A map v8 images built before a closure change report and their revision declares.
EARLIER = (*CURRENT, "engine/live_errors.py")


def declaration(paths):
    return ("RUNTIME_SOURCE_PATHS = " + repr(paths) + "\n").encode()


class SourceIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="source-identity-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.root = Path(cls.temporary.name)
        cls.git("init", "--quiet", "--initial-branch", "main")
        cls.builds, cls.engines = [], []
        for paths in (INCOMPLETE, CURRENT, EARLIER):
            files = {path: (path + "\n").encode() for path in (*paths, "engine/audit.py", "uv.lock")}
            files["engine/config.py"] = declaration(paths)
            files["uv.lock"] = image_tests.lock()
            for path, raw in files.items():
                destination = cls.root / path
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(raw)
            cls.git("add", ".")
            cls.git("commit", "--quiet", "-m", "source layout")
            revision = cls.git("rev-parse", "HEAD").strip()
            identity = {"image_ref": image.REPOSITORY + "@sha256:" + "a" * 64,
                        "image_digest": "sha256:" + "a" * 64, "platform": "linux/arm64",
                        "runtime_contract": CONTRACT, "build_revision": revision}
            inspection = {"source_files_sha256": {path: hashlib.sha256(files[path]).hexdigest() for path in paths},
                          "audit_source_sha256": hashlib.sha256(files["engine/audit.py"]).hexdigest(),
                          "dependency_lock_sha256": config.dependency_lock_sha256(files["uv.lock"])}
            engine = {path: hashlib.sha256(raw).hexdigest() for path, raw in files.items()
                      if path.startswith("engine/") and path.endswith(".py")}
            cls.builds.append((identity, inspection))
            cls.engines.append(engine)
        cls.git("update-ref", "refs/remotes/origin/main", "HEAD")

    @classmethod
    def git(cls, *args):
        return subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
                               "-c", "commit.gpgsign=false", *args], cwd=cls.root, capture_output=True,
                              text=True, check=True).stdout

    def live(self, build, identity, inspection):
        """Live's main check of `identity`, the image holding build `build`'s engine/*.py files."""
        with patch.object(image, "CHECKOUT", self.root), \
                patch.object(image, "_execution_sources", return_value=dict(self.engines[build])):
            return image.require_main_build(identity, inspection, execution=True)

    def check(self, build, inspection=None):
        identity, original = self.builds[build]
        return self.live(build, identity, original if inspection is None else inspection)

    def refused(self, build, inspection):
        self.assertEqual(refused(self.check, build, inspection).code, "RUNTIME_NOT_MAIN")

    def test_a_main_build_covers_exactly_its_own_revisions_layout(self):
        before = json.dumps(self.builds, sort_keys=True)
        self.assertEqual(self.check(1), self.builds[1][0]["build_revision"])
        self.assertEqual(json.dumps(self.builds, sort_keys=True), before)
        for build in (0, 2):  # revisions declaring another map, each with an image of it
            self.assertEqual(self.check(build), self.builds[build][0]["build_revision"])
        self.refused(1, self.builds[0][1])  # no new-revision downgrade to the shorter map
        downgraded = deepcopy(self.builds[1][1])
        downgraded["source_files_sha256"] = {key: value for key, value in downgraded["source_files_sha256"].items()
                                            if key in INCOMPLETE}
        self.refused(1, downgraded)  # even when all five reported hashes match the new revision
        self.refused(0, self.builds[1][1])  # do not rewrite history with new fields

    def test_an_earlier_map_is_no_main_build_of_another_revision(self):
        self.refused(1, self.builds[2][1])
        self.refused(2, self.builds[1][1])
        helper = image_tests.ProbeTests()
        caught = refused(helper.inspect, probe=helper.probe(source_files_sha256={key: "d" * 64 for key in EARLIER}))
        self.assertEqual(caught.code, "RUNTIME_MISMATCH")  # the image declares the current map

    def test_direct_main_check_rejects_missing_swapped_extra_or_invalid_fields(self):
        for field in ("engine/strategy.py", "engine/fill.py"):
            for change in ("omit", "wrong_hash", "invalid_hash"):
                candidate = deepcopy(self.builds[1][1])
                if change == "omit":
                    candidate["source_files_sha256"].pop(field)
                else:
                    candidate["source_files_sha256"][field] = "0" * 64 if change == "wrong_hash" else None
                with self.subTest(field=field, change=change):
                    self.refused(1, candidate)
        candidate = deepcopy(self.builds[1][1])
        candidate["source_files_sha256"]["engine/extra.py"] = "0" * 64
        self.refused(1, candidate)
        for field in ("audit_source_sha256", "dependency_lock_sha256"):  # Live still reads the auditor and lock
            with self.subTest(field=field):
                self.refused(1, {**deepcopy(self.builds[1][1]), field: "0" * 64})
        identity, changed = self.builds[1][0], deepcopy(self.builds[1][1])
        changed["source_files_sha256"]["engine/fill.py"] = "0" * 64
        with patch.object(image, "CHECKOUT", self.root):  # ceremony audit A1: reproduction does not hash
            self.assertEqual(image.require_main_build(identity, changed), identity["build_revision"])
        for malformed in (None, [], {}, {"source_files_sha256": None}):
            # Explicit None should exercise the direct entry, not check()'s convenience default.
            caught = refused(self.live, 1, self.builds[1][0], malformed)
            self.assertEqual(caught.code, "RUNTIME_NOT_MAIN")

    def test_probe_accepts_only_the_complete_declared_map(self):
        helper = image_tests.ProbeTests()
        probe = helper.probe(source_files_sha256={key: "d" * 64 for key in CURRENT})
        result, _ = helper.inspect(probe=probe)
        self.assertEqual(sorted(result["source_files_sha256"]), sorted(CURRENT))
        bad = [INCOMPLETE, tuple(path for path in CURRENT if path != "engine/fill.py"), (*CURRENT, "engine/extra.py")]
        for paths in bad:
            with self.subTest(paths=paths):
                probe = helper.probe(source_files_sha256={key: "d" * 64 for key in paths})
                caught = refused(helper.inspect, probe=probe)
            self.assertEqual(caught.code, "RUNTIME_MISMATCH")

    def test_trusted_declaration_is_parsed_without_executing_code(self):
        with tempfile.TemporaryDirectory() as temporary:
            marker = Path(temporary) / "executed"
            source = f"__import__('pathlib').Path({str(marker)!r}).touch()\n".encode() + declaration(CURRENT)
            self.assertEqual(image._declared_source_paths(source), CURRENT)
            self.assertFalse(marker.exists())

    def test_dynamic_ambiguous_unknown_or_missing_trusted_declaration_is_refused(self):
        variants = [b"", b"not Python !!!", b"RUNTIME_SOURCE_PATHS = make_paths()\n",
                    declaration(CURRENT) + declaration(INCOMPLETE),
                    declaration(CURRENT) + b"RUNTIME_SOURCE_PATHS += ()\n",
                    declaration(CURRENT) + b"RUNTIME_SOURCE_PATHS.update({})\n",
                    declaration(CURRENT) + b"RUNTIME_SOURCE_PATHS['x'] = 'x'\n",
                    declaration(CURRENT) + b"RUNTIME_SOURCE_PATHS |= ()\n",
                    declaration((*CURRENT[:-1], "../outside.py")),
                    declaration(tuple(path for path in CURRENT if path != "engine/config.py")),
                    b"if True:\n    " + declaration(CURRENT),
                    b"RUNTIME_SOURCE_PATHS = (*OTHER,)\n",
                    declaration((*CURRENT, "engine/fill.py"))]
        for source in variants:
            with self.subTest(source=source):
                caught = refused(image._declared_source_paths, source)
            self.assertEqual(caught.code, "RUNTIME_NOT_MAIN")
        identity, inspection = self.builds[1]
        original_git = image._git

        def changed(*args, **kwargs):
            if args == ("show", f"{identity['build_revision']}:engine/config.py"):
                return subprocess.CompletedProcess(args, 1, b"", b"missing")
            return original_git(*args, **kwargs)

        with patch.object(image, "_git", side_effect=changed):
            caught = refused(self.live, 1, identity, inspection)
        self.assertEqual(caught.code, "RUNTIME_NOT_MAIN")
