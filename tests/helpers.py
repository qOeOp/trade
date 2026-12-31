"""Helpers shared by test modules."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import io
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
import unittest
from collections.abc import Callable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

from shared.errors import Refusal

ROOT = Path(__file__).resolve().parents[1]


def load_script(path: str) -> ModuleType:
    """The Python file at `path` of the repository, which no import reaches (its name or directory is no module's)."""
    spec = importlib.util.spec_from_file_location(Path(path).stem.replace("-", "_"), ROOT / path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def serving(cleanup: Callable[..., Any], server: Any) -> Any:
    """`server`, answering on a thread until `cleanup` (a test's addCleanup) stops it."""
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()  # shutdown() waits one poll
    cleanup(server.server_close)
    cleanup(server.shutdown)
    return server


def http_service(cleanup: Callable[..., Any], answer: Callable[[str, str, bytes, Any], tuple[int, Any]],
                 path: Path | None = None) -> Any:
    """A stand-in HTTP service, on the Unix socket `path` or else on a loopback port: each request gets the status and
    the body (bytes, or a value sent as JSON) that `answer(method, path, body, headers)` gives."""
    class Handler(BaseHTTPRequestHandler):
        def reply(self) -> None:
            asked = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            status, value = answer(self.command, self.path, asked, self.headers)
            body = value if isinstance(value, bytes) else json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_DELETE = reply

        def log_message(self, *args: Any) -> None:
            pass

    class Local(socketserver.ThreadingUnixStreamServer):
        request_queue_size = 64  # a test may ask everything at once; the default backlog of 5 refuses some

    return serving(cleanup, ThreadingHTTPServer(("127.0.0.1", 0), Handler) if path is None else Local(str(path), Handler))


class RepositoryCase(unittest.TestCase):
    """Tests over a throwaway Git repository, `self.repo`, without a commit."""

    def setUp(self) -> None:
        self.repo = tempdir(self.addCleanup).resolve()
        self.git("init", "-q", "-b", "main")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-c", "user.name=CI", "-c", "user.email=ci@example.com", *args], cwd=self.repo,
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files: Mapping[str, str | None], message: str = "change") -> str:
        """Write `files` (None removes one) and commit all of the tree; the commit."""
        for name, text in files.items():
            path = self.repo / name
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")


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


class Answer(io.BytesIO):
    """An HTTP 200 answer, with the IP's weight in Binance's minute when `used` is given."""

    def __init__(self, body, used=None):
        super().__init__(json.dumps(body).encode())
        self.headers = {} if used is None else {"X-MBX-USED-WEIGHT-1M": str(used)}
