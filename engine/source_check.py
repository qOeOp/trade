"""The source check engine.load_strategy runs before it executes a strategy source. It refuses the plain routes
into the runner, files and dynamic execution; it is not a sandbox."""

from __future__ import annotations

import ast
from collections.abc import Callable
import importlib
import inspect
from types import ModuleType

from nautilus_trader.trading import Strategy

from engine.config import Refusal


# The source runs in the runner's process, so the source check refuses the routes by which it could reach the
# runner or a file: an import beyond pure computation and the native strategy API, a module reached through an
# allowed one or kept under another name, dynamic execution or attribute access by name, dunder and frame
# introspection, a private attribute of anything but `self`, a kept `type(...)`, the shared decimal context,
# assignment through an imported object or a call result, rebinding what the runner wraps, and a private name the
# runner keeps on the same instance: each of those begins with one of RUNNER_WORDS (`_live`, `_paper_held`).
SOURCE_STDLIB = frozenset({"__future__", "bisect", "calendar", "collections", "dataclasses", "datetime", "decimal",
                           "enum", "heapq", "itertools", "math", "statistics"})
SOURCE_NAUTILUS = ("nautilus_trader.common", "nautilus_trader.config", "nautilus_trader.core",
                   "nautilus_trader.indicators", "nautilus_trader.model", "nautilus_trader.trading")
SOURCE_EVALUATES = "nautilus_trader.model.custom"  # of those, this one runs the text of a class's annotations (#7098)
SOURCE_REFUSED_NAMES = frozenset({
    "breakpoint", "compile", "delattr", "eval", "exec", "getattr", "globals", "input", "locals", "open", "setattr",
    "vars",
})
SOURCE_REFUSED_ATTRIBUTES = frozenset({
    "DefaultContext", "ag_code", "ag_frame", "cr_code", "cr_frame", "f_back", "f_builtins", "f_code", "f_globals",
    "f_locals", "getcontext", "gi_code", "gi_frame", "gi_yieldfrom", "mro", "setcontext", "tb_frame", "tb_next",
})
SOURCE_DUNDERS = frozenset({"__init__", "__name__"})
RUNNER_WORDS = frozenset({"live", "metrics", "paper", "replay", "runner", "source", "unsent", "warming"})
RUNNER_PREFIXES = ", ".join(f"_{word}" for word in sorted(RUNNER_WORDS))
# What the runner wraps around the source (engine.strategy.guarded_callbacks): the native callbacks, the two hooks,
# the guarded clock and the read-only cache.
SOURCE_WRAPPED = frozenset({name for name in dir(Strategy) if name.startswith("on_")} | {
    "cache", "clock", "replay_diagnostics", "replay_integrity_findings", "shutdown_system"})
# Where a one-argument type(x) may appear: read at once, compared, or turned into text or a class check.
SOURCE_TYPE_USES = frozenset({"isinstance", "issubclass", "repr", "str"})


def _module_allowed(module: str) -> bool:
    return module != SOURCE_EVALUATES and (module.partition(".")[0] in SOURCE_STDLIB or any(
        module == allowed or module.startswith(allowed + ".") for allowed in SOURCE_NAUTILUS))


def _refused_attribute(name: str) -> bool:
    return name in SOURCE_REFUSED_ATTRIBUTES or (
        name.startswith("__") and name.endswith("__") and name not in SOURCE_DUNDERS)


def _runner_name(name: str) -> bool:
    return name.startswith("_") and name[1:].partition("_")[0] in RUNNER_WORDS


def _imported(node: ast.Import | ast.ImportFrom, found: list) -> dict[str, object]:
    """The names an allowed import binds and their objects; each refused part noted in `found`."""
    bound: dict[str, object] = {}
    if isinstance(node, ast.Import):
        for alias in node.names:
            if not _module_allowed(alias.name):
                found.append((node.lineno, f"import {alias.name}"))
            elif alias.asname:
                bound[alias.asname] = importlib.import_module(alias.name)
            else:
                bound[alias.name.partition(".")[0]] = importlib.import_module(alias.name.partition(".")[0])
        return bound
    name = node.module or ""
    if node.level or not _module_allowed(name):
        found.append((node.lineno, f"from {'.' * node.level}{name} import"))
        return bound
    module = importlib.import_module(name)
    for alias in node.names:
        if alias.name == "*" or _refused_attribute(alias.name):
            found.append((node.lineno, f"from {name} import {alias.name}"))
            continue
        value = getattr(module, alias.name, None)
        if value is None:
            value = importlib.import_module(f"{name}.{alias.name}")
        if isinstance(value, ModuleType) and not _module_allowed(value.__name__):
            found.append((node.lineno, f"from {name} import {alias.name} (module {value.__name__})"))
            continue
        bound[alias.asname or alias.name] = value
    return bound


