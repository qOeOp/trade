"""No refusal step an IDE page shows on a distributed install names a command line (#5885): neither what `paper serve`
sends (Paper, comparison) nor what the IDE's gateway relays from the product (Research, History); a checkout's keep
the catalogue's."""

import os
import re
import unittest
from unittest.mock import patch

from cli.main import COMMANDS
from paper.comparisons import Failure
from research_graph.product import ProductError
from shared import code_place, page_steps
from shared.refusals import CATALOGUE


PAIRS = sorted({f"{c.noun} {c.verb}" for c in COMMANDS}, key=len, reverse=True)
NAMED = re.compile(rf"(?<![\w-])({'|'.join(map(re.escape, PAIRS))})(?![\w-])|(?<![\w-])--[a-z]|cli\.main|docker ")
# Where a refusal leaves for a page: `paper serve` and the IDE's gateway.
EXITS = {"paper serve": lambda body: Failure.refused(body).body, "gateway": lambda body: ProductError(body).body}


def shown(code: str, exit: str) -> list[str]:
    return EXITS[exit]({"code": code, "message": "refused", "next_actions": list(CATALOGUE[code])})["next_actions"]


class PageSteps(unittest.TestCase):
    def test_distributed_steps_name_no_command_line(self):
        for exit in EXITS:
            with self.subTest(exit=exit), patch.dict(os.environ, {code_place.CODE: "image"}):
                steps = {code: shown(code, exit) for code in CATALOGUE}
                self.assertEqual({code: said for code, said in steps.items()
                                  if any(NAMED.search(step) for step in said)}, {})
                self.assertEqual(steps["COMPARE_UNCOVERED"], list(page_steps.PAGE["COMPARE_UNCOVERED"]))
                self.assertEqual(steps["UNKNOWN_CANDIDATE"], [page_steps.AGENT])
                self.assertEqual(steps["REPLICA_BUSY"], list(CATALOGUE["REPLICA_BUSY"]))  # no command line: as said

    def test_page_covers_only_catalogue_codes(self):
        self.assertLessEqual(set(page_steps.PAGE), set(CATALOGUE))

    def test_checkout_keeps_the_catalogue(self):
        for exit in EXITS:
            with self.subTest(exit=exit), patch.dict(os.environ, {code_place.CODE: "checkout"}):
                self.assertEqual(shown("LINE_ENDED", exit), list(CATALOGUE["LINE_ENDED"]))


if __name__ == "__main__":
    unittest.main()
