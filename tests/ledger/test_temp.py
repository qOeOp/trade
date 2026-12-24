"""If this fails, a `ledger temp` whose service did not start removes the log the refusal pointed to without
showing what it said, so the failure cannot be diagnosed (the paper container's LEDGER_START, #2952)."""

from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

from ledger import control
from shared.refusals import refuse
from tests.helpers import refused


class FailedStartTests(unittest.TestCase):
    def test_the_end_of_the_service_log_reaches_stderr_before_the_root_is_removed(self):
        parent = tempfile.TemporaryDirectory()
        self.addCleanup(parent.cleanup)
        root = Path(parent.name) / "ledger"

        def failed(name, kind, service_root):
            service_root.mkdir(parents=True)
            (service_root / "server.log").write_text("".join(f"line {i}\n" for i in range(60)) + "bind: refused\n")
            raise refuse("LEDGER_START", "the Dolt service did not accept connections in time or exited")

        stderr = io.StringIO()
        with mock.patch.object(control, "init", side_effect=failed), \
                contextlib.redirect_stderr(stderr):
            caught = refused(control.temp, str(root))
        self.assertEqual(caught.code, "LEDGER_START")
        self.assertFalse(root.exists())
        shown = stderr.getvalue()
        self.assertIn("bind: refused", shown)
        self.assertIn("line 59", shown)
        self.assertNotIn("line 20\n", shown)  # only the end

    def test_the_service_starts_under_a_memory_limit_unless_one_is_set(self):
        """If this fails, a temporary ledger's service holds twice what its writes need inside the MCP service's
        memory limit (#6216)."""
        for given, expected in ((None, "256MiB"), ("1GiB", "1GiB")):
            parent = tempfile.TemporaryDirectory()
            self.addCleanup(parent.cleanup)
            seen = []

            def failed(name, kind, service_root, seen=seen):
                seen.append(os.environ.get("GOMEMLIMIT"))
                raise refuse("LEDGER_START", "stopped here")

            environment = {} if given is None else {"GOMEMLIMIT": given}
            with mock.patch.dict(os.environ, environment), mock.patch.object(control, "init", side_effect=failed), \
                    contextlib.redirect_stderr(io.StringIO()):
                if given is None:
                    os.environ.pop("GOMEMLIMIT", None)
                refused(control.temp, str(Path(parent.name) / "ledger"))
                self.assertEqual((seen, os.environ.get("GOMEMLIMIT")), ([expected], given))



# A child runs `ledger temp`, whose stand-in for init has "started" a service (its service.json and pid
# file in place, no profile yet) and is then sent SIGTERM; the stand-in for stop_service records its call.
TERMINATED = textwrap.dedent("""
    import os, signal, sys
    from pathlib import Path
    from unittest import mock
    from ledger import control

    root, marker = Path(sys.argv[1]), Path(sys.argv[2])

    def started(name, kind, service_root):
        service_root.mkdir(parents=True)
        (service_root / "service.json").write_text("{}")
        (service_root / "server.pid").write_text("0")
        os.kill(os.getpid(), signal.SIGTERM)
        raise AssertionError("SIGTERM did not interrupt ledger temp")

    def stopped(service_root):
        marker.write_text(str(service_root))
        return {"running": False}

    with mock.patch.object(control, "init", side_effect=started), \\
            mock.patch.object(control.server, "stop_service", side_effect=stopped):
        control.temp(str(root))
""")


class TerminatedTests(unittest.TestCase):
    """If this fails, a `ledger temp` stopped by SIGTERM once its service started leaves that service running with
    no profile naming it, so no product command can stop it (#4209)."""

    def test_sigterm_after_the_service_starts_stops_it_and_removes_the_root(self):
        base = Path(tempfile.mkdtemp(prefix="ledger-temp-sigterm-")).resolve()
        self.addCleanup(shutil.rmtree, base, True)
        root, marker = base / "ledger", base / "stopped"
        child = subprocess.run([sys.executable, "-c", TERMINATED, str(root), str(marker)],
                               cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=60)
        self.assertEqual(child.returncode, 128 + signal.SIGTERM, child.stderr)
        self.assertEqual(marker.read_text() if marker.exists() else None, str(root / "s"))
        self.assertFalse(root.exists())


if __name__ == "__main__":
    unittest.main()
