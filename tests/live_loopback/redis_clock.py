"""The runners' Redis child beside a faster clock (tests.live_loopback.clock). redis-server runs on the real clock:
engine.redis_child starts it with a clean environment, so none is preloaded into it. The runner therefore waits for it
as many times longer on its own clock as that runs faster, and a stream entry Redis would stamp gets the runner's time,
from which Nautilus reads the stream."""

from __future__ import annotations

import os
import subprocess
import time
from typing import Any
from unittest import mock

from tests.live_loopback import clock


def patches() -> list:
    """What the runner's process replaces; nothing without a loopback clock."""
    if clock.CLOCK not in os.environ:
        return []
    rate = clock.rate()
    from engine import paper_redis, redis_child
    connection, command, start = redis_child.connection, redis_child.command, redis_child.start

    def longer(port: int) -> redis_child.Connection:
        found = connection(port)
        for name in ("connection_timeout", "response_timeout"):
            found[name] = round(found[name] * rate)
        return found

    def stamped(port: int, *parts: str, timeout: float = rate, **rest: Any) -> bytes | int | list:
        if parts[0] == "XADD":
            parts = tuple(f"{time.time_ns() // 10**6}-*" if part == "*" else part for part in parts)
        return command(port, *parts, timeout=timeout, **rest)

    stop = paper_redis.SECONDS * rate  # Paper's own wait for its exit, already longer; Live's says 10

    def started(*args: Any) -> tuple[subprocess.Popen, int]:
        process, port = start(*args)
        wait = process.wait
        process.wait = lambda timeout=None: wait(None if timeout is None else max(timeout, stop))
        return process, port

    return [mock.patch.object(redis_child, "connection", longer), mock.patch.object(redis_child, "command", stamped),
            mock.patch.object(redis_child, "start", started),
            *(mock.patch.object(module, name, getattr(module, name) * rate) for module, name in (
                (redis_child, "READY_SECONDS"), (paper_redis, "SECONDS"), (paper_redis, "HEALTH_SECONDS"),
                (paper_redis, "STALL_SECONDS")))]
