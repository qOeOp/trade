"""Refusals: their fixed shape, and catalogue repairs for every refusal code the product packages and
the command line raise and every failure reason they give."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import ast
import multiprocessing
from pathlib import Path
import unittest

from shared.errors import CODE, Refusal
from ledger.problems import REASONS
from shared.refusals import CATALOGUE, refuse
from tests.helpers import refused


ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ("cli", "crosscheck", "ledger", "live", "market", "mcp_service", "paper", "registration", "replay", "report",
            "runtime", "shared")


def literal_codes(names: tuple[str, ...]) -> dict[str, list[str]]:
    """Every literal code passed to a call named one of `names` (or `module.name`) in the packages, with its sites."""
    found: dict[str, list[str]] = {}
    for package in PACKAGES:
        for path in sorted((ROOT / package).glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                func = node.func.id if isinstance(node.func, ast.Name) else (
                    node.func.attr if isinstance(node.func, ast.Attribute) else None)
                if (func in names and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)):
                    found.setdefault(node.args[0].value, []).append(f"{package}/{path.name}:{node.lineno}")
    return found


def _given(call: ast.Call, position: int, parameter: str):
    return call.args[position] if len(call.args) > position else next(
        (keyword.value for keyword in call.keywords if keyword.arg == parameter), None)


def refused_codes() -> set[str]:
    """Every code a refuse(...) or Refusal(...) call in the packages can be given: a literal there, a literal given to
    (or the default of) a parameter that reaches such a call, followed to a fixed point, and the literal codes of a
    function whose local variable reaches one. A same-named string anywhere else is no refusal (#3941)."""
    trees = [ast.parse(path.read_text(encoding="utf-8")) for package in PACKAGES
             for path in sorted((ROOT / package).glob("*.py"))]
    functions = [node for tree in trees for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    calls = [node for tree in trees for node in ast.walk(tree) if isinstance(node, ast.Call)]
    feeds, codes = {("refuse", 0, "code"), ("Refusal", 0, "code")}, set()  # (function, position, parameter)
    while True:
        before = (len(feeds), len(codes))
        for call in calls:
            for name, position, parameter in tuple(feeds):
                given = _given(call, position, parameter) if _call_name(call) == name else None
                if isinstance(given, ast.Constant) and isinstance(given.value, str):
                    codes.add(given.value)
        for function in functions:
            positional = [*function.args.posonlyargs, *function.args.args]
            params = [arg.arg for arg in positional]
            defaults = dict(zip(params[len(params) - len(function.args.defaults):], function.args.defaults))
            for call in (node for node in ast.walk(function) if isinstance(node, ast.Call)):
                for name, position, parameter in tuple(feeds):
                    given = _given(call, position, parameter) if _call_name(call) == name else None
                    if not isinstance(given, ast.Name):
                        continue
                    if given.id in params:
                        feeds.add((function.name, params.index(given.id) - (params[:1] in (["self"], ["cls"])), given.id))
                        default = defaults.get(given.id)
                        codes.update([default.value] if isinstance(default, ast.Constant) else [])
                    else:
                        codes.update(node.value for node in ast.walk(function) if isinstance(node, ast.Constant)
                                     and isinstance(node.value, str) and CODE.fullmatch(node.value))
        if (len(feeds), len(codes)) == before:
            return codes


def _call_name(call: ast.Call) -> str | None:
    return call.func.id if isinstance(call.func, ast.Name) else (
        call.func.attr if isinstance(call.func, ast.Attribute) else None)


def _refused_in_a_worker(code: str) -> None:
    raise refuse(code, "refused in a worker", missing=("x",), expected="y")


class RefusalTests(unittest.TestCase):
    def test_every_raised_code_has_repair_commands(self):
        codes = literal_codes(("refuse", "Refusal"))
        self.assertTrue(codes)
        for code, sites in codes.items():
            with self.subTest(code=code, sites=sites):
                self.assertIn(code, CATALOGUE)
                self.assertTrue(CATALOGUE[code] and all(action.strip() for action in CATALOGUE[code]))

    def test_every_catalogued_code_is_one_a_package_refuses_with(self):
        """The other way: an entry nothing refuses with is a repair no one prints (#5408, #3941, #5624)."""
        self.assertEqual(sorted(set(CATALOGUE) - refused_codes()), [])

    def test_every_failure_reason_given_is_catalogued(self):
        codes = literal_codes(("reason",))
        self.assertTrue(codes)
        for code, sites in codes.items():
            with self.subTest(code=code, sites=sites):
                self.assertIn(code, REASONS)

    def test_a_compose_command_given_names_the_deployment_project(self):
        """A bare `docker compose` finds no compose file outside deploy/ and names no project (#5540): each one given
        names the project deploy/compose.yaml declares, as restart, stop, start and logs need without the file."""
        project = next(line.split(":", 1)[1].strip() for line in (ROOT / "deploy/compose.yaml").read_text().splitlines()
                       if line.startswith("name:"))
        bare = [f"{package}/{path.name}:{node.lineno}" for package in PACKAGES
                for path in sorted((ROOT / package).glob("*.py"))
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                if isinstance(node, ast.Constant) and isinstance(node.value, str)
                and node.value.count("docker compose ") > node.value.count(f"docker compose -p {project} ")]
        self.assertEqual(bare, [])

    def test_a_refusal_raised_in_a_worker_process_reaches_its_caller_whole(self):
        with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
            caught = refused(pool.submit(_refused_in_a_worker, "MONTH_EXISTS").result)
        expected = refuse("MONTH_EXISTS", "refused in a worker", missing=("x",), expected="y")
        self.assertEqual((caught.as_dict(), caught.next_actions),
                         (expected.as_dict(), expected.next_actions))

    def test_malformed_refusals_are_programming_errors(self):
        for kwargs in ({"code": "lower"}, {"code": "OK", "write_status": "maybe"},
                       {"code": "OK", "write_status": "unknown", "operation_id": None}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Refusal(kwargs.pop("code"), "message", **kwargs)
        self.assertEqual(Refusal("OK", "m", write_status="unknown", operation_id="op:1").operation_id, "op:1")
        with self.assertRaises(KeyError):
            refuse("NOT_IN_THE_CATALOGUE", "m")
