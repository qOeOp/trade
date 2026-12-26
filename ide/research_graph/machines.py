"""The remote machines as the page sees them (`/api/exec/machines`): each registered one with what its Paper and Live
last listed, when, and why the latest read failed (docs/plans/remote-machines-20261226.zh.md §2).

A page's request never waits for a machine: each has at most one read under way, in a thread of its own, started by a
request that finds its last one old. So one that cannot be reached neither slows nor hides the others, and shows what
it last said. Kept in this process's memory only; a machine registered again under the same name starts empty."""

from __future__ import annotations

from pathlib import Path
import threading
import time

from shared.exec_ssh import Remote, RemoteRefusal, names, send

EVERY = 8.0  # seconds between two reads of a machine while pages ask
FAILED_EVERY = 20.0  # and after a read that failed
TIMES = {"seconds": 45, "connect": 8}
PARTS = {"paper": "/api/paper/runs", "live": "/api/live"}


def _error(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def _failed(status: int, value: dict) -> dict | None:
    """Why an answer is no listing: Live's refusals are {ok, error}, Paper's {code, message}."""
    if status == 200 and value.get("ok") is not False:
        return None
    found = value["error"] if isinstance(value.get("error"), dict) else value
    return _error(str(found.get("code") or "EXEC_RESPONSE_UNKNOWN"), str(found.get("message") or f"It answered {status}."))


def _nothing() -> dict:
    return {part: {"at": None, "value": None, "error": None} for part in PARTS}


class Fleet:
    def __init__(self, root: Path | None):
        self.root, self.lock = root, threading.Lock()
        self.held: dict[tuple, dict] = {}  # a registration -> {parts, tried, reading}

    def _entry(self, key: tuple) -> dict:
        return self.held.setdefault(key, {"parts": _nothing(), "tried": None, "reading": threading.Lock()})

    def _read(self, remote: Remote, entry: dict) -> None:
        """Read both listings and take them in; the caller holds the entry's `reading`, released here."""
        try:
            down = None
            for part, path in PARTS.items():
                value, at, error = None, time.time(), down
                if down is None:
                    try:
                        status, answer = send(remote, "GET", path, None, **TIMES)
                        at, error = time.time(), _failed(status, answer)
                        value = answer.get("data") if part == "live" else answer
                    except RemoteRefusal as refused:
                        error = _error(refused.code, refused.message)
                        if refused.code != "EXEC_RESPONSE_UNKNOWN":
                            down = error  # not reached: the second read would only wait as long
                with self.lock:
                    entry["parts"][part] = {**entry["parts"][part], "error": error} if error else \
                        {"at": at, "value": value, "error": None}
        finally:
            entry["tried"] = time.monotonic()
            entry["reading"].release()

    @staticmethod
    def _unusable(name: str, error: dict) -> dict:
        return {"name": name, "host": None, "port": None, "fingerprint": None, "reading": False,
                **{part: {"at": None, "value": None, "error": error} for part in PARTS}}

    def _shown(self, name: str, wait: bool) -> dict:
        try:
            remote = Remote.load(self.root, name)
            made = remote.key.stat().st_mtime_ns  # each registration makes its own login key
        except OSError:  # removed meanwhile
            return self._unusable(name, _error("EXEC_REMOTE_UNCONFIGURED", f"{name} is not registered."))
        except RemoteRefusal as refused:
            return self._unusable(name, _error(refused.code, refused.message))
        with self.lock:
            entry = self._entry((name, made))
        if wait:
            entry["reading"].acquire()  # a read under way may have begun before what the user asks about
            self._read(remote, entry)
        elif self._due(entry) and entry["reading"].acquire(blocking=False):
            threading.Thread(target=self._read, args=(remote, entry), daemon=True).start()
        with self.lock:
            return {"name": name, "host": remote.host, "port": remote.port, "fingerprint": remote.fingerprint,
                    "reading": entry["reading"].locked(), **{part: dict(entry["parts"][part]) for part in PARTS}}

    @staticmethod
    def _due(entry: dict) -> bool:
        if entry["tried"] is None:
            return True
        failed = all(found["error"] for found in entry["parts"].values())
        return time.monotonic() - entry["tried"] >= (FAILED_EVERY if failed else EVERY)

    def listing(self) -> dict:
        """Every registered machine, without waiting for any."""
        return {"machines": [self._shown(name, wait=False) for name in names(self.root)]}

    def machine(self, name: str) -> dict:
        """One machine, read now: the page's Check and a start's last look."""
        Remote.load(self.root, name)  # an unknown name is refused, not shown
        return self._shown(name, wait=True)
