"""Which GHCR versions the retention workflow may delete: only old pull request builds."""

from datetime import UTC, datetime
import contextlib
import importlib.util
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ghcr_retention", ROOT / ".github/scripts/ghcr-retention.py")
assert spec and spec.loader
retention = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retention)

NOW = datetime(2026, 12, 31, tzinfo=UTC)
PR_COMMIT, MAIN_COMMIT, BRANCH_COMMIT = "a" * 40, "b" * 40, "d" * 40
DIGEST = "sha256:" + "c" * 64


def version(*tags, updated="2026-11-01T00:00:00Z", name=DIGEST):
    return {"name": name, "updated_at": updated, "metadata": {"container": {"tags": list(tags)}}}


def removable(item, pinned=frozenset()):
    return retention.removable(item, NOW, {MAIN_COMMIT, BRANCH_COMMIT}, set(pinned))


class RetentionTests(unittest.TestCase):
    def test_an_old_pull_request_index_and_its_native_manifests_go(self):
        for tags in (("pr-12", f"sha-{PR_COMMIT}"), ("pr-12-amd64", f"sha-{PR_COMMIT}-amd64"), ("pr-12-arm64",)):
            self.assertTrue(removable(version(*tags)), tags)

    def test_a_superseded_pull_request_push_goes_once_its_pr_tag_moved_on(self):
        for tags in ((f"sha-{PR_COMMIT}",), (f"sha-{PR_COMMIT}-amd64",), (f"sha-{PR_COMMIT}-arm64",)):
            self.assertTrue(removable(version(*tags)), tags)

    def test_everything_else_stays(self):
        for item in (
            version("pr-12", f"sha-{PR_COMMIT}", updated="2026-12-15T00:00:00Z"),  # retagged within 30 days
            version(),  # untagged: an index may still name it
            version(f"sha-{MAIN_COMMIT}"),  # a main build
            version(f"sha-{BRANCH_COMMIT}-arm64"),  # a build of a commit some branch or tag still holds
            version(f"sha-{PR_COMMIT}", updated="2026-12-15T00:00:00Z"),
            version("pr-12", "main"),
            version("pr-12", "v0.5.0"),
            version("exec-pr-12", f"exec-sha-{PR_COMMIT}"),  # an execution runtime build
            version("pr-12", f"sha-{MAIN_COMMIT}"),  # a commit of main
            version("pr-12-amd64", f"sha-{MAIN_COMMIT}-amd64"),
            version("pr-12", "latest"),
        ):
            self.assertFalse(removable(item), item["metadata"]["container"]["tags"])
        self.assertFalse(removable(version("pr-12"), pinned={DIGEST}))


class RunTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def git(self, *args, cwd=None):
        subprocess.run(["git", "-c", "user.name=CI", "-c", "user.email=ci@example.com", *args],
                       cwd=cwd or self.root, check=True, capture_output=True)

    def test_a_shallow_checkout_or_one_without_main_is_refused(self):
        origin = self.root / "origin"
        self.git("init", "-q", "-b", "main", str(origin))
        for n in range(2):
            self.git("commit", "--allow-empty", "-qm", str(n), cwd=origin)
        self.git("clone", "-q", "--depth", "1", origin.as_uri(), "shallow")
        with self.assertRaisesRegex(SystemExit, "shallow"):
            retention.held_commits(self.root / "shallow")
        self.git("clone", "-q", "--bare", str(origin), "full.git")  # no origin/main ref
        with self.assertRaisesRegex(SystemExit, "rev-parse failed"):
            retention.held_commits(self.root / "full.git")
        self.git("clone", "-q", str(origin), "complete")
        self.assertEqual(len(retention.held_commits(self.root / "complete")), 2)

    def run_main(self, argv):
        """main() against one removable version per package; returns the API calls made."""
        calls = []

        def request(method, url):
            calls.append(method)
            return ([{"id": 7, **version("pr-12", f"sha-{PR_COMMIT}")}] if method == "GET" else None), ""

        with patch.object(retention, "request", side_effect=request), \
                patch.object(retention, "held_commits", return_value={MAIN_COMMIT}), \
                patch.object(retention, "pinned_digests", return_value=set()), \
                contextlib.redirect_stdout(io.StringIO()):
            retention.main(argv)
        return calls

    def test_a_dry_run_deletes_nothing_and_delete_removes_each_chosen_version(self):
        packages = len(retention.PACKAGES)
        self.assertEqual(self.run_main([]), ["GET"] * packages)
        self.assertEqual(self.run_main(["--delete"]), ["GET", "DELETE"] * packages)
        with self.assertRaisesRegex(SystemExit, "usage"):
            self.run_main(["--dry-run"])


if __name__ == "__main__":
    unittest.main()
