"""The runners' Redis child beside a faster clock (tests.live_loopback.clock). redis-server runs on the real clock:
engine.redis_child starts it with a clean environment, so none is preloaded into it. The runner therefore waits for it
as many times longer on its own clock as that runs faster, and a stream entry Redis would stamp gets the runner's time,
from which Nautilus reads the stream. With or without such a clock, a child whose port is taken starts on another (elsewhere)."""

from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Callable
from typing import Any
from unittest import mock

from engine import redis_child
from tests.live_loopback import clock


STARTS = 5
Start = Callable[..., tuple[subprocess.Popen, int]]


def elsewhere(start: Start) -> Start:
    """`start` (engine.redis_child's), again when the child exits at once, which a port taken since it was chosen makes it do:
    scenes and their venues hold hundreds of connections on 127.0.0.1, each with a local port of the same range (#7209). A run's
    container has none: it connects from its own address, whose ports leave 127.0.0.1's free."""
    def started(*args: Any) -> tuple[subprocess.Popen, int]:
        for _ in range(STARTS - 1):
            process, port = start(*args)
            if redis_child.ready(process, port) or process.poll() is None:
                return process, port
        return start(*args)
    return started


def patches() -> list:
    """What the runner's process replaces."""
    if clock.CLOCK not in os.environ:
        return [mock.patch.object(redis_child, "start", elsewhere(redis_child.start))]
    rate = clock.rate()
    from engine import paper_redis
    connection, command, start = redis_child.connection, redis_child.command, elsewhere(redis_child.start)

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
