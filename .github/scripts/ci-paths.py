"""Select CI work from the complete PR merge diff, without GitHub's path-list limit.

The patterns are the calling workflow's own `on.push.paths` (CI_WORKFLOW, `github.workflow_ref`), so a component
runs on a pull request whenever its push run on main would: release-ready.cjs reads "no push run" as "nothing to
release". A workflow whose push is not filtered names its patterns instead (CI_PATHS), and they select
on a push too, from the commit the branch was at before it; a push without one its commit descends from runs everything.

A pull request also selects the workflow when it changes a repository module that a test module imports (directly or
through other repository modules) which quality skips because this workflow runs it (run-tests.py SKIPPED_ELSEWHERE,
and for runtime-image the Live loopback modules that use tests.live_loopback.harness.needs_redis): those imports are host code the test reads, not image inputs, so the push paths leave them out (#5296).
"""

import ast
import os
from pathlib import Path
import re
import subprocess


def pathspec(path: str) -> str:
    """A pattern selects its files; with a leading `!` it leaves them out of the other patterns."""
    return f":(top,glob,exclude){path[1:]}" if path.startswith("!") else f":(top,glob){path}"


def push_paths(source: str) -> list[str]:
    """The `on.push.paths` list of a workflow, in the block layout every workflow here uses: two spaces per level,
    one `- pattern` per line, quoted when it starts with `!`. Blank and comment lines and ` # comments` are skipped."""
    keys: list[str] = []  # the block keys enclosing the current line, one per level
    found = []
    for line in source.splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        level = (len(line) - len(line.lstrip())) // 2
        if keys == ["on", "push", "paths"] and level == 3 and text.startswith("- "):
            item = text[2:].strip()
            if item[:1] in ("'", '"'):
                found.append(item[1:item.index(item[0], 1)])
            else:
                found.append(re.split(r"\s#", item, maxsplit=1)[0].rstrip())
            continue
        if found:
            break
        keys = keys[:level] + ([text[:-1]] if text.endswith(":") else [])
    if not found:
        raise ValueError("the workflow has no on.push.paths list")
    return found


def workflow(reference: str) -> str:
    """The repository path of the running workflow from `github.workflow_ref` (owner/repo/path@ref)."""
    path = reference.rpartition("@")[0].split("/", 2)[2]
    if not path.startswith(".github/workflows/"):
        raise ValueError("the running workflow is not a repository workflow")
    return path


def skipped_elsewhere(source: str) -> dict[str, str]:
    """run-tests.py's SKIPPED_ELSEWHERE literal, read without running the script."""
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and [getattr(target, "id", None) for target in node.targets] == ["SKIPPED_ELSEWHERE"]:
            return ast.literal_eval(node.value)
    raise ValueError("run-tests.py has no SKIPPED_ELSEWHERE")


def module_file(root: Path, name: str) -> Path | None:
    path = root.joinpath(*name.split("."))
    return next((file for file in (path.with_suffix(".py"), path / "__init__.py") if file.is_file()), None)


def imported_files(root: Path, module: str) -> set[str]:
    """The repository files `module` loads: its own, its packages' __init__.py, and those of every repository module it
    imports anywhere in its source, transitively. Names that resolve to no repository file (the standard library and
    installed packages) are left out; a module that is not in the repository is an error."""
    if module_file(root, module) is None:
        raise ValueError(f"{module} is not a repository module")
    found: dict[Path, str] = {}
    pending = [module]
    while pending:
        name = pending.pop()
        file = module_file(root, name)
        if file is None or file in found:
            continue
        found[file] = name
        parts = name.split(".")
        pending += [".".join(parts[:end]) for end in range(1, len(parts))]
        package = parts if file.name == "__init__.py" else parts[:-1]
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"), str(file))):
            if isinstance(node, ast.Import):
                pending += [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    base = ".".join([*package[:len(package) - node.level + 1], *([base] if base else [])])
                pending += [base, *(f"{base}.{alias.name}" for alias in node.names)]
    return {file.relative_to(root).as_posix() for file in found}


def needs_redis(source: str) -> bool:
    """Whether a Live loopback module marks a test that runtime-image runs (tests/live_loopback/harness.py)."""
    return any(isinstance(node, ast.alias) and node.name == "needs_redis" for node in ast.walk(ast.parse(source)))


def test_imports(root: Path, workflow_path: str) -> list[str]:
    """The files that the test modules quality leaves to `workflow_path` import, as literal pathspecs."""
    named = Path(workflow_path).name
    skipped = skipped_elsewhere((root / ".github/scripts/run-tests.py").read_text(encoding="utf-8"))
    modules = [module for module, where in skipped.items() if where.split()[0] == named]
    if named == "runtime-image.yml":
        modules += [f"tests.live_loopback.{file.stem}" for file in (root / "tests/live_loopback").glob("test*.py")
                    if needs_redis(file.read_text(encoding="utf-8"))]
    files = set()
    for module in modules:
        files |= imported_files(root, module)
    return sorted(files)


def descends(base: str) -> bool:
    """Whether HEAD descends from `base`; no for a new branch's all-zero base."""
    return subprocess.run(["git", "merge-base", "--is-ancestor", base, "HEAD"], check=False, capture_output=True).returncode == 0


def main() -> None:
    changed = True
    event, base, named = os.environ["CI_EVENT_NAME"], os.environ["CI_BASE_SHA"], os.environ.get("CI_PATHS", "")
    if event == "pull_request" or event == "push" and named and descends(base):
        if named:
            paths = named.splitlines()
        else:
            workflow_path = workflow(os.environ["CI_WORKFLOW"])
            with open(workflow_path, encoding="utf-8") as source:
                paths = push_paths(source.read())
        if not base or not paths or any(not path for path in paths):
            raise ValueError("A PR base and nonempty path patterns are required")
        imports = [] if named else [f":(top,literal){file}" for file in test_imports(Path.cwd(), workflow_path)]
        result = subprocess.run(
            ["git", "diff", "--quiet", base, "HEAD", "--", *map(pathspec, paths), *imports], check=False
        )
        if result.returncode not in (0, 1):
            raise RuntimeError("Cannot determine the PR's changed paths")
        changed = result.returncode == 1
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"changed={str(changed).lower()}\n")


if __name__ == "__main__":
    main()
