"""The watch over one trial's replay, or one analysis container, that outlives its process (`python -m replay.watchdog`).

A host may end a command with SIGKILL to its whole process group (Antigravity's Stop does, #4559): no handler runs,
the stage containers run on, and the trial has neither capture nor run, so its registration can never be retried.
replay.entry.execute starts this watch in a session of its own, holding the write end of a pipe the watch reads,
and writes DONE to it once the trial is sealed. End of input without DONE means the process ended without sealing:
the watch then stops and removes the trial's stage containers by name and seals the capture as interrupted from the
process record, as an interrupt the process saw would have (a research or history capture refused for size is
stored as an invalid run, as there). What it cannot do it writes to its stderr, which
replay.seams keeps in the trial's working directory. It acts only on its own trial, and only after the process
that ran it has ended; a capture already there (the process sealed and ended before writing DONE) is left as it is.

A stop of the whole MCP service takes this watch with it, and the ledger too when Docker restarts. The service's next
start therefore hands the working directories it finds to `left` (`python -m replay.watchdog --left <ledger>
<workdir>...`, #6303), which seals those still unsealed the same way, a trial committed before its first process record
too (#6313).

An analysis has no trial: its watch (`--container <name>`, replay.seams.guarded) only stops the container (#6352).
"""

from __future__ import annotations

from contextlib import suppress
import functools
import io
import json
from pathlib import Path
import subprocess
import sys
from typing import BinaryIO

from ledger import db, execution, trials
from replay import seams
from shared.errors import Refusal
from shared.files import atomic_write

DONE = b"d"
KILLED = "the replay's process ended without sealing it (killed, as by a host's SIGKILL)"


def _stopped(names: list[str], stream: BinaryIO) -> bool:
    """Wait for DONE or the end of `stream`; at the end without DONE, stop the containers `names`. Whether it ended so."""
    if stream.read(1) == DONE:
        return False
    for name in names:
        with suppress(OSError, subprocess.SubprocessError):  # a Docker client that fails leaves the others, and a seal, to come
            seams.current.stop(name)
    return True


def watch(ledger: db.LedgerProfile, trial_id: int, workdir: Path, names: list[str], table_hashes: bool,
          stream: BinaryIO) -> bool:
    """Wait for DONE or the end of `stream`; at the end without DONE, stop the containers `names` and seal the
    trial as interrupted. Whether it sealed."""
    if not _stopped(names, stream):  # first, so that they stop even when the ledger cannot be reached; a sealed trial has none
        return False
    if db.write_once_back(ledger, lambda conn: execution.read_capture(conn, trial_id))["status"] != "missing":
        return False
    process = json.loads((Path(workdir) / execution.PROCESS).read_text(encoding="utf-8"))
    try:
        db.write_once_back(ledger, lambda conn: execution.seal_capture(
            conn, trial_id, Path(workdir), process["stages"], {"kind": "interrupted", "detail": KILLED},
            table_hashes=table_hashes))
    except Refusal as refusal:  # as replay.entry.execute does with a refused seal of a failed replay
        if refusal.code == "EXECUTION_CAPTURE_LIMIT" and process["purpose"] in trials.RUN_PURPOSES:
            message = refusal.message
            db.write_once_back(ledger, lambda conn: trials.ingest_capture_refusal(conn, trial_id, message))
        print(f"execution capture of trial {trial_id} was refused ({refusal.code}): {refusal.message}",
              file=sys.stderr)
        return False
    return True


def _unsealed(op_id: str, conn: db.LedgerConnection) -> dict | None:
    return conn.one(
        "SELECT trial_id, purpose, runner_argv FROM trial t WHERE op_id = %s AND NOT EXISTS (SELECT 1 FROM "
        "trial_capture c WHERE c.trial_id = t.trial_id) AND NOT EXISTS (SELECT 1 FROM run r WHERE r.trial_id = "
        "t.trial_id)", (op_id,))


def left(ledger: db.LedgerProfile, workdirs: list[Path]) -> bool:
    """Seal as interrupted each trial of `ledger` whose working directory an ended service left unsealed. Whether every
    one was looked up: False while the ledger does not answer, so the next start tries again. A directory of another
    ledger's trial (a temporary one's), or of one never committed, holds nothing to seal: no trial has its marker's
    operation."""
    for workdir in workdirs:
        try:
            marker = json.loads((workdir / execution.WORKDIR_MARKER).read_text(encoding="utf-8"))
            trial = db.write_once_back(ledger, functools.partial(_unsealed, marker["op_id"]))
            if trial is None:
                continue
            if not (workdir / execution.PROCESS).exists():
                atomic_write(workdir / execution.PROCESS, json.dumps(execution.first_record(
                    trial["trial_id"], trial["purpose"], db.json_column(trial["runner_argv"]))).encode())
            if watch(ledger, trial["trial_id"], workdir, [], False, io.BytesIO()):
                print(f"trial {trial['trial_id']}, which the service's stop interrupted, is sealed as interrupted",
                      file=sys.stderr)
        except (Refusal, OSError, ValueError, KeyError, AssertionError) as failed:  # one bad directory stops no other
            print(f"the replay in {workdir} is not sealed: {type(failed).__name__}: {failed}", file=sys.stderr)
            if isinstance(failed, Refusal) and db.is_lost(failed):
                return False
    return True


def main(argv: list[str]) -> int:
    if argv[0] == "--left":
        return 0 if left(db.profile(argv[1] or None), [Path(value) for value in argv[2:]]) else 1
    if argv[0] == "--container":
        _stopped(argv[1:], sys.stdin.buffer)
        return 0
    profile, trial_id, workdir, table_hashes, *names = argv
    watch(db.LedgerProfile.from_json(json.loads(profile)), int(trial_id), Path(workdir), names, table_hashes == "1",
          sys.stdin.buffer)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
