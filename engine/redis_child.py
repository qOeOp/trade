"""The runners' loopback Redis child: the runtime's pinned redis-server and one RESP command.

Paper (engine.paper_redis) and Live (engine.live_cache) each keep their own persistence options (Paper an RDB its
checkpoint saves, Live an AOF fsynced on every write), close policy and refusals; this module raises only
FileNotFoundError and OSError. The child listens only on loopback; no credential is accepted or supplied.
"""

from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from typing import IO, BinaryIO, TypedDict

from nautilus_trader.infrastructure import RedisCacheConfig

REDIS = Path("/opt/trade/redis")
READY_SECONDS = 10


class Connection(TypedDict):
    host: str
    port: int
    connection_timeout: int
    response_timeout: int
    number_of_retries: int
    max_delay: int


def connection(port: int) -> Connection:
    """The native cache's connection to the child. A dead cache must fail a read or write at once: rc7's defaults
    (20-second timeouts, 100 retries) leave its writer task retrying, `close()` waits for that task, and
    `node.dispose()` then does not return (measured 2026-11-15: `paper stop` took 92 s and ended in SIGKILL)."""
    return {"host": "127.0.0.1", "port": port, "connection_timeout": 1, "response_timeout": 1, "number_of_retries": 0,
            "max_delay": 1}


def config(port: int) -> RedisCacheConfig:
    """The native cache configuration of `connection`."""
    return RedisCacheConfig(**connection(port))


def _reply(stream: BinaryIO, items: int = 32) -> bytes | int | list | None:
    line = stream.readline(65537)
    if len(line) > 65536 or not line.endswith(b"\r\n"):
        raise OSError("incomplete native cache response")
    kind, value = line[:1], line[1:-2]
    if kind == b"+":
        return value
    if kind == b"-":
        # Redis error text is not needed to decide whether persistence is healthy.
        raise OSError("native cache rejected the command")
    if kind == b":":
        return int(value)
    if kind in (b"$", b"*") and value == b"-1":
        return None  # a key that does not exist
    if kind == b"$":
        size = int(value)
        if not 0 <= size <= 1 << 20:
            raise OSError("invalid native cache payload length")
        payload = stream.read(size + 2)
        if len(payload) != size + 2 or not payload.endswith(b"\r\n"):
            raise OSError("incomplete native cache payload")
        return payload[:-2]
    if kind == b"*":
        count = int(value)
        if not 0 <= count <= items:
            raise OSError("invalid native cache response count")
        return [_reply(stream, items) for _ in range(count)]
    raise OSError("unsupported native cache response")


def command(port: int, *parts: str, timeout: float = 1, items: int = 32) -> bytes | int | list | None:
    """One unauthenticated command to the local child; an error reply raises OSError. A reply holds at most `items`
    elements per array (a reader of Nautilus' lists and sets passes more) and None for a missing key."""
    payload = b"*" + str(len(parts)).encode() + b"\r\n"
    for part in parts:
        value = part.encode()
        payload += b"$" + str(len(value)).encode() + b"\r\n" + value + b"\r\n"
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as connection:
        connection.sendall(payload)
        with connection.makefile("rb") as stream:
            return _reply(stream, items)


def start(directory: Path, options: list[str], stdout: IO) -> tuple[subprocess.Popen, int]:
    """redis-server on a free loopback port, keeping its files in ``directory`` with the caller's persistence
    ``options``. FileNotFoundError when the runtime carries none; a host Redis is never used."""
    loaders = list(REDIS.glob("ld-musl-*.so.1"))
    if len(loaders) != 1 or not (REDIS / "redis-server").is_file():
        raise FileNotFoundError("the pinned runtime has no native Redis executable")
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        port = available.getsockname()[1]
    process = subprocess.Popen(
        # A fresh interpreter clears the runner's inherited blocked signal mask before exec.
        # preexec_fn would run Python after fork in a multithreaded process.
        [sys.executable, "-c", "import os,signal,sys; "
         "signal.pthread_sigmask(signal.SIG_SETMASK, []); os.execv(sys.argv[1], sys.argv[1:])",
         str(loaders[0]), "--library-path", str(REDIS / "lib"), str(REDIS / "redis-server"),
         "--bind", "127.0.0.1", "--port", str(port), "--dir", str(directory), *options],
        stdin=subprocess.DEVNULL, stdout=stdout, stderr=subprocess.STDOUT,
        env={"PATH": os.defpath, "LANG": "C"},
    )
    return process, port


def ready(process: subprocess.Popen, port: int) -> bool:
    """Whether the child answers PING within READY_SECONDS; False once it exited or the time ran out."""
    deadline = time.monotonic() + READY_SECONDS
    while process.poll() is None and time.monotonic() < deadline:
        try:
            if command(port, "PING") == b"PONG":
                return True
        except OSError:
            pass
        time.sleep(0.02)
    return False
