"""The start passphrase of an execution-only Live control (docs/plans/remote-execution-ssh-20261220.zh.md §6). The
owner sets it on the host (deploy/remote/exec-passphrase), which keeps only its salted scrypt hash, mounted read-only
here; nothing on the workstation keeps it. A run's first start and a change of the notification settings name it;
a stop, a preflight, a reconciliation, a restart and the control's own maintenance never do. ATTEMPTS wrong ones
within WINDOW_NS refuse every one, the right one included, for WINDOW_NS after the last of them; the failures are
kept in the custody root, so a restarted control counts them too."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
import re
import time

from deploy.live_configuration import PASSPHRASE_MOUNT
from live import state

FILE = Path(PASSPHRASE_MOUNT) / "passphrase.json"  # deploy/remote/exec-passphrase writes it on the host
FORMAT = 1
SCRYPT = {"n": 2**15, "r": 8, "p": 1}
MAXMEM = 64 * 1024 * 1024  # scrypt at n=2**15, r=8 needs 32 MiB; hashlib's default cap refuses it
LONGEST = 1024  # characters a request may name
FAILURES = "passphrase.jsonl"
WINDOW_NS = 15 * 60 * 10**9
ATTEMPTS = 5
HEX = re.compile(r"[0-9a-f]+\Z")


def _stored(path: Path) -> tuple[bytes, bytes]:
    try:
        value = json.loads(path.read_bytes())
    except FileNotFoundError:
        raise state.fail("LIVE_PASSPHRASE_UNSET", "set the start passphrase on the host first") from None
    except (OSError, ValueError):
        raise state.fail("LIVE_PASSPHRASE_UNAVAILABLE", "the start passphrase cannot be read") from None
    if (not isinstance(value, dict) or set(value) != {"format", "kdf", *SCRYPT, "salt", "hash"}
            or value["format"] != FORMAT or value["kdf"] != "scrypt"
            or any(type(value[name]) is not int or value[name] != SCRYPT[name] for name in SCRYPT)
            or not all(isinstance(value[name], str) and HEX.fullmatch(value[name]) and len(value[name]) == size
                       for name, size in (("salt", 32), ("hash", 64)))):
        raise state.fail("LIVE_PASSPHRASE_UNAVAILABLE", "the start passphrase file is malformed")
    return bytes.fromhex(value["salt"]), bytes.fromhex(value["hash"])


def digest(given: str, salt: bytes) -> bytes:
    return hashlib.scrypt(given.encode(), salt=salt, maxmem=MAXMEM, dklen=32, **SCRYPT)


def require_locked(root: Path, subject: str, given: object, *, now_ns: int | None = None) -> None:
    """Under the account lock (so concurrent requests are counted one by one): LIVE_PASSPHRASE_LOCKED after ATTEMPTS
    failures within WINDOW_NS, else LIVE_PASSPHRASE_WRONG, recording a failure of `subject` (a run ID, or the
    settings it changes), unless `given` is the passphrase. A hash that cannot be computed is
    LIVE_PASSPHRASE_UNAVAILABLE and counts as no failure. Never records or reports the passphrase."""
    now = time.time_ns() if now_ns is None else now_ns
    salt, expected = _stored(FILE)
    failures = root / FAILURES
    times = sorted(row["observed_ns"] for row in state.events(failures))
    # Locked while ATTEMPTS failures fell within one window that ended less than WINDOW_NS ago (no failure is
    # recorded while locked, so the pause runs its whole length).
    if any(times[index + ATTEMPTS - 1] - times[index] < WINDOW_NS and now - times[index + ATTEMPTS - 1] < WINDOW_NS
           for index in range(len(times) - ATTEMPTS + 1)):
        raise state.fail("LIVE_PASSPHRASE_LOCKED", "too many wrong passphrases; starts are paused for 15 minutes")
    if not isinstance(given, str) or not given:
        raise state.fail("LIVE_PASSPHRASE_WRONG", "the start passphrase is required")
    try:
        found = digest(given, salt)
    except (ValueError, MemoryError):
        raise state.fail("LIVE_PASSPHRASE_UNAVAILABLE", "the start passphrase cannot be checked now") from None
    if not hmac.compare_digest(found, expected):
        state.append(failures, "passphrase_failed", subject)
        raise state.fail("LIVE_PASSPHRASE_WRONG", "the start passphrase is wrong")
