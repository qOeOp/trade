"""Temporary ledgers over MCP (distribution plan §5.3): ledger_temp makes one, ledger_temp_stop stops and removes it.

A skill tries a source on a temporary ledger before the research ledger (research-round: a precheck that finds the
window where every order path runs). `ledger temp` makes the ledger under this service's own temporary directory,
where the Agent cannot write, with its Dolt service a process of this service's, which ends when the service does
(server.py sets ledger/server.py's OWNER). Every tool whose command takes --ledger takes `ledger`, a name
ledger_temp answered: that call reads and writes the temporary ledger instead of the service's research ledger.
"""

from __future__ import annotations

import contextlib
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

from ledger import server
from mcp_service import temporary, tools
from shared.errors import Refusal
from shared.refusals import refuse

LIMIT = 2  # running temporary ledgers at once: each is a Dolt server inside mcp's memory cap
MAKING = threading.Lock()  # one make at a time, so concurrent calls cannot pass LIMIT between the count and the start
TOOLS = {
    "ledger_temp": ("An isolated temporary ledger, for trying a source before the research ledger: its own "
                    "database and Dolt service, made empty with the current schema. Answers its `ledger` name "
                    "(pass it as `ledger` to any tool that reads or writes a ledger), root, address and accounts. "
                    f"At most {LIMIT} run at once; ledger_temp_stop ends one, and every one ends with this "
                    "service.", {"type": "object", "properties": {}, "additionalProperties": False}),
    "ledger_temp_stop": ("Stop a temporary ledger's service and remove it with everything written to it.",
                         {"type": "object", "properties": {"ledger": temporary.ARGUMENT}, "required": ["ledger"],
                          "additionalProperties": False}),
}


def running() -> int:
    return sum(server.server_pid(path / "s") is not None
               for path in Path(tempfile.gettempdir()).glob("ledger-*") if (path / "s").is_dir())


def make() -> tuple[Any, bool]:
    """ledger_temp: `ledger temp` in this service's own temporary directory (never a call's private one, which goes
    with the call), refused past LIMIT."""
    with MAKING:
        if running() >= LIMIT:
            return refuse("TEMP_LEDGER_LIMIT", f"{LIMIT} temporary ledgers are running",
                          expected="ledger_temp_stop of one no longer needed").as_dict(), True
        try:
            made, error = _made(tools._run(tools.command(["ledger", "temp"]), None, tools.TIMEOUT_SECONDS))
        except Refusal as refusal:  # its timeout
            made, error = refusal.as_dict(), True
        if error:  # a start killed before its profile file was written leaves a server nothing can name
            for path in Path(tempfile.gettempdir()).glob("ledger-*"):
                if not any(path.glob("temp-*.json")) and (path / "s").is_dir():
                    with contextlib.suppress(RuntimeError):
                        server.stop_service(path / "s")
                    shutil.rmtree(path, ignore_errors=True)
        return made, error


def _made(done: subprocess.CompletedProcess[str]) -> tuple[Any, bool]:
    for stream, error in ((done.stdout, done.returncode != 0), (done.stderr, True)):
        try:
            printed = tools._last_json(stream)
        except ValueError:
            continue
        if not error:
            printed = {"ledger": Path(printed.pop("profile")).stem, **printed}
        return printed, error
    return refuse("TOOL_FAILED", f"ledger temp exited {done.returncode} without a JSON result: "
                                 f"{done.stderr[-2000:]}").as_dict(), True


def stop(name: str) -> dict[str, Any]:
    """ledger_temp_stop: stop the service of `name` and remove its root."""
    found = temporary.root(name)
    try:
        server.stop_service(found / "s")
    except RuntimeError as failed:  # it did not stop in time
        raise refuse("TOOL_FAILED", f"ledger_temp_stop {name}: {failed}") from None
    shutil.rmtree(found)
    return {"ledger": name, "stopped": True, "removed": True}
