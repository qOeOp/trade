"""What the loopback tests' harness makes of a runner's journal (tests/live_loopback/harness.py)."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from tests.live_loopback.harness import Loopback


class JournalTests(unittest.TestCase):
    def test_only_a_last_line_still_being_written_is_left_out(self):
        with tempfile.TemporaryDirectory() as directory:
            run = SimpleNamespace(output=Path(directory))
            self.assertEqual(Loopback.events(run), [])
            path = run.output / "events.jsonl"
            for text, rows in ((b'{"a": 1}\n{"b": "\xe2', [{"a": 1}]), (b'{"a": 1}\n{"b": 2}', [{"a": 1}]),
                               (b'{"a": 1}\n{"b": 2}\n', [{"a": 1}, {"b": 2}]), (b"", [])):
                path.write_bytes(text)
                self.assertEqual(Loopback.events(run), rows)
            path.write_bytes(b'{"a": 1}\n{"b": \n{"c": 3}\n')
            with self.assertRaises(json.JSONDecodeError):
                Loopback.events(run)


if __name__ == "__main__":
    unittest.main()
