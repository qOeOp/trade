"""Run each test module in its own process, several at once.

The Live loopback modules spend nearly all their time waiting on the real clock, about 1% of a CPU each, so they have
places of their own beside the others, which take one fewer than the runner has CPUs. Modules are the ones `unittest discover -s tests -t . -p 'test_*.py'`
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
    "tests.live_loopback.test_never_arrived",
    "tests.live_loopback.test_stop_late_fill",
    "tests.live_loopback.test_unneeded_close",
    "tests.live_loopback.test_unheard_stops",
    "tests.live_loopback.test_unread_entries",
    "tests.live_loopback.test_terms",
    "tests.live_loopback.test_stop_unknown_entry",
    "tests.live_loopback.test_refused_stop",
    "tests.live_loopback.test_lost_kline",
    "tests.live_loopback.test_paper_lost_kline",
    "tests.live_loopback.test_paused_contract",
    "tests.live_loopback.test_passed_stop",
    "tests.live_loopback.test_kept_stop",
    "tests.live_loopback.test_host_faults",
    "tests.live_loopback.test_contracts",
    "tests.live_loopback.test_filling_entries",
    "tests.live_loopback.test_waiting_entries",
    "tests.live_loopback.test_ended_contract",
    "tests.live_loopback.test_settlement_check",
    "tests.live_loopback.test_timer_order",
    "tests.live_loopback.test_unknown_submit",
    "tests.live_loopback.test_delisting",
    "tests.live_loopback.test_external",
    "tests.live_loopback.test_ban",
    "tests.live_loopback.test_settlement_faults",
    "tests.live_loopback.test_settlement_refused",
    "tests.live_loopback.test_gtd",
    "tests.live_loopback.test_streams",
    "tests.replay.test_history",
    "tests.live_loopback.test_settlement",
    "tests.live_loopback.test_unsent_cancel",
    "tests.live_loopback.test_delays",
    "tests.market.test_store",
    "tests.live_loopback.test_stop_beyond_leg",
    "tests.live_loopback.test_round_trip",
    "tests.live_loopback.test_own_margin",
    "tests.live_loopback.test_environment",
    "tests.report.test_calibration",
    "tests.cli.test_commands",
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
    "tests.live_loopback.test_fetched_kline": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_findings_restart": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_held": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_interrupted_entry": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_interrupted_unanswered": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_late_storage": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_never_arrived": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_paper_lost_kline": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_paper_settlement": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_paper_terms": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_settlement_down": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_terms": "runtime-image.yml (the execution image's Redis)",
    "tests.live_loopback.test_unsent_cancel": "runtime-image.yml (the execution image's Redis)",
}


# The Live loopback modules run on a clock this many times the real one (tests/live_loopback/clock.py); unset, on the
# real clock, which CI keeps: it alone shows races on this machine and real-time deadlines. Set it for a quick local run. At 30, twelve contracts beside other tests
# overran the runner's own real-time deadlines; 10 held.
RATE = os.environ.get("LOOPBACK_RATE", "")
# Always at 10: its races come from the fake venue's seeded delays, on the test's clock, and three seeds take 40 minutes.
DELAYED = "tests.live_loopback.test_delays"


LOOPBACK_AT_ONCE = 10  # at least; on a runner with 4 CPUs each part then takes about as long as its slowest module


def loopback(module: str) -> bool:
    return module.startswith("tests.live_loopback.")


def modules(root: Path) -> list[str]:
    """Discovery's modules: every test_*.py under tests/, refused outside a package, where discovery would miss it."""
    files = sorted(root.rglob("test_*.py"))
    if missed := [str(path) for path in files if any(
            not (root / directory / "__init__.py").exists() for directory in path.relative_to(root).parents)]:
        raise SystemExit("a directory above these lacks __init__.py, so no run would find them: " + ", ".join(missed))
    return [".".join(path.relative_to(root.parent).with_suffix("").parts) for path in files]


def run(module: str) -> tuple[str, int, float, str]:
    start = time.monotonic()
    rate = RATE or ("10" if module == DELAYED else "")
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
    """FIRST in its order, then the Live loopback modules it does not name, then the rest."""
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
    names = sorted(modules(Path("tests")), key=order)
    if not names:
        raise SystemExit("no test modules found under tests/")
    names = part(names, k, n)
    if not names:
        raise SystemExit(f"part {k} of {n} holds no test module")
    cpus = os.process_cpu_count() or 1
    waiting, working = max(LOOPBACK_AT_ONCE, cpus), max(1, cpus - 1)
    print(f"{len(names)} test modules (part {k} of {n}), {waiting} Live loopback and {working} others at a time", flush=True)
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
    print("Slowest modules:")
    for module, _, seconds in sorted(results, key=lambda result: -result[2])[:15]:
        print(f"{seconds:8.1f} s  {module}")
    failed = sorted(module for module, code, _ in results if code != 0)
    if failed:
        raise SystemExit("failed modules: " + ", ".join(failed))


if __name__ == "__main__":
    main()
