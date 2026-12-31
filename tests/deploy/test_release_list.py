"""The release list and the plugin (deploy/release_list.py, deploy/release-list.md, deploy/atelier/): what the release
workflow writes to qOeOp/atelier and what it refuses. Runs with the system Python, as
the release workflow's job atelier does."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest

from deploy import release_list

R, S = "1" * 40, "2" * 40
SCRIPT = Path(release_list.__file__)


def images(fill="a"):
    return tuple(f"ghcr.io/qoeop/{name}@sha256:{fill * 64}" for name in release_list.IMAGES.values())


def entry(version, revision=R, fill="a", withdrawn=False):
    ide, service, runtime = images(fill)
    return {"version": version, "revision": revision, "line": release_list.line(version), "TRADE_IDE_IMAGE": ide,
            "TRADE_SERVICE_IMAGE": service, "TRADE_RUNTIME_IMAGE": runtime, "withdrawn": withdrawn}


class ReleaseList(unittest.TestCase):
    def test_add_appends_once_and_a_rerun_changes_nothing(self):
        first = release_list.add(None, "0.9.0", R, *images())
        self.assertEqual(json.loads(first), {"releases": [entry("0.9.0")]})
        self.assertEqual(json.loads(first)["releases"][0]["line"], "v0.9")
        second = release_list.add(first, "0.9.1", S, *images("b"))
        self.assertEqual(release_list.parse(second), [entry("0.9.0"), entry("0.9.1", S, "b")])
        self.assertEqual(release_list.add(second, "0.9.1", S, *images("b")), second)

    def test_add_refuses_another_commit_or_image_an_older_version_and_a_bad_image(self):
        text = release_list.add(None, "0.9.1", R, *images())
        ide, service, runtime = images()
        for argv, why in ((("0.9.1", S, ide, service, runtime), "listed with another"),
                          (("0.9.1", R, ide, images("b")[1], runtime), "listed with another"),
                          (("0.9.0", R, ide, service, runtime), "below the newest listed version of its line"),
                          (("0.9.2", R, ide, "ghcr.io/qoeop/trade-service:main", runtime), "TRADE_SERVICE_IMAGE"),
                          (("0.9.2", R, service, ide, runtime), "TRADE_IDE_IMAGE"),
                          (("0.9.2", "HEAD", ide, service, runtime), "revision"),
                          (("0.9", R, ide, service, runtime), "is not X.Y.Z")):
            with self.subTest(argv=argv), self.assertRaisesRegex(ValueError, why):
                release_list.add(text, *argv)

    def test_an_earlier_lines_version_is_added_in_its_place(self):
        text = release_list.render([entry("0.8.3"), entry("0.9.11"), entry("0.10.0", S)])
        added = release_list.add(text, "0.9.12", S, *images("b"))
        self.assertEqual([item["version"] for item in release_list.parse(added)], ["0.8.3", "0.9.11", "0.9.12", "0.10.0"])
        self.assertEqual(release_list.newest(release_list.parse(added)), "0.10.0")
        self.assertEqual(release_list.add(added, "0.9.12", S, *images("b")), added)
        with self.assertRaisesRegex(ValueError, "of its line, 0.9.11"):
            release_list.add(text, "0.9.10", S, *images("b"))

    def test_add_keeps_a_withdrawn_entry(self):
        text = release_list.render([entry("0.9.0", withdrawn=True)])
        self.assertTrue(release_list.parse(release_list.add(text, "0.9.1", S, *images()))[0]["withdrawn"])
        withdrawn = release_list.render([entry("0.9.1", withdrawn=True)])
        self.assertEqual(release_list.add(withdrawn, "0.9.1", R, *images()), withdrawn, "a rerun keeps the flag")

    def test_withdraw_marks_a_listed_version_only(self):
        text = release_list.add(release_list.add(None, "0.9.0", R, *images()), "0.9.1", S, *images("b"))
        withdrawn = release_list.withdraw(text, "0.9.0")
        self.assertEqual(release_list.parse(withdrawn), [entry("0.9.0", withdrawn=True), entry("0.9.1", S, "b")])
        self.assertEqual(release_list.withdraw(withdrawn, "0.9.0"), withdrawn)
        for listed in (text, None):
            with self.assertRaisesRegex(ValueError, "not listed"):
                release_list.withdraw(listed, "0.9.2")

    def test_the_plugin_starts_the_released_entry_image_by_digest(self):
        entry = "ghcr.io/qoeop/trade-entry@sha256:" + "e" * 64
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            done = subprocess.run([sys.executable, str(SCRIPT), "plugin", str(root), "0.9.0", entry],
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            plugin = root / "plugins" / "atelier"
            server = json.loads((plugin / ".mcp.json").read_text())["mcpServers"]["research"]
            # GUI apps on macOS start it with PATH=/usr/bin:/bin:/usr/sbin:/sbin, where docker is not (#5915)
            self.assertEqual((server["command"], server["args"][2:6], server["args"][-1]),
                             ("/bin/sh", ["docker", "run", "-i", "--rm"], entry))
            minimal = {"PATH": str(root / "nothing"), "HOME": directory}  # no docker on PATH, as /usr/bin on macOS
            bin_dir = root / ".docker" / "bin"
            bin_dir.mkdir(parents=True)
            (bin_dir / "docker").write_text('#!/bin/sh\necho "$@"\n')
            (bin_dir / "docker").chmod(0o755)
            ran = subprocess.run([server["command"], *server["args"][:2], "docker", "version"], env=minimal,
                                 capture_output=True, text=True)
            self.assertEqual((ran.returncode, ran.stdout), (0, "version\n"))
            # Antigravity reads its own manifest and mcp_config.json, and has no userConfig to fill the socket
            antigravity = json.loads((plugin / "mcp_config.json").read_text())["mcpServers"]["research"]
            self.assertEqual(antigravity, {**server, "args": [arg.replace("${user_config.docker_socket}",
                                                                          "/var/run/docker.sock")
                                                              for arg in server["args"]]})
            versions = (json.loads((plugin / ".claude-plugin" / "plugin.json").read_text())["version"],
                        json.loads((plugin / ".antigravity-plugin" / "plugin.json").read_text())["version"],
                        json.loads((root / ".claude-plugin" / "marketplace.json").read_text())["plugins"][0]["version"])
            self.assertEqual(versions, ("0.9.0", "0.9.0", "0.9.0"))
            self.assertIn(f"docker pull {entry}", (plugin / "skills" / "atelier" / "SKILL.md").read_text())
            for bad in (("0.9", entry), ("0.9.0", "ghcr.io/qoeop/trade-entry:main")):
                with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "by index digest"):
                    release_list.plugin(root, *bad)

    def test_the_plugin_follows_the_newest_release_not_withdrawn(self):
        entries = [entry("0.9.0"), entry("0.9.1", S, withdrawn=True)]
        self.assertEqual(release_list.newest(entries), "0.9.0")
        self.assertIsNone(release_list.newest(entries[1:]))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "releases.json"
            path.write_text(release_list.render(entries))
            shown = subprocess.run([sys.executable, str(SCRIPT), "newest", str(path)], capture_output=True, text=True)
            self.assertEqual((shown.returncode, shown.stdout), (0, "0.9.0\n"))

    def test_a_withdrawal_puts_back_the_plugin_of_the_newest_version_left(self):
        """#6017: the workflow's own step, its clone and push over a local repository in place of qOeOp/atelier."""
        workflow = (SCRIPT.parents[1] / ".github/workflows/release.yml").read_text()
        step = workflow.split("- name: Append the version to the release list", 1)[1].split("        run: |\n", 1)[1]
        with tempfile.TemporaryDirectory() as directory:
            origin = Path(directory, "origin")
            clean = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
            def git(*argv):
                return subprocess.run(["git", *argv], check=True, capture_output=True, text=True, env=clean).stdout
            git("init", "-q", "--bare", "-b", "main", str(origin))
            git("clone", "-q", str(origin), f"{directory}/seed")
            Path(directory, "seed", "README.md").write_text("seed\n")
            git("-C", f"{directory}/seed", "add", "README.md")
            git("-C", f"{directory}/seed", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "seed")
            git("-C", f"{directory}/seed", "push", "-q", "origin", "HEAD:main")
            script = textwrap.dedent(step).replace("git@github.com:qOeOp/atelier.git", str(origin))

            def run(version, withdraw=False, fill="a"):
                with tempfile.TemporaryDirectory() as runner:
                    ide, service, runtime = images(fill)
                    subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script], check=True, capture_output=True,
                                   env={**clean, "RUNNER_TEMP": runner, "GITHUB_WORKSPACE": str(SCRIPT.parents[1]),
                                        "VERSION": version, "WITHDRAW": str(withdraw).lower(), "REVISION": R,
                                        "IDE": ide, "SERVICE": service, "RUNTIME": runtime, "DEPLOY_KEY": "x",
                                        "ENTRY": f"ghcr.io/qoeop/trade-entry@sha256:{fill * 64}"})
                shown = lambda path: git("-C", str(origin), "show", f"main:{path}")
                return ([(item["version"], item["withdrawn"]) for item in json.loads(shown("releases.json"))["releases"]],
                        re.findall(r"trade-entry@sha256:(.)", shown("plugins/atelier/.mcp.json")),
                        git("-C", str(origin), "rev-parse", "main:plugins"))
            first = run("0.9.0")
            self.assertEqual(run("0.9.1", fill="b")[1], ["b"])
            listed, started, files = run("0.9.1", withdraw=True)
            self.assertEqual((listed, started, files), ([("0.9.0", False), ("0.9.1", True)], ["a"], first[2]))
            self.assertEqual(run("0.9.0", withdraw=True)[1], ["a"], "none is left: the plugin stays")
            # An earlier line's version after a later line's: the plugin stays the later one's until that is withdrawn.
            later = run("0.10.0", fill="c")
            listed, started, files = run("0.9.2", fill="d")
            self.assertEqual(([version for version, _ in listed], started, files),
                             (["0.9.0", "0.9.1", "0.9.2", "0.10.0"], ["c"], later[2]))
            head = git("-C", str(origin), "rev-parse", "main")
            run("0.9.2", fill="d")
            self.assertEqual(git("-C", str(origin), "rev-parse", "main"), head, "a rerun changes nothing")
            self.assertEqual(run("0.10.0", withdraw=True)[1], ["d"])

    def test_parse_refuses_what_the_format_does_not_allow(self):
        cases = {"not JSON": "{", "releases": json.dumps([]),
                 "in that order": json.dumps({"releases": [{**entry("0.9.0"), "extra": 1}]}),
                 "of line": json.dumps({"releases": [{**entry("0.9.0"), "line": "0.9"}]}),
                 "withdrawn is not": json.dumps({"releases": [{**entry("0.9.0"), "withdrawn": "no"}]}),
                 "oldest first": release_list.render([entry("0.9.1"), entry("0.9.0")]),
                 "once each": release_list.render([entry("0.9.0"), entry("0.9.0")])}
        for why, text in cases.items():
            with self.subTest(why), self.assertRaisesRegex(ValueError, why):
                release_list.parse(text)

    def test_the_workflow_runs_it_as_a_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "releases.json"
            run = lambda *argv: subprocess.run([sys.executable, str(SCRIPT), "add", str(path), *argv],
                                               capture_output=True, text=True, cwd=directory)
            self.assertEqual(run("0.9.0", R, *images()).returncode, 0)
            refused = run("0.9.0", S, *images())
            self.assertEqual(refused.returncode, 1)
            self.assertIn("listed with another", refused.stderr)
            self.assertEqual(release_list.parse(path.read_text()), [entry("0.9.0")])
            self.assertEqual(subprocess.run([sys.executable, str(SCRIPT), "withdraw", str(path), "0.9.0"]).returncode, 0)
            self.assertEqual(release_list.parse(path.read_text()), [entry("0.9.0", withdrawn=True)])


if __name__ == "__main__":
    unittest.main()
