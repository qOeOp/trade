"""If this fails, live/README.md's lists of why a run stops and which entries are denied alone, or engine/faults.py's,
drifted from the engine."""

import ast
import re
import unittest
from pathlib import Path

from engine.faults import LIVE_LOST, LIVE_STOPS, gates
from engine.live_commands import PAST_LIMIT
from engine.live_records import NEVER_ARRIVED
from engine.live_refused import LOST_ALONE

ROOT = Path(__file__).resolve().parents[2]
STOPS, DENIALS = {"begin_stop": 0, "lose_connection": 0}, {"deny": 2, "deny_staged": 1, "deny_first": 1, "deny_taken": 1, "record_denial": 2, "EntryRefusal": 1}  # and where the reason stands
PASSED_ON = {"self.begun_stop", "reason", "detail", "past", "small.detail", "NEVER_ARRIVED"}  # an argument handed on, the journal's own reason, or a named one


def literals(calls: dict[str, int]) -> tuple[set[str], set[str]]:
    """The reasons the engine's calls name, and the source text of those that are no literal."""
    named, other = set(), set()
    for path in (ROOT / "engine").glob("live*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            name = isinstance(node, ast.Call) and (getattr(node.func, "attr", None) or getattr(node.func, "id", None))
            if name in calls:
                given = node.args[calls[name]]
                for each in (given.body, given.orelse) if isinstance(given, ast.IfExp) else (given,):
                    (named if isinstance(each, ast.Constant) else other).add(getattr(each, "value", None) if isinstance(each, ast.Constant) else ast.unparse(each))
    return named, other


def rows(heading: str) -> list[list[str]]:
    section = (ROOT / "live/README.md").read_text().split(f"\n### {heading}\n")[1].split("\n#")[0]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in re.findall(r"^\| `.*$", section, re.MULTILINE)]


class StopReasonTests(unittest.TestCase):
    def test_the_readme_lists_every_stop_and_whether_it_fails_the_run(self):
        named, other = literals(STOPS)
        self.assertLessEqual(other, PASSED_ON)
        self.assertEqual({row[0].strip("`"): row[1] for row in rows("Why a run stops")},
                         {reason: "yes" if fails else "no" for reason, fails in LIVE_STOPS.items()})
        self.assertEqual(set(LIVE_STOPS), named)

    def test_the_readme_lists_every_entry_denied_alone(self):
        named, other = literals(DENIALS)
        self.assertLessEqual(other, PASSED_ON)
        named |= gates("denied") | {*LOST_ALONE.values(), *PAST_LIMIT, NEVER_ARRIVED}
        self.assertEqual({row[0].strip("`") for row in rows("Entries denied alone")}, named)
        self.assertEqual(set(LIVE_LOST), named)
        self.assertEqual({detail for detail, told in LIVE_LOST.items() if not told}, gates("denied") | {
            "entry_account_unavailable", "entry_before_first_data", "entry_clock_skew", "entry_during_market_exit", "entry_hold_bar",
            "entry_hold_expired", "entry_outside_membership", "entry_terms_changed", "entry_while_another_waits", "entry_while_bars_missing",
            "entry_while_contract_not_trading", "entry_while_interrupted"}, "what the user is not told of")


if __name__ == "__main__":
    unittest.main()
