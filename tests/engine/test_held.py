"""engine.run --held (#5082): one engine stays at each day's cut, and each cut's reports are the replay from the
start ended there; an export that gives the engine otherwise than it holds is a rebuild."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from engine.compare_reports import compare_reports
from engine.config import Refusal, parse_configuration, utc_text
from tests.engine.test_recovery import SRC, VARIANTS
from tests.engine import test_stream
from tests.engine.test_stream import DAY, START, contract

NS = 10**6
SYMBOLS = ["AAAUSDT", "BBBUSDT", "CCCUSDT"]
TIMEOUT = 300


def export(root: Path, days: float, margins: tuple[str, str] | None = None) -> Path:
    """The test contracts' whole-window export through `days` days (as a held replay's next cut's): the same
    minutes on every day it shares with a longer one; with `margins`, the last contract's instrument has them."""
    whole = test_stream.series

    def series(seed, minutes):
        return {name: values[:len(minutes)] for name, values in whole(seed, np.arange(2 * 1440)).items()}

    for seed, symbol in enumerate(SYMBOLS):
        with mock.patch.object(test_stream, "series", series):
            contract(root, symbol, np.arange(int(days * 1440)), [], seed=seed + 1,
                     margins=margins if symbol == SYMBOLS[-1] else None)
        path = root / symbol / "export.json"
        receipt = json.loads(path.read_text())
        path.write_text(json.dumps({**receipt, "end_ns": (START + int(days * DAY)) * NS}))
    return root


class HeldReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        save, load = VARIANTS["good"]
        self.source = self.root / "ranked.py"
        self.source.write_text(SRC.replace("SAVE_SHARED", save).replace("LOAD_SHARED", load))

    def tearDown(self):
        self.temp.cleanup()

    def argv(self, market: Path, days: float, output: Path) -> list[str]:
        return [sys.executable, "-m", "engine.run", "--market-root", str(market), "--market-day", "c" * 32,
                "--symbols", *SYMBOLS, "--start", utc_text(START * NS),
                "--trade-start", utc_text((START + 3_600_000) * NS), "--end", utc_text((START + int(days * DAY)) * NS),
                "--strategy-file", str(self.source), "--strategy-class", "Ranked",
                "--strategy-sha256", hashlib.sha256(self.source.read_bytes()).hexdigest(), "--output", str(output)]

    def held(self, *following: tuple[Path, float]) -> Path:
        """A held replay cut after day one, then given each (export, days) of `following`."""
        inputs, output = self.root / "held-in", self.root / "held-out"
        inputs.mkdir()
        process = subprocess.Popen([*self.argv(export(self.root / "one", 1), 1, output), "--held", str(inputs)],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for number, (market, days) in enumerate(following, start=2):
            (inputs / f"next-{number}.json").write_text(json.dumps({
                "market_root": str(market), "market_day": "c" * 32, "end": utc_text((START + int(days * DAY)) * NS)}))
        (inputs / f"next-{len(following) + 2}.json").write_text(json.dumps({"stop": True}))
        log, _ = process.communicate(timeout=TIMEOUT)
        self.assertEqual(process.returncode, 0, log[-3000:])
        return output

    def test_each_cut_reports_the_replay_from_the_start_ended_there(self):
        markets = {days: export(self.root / f"export-{days}", days) for days in (1, 1.5, 2)}
        output = self.held(*((markets[days], days) for days in (1, 1.5, 2)))
        for cut, days in ((1, 1), (2, 1), (3, 1.5), (4, 2)):  # cut 2: no events since the last; 3: inside a day
            with self.subTest(cut=cut):
                self.assertEqual(json.loads((output / f"cut-{cut}" / "status.json").read_text())["exit"], 0)
                fresh = self.root / f"fresh-{cut}"
                done = subprocess.run(self.argv(markets[days], days, fresh), capture_output=True, text=True,
                                      timeout=TIMEOUT)
                self.assertEqual(done.returncode, 0, done.stdout[-3000:] + done.stderr[-3000:])
                verdict = compare_reports(fresh, output / f"cut-{cut}")
                self.assertTrue(verdict["passed"], json.dumps(verdict)[:3000])
                self.assertGreater(verdict["tables"]["orders"]["counts"][0], 0)

    def test_an_export_that_gives_a_piece_otherwise_is_a_rebuild(self):
        output = self.held((export(self.root / "two", 2, margins=("0.2", "0.1")), 2))
        status = json.loads((output / "cut-2" / "status.json").read_text())
        self.assertIn("row 2 differs", status["rebuild"])
        self.assertFalse((output / "cut-2" / "orders.csv").exists())

    def test_a_held_replay_takes_no_recovery_check(self):
        with self.assertRaises(Refusal) as caught:
            parse_configuration(self.argv(self.root, 1, self.root / "out")[3:] + ["--held", "x", "--recovery-check"])
        self.assertEqual(caught.exception.code, "HELD_RECOVERY_CHECK")


if __name__ == "__main__":
    unittest.main()
