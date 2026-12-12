"""The watch over one trial's replay that outlives its process (`python -m replay.watchdog`).

A host may end a command with SIGKILL to its whole process group (Antigravity's Stop does, #4559): no handler runs,
the stage containers run on, and the trial has neither capture nor run, so its registration can never be retried.
replay.entry.execute starts this watch in a session of its own, holding the write end of a pipe the watch reads,
and writes DONE to it once the trial is sealed. End of input without DONE means the process ended without sealing:
the watch then stops and removes the trial's stage containers by name and seals the capture as interrupted from the
process record, as an interrupt the process saw would have (a research or validation capture refused for size is
stored as an invalid run with its recovery material, as there). What it cannot do it writes to its stderr, which
replay.seams keeps in the trial's working directory. It acts only on its own trial, and only after the process
that ran it has ended; a capture already there (the process sealed and ended before writing DONE) is left as it is. A
process killed before its first process record started no container and leaves nothing to seal: its trial stays
without a capture, retryable while its working directory shows that (register.retryable).
"""

from __future__ import annotations

from contextlib import suppress
import json
from pathlib import Path
import subprocess
import sys
from typing import BinaryIO

from ledger import db, execution, trials
from replay import seams
from shared.errors import Refusal

DONE = b"d"
KILLED = "the replay's process ended without sealing it (killed, as by a host's SIGKILL)"


def watch(ledger: db.LedgerProfile, trial_id: int, workdir: Path, names: list[str], table_hashes: bool,
          stream: BinaryIO) -> bool:
    """Wait for DONE or the end of `stream`; at the end without DONE, stop the containers `names` and seal the
    trial as interrupted. Whether it sealed."""
    if stream.read(1) == DONE:
        return False
    for name in names:  # first, so that they stop even when the ledger cannot be reached; a sealed trial has none
        with suppress(OSError, subprocess.SubprocessError):  # a Docker client that fails leaves the seal to come
            seams.current.stop(name)
    record = Path(workdir) / execution.PROCESS
    if not record.exists():  # killed before its first process record: no container started, nothing to seal
        return False
    with db.connect(ledger, "writer") as conn:
        if execution.read_capture(conn, trial_id)["status"] != "missing":
            return False
    process = json.loads(record.read_text(encoding="utf-8"))
    try:
        with db.connect(ledger, "writer") as conn:
            execution.seal_capture(conn, trial_id, Path(workdir), process["stages"],
                                   {"kind": "interrupted", "detail": KILLED}, table_hashes=table_hashes)
    except Refusal as refusal:  # as replay.entry.execute does with a refused seal of a failed replay
        if refusal.code == "EXECUTION_CAPTURE_LIMIT" and process["purpose"] in trials.RUN_PURPOSES:
            with db.connect(ledger, "writer") as conn:
                trials.ingest_capture_refusal(conn, trial_id, Path(workdir), refusal.as_dict())
        print(f"execution capture of trial {trial_id} was refused ({refusal.code}): {refusal.message}",
              file=sys.stderr)
        return False
    return True


def main(argv: list[str]) -> int:
    profile, trial_id, workdir, table_hashes, *names = argv
    watch(db.LedgerProfile.from_json(json.loads(profile)), int(trial_id), Path(workdir), names, table_hashes == "1",
          sys.stdin.buffer)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
