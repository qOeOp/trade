"""Run each test module in its own process, and each Live loopback test in one of its own, several at once.

The Live loopback tests spend nearly all their time waiting on the real clock, so they have places of their own beside
the modules, which take one fewer than the runner has CPUs. Modules are the ones `unittest discover -s tests -t . -p 'test_*.py'`
finds; the output of each is printed whole when it ends, and any failure fails the run.
`--shard K/N` runs only the K-th of N disjoint parts (CI runs the parts as parallel jobs); without it, everything.
`--strict-skips` (CI) also fails whatever skipped a test, except the modules SKIPPED_ELSEWHERE names.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import re
from pathlib import Path
import subprocess
import sys
import time

# The slowest modules start first, slowest first (as measured on main's quality run), so none of them begins late and
# finishes last, and dealing them back and forth spreads them across the parts. The "Slowest" table at the end of a run
# shows when this list needs changing.
FIRST = (
    "tests.replay.test_history",
    "tests.market.test_store",
    "tests.report.test_calibration",
    "tests.cli.test_commands",
)
# Modules that may skip tests under --strict-skips, each because the workflow named runs what it skips; any other
# skip there fails the run, so a missing tool or image on the runner cannot pass as green (#4944).
# A pull request selects that workflow when it changes a repository module one of these imports (ci-paths.py), or a
# Live loopback module whose tests need Redis does: runtime-image runs those tests (harness.needs_redis), not this script.
SKIPPED_ELSEWHERE = {
    "tests.deploy.test_release_proxy": "release-plane.yml (Caddy and OAuth2 Proxy)",
    "tests.deploy.test_remote_auth": "release-plane.yml (Caddy and OAuth2 Proxy)",
    "tests.engine.test_paper_cache_faults": "runtime-image.yml (the execution image's Redis)",
}


# The Live loopback modules run on a clock this many times the real one (tests/live_loopback/clock.py); unset, on the
# real clock, which CI keeps: it alone shows races on this machine and real-time deadlines. Set it for a quick local run. At 30, twelve contracts beside other tests
# overran the runner's own real-time deadlines; 10 held.
RATE = os.environ.get("LOOPBACK_RATE", "")
# Always at 10: its races come from the fake venue's seeded delays, on the test's clock, and three seeds take 40 minutes.
DELAYED = "tests.live_loopback.test_delays"


LOOPBACK_AT_ONCE = 20  # at least, on a runner with 4 CPUs


def loopback(module: str) -> bool:
    return module.startswith("tests.live_loopback.")


def modules(root: Path) -> list[str]:
    """Discovery's modules: every test_*.py under tests/, refused outside a package, where discovery would miss it."""
    files = sorted(root.rglob("test_*.py"))
    if missed := [str(path) for path in files if any(
            not (root / directory / "__init__.py").exists() for directory in path.relative_to(root).parents)]:
        raise SystemExit("a directory above these lacks __init__.py, so no run would find them: " + ", ".join(missed))
    return [".".join(path.relative_to(root.parent).with_suffix("").parts) for path in files]


def loopback_tests() -> list[str]:
    """The Live loopback tests, but those runtime-image runs because they need its Redis."""
    sys.path.insert(0, str(Path.cwd()))
    from tests.live_loopback.harness import test_ids

    return test_ids(redis=False)


def run(module: str) -> tuple[str, int, float, str]:
    start = time.monotonic()
    rate = RATE or ("10" if module.startswith(f"{DELAYED}.") else "")
    faster = ["-m", "tests.live_loopback.clock", "--rate", rate, "--", "python"] if rate and loopback(module) else []
    done = subprocess.run([sys.executable, *faster, "-m", "unittest", module], capture_output=True, text=True, check=False)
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
    """FIRST in its order, then the Live loopback tests, then the rest."""
    if name in FIRST:
        return 0, FIRST.index(name)
    return (1 if loopback(name) else 2), 0


def part(names: list[str], k: int, n: int) -> list[str]:
    """The K-th of N parts, dealt back and forth (1..N, N..1, ...) from the slowest-first order: dealing in turn
    would give part 1 the slower module of every round."""
    return [name for index, name in enumerate(names)
            if (index % n if index // n % 2 == 0 else n - 1 - index % n) == k - 1]


def main() -> None:
    k, n, strict = arguments(sys.argv[1:])
    names = [name for name in modules(Path("tests")) if not loopback(name)]
    if not names:
        raise SystemExit("no test modules found under tests/")
    names = sorted([*names, *loopback_tests()], key=order)
    names = part(names, k, n)
    if not names:
        raise SystemExit(f"part {k} of {n} holds no test")
    cpus = os.process_cpu_count() or 1
    waiting, working = max(LOOPBACK_AT_ONCE, cpus), max(1, cpus - 1)
    waits = sum(map(loopback, names))
    print(f"part {k} of {n}: {waits} Live loopback tests, {waiting} at a time, and {len(names) - waits} modules, {working} at a time",
          flush=True)
    results = []
    with ThreadPoolExecutor(waiting) as loopbacks, ThreadPoolExecutor(working) as others:
        for future in as_completed([(loopbacks if loopback(name) else others).submit(run, name) for name in names]):
            module, code, seconds, output = future.result()
            if code == 0 and strict and module not in SKIPPED_ELSEWHERE and (count := skipped(output)):
                output += f"{count} skipped test(s): no other workflow runs them, so a skip here fails (--strict-skips)\n"
                code = 1
            results.append((module, code, seconds))
            print(f"=== {module}: {'ok' if code == 0 else f'FAILED (exit {code})'} in {seconds:.1f} s", flush=True)
            print(output, end="" if output.endswith("\n") else "\n", flush=True)
    print("Slowest:")
    for module, _, seconds in sorted(results, key=lambda result: -result[2])[:15]:
        print(f"{seconds:8.1f} s  {module}")
    failed = sorted(module for module, code, _ in results if code != 0)
    if failed:
        raise SystemExit("failed: " + ", ".join(failed))


if __name__ == "__main__":
    main()
