"""Run each test module in its own process, as many at once as the runner has CPUs.

The tests mostly wait on the throwaway Dolt services and subprocesses they start, so one process
leaves the runner idle. Modules are the ones `unittest discover -s tests -t . -p 'test_*.py'`
finds; each module's output is printed whole when it ends, and any failed module fails the run.
`--shard K/N` runs only the K-th of N disjoint parts (CI runs the parts as parallel jobs); without it, all modules.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import re
from pathlib import Path
import subprocess
import sys
import time

# Modules that each take most of the step on their own start first, slowest first, so none of them begins late
# and finishes last; the "Slowest modules" table at the end of a run shows when this list needs changing.
FIRST = (
    "tests.live_loopback.test_host_faults",
    "tests.live_loopback.test_unknown_submit",
    "tests.live_loopback.test_ban",
    "tests.live_loopback.test_external",
    "tests.live_loopback.test_streams",
    "tests.live_loopback.test_unsent_cancel",
    "tests.live_loopback.test_contracts",
    "tests.live_loopback.test_gtd",
    "tests.live_loopback.test_environment",
    "tests.live_loopback.test_round_trip",
    "tests.market.test_store",
    "tests.live_loopback.test_terms",
    "tests.cli.test_commands",
)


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


def shard(argv: list[str]) -> tuple[int, int]:
    """(K, N) from `--shard K/N`, or (1, 1) for every module."""
    if not argv:
        return 1, 1
    if len(argv) != 2 or argv[0] != "--shard" or not re.fullmatch(r"[1-9][0-9]*/[1-9][0-9]*", argv[1]):
        raise SystemExit("usage: run-tests.py [--shard K/N]")
    k, n = map(int, argv[1].split("/"))
    if k > n:
        raise SystemExit(f"shard {k} of {n} does not exist")
    return k, n


def main() -> None:
    k, n = shard(sys.argv[1:])
    names = sorted(modules(Path("tests")), key=lambda name: FIRST.index(name) if name in FIRST else len(FIRST))
    if not names:
        raise SystemExit("no test modules found under tests/")
    # Dealt in turn from the slowest-first order, so FIRST's long modules alternate between the parts.
    names = names[k - 1::n]
    if not names:
        raise SystemExit(f"part {k} of {n} holds no test module")
    workers = os.process_cpu_count() or 1
    print(f"{len(names)} test modules (part {k} of {n}), {workers} at a time", flush=True)
    results = []
    with ThreadPoolExecutor(workers) as pool:
        for future in as_completed([pool.submit(run, name) for name in names]):
            module, code, seconds, output = future.result()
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
