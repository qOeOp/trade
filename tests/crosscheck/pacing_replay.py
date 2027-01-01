"""Fake-clock replay of the requests `crosscheck.preliminary.overlay` makes, through the pacing code as it is.

    python harness.py CODE_DIR [--contracts 513] [--out FILE]

CODE_DIR is a checkout (main, or the branch with the change). Nothing is sent: `market.sources._connection` is stood in
for, so `_rest`, `_get`, `_hourly_reads_left` and the refusal on a 429 run as written. The clock is the harness's: a
sleep advances it once every thread of the process sleeps, so the waits of two threads pass together as they would.
Every request is logged at the moment it goes out; the report is, per Binance limit, the most in any rolling window.

The sequences: 513 contracts whose last stored rows lie 23.17 h and 47.17 h before the window's end (as the pacing table
of #6907), the source having received metrics and both index klines; each contract's last stored row is set by hand
(as tests/crosscheck/test_preliminary.py Limits does), on an empty market.

Situations: alone; 2 and 3 processes at once (each with its own state, as separate processes have; logs merged);
a 429 (the comparison ends; a new one begins at once); a kill and a restart at once.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, UTC
import heapq
import itertools
import json
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import urllib.parse
import zlib

HOUR, MINUTE, DAY = 3_600_000, 60_000, 86_400_000


class Killed(BaseException):
    pass


class Sim:
    """The process's clock. `running` counts threads not asleep; when none runs, time moves to the next waking."""

    def __init__(self, at: float):
        self.now, self.cond, self.running, self.sleepers, self.order = at, threading.Condition(), 1, [], itertools.count()
        self.slept: dict[str, float] = defaultdict(float)
        self.names = threading.local()

    def monotonic(self):
        return self.now

    def time(self):
        return self.now

    def time_ns(self):
        return int(self.now * 1e9)

    def sleep(self, seconds, why=None):
        with self.cond:
            self.slept[why or getattr(self.names, "asking", "hourly")] += max(seconds, 0)
            me = [self.now + max(seconds, 0), next(self.order), False]
            heapq.heappush(self.sleepers, me)
            self.running -= 1
            self._advance()
            while not me[2]:
                if not self.cond.wait(timeout=120):
                    raise AssertionError("the fake clock is stuck")

    def _advance(self):
        if self.running == 0 and self.sleepers:
            self.now = max(self.now, self.sleepers[0][0])
            while self.sleepers and self.sleepers[0][0] <= self.now:
                heapq.heappop(self.sleepers)[2] = True
                self.running += 1
            self.cond.notify_all()

    def block(self):
        with self.cond:
            self.running -= 1
            self._advance()

    def unblock(self):
        with self.cond:
            self.running += 1


def threads_of(sim: Sim):
    class Thread(threading.Thread):
        def start(self):
            sim.unblock()
            super().start()

        def run(self):
            try:
                super().run()
            finally:
                sim.block()

        def join(self, timeout=None):
            sim.block()
            super().join()
            sim.unblock()
    return SimpleNamespace(Thread=Thread)


def value(symbol: str, at: int, salt: int = 0) -> int:
    return zlib.crc32(f"{symbol}{at}{salt}".encode())


