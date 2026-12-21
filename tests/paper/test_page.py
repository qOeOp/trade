"""No refusal step the IDE's page shows on a distributed install names a command line (#5885); a checkout's keep the
catalogue's."""

import os
import re
import unittest
from unittest.mock import patch

from cli.main import COMMANDS
from paper import page
from paper.comparisons import Failure
from shared.refusals import CATALOGUE


PAIRS = sorted({f"{c.noun} {c.verb}" for c in COMMANDS}, key=len, reverse=True)
NAMED = re.compile(rf"(?<![\w-])({'|'.join(map(re.escape, PAIRS))})(?![\w-])|(?<![\w-])--[a-z]|cli\.main|docker ")


def refused(code: str) -> dict:
    return Failure.refused({"code": code, "message": "refused", "next_actions": list(CATALOGUE[code])}).body


class PageSteps(unittest.TestCase):
    def test_distributed_steps_name_no_command_line(self):
        with patch.dict(os.environ, {"TRADE_CODE": "image"}):
            shown = {code: refused(code)["next_actions"] for code in CATALOGUE}
        named = {code: steps for code, steps in shown.items() if any(NAMED.search(step) for step in steps)}
        self.assertEqual(named, {})
        self.assertEqual(shown["COMPARE_UNCOVERED"], list(page.PAGE["COMPARE_UNCOVERED"]))
        self.assertEqual(shown["UNKNOWN_CANDIDATE"], [page.AGENT])
        self.assertEqual(shown["REPLICA_BUSY"], list(CATALOGUE["REPLICA_BUSY"]))  # no command line: as said

    def test_page_covers_only_catalogue_codes(self):
        self.assertLessEqual(set(page.PAGE), set(CATALOGUE))

    def test_checkout_keeps_the_catalogue(self):
        with patch.dict(os.environ, {"TRADE_CODE": ""}):
            self.assertEqual(refused("PAPER_MEMORY_FULL")["next_actions"], list(CATALOGUE["PAPER_MEMORY_FULL"]))


if __name__ == "__main__":
    unittest.main()
