"""If this fails, the market overview (ide/overview/src/universe.ts STABLECOINS) leaves out other stablecoins than
the market's universe (market/universe.py STABLECOINS) does, so the overview lists contracts research never holds,
or hides ones it does."""

import re
import unittest
from pathlib import Path

from market.universe import STABLECOINS

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "ide" / "overview" / "src" / "universe.ts"


class StablecoinsOnOverviewTests(unittest.TestCase):
    def test_the_overview_leaves_out_the_same_stablecoins(self):
        found = re.search(r"const STABLECOINS = new Set\(\[(.*?)\]\);", PAGE.read_text(encoding="utf-8"), re.S)
        if found is None:
            raise AssertionError("ide/overview/src/universe.ts declares no STABLECOINS set")
        self.assertEqual(set(re.findall(r'"([^"]+)"', found.group(1))), set(STABLECOINS))


if __name__ == "__main__":
    unittest.main()