def source_findings(source: bytes) -> list[str]:
    """engine.source_findings: what in the source reaches outside its own rules, one line each with its line
    number, in line order; [] when nothing does. Static (it imports only allowed modules), so it proves no
    safety: it refuses the routes to the runner and to files that need no visibly odd code."""
    tree = ast.parse(source, filename="<strategy>")
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found: list[tuple[int, str]] = []
    imported: dict[str, object] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imported.update(_imported(node, found))
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        named = {ast.Name: "id", ast.Attribute: "attr", ast.FunctionDef: "name", ast.AsyncFunctionDef: "name",
                 ast.ClassDef: "name"}.get(type(node))
        found += [(line, f"name {name}: the runner keeps its own names on the instance under {RUNNER_PREFIXES}")
                  for name in ([getattr(node, named)] if named else getattr(node, "kwd_attrs", [])) if _runner_name(name)]
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "__new__"
                or isinstance(node, ast.ImportFrom) and any(alias.name == "StrategyConfig" for alias in node.names)
                or isinstance(node, ast.Attribute) and node.attr == "StrategyConfig"):
            found.append((line, "__new__ or StrategyConfig: the runner allocates and configures the strategy "
                                "(engine.strategy.source_config)"))
        if isinstance(node, ast.Name):
            if node.id in SOURCE_REFUSED_NAMES or (
                    node.id.startswith("__") and node.id.endswith("__") and node.id not in SOURCE_DUNDERS):
                found.append((line, f"name {node.id}"))
            elif isinstance(imported.get(node.id), ModuleType):
                parent, value, path = parents.get(node), imported[node.id], node.id
                if not (isinstance(parent, ast.Attribute) and parent.value is node and isinstance(node.ctx, ast.Load)):
                    found.append((line, f"module {node.id} used other than by attribute"))
                while isinstance(parent, ast.Attribute) and isinstance(value, ModuleType):
                    value, path = getattr(value, parent.attr, None), f"{path}.{parent.attr}"
                    if isinstance(value, ModuleType) and not _module_allowed(value.__name__):
                        found.append((line, f"attribute {path} (module {value.__name__})"))
                        break
                    parent = parents.get(parent)
        elif isinstance(node, ast.Attribute):
            if _refused_attribute(node.attr):
                found.append((line, f"attribute {node.attr}"))
            elif node.attr.startswith("_") and not node.attr.startswith("__") and not (
                    isinstance(node.value, ast.Name) and node.value.id == "self"):
                found.append((line, f"private attribute {ast.unparse(node)}"))
            if isinstance(node.ctx, (ast.Store, ast.Del)):
                root = node.value
                while isinstance(root, (ast.Attribute, ast.Subscript)):
                    root = root.value
                if not isinstance(root, ast.Name) or root.id in imported or node.attr in SOURCE_WRAPPED:
                    found.append((line, f"assignment to {ast.unparse(node)}"))
        elif isinstance(node, ast.MatchClass):
            found += [(line, f"attribute {name}") for name in node.kwd_attrs if _refused_attribute(name)]
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "type"
              and len(node.args) == 1 and not node.keywords):
            parent = parents.get(node)
            if not (isinstance(parent, ast.Attribute) and parent.value is node
                    or isinstance(parent, (ast.Compare, ast.FormattedValue))
                    or isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name)
                    and parent.func.id in SOURCE_TYPE_USES):
                found.append((line, "type(...) kept other than by attribute, comparison, text or class check"))
    return [f"line {line}: {text}" for line, text in sorted(set(found))]


# Order APIs outside engine.order_rules, refused when the source names them at all.
FORBIDDEN_ORDER_APIS = frozenset({"submit_order_list", "bracket", "add_exec_algorithm", "close_all_positions"})
# The native order commands the runner's classes (order rules, Paper, Live) put before the source. Reached through
# super() or through a strategy class rather than the instance, one resolves past them to the native Strategy.
ORDER_COMMANDS = frozenset({"submit_order", "modify_order", "modify_orders", "cancel_order", "cancel_orders",
                            "cancel_all_orders", "close_position", "market_exit"})
# The native data commands, which engine.strategy.Subscriptions, history.Warming and Paper refuse or record before
# the source (#4500). Each route-past check: its refusal, the command names it guards, what they would skip.
DATA_COMMANDS = ("subscribe_", "unsubscribe_", "request_", "publish_data")
# What else the runner puts before the source: the read-only cache, the guarded clock, the factory of its order IDs and
# Live's answer to a shutdown (#7043).
RUNNER_STATE = frozenset({"cache", "clock", "order_factory", "shutdown_system"})
BYPASSES: tuple[tuple[str, Callable[[str], bool], str], ...] = (
    ("ORDER_RULE", ORDER_COMMANDS.__contains__, "the native order commands past the order rules (engine.order_rules)"),
    ("SUBSCRIPTION_OUTSIDE_CONTRACT", lambda name: name.startswith(DATA_COMMANDS) and hasattr(Strategy, name),
     "the native subscriptions and requests past the run's contract (engine.strategy.Subscriptions)"),
    ("SOURCE_REACH", RUNNER_STATE.__contains__, "the native cache, clock, order factory or shutdown past the runner's own"))


