"""Long replays on synthetic markets (docs/plans/simulated-venue-20261227.zh.md, step 2): a month of each strategy
shape of long_shapes.py through research-round's scenario runner, with the replay's own engine and audit. A year, by
hand:

    LONG_REPLAY_DAYS=365 uv run --frozen python -m unittest tests.replay.test_long_replay
"""

from collections import Counter
import csv
from decimal import Decimal
import json
import os
from pathlib import Path
import resource
import sys
import unittest

from engine.compare import report_fingerprint
from runtime.container import stage_peak
from tests.helpers import load_script, tempdir

DAYS = int(os.environ.get("LONG_REPLAY_DAYS", "31"))
CONTRACTS = 6
SHAPES = {"LimitAndStop": (), "LongKline": (), "OpenInterest": ("metrics",), "Rotation": ()}
# The native account keeps a day of states, and those of the chunk being run: 50,000 events, under three days of six
# contracts' minutes and marks.
STATES_KEPT_DAYS = 4
scenarios = load_script(".agents/skills/research-round/assets/scenarios.py")


def rows(reports: Path, name: str) -> list[dict]:
    with open(reports / name, encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def wallet(reports: Path, funding: str) -> Decimal:
    """The balance the run's own fills and funding leave: a position still open has paid for what it holds."""
    balance = Decimal(json.loads((reports / "summary.json").read_text())["starting_balance_usdt"]) + Decimal(funding)
    for fill in rows(reports, "fills.csv"):
        value = Decimal(fill["last_qty"]) * Decimal(fill["last_px"])
        balance += (value if fill["order_side"] == "SELL" else -value) - Decimal(fill["commission"].split()[0])
    for position in rows(reports, "positions.csv"):
        if not position["ts_closed"]:
            held = Decimal(position["quantity"]) * Decimal(position["avg_px_open"])
            balance += held if position["side"] == "LONG" else -held
    return balance


def most_states(reports: Path, days: int) -> int:
    """The most account states of any `days` UTC days with a state, one after another."""
    by_day = Counter(row["ts_event"][:10] for row in rows(reports, "account.csv"))
    counts = [count for _, count in sorted(by_day.items())]
    return max(sum(counts[at:at + days]) for at in range(len(counts)))


class LongReplayTests(unittest.TestCase):
    def replay(self, shape: str) -> Path:
        """One calm replay and audit of the shape, clean; its run's directory."""
        work = tempdir(self.addCleanup, prefix="long-replay-")
        report = scenarios.scan(Path(__file__).with_name("long_shapes.py"), shape, [], work, timeout=3600, days=DAYS,
                                symbols=scenarios.SYMBOLS[:CONTRACTS], history_days=3, tracks=SHAPES[shape])
        self.assertEqual((report["calm"]["status"], report["calm"]["codes"]), ("clean", []), report["calm"])
        return work / "calm"

    def test_a_long_replay_adds_up_repeats_and_holds_no_more_for_being_long(self):
        fills = 0
        for shape in SHAPES:
            with self.subTest(shape):
                run = self.replay(shape)
                reports = run / "run" / "reports"
                facts = json.loads((run / "audit.json").read_text())["native_economics"]
                self.assertNotEqual(Decimal(facts["reported_funding_usdt"]), 0)
                self.assertAlmostEqual(wallet(reports, facts["reported_funding_usdt"]),
                                       Decimal(facts["final_balance_usdt"]), delta=Decimal("0.01"))
                held = max(coin["states_held"] for coin in json.loads((reports / "summary.json").read_text())["per_coin"])
                self.assertGreater(held, 0)
                self.assertLessEqual(held, most_states(reports, STATES_KEPT_DAYS), "account states grow with the run")
                self.assertEqual(report_fingerprint(reports),
                                 report_fingerprint(self.replay(shape) / "run" / "reports"), "the same input twice")
                fills = max(fills, len(rows(reports, "fills.csv")))
        # The product's own peak of a replay of any length, a part for each fill apart. A month of six contracts fits whole
        # in the engine's first window, so only a year shows memory that grows with the length.
        peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        self.assertLessEqual(peak, stage_peak(CONTRACTS, fills, 1))


if __name__ == "__main__":
    unittest.main()
