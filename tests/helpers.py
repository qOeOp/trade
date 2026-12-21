"""Helpers shared by test modules."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any

from shared.errors import Refusal

def refused(call: Callable[..., Any], *args: Any,
            error: type[BaseException] | tuple[type[BaseException], ...] = Refusal, **kwargs: Any) -> Any:
    """The `error` (a Refusal by default, or one of a tuple) that `call(*args, **kwargs)` raises; its `.code` is the
    refusal code."""
    try:
        call(*args, **kwargs)
    except error as caught:
        return caught
    raise AssertionError(f"{getattr(call, '__name__', call)} raised no {error}")


def assert_refused(test: unittest.TestCase, code: str, call: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """The Refusal `call(*args, **kwargs)` raises, after `test` checks that its code is `code`."""
    caught = refused(call, *args, **kwargs)
    test.assertEqual(caught.code, code, caught.message)
    return caught


# $1 is the owner's process ID, $2 its scratch directory: once the owner is gone and no process names a path under
# the directory (its Dolt servers end with their owner, ledger.server.OWNER), the directory goes; while one still
# runs after 120 s, it stays, so that server can still be found and stopped.
SCRATCH_REAP = """(while kill -0 "$1"; do sleep 1; done
 for _ in $(seq 120); do
   pgrep -f -- "$2/" >/dev/null || { rm -rf "$2"; exit; }
   sleep 1
 done) </dev/null >/dev/null 2>&1 &
"""
_scratch: list[Path] = []


def scratch() -> Path:
    """This test process's directory under /tmp (short: a service's socket path must fit) for the roots of the Dolt
    services it starts. A killed test process never reaches the cleanup that removes a root; a watchdog started with
    the directory removes it once the process and its servers are gone (#4804)."""
    if not _scratch:
        _scratch.append(Path(tempfile.mkdtemp(prefix="tt-", dir="/tmp")))
        subprocess.run(["/bin/sh", "-c", SCRATCH_REAP, "sh", str(os.getpid()), str(_scratch[0])],
                       start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=30)
    return _scratch[0]


def tempdir(cleanup: Callable[..., Any], prefix: str | None = None, dir: str | None = None) -> Path:
    """A new temporary directory that `cleanup` (a test's addCleanup or a class's addClassCleanup) removes."""
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=dir))
    cleanup(shutil.rmtree, path, True)
    return path


def bind_mounted(cleanup: Callable[..., Any], *folders: Path, volumes: tuple[Path, ...] = ()) -> Any:
    """A patch of shared.locks' mount table with `folders` as Docker Desktop bind mounts (fakeowner) and then
    `volumes` as ext4 mounts over an ext4 root, mount points escaped as the kernel writes them; enter it with `with`."""
    from unittest.mock import patch
    from shared import locks
    table = Path(tempdir(cleanup)) / "mountinfo"
    lines = ["21 1 254:1 / / rw,relatime - ext4 /dev/vda1 rw"]
    for n, (folder, kind) in enumerate([(folder, "fakeowner") for folder in folders] + [(v, "ext4") for v in volumes]):
        point = str(Path(folder).resolve()).replace(" ", "\\040")
        lines.append(f"{30 + n} 21 0:{50 + n} / {point} rw - {kind} x rw")
    table.write_text("\n".join(lines) + "\n")
    return patch.object(locks, "MOUNTINFO", table)
