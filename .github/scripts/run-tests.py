"""Run each test module in its own process, as many at once as the runner has CPUs.

The tests mostly wait on the throwaway Dolt services and subprocesses they start, so one process
leaves the runner idle. Modules are the ones `unittest discover -s tests -t . -p 'test_*.py'`
finds; each module's output is printed whole when it ends, and any failed module fails the run.
`--shard K/N` runs only the K-th of N disjoint parts (CI runs the parts as parallel jobs); without it, all modules.
`--strict-skips` (CI) also fails any module that skipped a test, except those SKIPPED_ELSEWHERE names.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import re
from pathlib import Path
import subprocess
import sys
import time

# Modules that each take most of the step on their own start first, slowest first (as measured on main's quality run),
# so none of them begins late and finishes last, and dealing them back and forth spreads them across the parts; a Live
# loopback module not named here still starts before every other module. The "Slowest modules" table at the end of a
# run shows when this list needs changing.
FIRST = (
    "tests.live_loopback.test_host_faults",
    "tests.live_loopback.test_contracts",
    "tests.live_loopback.test_unknown_submit",
    "tests.live_loopback.test_external",
    "tests.live_loopback.test_ban",
    "tests.live_loopback.test_gtd",
    "tests.live_loopback.test_passed_stop",
    "tests.live_loopback.test_streams",
    "tests.live_loopback.test_delisting",
    "tests.live_loopback.test_unsent_cancel",
    "tests.live_loopback.test_round_trip",
    "tests.live_loopback.test_own_margin",
    "tests.live_loopback.test_environment",
    "tests.replay.test_history",
    "tests.live_loopback.test_terms",
    "tests.report.test_calibration",
    "tests.cli.test_commands",
    "tests.market.test_store",
)
# Modules that may skip tests under --strict-skips, each because the workflow named runs what it skips; any other
# skip there fails the run, so a missing tool or image on the runner cannot pass as green (#4944).
# A pull request selects that workflow when it changes a repository module one of these imports (ci-paths.py).
SKIPPED_ELSEWHERE = {
    "tests.deploy.test_release_proxy": "release-plane.yml (Caddy and OAuth2 Proxy)",
    "tests.deploy.test_remote_auth": "release-plane.yml (Caddy and OAuth2 Proxy)",
    "tests.engine.test_paper_cache_faults": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_begun_stop": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_contracts": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_held": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_paper_settlement": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_settlement_down": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_unsent_cancel": "runtime-image.yml (the execution image's Redis)",
}


def modules(root: Path) -> list[str]:
    """Discovery's modules: test_*.py files in packages reachable from tests/ through __init__.py."""
    found = []
    for directory, subdirectories, files in os.walk(root):
        if not (Path(directory) / "__init__.py").exists():
            subdirectories.clear()
            continue
        subdirectories.sort()
        relative = Path(directory).relative_to(root.parent)
        found += [".".join((*relative.parts, name[:-3])) for name in sorted(files)
                  if name.startswith("test_") and name.endswith(".py")]
    return found


def run(module: str) -> tuple[str, int, float, str]:
    start = time.monotonic()
    done = subprocess.run([sys.executable, "-m", "unittest", module], capture_output=True, text=True, check=False)
    return module, done.returncode, time.monotonic() - start, done.stdout + done.stderr


def arguments(argv: list[str]) -> tuple[int, int, bool]:
    """(K, N, strict) from `[--shard K/N] [--strict-skips]`: (1, 1) for every module."""
    strict = "--strict-skips" in argv
    rest = [argument for argument in argv if argument != "--strict-skips"]
    if not rest:
        return 1, 1, strict
    if len(rest) != 2 or rest[0] != "--shard" or not re.fullmatch(r"[1-9][0-9]*/[1-9][0-9]*", rest[1]):
        raise SystemExit("usage: run-tests.py [--shard K/N] [--strict-skips]")
    k, n = map(int, rest[1].split("/"))
    if k > n:
        raise SystemExit(f"shard {k} of {n} does not exist")
    return k, n, strict


def skipped(output: str) -> int:
    """How many tests unittest's closing line says it skipped."""
    found = re.search(r"^(?:OK|FAILED) \((?:.*, )?skipped=([0-9]+)", output, re.MULTILINE)
    return int(found[1]) if found else 0


def order(name: str) -> tuple[int, int]:
    """FIRST in its order, then the Live loopback modules it does not name, then the rest."""
    if name in FIRST:
        return 0, FIRST.index(name)
    return (1 if name.startswith("tests.live_loopback.") else 2), 0


def part(names: list[str], k: int, n: int) -> list[str]:
    """The K-th of N parts, dealt back and forth (1..N, N..1, ...) from the slowest-first order: dealing in turn
    would give part 1 the slower module of every round."""
    return [name for index, name in enumerate(names)
            if (index % n if index // n % 2 == 0 else n - 1 - index % n) == k - 1]


def main() -> None:
    k, n, strict = arguments(sys.argv[1:])
    names = sorted(modules(Path("tests")), key=order)
    if not names:
        raise SystemExit("no test modules found under tests/")
    names = part(names, k, n)
    if not names:
        raise SystemExit(f"part {k} of {n} holds no test module")
    workers = os.process_cpu_count() or 1
    print(f"{len(names)} test modules (part {k} of {n}), {workers} at a time", flush=True)
    results = []
    with ThreadPoolExecutor(workers) as pool:
        for future in as_completed([pool.submit(run, name) for name in names]):
            module, code, seconds, output = future.result()
            if code == 0 and strict and module not in SKIPPED_ELSEWHERE and (count := skipped(output)):
                output += f"{count} skipped test(s): no other workflow runs them, so a skip here fails (--strict-skips)\n"
                code = 1
            results.append((module, code, seconds))
            print(f"=== {module}: {'ok' if code == 0 else f'FAILED (exit {code})'} in {seconds:.1f} s", flush=True)
            print(output, end="" if output.endswith("\n") else "\n", flush=True)
    print("Slowest modules:")
    for module, _, seconds in sorted(results, key=lambda result: -result[2])[:15]:
        print(f"{seconds:8.1f} s  {module}")
    failed = sorted(module for module, code, _ in results if code != 0)
    if failed:
        raise SystemExit("failed modules: " + ", ".join(failed))


if __name__ == "__main__":
    main()
