"""The temporary ledgers ledger_temp made (ledgers.py), as a tool's `ledger` argument names them."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from ledger import server
from shared.refusals import refuse

NAME = re.compile(r"temp-[0-9a-f]{8}\Z")  # ledger/control.py temp: temp-<hex>, in <tmp>/ledger-<hex>
ARGUMENT = {"type": "string", "pattern": "^temp-[0-9a-f]{8}$",
            "description": "a temporary ledger ledger_temp made (its `ledger`): this call reads and writes it "
                           "instead of the research ledger"}


def root(name: str) -> Path:
    """The root of the temporary ledger `name` in this service's temporary directory; LEDGER_UNKNOWN unless it is one
    ledger_temp made and has not removed. TEMP_LEDGER_UNKNOWN otherwise, never LEDGER_UNKNOWN: that one is a new
    installation to research-start, and its repairs are a checkout's."""
    found = Path(tempfile.gettempdir()) / f"ledger-{name.removeprefix('temp-')}"
    if not NAME.match(name) or not (found / f"{name}.json").is_file():
        raise refuse("TEMP_LEDGER_UNKNOWN", f"{name} is no temporary ledger of this service", missing=("ledger",),
                     expected="a `ledger` name ledger_temp answered")
    if server.server_pid(found / "s") is None:  # an earlier run's: its service ended with that run
        raise refuse("TEMP_LEDGER_UNKNOWN", f"{name}'s service no longer runs", missing=("ledger",),
                     expected="a new temporary ledger (ledger_temp)")
    return found


def profile(name: str) -> str:
    """The profile file of the temporary ledger `name`, as --ledger takes it."""
    return str(root(name) / f"{name}.json")
