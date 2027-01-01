"""If this fails, a kind of line a Paper run journals has no place on the page: the Events list
(ide/web/src/model/paper.ts KIND) drops a line whose kind it does not categorize, so a new kind must either get a
category there or be named here as not an event (issue #4252). A KIND entry no runner writes fails too."""

import ast
import re
import unittest
from pathlib import Path

from crosscheck import fed

ROOT = Path(__file__).resolve().parents[2]
# The modules that write the Paper journal: engine.paper_journal's journal() and market(), their callers, and the
# writers it hands them to (engine.realtime.MarketRows, engine.membership.Membership, engine.paper_terms.release,
# engine.settlement.Settlements).
WRITERS = {"delisting.py": "journal", "paper.py": "journal", "paper_journal.py": "journal", "paper_source.py": "journal",
           "paper_recorder.py": "journal", "realtime.py": "_write", "membership.py": "_record", "paper_terms.py": "record",
           "paper_klines.py": "journal",
           "settlement.py": "journal"}
PAGE = ROOT / "ide" / "web" / "src" / "model" / "paper.ts"
# Lines the page does not list: bars, Binance's kline send times and the source's custom data (paper/journal.py NOT_LISTED), its
# warm-up digests and the account snapshots (evidence for `paper compare` and the equity path).
NOT_EVENTS = {"bar", "kline_events", *fed.VALUES, "warmup", "snapshot"}
MADE_BY_PAGE = {"restart"}  # ide/web/src/model/joined.ts: where one run of a chain took over from the one before


def written() -> set[str]:
    """Every kind named as a string literal in a call of a journal writer."""
    kinds = set(fed.RECORDS)  # written under the name of what was received (engine.realtime.MarketRows.fed, unsubscribed)
    for name, writer in WRITERS.items():
        for node in ast.walk(ast.parse((ROOT / "engine" / name).read_text())):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
            first = node.args[0]
            if called in (writer, "market") and isinstance(first, ast.Constant) and isinstance(first.value, str):
                kinds.add(first.value)
    return kinds


def categorized() -> dict[str, str]:
    """The page's KIND map: kind -> category."""
    block = re.search(r"const KIND: Record<string, Category> = \{(.*?)\};", PAGE.read_text(), re.S)
    if block is None:
        raise AssertionError("model/paper.ts declares no KIND map")
    return dict(re.findall(r"(\w+): \"(\w+)\"", block.group(1)))


class JournalKindsOnPageTests(unittest.TestCase):
    def test_every_journalled_kind_is_an_event_or_named_as_not_one(self):
        kinds = written()
        self.assertTrue({"order", "kline_socket", "membership_stale", "entry_not_sent"} <= kinds, kinds)  # the scan reads
        listed = set(categorized())
        self.assertEqual(sorted(kinds - NOT_EVENTS - listed), [], "journalled kinds the Events list drops")
        self.assertEqual(sorted(listed - kinds - MADE_BY_PAGE), [], "KIND entries no Paper runner writes")
        self.assertEqual(sorted(NOT_EVENTS & listed), [])
