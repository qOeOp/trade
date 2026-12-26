"""The owner's host commands for execution over SSH (deploy/remote/exec-passphrase, deploy/remote/live-key): the
passphrase hash the Live control checks, and API keys typed on the host that reach only the control's stdin."""

from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from live import passphrase, state

REMOTE = Path(__file__).resolve().parents[2] / "deploy" / "remote"
SECRET = "correct horse battery staple"


def load(name: str):
    loader = SourceFileLoader(name.replace("-", "_"), str(REMOTE / name))
    module = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class SshdFileTests(unittest.TestCase):
    def test_sshd_accepts_the_file_and_applies_the_forced_command_to_the_account_alone(self):
        sshd = shutil.which("sshd", path="/usr/sbin:/usr/bin")
        assert sshd is not None
        with tempfile.TemporaryDirectory() as directory:
            key = f"{directory}/key"
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
            for user, applied in (("trade-exec", True), ("root", False)):
                found = subprocess.run([sshd, "-T", "-h", key, "-f", str(REMOTE / "trade-exec.sshd.conf"), "-C",
                                        f"user={user},host=w,addr=192.0.2.1,laddr=192.0.2.2,lport=22"],
                                       capture_output=True, text=True, check=False)
                self.assertEqual(found.returncode, 0, found.stderr)
                self.assertEqual("forcecommand /opt/trade-exec/exec-gateway " in found.stdout, applied)


class PassphraseCommandTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="xp-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.directory.chmod(0o700)
        self.command = load("exec-passphrase")
        self.root = self.directory / "root"
        self.root.mkdir(mode=0o700)

    def set(self, *answers):
        given = iter(answers)
        with patch("sys.stderr", io.StringIO()), patch("sys.stdout", io.StringIO()):
            return self.command.main(lambda _prompt: next(given), str(self.directory))

    def check(self, given):
        with patch.object(passphrase, "FILE", self.directory / "passphrase.json"), state.serialized(self.root) as root:
            passphrase.require_locked(root, "run", given)

    def test_the_hash_it_writes_is_the_one_the_control_checks(self):
        self.assertEqual(self.set(SECRET, SECRET), 0)
        stored = (self.directory / "passphrase.json")
        self.assertEqual(stored.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(SECRET, stored.read_text())
        self.check(SECRET)
        with self.assertRaises(Exception) as wrong:
            self.check(SECRET + "!")
        self.assertEqual(wrong.exception.code, "LIVE_PASSPHRASE_WRONG")
        self.assertEqual(self.set("another long passphrase", "another long passphrase"), 0)  # replaced whole
        self.check("another long passphrase")
        self.assertEqual(sorted(path.name for path in self.directory.iterdir()), ["passphrase.json", "root"])

    def test_a_short_or_mistyped_passphrase_changes_nothing(self):
        self.assertEqual(self.set("short", "short"), 1)
        self.assertEqual(self.set(SECRET, SECRET + "x"), 1)
        self.assertFalse((self.directory / "passphrase.json").exists())

    def test_a_directory_others_can_read_is_refused(self):
        self.directory.chmod(0o755)
        with self.assertRaises(SystemExit):
            self.set(SECRET, SECRET)
        self.assertFalse((self.directory / "passphrase.json").exists())


class LiveKeyCommandTests(unittest.TestCase):
    COMMAND = ["python", "-m", "cli.main", "live", "serve", "--configuration", "/state/live/b/configuration.json",
               "--release-state", "/state", "--release-web", "trade-release-web-b"]

    def setUp(self):
        self.command = load("live-key")
        self.calls = []

    def docker(self, names="trade-release-live-b\n", command=None):
        def run(argv, input=None, capture_output=True, check=False):
            self.calls.append((argv, input))
            if argv[1] == "ps":
                out = names
            elif argv[1] == "inspect":
                out = json.dumps(command or self.COMMAND)
            else:
                out = json.dumps({"status": 200, "body": {"ok": True, "data": {"credential_ref": "f" * 32}}})
            return type("Done", (), {"returncode": 0, "stdout": out.encode(), "stderr": b""})()
        return patch.object(self.command.subprocess, "run", side_effect=run)

    def test_a_key_typed_here_reaches_only_the_controls_stdin(self):
        answers = iter(["typed-key", "typed-secret"])
        with self.docker(), patch("sys.stdout", io.StringIO()) as printed:
            self.assertEqual(self.command.main(["save", "--environment", "live"], lambda _prompt: next(answers)), 0)
        argv, given = self.calls[-1]
        self.assertEqual(argv[:4], ["docker", "exec", "-i", "trade-release-live-b"])
        self.assertEqual(argv[4:], ["python", "-m", "cli.main", "live", "web-command", "--configuration",
                                    "/state/live/b/configuration.json", "--action", "credential_save",
                                    "--release-state", "/state", "--release-web", "trade-release-web-b"])
        body = json.loads(given)
        self.assertEqual((body["api_key"], body["api_secret"], body["environment"]), ("typed-key", "typed-secret", "live"))
        self.assertNotIn("typed", json.dumps([call[0] for call in self.calls]) + printed.getvalue())
        self.assertNotIn("typed", json.dumps(dict(os.environ)))

    def test_a_removal_names_its_key_and_a_handover_or_another_command_is_refused(self):
        with self.docker(), patch("sys.stdout", io.StringIO()):
            self.assertEqual(self.command.main(["remove", "--environment", "demo", "--ref", "a" * 32]), 0)
        self.assertEqual(self.calls[-1][0][-7:-4], ["credential_remove", "--target", "a" * 32])
        for names, command in (("trade-release-live-a\ntrade-release-live-b\n", None), ("", None),
                               ("trade-release-live-b\n", [*self.COMMAND[:5], "--other"])):
            with self.subTest(names=names, command=command), self.docker(names, command), \
                    self.assertRaises(SystemExit):
                self.command.main(["remove", "--environment", "live", "--ref", "a" * 32])
        with self.assertRaises(SystemExit):
            self.command.main(["remove", "--environment", "live", "--ref", "not-a-ref"])


if __name__ == "__main__":
    unittest.main()
