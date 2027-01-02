"""If this fails, Live's entry-gate reasons drifted from the engine: the reasons engine.live_connection closes the gate
for and withdraws entries (live/compare.py WITHDRAWING_REASONS), every reason a gate event names (live/views.py
GATE_REASONS, built on it) and the page's words for them (ide/web/src/model/liveTradingMap.ts GATE_TEXT)."""

import ast
import re
import unittest
from pathlib import Path

from engine.faults import LIVE_GATES, gates
from engine.live_connection import AWAITED, LATE
from live import notify_gate
from live.compare import WITHDRAWING_REASONS
from live.views import GATE_REASONS

ROOT = Path(__file__).resolve().parents[2]


def _name(call: ast.Call) -> str | None:
    return call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", None)


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    return next((keyword.value for keyword in call.keywords if keyword.arg == name), None)


def _closed(node: ast.expr) -> bool:
    """Whether `node` is a connection's set of reasons (`state.closed`, `session.connection.closed`)."""
    return isinstance(node, ast.Attribute) and node.attr == "closed"


def engine_reasons() -> tuple[set[str], set[str], list[str]]:
    """Over every engine module: the reasons close_entries is called with, the other reasons the gate can name (an
    entries_closed event written directly, a reason put into a connection's `closed` without close_entries), and the
    places whose reason neither a literal nor a loop over a tuple of literals gives (close_entries's own body, which
    passes its argument on, aside)."""
    closing, named, unresolved = set(), set(), []
    for path in sorted((ROOT / "engine").glob("*.py")):
        tree = ast.parse(path.read_text())
        loops: dict[int, tuple[str, set]] = {}
        inside: set[int] = set()  # the nodes of close_entries's own definition
        for node in ast.walk(tree):
            if isinstance(node, ast.For) and isinstance(node.target, ast.Name) and isinstance(node.iter, ast.Tuple):
                values = {e.value for e in node.iter.elts if isinstance(e, ast.Constant)}
                for inner in ast.walk(node):
                    loops[id(inner)] = (node.target.id, values)
            if isinstance(node, ast.FunctionDef) and node.name == "close_entries":
                inside |= {id(inner) for inner in ast.walk(node)}

        def read(holder: ast.AST, reason: ast.expr | None) -> set[str]:
            if isinstance(reason, ast.Constant) and isinstance(reason.value, str):
                return {reason.value}
            if isinstance(reason, ast.Name) and loops.get(id(holder), ("",))[0] == reason.id:
                return loops[id(holder)][1]
            if id(holder) not in inside:
                unresolved.append(f"{path.name}:{holder.lineno}")  # type: ignore[attr-defined]
            return set()

        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _name(node) == "close_entries":
                closing |= read(node, node.args[1] if len(node.args) >= 2 else _keyword(node, "reason"))
            elif (isinstance(node, ast.Call) and _name(node) == "event" and node.args
                  and isinstance(node.args[0], ast.Constant) and node.args[0].value == "entries_closed"):
                named |= read(node, _keyword(node, "reason"))
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and node.func.attr == "setdefault" and _closed(node.func.value) and node.args):
                named |= read(node, node.args[0])
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Subscript) and _closed(target.value):
                        named |= read(node, target.slice)
    return closing, named, unresolved


class GateReasonTests(unittest.TestCase):
    def test_the_reason_sets_are_the_engine_s(self):
        closing, named, unresolved = engine_reasons()
        self.assertEqual(unresolved, [], "gate reasons this test cannot read")
        self.assertEqual(sorted(WITHDRAWING_REASONS), sorted(closing))
        self.assertEqual(sorted(GATE_REASONS), sorted(closing | named))
        self.assertEqual(sorted(LIVE_GATES), sorted(closing | named | {LATE, AWAITED}))  # two no gate event names
        self.assertEqual(gates("ends"), set(notify_gate.HELD))  # the notice says they hold entries closed for the rest of the run

    def test_the_page_words_every_reason_a_gate_event_names(self):
        block = re.search(r"const GATE_TEXT: Record<string, string> = \{(.*?)\};",
                          (ROOT / "ide/web/src/model/liveTradingMap.ts").read_text(), re.S)
        self.assertIsNotNone(block)
        self.assertEqual(sorted(re.findall(r"(\w+): \"", block.group(1))), sorted(GATE_REASONS))


if __name__ == "__main__":
    unittest.main()
