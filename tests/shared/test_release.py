"""Release bundles (shared.release): a root without `.git` that states its commit runs unchecked, records that commit
and replays on the image it states, with no git call; a checkout ignores the statement."""

from __future__ import annotations

import hashlib
import os
import subprocess
import unittest
from unittest.mock import patch

from engine import config as engine_config
from ledger import metrics
from registration import runner, seams
from runtime import image
from runtime.identity import LAYOUT
from shared import release
from shared.refusals import refuse
from tests.helpers import assert_refused, tempdir


COMMIT = "c" * 40
DIGEST = "sha256:" + "d" * 64
STATED = f"{image.REPOSITORY}@{DIGEST}"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
           "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}


def no_git(command, *args, **kwargs):
    raise AssertionError(f"a release bundle ran {command}")


def bundle(**variables: str):
    """The environment a release script sets (shared.release.COMMIT and RUNTIME)."""
    return patch.dict(os.environ, {release.COMMIT: COMMIT, release.RUNTIME: STATED, **variables})


def inspection() -> dict:
    digest = hashlib.sha256(b"x").hexdigest()
    return {"source_files_sha256": {path: digest for path in LAYOUT["source_paths"]},
            "audit_source_sha256": digest, "dependency_lock_sha256": digest}


class ReleaseBundleTests(unittest.TestCase):
    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="bundle-", dir="/tmp")
        self.checkout = self.root / "checkout"
        self.checkout.mkdir()
        for argv in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "product"]):
            subprocess.run(["git", *argv], cwd=self.checkout, env=GIT_ENV, check=True, capture_output=True)
        self.head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.checkout, env=GIT_ENV, check=True,
                                   capture_output=True, text=True).stdout.strip()
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()

    def test_only_a_root_without_git_that_states_a_commit_is_a_bundle(self):
        with bundle():
            self.assertEqual(release.commit(self.bundle), COMMIT)
            self.assertIsNone(release.commit(self.checkout), "a checkout ignores the statement")
        for stated in ("", "C" * 40, "c" * 39, "not a commit"):
            with self.subTest(stated=stated), bundle(**{release.COMMIT: stated}):
                self.assertIsNone(release.commit(self.bundle))
        with patch.dict(os.environ, {release.COMMIT: ""}):
            os.environ.pop(release.COMMIT)
            self.assertIsNone(release.commit(self.bundle))

    def test_a_bundle_records_its_stated_commit_and_passes_both_gates_without_git(self):
        with bundle(), patch("subprocess.run", side_effect=no_git):
            self.assertEqual(metrics.product_commit(self.bundle), COMMIT)
            runner.require_current(self.bundle)
            runner.require_fresh(self.bundle)

    def test_a_checkout_keeps_its_rules_whatever_the_bundle_variables_say(self):
        with bundle(), patch.dict(os.environ, GIT_ENV):
            self.assertEqual(metrics.product_commit(self.checkout), self.head)
            assert_refused(self, "STALE_CHECKOUT", runner.require_current, self.checkout)  # no fetched origin/main
            assert_refused(self, "STALE_CHECKOUT", runner.require_fresh, self.checkout)  # no origin
        assert_refused(self, "STALE_CHECKOUT", metrics.product_commit, self.bundle)  # a plain directory, unstated

    def test_live_s_main_build_check_reads_history_in_a_bundle_too(self):
        """Live (live/runs.py) calls require_main_build as it is: a bundle skips no history for it."""
        identity = {"image_ref": STATED, "image_digest": DIGEST, "platform": "linux/arm64",
                    "runtime_contract": engine_config.RUNTIME_CONTRACT, "build_revision": "e" * 40}
        calls = []

        def git(*argv, cwd=None):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 1, b"", b"")  # not on main, not fetchable
        with bundle(), patch("runtime.image.CHECKOUT", self.bundle), patch("runtime.image._git", side_effect=git):
            assert_refused(self, "RUNTIME_NOT_MAIN", image.require_main_build, identity, inspection())
        self.assertIn(("merge-base", "--is-ancestor", "e" * 40, "origin/main"), calls)

    def test_a_worktree_whose_git_is_a_file_is_never_a_bundle(self):
        worktree = self.root / "worktree"
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(worktree)], cwd=self.checkout, env=GIT_ENV,
                       check=True, capture_output=True)
        self.assertTrue((worktree / ".git").is_file())
        with bundle():
            self.assertIsNone(release.commit(worktree))
            self.assertEqual(metrics.product_commit(worktree), self.head)

    def test_a_bundle_replays_on_its_stated_image_and_checks_builds_without_history(self):
        pulled = []

        def docker(*argv, timeout, reference):
            pulled.append(reference)
            raise refuse("RUNTIME_UNAVAILABLE", "stop once the reference is chosen")
        identity = {"image_ref": STATED, "image_digest": DIGEST, "platform": "linux/arm64",
                    "runtime_contract": engine_config.RUNTIME_CONTRACT, "build_revision": "e" * 40}
        with bundle(), patch("runtime.image.CHECKOUT", self.bundle), patch("runtime.image._docker", side_effect=docker):
            assert_refused(self, "RUNTIME_UNAVAILABLE", image.resolve)
            self.assertEqual(pulled, [STATED])
            with patch("subprocess.run", side_effect=no_git):  # research, validation and reproduction's seams
                self.assertEqual(seams._require_main_build(identity, inspection()), "e" * 40)
                self.assertEqual(seams._require_ci_build(identity, inspection()), "e" * 40)
                broken = {**inspection(), "source_files_sha256": {}}
                assert_refused(self, "RUNTIME_NOT_MAIN", seams._require_main_build, identity, broken)
                assert_refused(self, "RUNTIME_NOT_CI_BUILT", seams._require_ci_build,
                               {**identity, "image_ref": f"registry.invalid/other@{DIGEST}"}, inspection())
                unlabelled = {key: value for key, value in identity.items() if key != "build_revision"}
                assert_refused(self, "RUNTIME_NOT_MAIN", seams._require_main_build, unlabelled, inspection())
        for stated in ({release.RUNTIME: ""}, {release.RUNTIME: f"{image.REPOSITORY}:main"}):
            with self.subTest(stated=stated), bundle(**stated), patch("runtime.image.CHECKOUT", self.bundle):
                caught = assert_refused(self, "RUNTIME_UNAVAILABLE", image.resolve)
            self.assertIn(release.RUNTIME, caught.message)
        with bundle(), patch("runtime.image.CHECKOUT", self.checkout), \
                patch("runtime.image._docker", side_effect=docker):
            assert_refused(self, "RUNTIME_UNAVAILABLE", image.resolve)
        self.assertEqual(pulled[-1], image.CURRENT, "a checkout keeps the main tag")


if __name__ == "__main__":
    unittest.main()
