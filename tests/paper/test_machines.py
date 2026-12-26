"""Registering remote machines (paper.machines): nothing is usable until what the host itself printed names the key
read here, what is then registered is what shared.exec_ssh reads, and a machine with runs is not forgotten."""

import json
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from paper import machines
from paper.comparisons import Failure
from shared import exec_ssh

KEY = "AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
OTHER = "AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
SEALED = {"paper_id": 1, "state": "sealed"}
FREE = {"run_id": "l", "host": {"account_owned": False}}


def printed(key: str) -> str:
    """The line the host prints for its key."""
    return f"256 {exec_ssh.fingerprint(f'h ssh-ed25519 {key}')} root@box (ED25519)\n"


class MachinesTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.machines, self.key = machines.Machines(self.root), KEY
        real = subprocess.run

        def run(command, **kwargs):
            if command[0] == "ssh-keyscan":
                line = f"# {command[-1]}:22 SSH-2.0\n{command[-1]} ssh-ed25519 {self.key}\n" if self.key else ""
                return subprocess.CompletedProcess(command, 0, line, "")
            return real(command, **kwargs)
        self.enterContext(patch.object(machines.subprocess, "run", side_effect=run))
        self.paper, self.live = (200, {"runs": []}), (200, {"ok": True, "data": {"runs": []}})
        self.enterContext(patch.object(exec_ssh, "send", side_effect=self.answer))

    def answer(self, remote, method, path, body, **times):
        found = self.paper if "paper" in path else self.live
        if isinstance(found, Exception):
            raise found
        return found

    def register(self, name="box", host="exec.example", port=22):
        line = self.machines.propose({"name": name, "host": host, "port": port})["line"]
        self.machines.confirm(name, {"printed": printed(self.key)})
        return line

    def refused(self, code, act, *args):
        with self.assertRaises(Failure) as found:
            act(*args)
        self.assertEqual(found.exception.body["code"], code)
        return found.exception.body["message"]

    def test_a_proposed_machine_is_not_registered_and_shows_no_fingerprint(self):
        found = self.machines.propose({"name": "box", "host": "exec.example"})
        self.assertEqual(exec_ssh.names(self.root), [])
        self.assertNotIn("SHA256:", json.dumps(found), "the user reads it from the host, not here")

    def test_another_fingerprint_registers_nothing_and_does_not_say_the_key_read(self):
        self.machines.propose({"name": "box", "host": "exec.example"})
        message = self.refused("EXEC_REMOTE_HOST_KEY", self.machines.confirm, "box", {"printed": printed(OTHER)})
        self.assertIn(exec_ssh.fingerprint(f"h ssh-ed25519 {OTHER}"), message)
        self.assertNotIn(exec_ssh.fingerprint(f"h ssh-ed25519 {KEY}"), message, "pasted back, it would be accepted")
        for text in (None, "", "yes", "SHA256:short", printed(KEY) + printed(OTHER)):
            with self.subTest(text=text):
                self.refused("USAGE_ERROR", self.machines.confirm, "box", {"printed": text})
        self.assertEqual(exec_ssh.names(self.root), [])

    def test_a_confirmed_machine_is_what_requests_read(self):
        line = self.register(port=2222)
        found = exec_ssh.Remote.load(self.root, "box")
        self.assertEqual((found.host, found.port, found.user), ("exec.example", 2222, "trade-exec"))
        self.assertEqual(found.key.stat().st_mode & 0o777, 0o600)
        self.assertEqual([path.name for path in self.root.iterdir()], ["box"], "nothing waits beside it")
        public = (self.root / "box" / "id_ed25519.pub").read_text().strip()
        words = shlex.split(line)
        self.assertEqual(words[:3], ["sudo", "sh", "-c"])
        self.assertEqual(words[4], f'restrict,command="{machines.FORCED}" {public}')
        self.refused("EXEC_REMOTE_UNCONFIGURED", self.machines.confirm, "box", {"printed": printed(KEY)})

    def test_the_hosts_two_lines_admit_and_withdraw_this_key_alone(self):
        """Run here on a file of this test's, without sudo, with a stand-in for the host's ssh-keygen."""
        keys = self.root / "authorized_keys"
        keys.write_text("restrict ssh-ed25519 AAAAother someone")  # its last line unended
        line = self.register()
        tools = self.root / "tools"
        tools.mkdir()
        (tools / "ssh-keygen").write_text("#!/bin/sh\necho printed\n")
        (tools / "ssh-keygen").chmod(0o755)

        def on_host(command):
            local = command.removeprefix("sudo ").replace(machines.AUTHORIZED, str(keys))
            return subprocess.check_output(["sh", "-c", local], text=True, env={"PATH": f"{tools}:/usr/bin:/bin"})
        self.assertEqual(on_host(line), "printed\n")
        public = (self.root / "box" / "id_ed25519.pub").read_text().strip()
        self.assertEqual([one for one in keys.read_text().splitlines() if one],
                         ["restrict ssh-ed25519 AAAAother someone", f'restrict,command="{machines.FORCED}" {public}'])
        withdrawn = self.machines.remove("box", {})["line"]
        pattern = re.fullmatch(r"sudo sed -i '\\\|(.+)\|d' (.+)", withdrawn)
        assert pattern is not None
        self.assertEqual((pattern[1], pattern[2]), (public.split()[1], machines.AUTHORIZED))
        left = subprocess.check_output(["sed", rf"\|{pattern[1]}|d", str(keys)], text=True)  # -i differs on macOS
        self.assertEqual(left.split(), ["restrict", "ssh-ed25519", "AAAAother", "someone"])

    def test_nothing_is_changed_in_place_and_one_machine_has_one_name(self):
        self.register()
        self.refused("EXEC_MACHINE_EXISTS", self.machines.propose, {"name": "box", "host": "other.example"})
        self.assertIn("box", self.refused("EXEC_MACHINE_DUPLICATE", self.machines.propose,
                                          {"name": "twin", "host": "alias.example"}))
        self.key = OTHER
        self.register("twin", "other.example")
        self.assertEqual(exec_ssh.names(self.root), ["box", "twin"])

    def test_a_malformed_machine_is_refused(self):
        for body in ({"name": "Box"}, {"name": "../x"}, {"name": ".box"}, {"name": "box-"}, {"name": 3}, {"name": "b" * 33},
                     {"host": "-oProxyCommand=x"}, {"host": "a b"}, {"host": None}, {"port": 0}, {"port": "22"}, {"port": True}):
            with self.subTest(body=body):
                self.refused("USAGE_ERROR", self.machines.propose, {"name": "box", "host": "exec.example", **body})
        self.key = ""
        self.refused("EXEC_REMOTE_UNAVAILABLE", self.machines.propose, {"name": "box", "host": "exec.example"})
        self.assertEqual(list(self.root.iterdir()), [])

    def test_a_machine_with_runs_is_kept(self):
        self.register()
        for paper, live, code in (
                ([SEALED, {"paper_id": 2, "state": "running"}], [], "EXEC_MACHINE_BUSY"),
                ([], [{"run_id": "l", "host": {"account_owned": True}}], "EXEC_MACHINE_BUSY"),
                ([], [{"run_id": "l"}], "EXEC_MACHINE_BUSY"),  # one whose hold cannot be read
                (None, [], "EXEC_MACHINE_UNREAD"), ([], None, "EXEC_MACHINE_UNREAD")):
            with self.subTest(paper=paper, live=live):
                self.paper, self.live = (200, {"runs": paper}), (200, {"ok": True, "data": {"runs": live}})
                self.refused(code, self.machines.remove, "box", {})
                if code == "EXEC_MACHINE_BUSY":
                    self.refused(code, self.machines.remove, "box", {"unread": True})
        self.paper, self.live = (200, {"runs": [], "starting": ["s@1"]}), (200, {"ok": True, "data": {"runs": []}})
        self.assertIn("s@1", self.refused("EXEC_MACHINE_BUSY", self.machines.remove, "box", {}))
        self.assertEqual(exec_ssh.names(self.root), ["box"])
        self.paper, self.live = (200, {"runs": [SEALED]}), (200, {"ok": True, "data": {"runs": [FREE]}})
        self.machines.remove("box", {})
        self.assertEqual(list(self.root.iterdir()), [])
        self.refused("EXEC_REMOTE_UNCONFIGURED", self.machines.remove, "box", {})

    def test_a_machine_that_cannot_be_read_goes_only_when_the_user_says_so(self):
        self.register()
        self.paper = exec_ssh.RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "box cannot be reached; nothing was sent.")
        for body in ({}, {"unread": 1}):
            self.assertIn("box cannot be reached", self.refused("EXEC_MACHINE_UNREAD", self.machines.remove, "box", body))
        self.machines.remove("box", {"unread": True})
        self.assertEqual(exec_ssh.names(self.root), [])

    def test_a_host_without_live_is_read_as_holding_none(self):
        self.register()
        self.live = (503, {"ok": False, "error": {"code": "LIVE_NOT_CONFIGURED", "message": "x"}})
        self.machines.remove("box", {})
        self.assertEqual(exec_ssh.names(self.root), [])

    def test_a_host_that_registers_none_refuses_all(self):
        """The release host's controller, which a workstation reaches over SSH."""
        none = machines.Machines(None)
        for act, args in ((none.propose, ({"name": "box", "host": "exec.example"},)), (none.confirm, ("box", {})),
                          (none.remove, ("box", {}))):
            self.refused("EXEC_REMOTE_UNCONFIGURED", act, *args)


if __name__ == "__main__":
    unittest.main()