# Hooks through which the language hands a source a class object it never named, and the builtins the bypass
# check trusts by name.
CLASS_HOOKS = frozenset({"__init_subclass__", "__set_name__", "__get__", "__set__", "__delete__", "__class_getitem__",
                         "__mro_entries__", "__prepare__", "__instancecheck__", "__subclasscheck__"})
CLASS_CHECKS = frozenset({"isinstance", "issubclass", "super"}) | SOURCE_TYPE_USES
TRUSTED_BUILTINS = CLASS_CHECKS | {"classmethod"}


def bypass_findings(source: bytes, guarded: Callable[[str], bool]) -> list[str]:
    """The routes past the runner's guard of the command names `guarded` admits (BYPASSES), one line each. A
    strategy class (native Strategy or ExecutionAlgorithm, a source class extending one, a name assigned one, a
    classmethod's `cls` in one) may serve as a base, a class check, a super() argument, a class pattern, an `is`
    operand, an annotation, text or the reader of a non-command attribute, nothing else. super() in a strategy class
    or a class it extends, or with arguments, may only read a non-command attribute at once. No class defines a hook
    that receives a class or takes class keywords, no strategy class or class it extends is decorated or has a base
    other than a traced class name, no strategy class is kept as a class attribute, the source rebinds none of the
    builtins this check trusts, and `classmethod` appears only as a decorator."""
    tree = ast.parse(source, filename="<strategy>")
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    imported: dict[str, object] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imported.update(_imported(node, []))

    def resolved(node: ast.AST) -> object:
        if isinstance(node, ast.Name):
            return imported.get(node.id)
        if isinstance(node, ast.Attribute) and isinstance(value := resolved(node.value), ModuleType):
            return getattr(value, node.attr, None)
        return None

    def functions(node: ast.AST) -> list[ast.AST]:
        found: list[ast.AST] = []
        above = parents.get(node)
        while above is not None:
            if isinstance(above, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                found.append(above)
            above = parents.get(above)
        return found

    def named(node: ast.AST) -> str | None:
        return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None

    classes: set[str] = set()  # strategy classes and names assigned one
    receivers: set[tuple[int, str]] = set()  # (classmethod, its first parameter)

    def strategy_class(node: ast.AST) -> bool:
        if isinstance(node, ast.Name) and any((id(f), node.id) in receivers for f in functions(node)):
            return True
        if named(node) in classes:
            return True
        value = resolved(node)
        return inspect.isclass(value) and any(hasattr(value, name) for name in ORDER_COMMANDS)

    definitions = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
    aliases: dict[str, set[str]] = {node.name: {node.name} for node in definitions}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, (ast.Name, ast.Attribute)):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    aliases.setdefault(target.id, set()).add(named(node.value) or "")
    # Names bound other than by a class statement or a plain `name = name` assignment: a base spelled so is untraced.
    untraced = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load)
                and not (isinstance(parent := parents.get(node), ast.Assign) and node in parent.targets
                         and isinstance(parent.value, (ast.Name, ast.Attribute)))}
    untraced |= {node.arg for node in ast.walk(tree) if isinstance(node, ast.arg)}
    untraced |= {node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    untraced |= {name for name, value in imported.items() if not inspect.isclass(value)}
    related: set[str] = set()
    size = -1
    while size != len(classes) + len(related) + len(receivers):  # until nothing more is found
        size = len(classes) + len(related) + len(receivers)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and any(strategy_class(base) for base in node.bases):
                classes.add(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and node.value is not None \
                    and strategy_class(node.value):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                classes.update(target.id for target in targets if isinstance(target, ast.Name))
        related |= {node.name for node in definitions if node.name in classes}
        for node in definitions:  # the source classes a strategy class extends: their super() reaches Strategy too
            if node.name in related:
                for base in node.bases:
                    related |= aliases.get(named(base) or "", set())
        for node in definitions:
            if node.name in related:
                for method in node.body:
                    if (isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
                            and any(isinstance(d, ast.Name) and d.id == "classmethod" for d in method.decorator_list)
                            and (first := (method.args.posonlyargs + method.args.args)[:1])):
                        receivers.add((id(method), first[0].arg))
    annotations = {id(part) for node in ast.walk(tree) for annotation in (
        [node.annotation] if isinstance(node, (ast.arg, ast.AnnAssign)) else
        [node.returns] if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else [])
        if annotation is not None for part in ast.walk(annotation)}

    def enclosing_class(node: ast.AST) -> ast.ClassDef | None:
        above = parents.get(node)
        while above is not None and not isinstance(above, ast.ClassDef):
            above = parents.get(above)
        return above

    def allowed(node: ast.AST) -> bool:
        parent = parents.get(node)
        if (isinstance(parent, ast.Attribute) and parent.value is node and not guarded(parent.attr)
                or isinstance(parent, ast.ClassDef) and node in parent.bases
                or isinstance(parent, ast.MatchClass) and parent.cls is node
                or isinstance(parent, ast.Compare) and all(isinstance(op, (ast.Is, ast.IsNot)) for op in parent.ops)
                or isinstance(parent, ast.FormattedValue)):
            return True
        if isinstance(parent, (ast.Assign, ast.AnnAssign)) and parent.value is node:
            targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
            # each name is then a strategy class; in a class body it would be another object's attribute
            return (all(isinstance(target, ast.Name) for target in targets)
                    and not isinstance(parents.get(parent), ast.ClassDef))
        while isinstance(parent, ast.Tuple) or isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.BitOr):
            node, parent = parent, parents.get(parent)
        return (isinstance(parent, ast.Call) and node in parent.args and isinstance(parent.func, ast.Name)
                and parent.func.id in CLASS_CHECKS)

    found: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if id(node) in annotations:
            continue
        line, parent = getattr(node, "lineno", 0), parents.get(node)
        bound = (node.name if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else
                 node.id if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load) else
                 node.arg if isinstance(node, ast.arg) else
                 (node.asname or node.name) if isinstance(node, ast.alias) else None)
        if bound in TRUSTED_BUILTINS:
            found.add((line, f"rebinds {bound}"))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in CLASS_HOOKS:
            found.add((line, f"def {node.name}"))
        elif isinstance(node, ast.ClassDef) and (node.keywords or node.name in related and (
                node.decorator_list or not all(
                    inspect.isclass(resolved(base)) or named(base) in aliases and named(base) not in untraced
                    for base in node.bases))):
            found.add((line, f"class {node.name}: keywords, decorators or a base other than a traced class name"))
        elif isinstance(node, ast.Name) and node.id == "classmethod":
            if not (isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)) and node in parent.decorator_list):
                found.add((line, "classmethod other than as a decorator"))
        elif isinstance(node, ast.Name) and node.id == "super":
            call = parent if isinstance(parent, ast.Call) and parent.func is node else None
            above = parents.get(call) if call else None
            owner = enclosing_class(node)
            if call is not None and not call.args and owner is not None and owner.name not in related:
                continue
            if not (isinstance(above, ast.Attribute) and above.value is call and not guarded(above.attr)):
                found.add((line, ast.unparse(above if isinstance(above, ast.Attribute) else parent or node)))
        elif (isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load) and strategy_class(node)
              and not allowed(node)):
            found.add((line, ast.unparse(parent if isinstance(parent, ast.Attribute) else node)))
    return [f"line {line}: {text}" for line, text in sorted(found)]