def body(target: str, symbols_all: list[str], step_of) -> bytes:
    parts = urllib.parse.urlsplit(target)
    query = dict(urllib.parse.parse_qsl(parts.query))
    name = parts.path.rsplit("/", 1)[-1]
    low, high, limit = int(query["startTime"]), int(query["endTime"]), int(query["limit"])
    symbol = query.get("symbol") or query.get("pair")
    if name in ("klines", "markPriceKlines"):
        step = step_of[query["interval"]]
        return json.dumps([[at, "1", "2", "1", "1", "0" if name == "markPriceKlines" else "5", at + step - 1, "7", 3, "1", "1.25"]
                           for at in list(range(-(-low // step) * step, high + 1, step))[:limit]]).encode()
    if name == "fundingRate":
        slot = 8 * 60 * MINUTE
        rows = [{"symbol": own, "fundingTime": at, "fundingRate": f"0.000{value(own, at) % 900 + 100}"}
                for at in range(-(-low // slot) * slot, high + 1, slot) for own in ([symbol] if symbol else symbols_all)]
        return json.dumps(rows[:limit]).encode()
    step = 5 * MINUTE
    if parts.path.startswith("/futures/data/"):
        return json.dumps([{"symbol": symbol, "timestamp": at, "sumOpenInterest": "12.5", "longShortRatio": "1.5",
                            "longAccount": "0.6", "shortAccount": "0.4"}
                           for at in list(range(-(-low // step) * step, high + 1, step))[:limit]]).encode()
    assert name in ("premiumIndexKlines", "indexPriceKlines"), target
    return json.dumps([[at, "1", "1", "1", "0.001", "0", at + step - 1, "0", 60, "0", "0", "0"]
                       for at in list(range(-(-low // step) * step, high + 1, step))[:limit]]).encode()


def limit_of(path: str, query: dict, kline_weight) -> tuple[str, int]:
    if path == "/fapi/v1/fundingRate":
        return "fundingRate", 1
    if path.startswith("/futures/data/"):
        return "futures/data", 1
    return "weight", kline_weight(int(query["limit"]))


def run(begin: float, lack_h: float, contracts: int, end_ms: int, *, latency: float = 0.0, refuse_at: int | None = None,
        kill_at: float | None = None) -> dict:
    """One process's comparison from `begin` (seconds) of the window ending at `end_ms`:
    its request log [(sent at, limit, units, answered at)], the seconds it took, what it slept by limit."""
    from crosscheck import preliminary
    from engine.rest_pace import kline_weight
    from market import files, sources
    from shared.errors import Refusal
    assert Path(preliminary.__file__).resolve().is_relative_to(Path(sys.path[0]).resolve()), preliminary.__file__
    last = end_ms - int(lack_h * HOUR)
    symbols = [f"A{n:03d}USDT" for n in range(contracts)]
    sim, log, lock = Sim(begin), [], threading.Lock()
    state = {"refused_at": None}

    class Connection:
        def request(self, method, target, headers=None):
            if kill_at is not None and sim.now >= kill_at:
                raise Killed
            parts = urllib.parse.urlsplit(target)
            name, units = limit_of(parts.path, dict(urllib.parse.parse_qsl(parts.query)), kline_weight)
            with lock:
                self.entry = [sim.now, name, units, None]
                log.append(self.entry)
                self.refused = refuse_at is not None and len(log) == refuse_at
            self.target = target

        def getresponse(self):
            if latency:
                sim.sleep(latency, "answer")
            self.entry[3] = sim.now
            if self.refused:
                state["refused_at"] = sim.now
                return SimpleNamespace(status=429, headers={"Retry-After": "60"}, read=lambda *_: b"", will_close=False, length=None)
            data = body(self.target, symbols, sources.STEP_MS)
            return SimpleNamespace(status=200, headers={}, read=lambda *_: data, will_close=False, length=None)
    connections = threading.local()

    def connection(host):
        if not hasattr(connections, "own"):
            connections.own = Connection()
        return connections.own
    rest = sources._rest

    def paced(path, params, patient=True):
        sim.names.asking = limit_of(path, params, kline_weight)[0]
        try:
            return rest(path, params, patient)
        finally:
            sim.names.asking = "hourly"

    def latest(market, table, asked, low, high, by=None):
        if table == "bar":
            at = last // MINUTE * MINUTE - MINUTE
            return {(symbol, kind): at for symbol in asked for kind in ("LAST", "MARK")}
        if table in ("kline", "kline_flow"):
            return {}
        at = last // (8 * HOUR) * 8 * HOUR if table == "funding" else last // 300_000 * 300_000 - 300_000
        return dict.fromkeys(asked, at)
    ended = "ended"
    with tempfile.TemporaryDirectory() as temporary:
        from unittest import mock
        patches = [mock.patch.object(sources, "_connection", connection), mock.patch.object(sources, "_rest", paced),
                   mock.patch.object(sources, "time", sim), mock.patch.object(preliminary, "time", sim),
                   mock.patch.object(sources, "_NEXT_REST", {}), mock.patch.object(preliminary, "_latest", latest),
                   mock.patch.object(preliminary, "_whole", return_value=SimpleNamespace(temporary=Path(temporary) / "market" / "x")),
                   mock.patch.object(preliminary, "_pool", return_value=[]), mock.patch.object(files, "place")]
        if hasattr(preliminary, "threading"):
            patches.append(mock.patch.object(preliminary, "threading", threads_of(sim)))
        for patch in patches:
            patch.start()
        try:
            (Path(temporary) / "real").mkdir()
            preliminary.overlay({"root": str(Path(temporary) / "real")}, symbols, (end_ms - 48 * HOUR) * 10**6, end_ms * 10**6,
                                ["metrics", "premium_index", "index_price"], Path(temporary) / "market")
        except Refusal as exc:
            ended = f"refused {exc.code}"
            if refuse_at is None:
                raise
        except Killed:
            ended = "killed"
        finally:
            for patch in reversed(patches):
                patch.stop()
    if kill_at is not None:
        log = [entry for entry in log if entry[0] < kill_at]
    return {"log": log, "seconds": (kill_at if ended == "killed" else sim.now) - begin, "ended": ended,
            "slept": dict(sim.slept), "refused_at": state["refused_at"], "end": sim.now if ended != "killed" else kill_at}


def most(log: list, name: str, window: float) -> int:
    """The most units of limit `name` sent in any `window` seconds (t - window, t]."""
    held, used, top = [], 0, 0
    for at, _, units, _ in sorted(entry for entry in log if entry[1] == name):
        held.append((at, units))
        used += units
        while held[0][0] <= at - window:
            used -= held.pop(0)[1]
        top = max(top, used)
    return top


def hourly(log: list) -> int:
    """futures/data requests in the minutes an hourly run's reads count: from minute 34 (its first read at 39, less 5) to 55."""
    return sum(1 for at, name, _, _ in log if name == "futures/data" and 34 * 60 <= at % 3600 < 55 * 60)


def report(label: str, runs: list[dict]) -> dict:
    log = sorted(entry for found in runs for entry in found["log"])
    return {"situation": label, "requests": len(log), "by limit": {name: [sum(1 for e in log if e[1] == name), sum(e[2] for e in log if e[1] == name)] for name in ("weight", "futures/data", "fundingRate")}, "weight in 60 s": most(log, "weight", 60),
            "futures/data in 300 s": most(log, "futures/data", 300), "fundingRate in 300 s": most(log, "fundingRate", 300),
            "futures/data in an hourly run's minutes": hourly(log),
            "minutes": [round(found["seconds"] / 60, 1) for found in runs], "ended": [found["ended"] for found in runs],
            "slept min": [{name: round(seconds / 60, 1) for name, seconds in sorted(found["slept"].items())} for found in runs]}


def after_refusal(found: dict) -> dict:
    at = found["refused_at"]
    return {"sent after the refusal arrived": sum(1 for entry in found["log"] if entry[0] > at),
            "on the wire when it arrived": sum(1 for entry in found["log"] if entry[0] <= at and (entry[3] is None or entry[3] > at))}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("code")
    parser.add_argument("--contracts", type=int, default=513)
    parser.add_argument("--out", default="")
    parser.add_argument("--only", default="")
    parser.add_argument("--lacks", default="23.17,47.17")
    parser.add_argument("--alone", action="store_true")
    parser.add_argument("--end", default="23:10")  # the window's end, UTC; the comparison begins then (or 30 minutes later)
    asked = parser.parse_args()
    sys.path.insert(0, str(Path(asked.code).resolve()))
    day = datetime(2026, 12, 31, tzinfo=UTC).timestamp()
    results = []

    def emit(found: dict, **more) -> None:
        results.append({**found, **more})
        print(json.dumps(results[-1]), flush=True)
    for lack in map(float, asked.lacks.split(",")):
        if asked.only and str(lack) not in asked.only:
            continue
        for minute, latency in ((10, 0.0), (10, 0.1), (40, 0.0)):  # begun at 23:10 as #6907's; with an answer time; begun in an hourly run's minutes
            hours, minutes = map(int, asked.end.split(":"))
            end_ms = int(day * 1000) + hours * HOUR + minutes * MINUTE
            begin = end_ms / 1000 + (minute - 10) * 60
            alone = run(begin, lack, asked.contracts, end_ms, latency=latency)
            emit(report("alone", [alone]), lack_h=lack, begun_minute=minute, latency=latency)
            if (minute, latency) != (10, 0.1) or asked.alone:
                continue
            total = len(alone["log"])
            for count in (2, 3):  # other processes begin 0.03 s and 0.31 s later: between the first one's requests
                others = [run(begin + offset, lack, asked.contracts, end_ms, latency=latency) for offset in (0.03, 0.31)[:count - 1]]
                emit(report(f"{count} processes at once", [alone, *others]), lack_h=lack, begun_minute=minute, latency=latency)
            for share in (0.1, 0.5, 0.9):  # a 429 at that share of the requests, then a new comparison at once
                first = run(begin, lack, asked.contracts, end_ms, latency=latency, refuse_at=int(total * share))
                again = run(first["end"], lack, asked.contracts, end_ms, latency=latency)
                emit(report(f"a 429 at request {int(total * share)}, a new comparison at once", [first, again]), lack_h=lack,
                     begun_minute=minute, latency=latency, **after_refusal(first))
            for seconds in (97.3, 400.1, 1000.7, 1500.3):  # killed then, begun again at once; and killed three times over
                first = run(begin, lack, asked.contracts, end_ms, latency=latency, kill_at=begin + seconds)
                again = run(first["end"], lack, asked.contracts, end_ms, latency=latency)
                emit(report(f"killed after {seconds} s, begun again at once", [first, again]), lack_h=lack, begun_minute=minute, latency=latency)
            chain, at = [], begin
            for _ in range(3):
                chain.append(run(at, lack, asked.contracts, end_ms, latency=latency, kill_at=at + 200.05))
                at = chain[-1]["end"]
            chain.append(run(at, lack, asked.contracts, end_ms, latency=latency))
            emit(report("killed every 200 s three times, each begun again at once", chain), lack_h=lack, begun_minute=minute, latency=latency)
    if asked.out:
        Path(asked.out).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
