"""Product packages import only downward: a package imports packages of lower layers, never one of its own layer
or a higher one. deploy, the host controller on system Python, is the lowest and imports no product package. ide
stands apart: it imports only the modules ISOLATED names for it (shared.http, standard library only) and no product
package imports it. Inside a package, modules form no new import cycle: the import
edges that close a cycle today are listed in CYCLE_EDGES, and the list only shrinks. Imports inside functions and
TYPE_CHECKING blocks count, and so does Python code held in a string (a `python -c` run in the product image): it may
import any layer, since the image holds them all, but not an isolated package."""

import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
# Lowest first.
LAYERS = (
    ("deploy",),
    ("shared", "engine"),
    ("market",),
    ("ledger",),
    ("runtime",),
    ("registration",),
    ("report",),
    ("replay",),
    ("paper", "live"),
    ("cli",),
)
ISOLATED = {"ide": ("shared.http",)}  # a package no product package imports, and the only modules it may import
RANK = {package: rank for rank, layer in enumerate(LAYERS) for package in layer}
SKIPPED = {"node_modules", ".venv", "__pycache__"}
# Module imports that lie on an import cycle inside their package (measured 2026-11-21). Remove a line when its
# cycle is gone; never add one: break the new cycle instead (move the shared code down into its own module).
CYCLE_EDGES = frozenset({
    "engine.live_commands -> engine.live_session",
    "engine.live_session -> engine.live_commands",
})


def product_files():
    for package in (*RANK, *ISOLATED):
        for path in sorted((ROOT / package).rglob("*.py")):
            if not SKIPPED.intersection(path.relative_to(ROOT).parts):
                yield package, path


def imported_names(path: Path):
    """(line, dotted name) of each absolute import in the file: the module, or `module.name` for `from module import
    name`."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                yield node.lineno, f"{node.module}.{alias.name}"


def inline_imports(path: Path):
    """(line, top-level package) of each absolute import in the Python code a string constant of the file holds."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and "import" in node.value:
            try:
                code = ast.parse(node.value)
            except (SyntaxError, ValueError):
                continue
            for inner in ast.walk(code):
                if isinstance(inner, ast.Import):
                    yield from ((node.lineno, alias.name.split(".")[0]) for alias in inner.names)
                elif isinstance(inner, ast.ImportFrom) and inner.level == 0 and inner.module:
                    yield node.lineno, inner.module.split(".")[0]


def violations() -> list[str]:
    found = []
    for package, path in product_files():
        for line, target in inline_imports(path):
            if target != package and target in ISOLATED:
                found.append(f"{path.relative_to(ROOT)}:{line} runs code importing {target}")
        for line, name in imported_names(path):
            target = name.split(".")[0]
            if target != package and (target in RANK or target in ISOLATED) and refused(package, name):
                found.append(f"{path.relative_to(ROOT)}:{line} imports {name}")
    return found


def refused(package: str, name: str) -> bool:
    """Whether product package `package` may not import `name` (a dotted name in another product package)."""
    target = name.split(".")[0]
    if package in ISOLATED:
        return not any(name == allowed or name.startswith(allowed + ".") for allowed in ISOLATED[package])
    return target in ISOLATED or RANK[target] >= RANK[package]


def module_name(path: Path) -> str:
    parts = path.relative_to(ROOT).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def import_graph() -> dict[str, set[str]]:
    """Each product module and the product modules it imports (`from p import m` imports module p.m)."""
    paths = {module_name(path): path for _, path in product_files()}

    def known(name: str) -> str | None:
        while name and name not in paths:
            name = name.rpartition(".")[0]
        return name or None

    graph = {}
    for module, path in paths.items():
        package = module if path.name == "__init__.py" else module.rpartition(".")[0]
        targets = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
            if isinstance(node, ast.Import):
                targets.update(known(alias.name) for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = package.split(".")[:len(package.split(".")) - node.level + 1] if node.level else []
                source = ".".join([*base, *([node.module] if node.module else [])])
                for alias in node.names:
                    submodule = f"{source}.{alias.name}"
                    targets.add(submodule if submodule in paths else known(source))
        graph[module] = {target for target in targets if target and target != module}
    return graph


def cycle_edges(graph: dict[str, set[str]]) -> set[str]:
    """The edges inside a strongly connected component: each one closes an import cycle."""
    order: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    components = []

    def visit(module: str) -> None:  # Tarjan; the module graph is a few hundred nodes deep at most
        order[module] = low[module] = len(order)
        stack.append(module)
        for target in sorted(graph[module]):
            if target not in order:
                visit(target)
                low[module] = min(low[module], low[target])
            elif target in stack:
                low[module] = min(low[module], order[target])
        if low[module] == order[module]:
            component = set()
            while not component or module not in component:
                component.add(stack.pop())
            components.append(component)

    for module in sorted(graph):
        if module not in order:
            visit(module)
    return {f"{source} -> {target}" for component in components for source in component
            for target in graph[source] & component}


class PackageLayerTests(unittest.TestCase):
    def test_packages_import_only_lower_layers(self):
        self.assertEqual(violations(), [], "move the code to the lower package, or the import to the higher one")

    def test_ide_imports_only_shared_and_nothing_imports_ide(self):
        self.assertFalse(refused("ide", "shared.http.Server"))
        self.assertFalse(refused("ide", "shared.http"))
        # shared.version imports deploy: only the standard-library module is open to ide
        for name in ("shared", "shared.version", "shared.httpx", "deploy", "engine", "ledger", "live.reconcile",
                     "paper", "cli"):
            self.assertTrue(refused("ide", name), name)
        for package in ("deploy", "shared", "live", "paper", "cli"):
            self.assertTrue(refused(package, "ide.research_graph"), package)

    def test_no_new_import_cycle_inside_a_package(self):
        found = cycle_edges(import_graph())
        self.assertEqual(sorted(found - CYCLE_EDGES), [],
                         "these imports close a new cycle: move the shared code down into a module both can import")
        self.assertEqual(sorted(CYCLE_EDGES - found), [], "these cycles are gone: remove them from CYCLE_EDGES")