def read_names(source: bytes) -> set[str]:
    """Every name and attribute the source reads, `x += 1` being a read."""
    nodes = list(ast.walk(ast.parse(source)))
    added = [node.target for node in nodes if isinstance(node, ast.AugAssign)]
    return {node.attr if isinstance(node, ast.Attribute) else node.id for node in nodes
            if isinstance(node, (ast.Attribute, ast.Name)) and (isinstance(node.ctx, ast.Load) or node in added)}


def set_on_self(source: bytes) -> set[str]:
    """Every attribute the source assigns on an instance: `self.x = 1`."""
    return {node.attr for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Attribute)
            and isinstance(node.ctx, ast.Store) and getattr(node.value, "id", None) == "self"}


def check(source: bytes) -> None:
    """engine.source_check.check: refuse a source that reaches the runner, a file or dynamic execution
    (SOURCE_REACH), names an order API outside the order rules (ORDER_RULE), or routes past the runner's guard
    of a command (BYPASSES); a source that does not parse or import is SOURCE_EXECUTION_FAILED."""
    try:
        reach = source_findings(source)
    except (SyntaxError, ValueError, ImportError) as exc:
        raise Refusal("SOURCE_EXECUTION_FAILED", f"{type(exc).__name__}: {exc}") from exc
    if reach:
        raise Refusal("SOURCE_REACH", "; ".join(reach))
    attributes = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Attribute)]
    named = sorted({node.attr for node in attributes if node.attr in FORBIDDEN_ORDER_APIS})
    if named:
        raise Refusal("ORDER_RULE", f"the source names {', '.join(named)}, outside the order rules (engine.order_rules)")
    for code, guarded, what in BYPASSES:
        past = bypass_findings(source, guarded)
        if past:
            raise Refusal(code, f"{'; '.join(past)}: super() or a strategy class reaches {what}; use them on the "
                                "instance")
