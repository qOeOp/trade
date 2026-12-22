"""Registering the remote execution host (deploy/exec_register.py): nothing is written until the user confirms the
host key they compared, and what is written is what the IDE's SSH client reads."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy import exec_register

KEY = "AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"


class RegisterTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        real = subprocess.run
        self.scanned = f"exec.example ssh-ed25519 {KEY}\n"

        def run(command, **kwargs):
            if command[0] == "ssh-keyscan":
                return subprocess.CompletedProcess(command, 0, self.scanned if kwargs.get("text") else
                                                   self.scanned.encode(), "")
            return real(command, **kwargs)

        patcher = patch.object(exec_register.subprocess, "run", side_effect=run)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_unconfirmed_host_key_writes_nothing(self):
        (self.data / "remote").mkdir()
        (self.data / "remote" / "host.json").write_text("earlier")
        with self.assertRaises(SystemExit):
            exec_register.register(self.data, "exec.example", 22, ask=lambda _: "y")
        self.assertEqual((self.data / "remote" / "host.json").read_text(), "earlier")

    def test_a_host_offering_no_single_key_or_a_bad_name_is_refused(self):
        self.scanned = ""
        with self.assertRaises(SystemExit):
            exec_register.register(self.data, "exec.example", 22, ask=lambda _: "yes")
        for host in ("-oProxyCommand=x", "a b"):
            with self.assertRaises(SystemExit):
                exec_register.register(self.data, host, 22, ask=lambda _: "yes")
        self.assertFalse((self.data / "remote").exists())

    def test_registering_again_replaces_the_files_inside_the_mounted_directory(self):
        exec_register.register(self.data, "exec.example", 22, ask=lambda _: "yes")
        inode = (self.data / "remote").stat().st_ino
        first = (self.data / "remote" / "id_ed25519.pub").read_text()
        exec_register.register(self.data, "exec.example", 22, ask=lambda _: "yes")
        self.assertEqual((self.data / "remote").stat().st_ino, inode)
        self.assertNotEqual((self.data / "remote" / "id_ed25519.pub").read_text(), first)
        self.assertEqual(sorted(path.name for path in self.data.iterdir()), ["remote"])

    def test_a_confirmed_registration_is_what_the_ide_reads(self):
        line = exec_register.register(self.data, "exec.example", 2222, ask=lambda _: "yes")
        remote = self.data / "remote"
        self.assertEqual(json.loads((remote / "host.json").read_text()),
                         {"host": "exec.example", "port": 2222, "user": "trade-exec"})
        self.assertEqual((remote / "known_hosts").read_text(), self.scanned)
        self.assertEqual((remote / "id_ed25519").stat().st_mode & 0o777, 0o600)
        public = (remote / "id_ed25519.pub").read_text().strip()
        self.assertEqual(line, f'restrict,command="{exec_register.FORCED}" {public}')


if __name__ == "__main__":
    unittest.main()
