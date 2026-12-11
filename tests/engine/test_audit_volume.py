"""The bars-execution fill bound of limit-priced orders (engine.audit_prices.volume_findings, #5209)."""

from pathlib import Path
import tempfile
import unittest

from engine.audit_prices import FILL_VOLUMES, volume_findings
from tests.engine.helpers import write_csv


class AboveVolumeTests(unittest.TestCase):
    def found(self, kind, quantities, volume, stamps=None):
        orders = [{"client_order_id": "O-1", "type": kind}]
        stamps = stamps or ["T"] * len(quantities)
        fills = [{"client_order_id": "O-1", "event_id": f"E-{index}", "last_qty": quantity, "ts_event": stamp}
                 for index, (quantity, stamp) in enumerate(zip(quantities, stamps, strict=True))]
        with tempfile.TemporaryDirectory() as directory:
            write_csv(Path(directory) / FILL_VOLUMES, [{"event_id": row["event_id"], "bar_volume": volume}
                                                     for row in fills])
            return volume_findings(orders, fills, Path(directory))

    def test_a_limit_is_held_to_four_quarters_of_its_bar_at_one_stamp(self):
        self.assertEqual(self.found("LIMIT", ["10.000"] * 4, "40.000"), [])
        self.assertEqual(self.found("LIMIT", ["10.000"] * 5, "40.000"),
                         ["FILL_ABOVE_BAR_VOLUME: order O-1 filled 50.000 at T, bar volume 40.000"])
        self.assertEqual(self.found("STOP_LIMIT", ["10.000"] * 5, "40.000"),
                         ["FILL_ABOVE_BAR_VOLUME: order O-1 filled 50.000 at T, bar volume 40.000"])
        self.assertEqual(self.found("LIMIT", ["10.000"] * 5, "40.000", stamps=["T"] * 4 + ["U"]), [])

    def test_quarters_round_up_to_the_size_step_and_market_orders_are_not_held(self):
        # Nautilus rounds a quarter of 0.002 to one step of 0.001; four of them exceed the bar's volume legitimately.
        self.assertEqual(self.found("LIMIT", ["0.001"] * 4, "0.002"), [])
        self.assertEqual(self.found("MARKET", ["10.000", "90.000"], "40.000"), [])
        self.assertEqual(self.found("STOP_MARKET", ["10.000", "90.000"], "40.000"), [])


if __name__ == "__main__":
    unittest.main()
