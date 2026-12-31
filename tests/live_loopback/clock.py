"""The loopback tests on a faster clock, from any start: a test's hours pass in minutes, in the unmodified runner and the
fake venue alike (docs/plans/simulated-venue-20261227.zh.md).

    python -m tests.live_loopback.clock --rate 30 [--start 2025-12-31T22:30] -- python -m unittest tests.live_loopback.test_ban

It compiles clock.c with the host's `cc` (or takes the library LOOPBACK_CLOCK_LIBRARY names) and starts the command with it preloaded. Every process that inherits the
environment shares the clock; one that does not would give wrong results without an error, so the harness has each
runner check its own (`check`). At a rate, a failure is a defect only once it fails at rate 1 too, or its cause is shown
not to depend on the rate; a pass says nothing about races or real-time deadlines.

The tests that need Redis run in the execution image, which has no compiler: build the library with a Linux one (any image
of the same architecture with glibc and `cc`, such as gcc:14) and mount it. $OUT is an absolute path. Live's runner is
the image's engine/, not the checkout's: for a branch that changes engine/, mount that at /opt/trade/engine too.

    docker run --rm -v "$PWD":/w:ro -v "$OUT":/out gcc:14 cc -shared -fPIC -O2 -U_FORTIFY_SOURCE -o /out/clock.so \\
        /w/tests/live_loopback/clock.c -ldl -lpthread
    docker run --rm --network none -v "$PWD":/w:ro -v "$OUT":/out:ro --tmpfs /tmp:rw,exec,size=2g -w /w \\
        -e PYTHONPATH=/opt/trade:/w -e PYTHONSAFEPATH=1 -e PYTHONDONTWRITEBYTECODE=1 -e LOOPBACK_CLOCK_LIBRARY=/out/clock.so \\
        ghcr.io/qoeop/trade-runtime:exec-main python -m tests.live_loopback.clock --rate 10 -- \\
        python -m unittest tests.live_loopback.test_paper_settlement
"""

from __future__ import annotations

import argparse
import ctypes
from datetime import UTC, datetime
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

SOURCE = Path(__file__).with_name("clock.c")
CLOCK = "LOOPBACK_CLOCK"
PRELOAD = "DYLD_INSERT_LIBRARIES" if sys.platform == "darwin" else "LD_PRELOAD"
KEEPER = """import ctypes, os, sys
path, rate, parent, priority = sys.argv[1:]
failed = ctypes.CDLL(None).loopback_clock_beat(path.encode(), ctypes.c_double(float(rate)), int(parent), int(priority))
if failed: sys.exit(os.strerror(failed))
os.unlink(path)"""


def utc(text: str) -> datetime:
    found = datetime.fromisoformat(text)
    return found if found.tzinfo else found.replace(tzinfo=UTC)


def library() -> Path:
    """LOOPBACK_CLOCK_LIBRARY, or clock.c compiled, kept in the temporary directory under its source's hash."""
    if given := os.environ.get("LOOPBACK_CLOCK_LIBRARY"):
        return Path(given)
    built = Path(tempfile.gettempdir()) / f"loopback-clock-{os.getuid()}-{hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:16]}.so"
    if not built.exists():
        with tempfile.TemporaryDirectory(dir=built.parent) as directory:
            made = Path(directory) / "clock.so"
            subprocess.run(["cc", "-shared", "-fPIC", "-O2", "-U_FORTIFY_SOURCE", "-Wall", "-Wextra", "-Werror", "-o", str(made), str(SOURCE),
                            *(["-ldl", "-lpthread"] if sys.platform == "linux" else [])], check=True)
            made.replace(built)
    return built


def environment(rate: float, start: datetime | None = None) -> dict[str, str]:
    """What a process needs in its environment to run at `rate` from `start` (now without it)."""
    if CLOCK in os.environ:
        raise RuntimeError("this process already runs on a loopback clock")
    mono = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW if sys.platform == "darwin" else time.CLOCK_MONOTONIC)
    wall = time.time_ns() if start is None else int(start.timestamp()) * 10**9
    return {CLOCK: f"{rate} {mono} {wall}", PRELOAD: str(library())}


def hold(given: dict[str, str], priority: int = 1) -> dict[str, str]:
    """`given` (environment) with a clock that stops while the machine does, kept by a process that ends with this one.

    `priority` 0 is for this module's own test: any program that wants the CPU then stops the clock."""
    if sys.platform != "linux":
        raise RuntimeError("--hold needs Linux: run it in the execution image")
    speed, mono, _ = given[CLOCK].split()
    with tempfile.NamedTemporaryFile(prefix="loopback-clock-", delete=False) as file:
        file.write(struct.pack("=7Q", 0, int(mono), 0, int(mono), 0, 0, 0))
    keeper = subprocess.Popen([sys.executable, "-c", KEEPER, file.name, speed, str(os.getpid()), str(priority)],
                              env={**{key: value for key, value in os.environ.items() if key != CLOCK}, PRELOAD: given[PRELOAD]})
    while not struct.unpack("=7Q", Path(file.name).read_bytes())[0]:
        if keeper.poll() is not None:
            Path(file.name).unlink(missing_ok=True)
            raise PermissionError("--hold needs a real-time priority for the clock's keeper: docker run --cap-add SYS_NICE")
        time.sleep(0.01)
    return {**given, CLOCK: f"{given[CLOCK]} {file.name}"}


def held() -> dict[str, float] | None:
    """How long a clock of `hold` stopped so far, in real seconds: `all` and the `longest` time; None on another clock."""
    if len(words := os.environ.get(CLOCK, "").split()) < 4:
        return None
    *_, lost, longest = struct.unpack("=7Q", Path(words[3]).read_bytes())
    return {"all": round(lost / 1e9, 3), "longest": round(longest / 1e9, 3)}


def rate() -> float:
    """How many of its seconds pass in a real one."""
    return float(os.environ[CLOCK].split()[0]) if CLOCK in os.environ else 1.0


def limit(timeout: float | None, hang: float) -> float:
    """How long a test waits, on its clock. `timeout` is part of what it asserts, so it keeps its length but for two real
    seconds of this machine's own delay; without one the wait only ends a hung test, after `hang` real seconds."""
    return hang * rate() if timeout is None else timeout + 2 * (rate() - 1)


def window(seconds: float) -> float:
    """How long to watch that nothing happens: `seconds` of the test's clock, and two real ones at any faster rate."""
    return max(seconds, 2 * rate()) if rate() > 1 else seconds


def check(expected: str) -> None:
    """Refuse to run on another clock than `expected`, the starting process's LOOPBACK_CLOCK ('' for the real one)."""
    found = os.environ.get(CLOCK, "")
    loaded = getattr(ctypes.CDLL(None), "loopback_clock_on", None)
    if found != expected or bool(loaded and loaded()) != bool(expected):
        raise RuntimeError(f"this process does not run on its test's clock: {found!r} for {expected!r}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rate", type=float, required=True)
    parser.add_argument("--start", type=utc, help="UTC unless it names an offset")
    parser.add_argument("--hold", action="store_true", help="stop the clock while the machine stops (Linux)")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    command[0] = sys.executable if command[0] == "python" else command[0]
    given = environment(args.rate, args.start)
    os.execvpe(command[0], command, {**os.environ, **(hold(given) if args.hold else given)})


if __name__ == "__main__":
    main()
