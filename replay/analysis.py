"""`replay analyze` (replay.analysis): one Agent-written Python script in an isolated container of the replay runtime (distribution
plan §5.5, decision 12.6; native probes, research-round's scenarios.py, the recovery check, report analysis).

The container is a replay stage's (runtime.container.analysis_command): the paired runtime image in a product image
(runtime.pairing), else the one --runtime names; no network, a read-only root, every capability dropped, the stage's
process limits and memory limit, for which it holds room among the host's replays as one of them does
(replay.entry.admitted, #6187); it ends with this process, killed or not (replay.seams.guarded). It reads a private copy of the script, of --inputs and of the product's own `market` and
`shared` packages, which the runtime image lacks, at /work (read-only), and writes only /reports, which is --output.
The service image and the paired runtime share uv.lock (a replay input), so those packages run on the libraries they
were written for. Nothing it writes reaches the ledger. Its stdout and stderr are kept in --output.
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile

from ledger import db
from replay import entry, seams
from runtime import container, image, pairing
from shared import paths
from shared.refusals import refuse

ROOT = Path(__file__).resolve().parents[1]
LIBRARIES = ("market", "shared")
SECONDS = 4 * 3600  # an analysis running longer is stopped: a scenario scan takes minutes, a probe seconds
TAIL = 4000


def _tail(handle) -> str:
    handle.seek(0, 2)
    handle.seek(max(0, handle.tell() - TAIL))
    return handle.read().decode("utf-8", errors="replace")


def _keep(output: Path, name: str, handle) -> bool:
    """Write the whole stream into `output` as a new file, never through or over what the script left there."""
    try:
        descriptor = os.open(output / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    except OSError:
        return False
    handle.seek(0)
    with os.fdopen(descriptor, "wb") as kept:
        shutil.copyfileobj(handle, kept)
    return True


def analyze(ledger: db.LedgerProfile, script: Path, inputs: Path | None, output: Path, runtime: str | None,
            argv: list[str]) -> tuple[dict, int]:
    """Run `script` with `argv` (exit 1 when it fails); the answer names its exit code, its kept output and the image.
    It waits for room among the replays of `ledger`'s host, saying so on stderr, as a replay does. Its streams are captured outside what it can write, then kept in `output` unless it made those names itself. A
    SIGTERM (a task's cancel) stops the container and removes the copy."""
    output = paths.temporary_path(output)
    if not script.is_file():
        raise refuse("USAGE_ERROR", f"--script {script} is not a file", missing=(str(script),))
    if inputs is not None and not inputs.is_dir():
        raise refuse("USAGE_ERROR", f"--inputs {inputs} is not a directory", missing=(str(inputs),))
    identity = image.resolve(pairing.paired() if pairing.in_image() else runtime)
    pairing.check(identity)
    with entry.admitted(ledger, "the analysis") as held:
        return run(identity, script, inputs, output, argv, held=held)


def run(identity: dict, script: Path, inputs: Path | None, output: Path, argv: list[str],
        memory: int | None = None, held: container.Held | None = None) -> tuple[dict, int]:
    """analyze on a resolved runtime `identity`, limited to `memory` bytes (default the stage limit, for which the
    caller holds the room `held`; replay source reads a recorded image's file at a limit that needs none)."""
    output.mkdir()
    work = Path(tempfile.mkdtemp(prefix="analysis-"))  # under the temporary root, which docker-api-mcp mounts from
    with seams.stopping(), tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        try:
            shutil.copyfile(script, work / "script.py")
            if inputs is not None:
                shutil.copytree(inputs, work / "inputs", symlinks=True)
            for package in LIBRARIES:
                shutil.copytree(ROOT / package, work / "lib" / package, ignore=shutil.ignore_patterns("__pycache__"))
            name = f"replay-analysis-{secrets.token_hex(6)}"
            command = container.analysis_command(
                identity, [(work, "/work", True), (output, container.REPORTS, False)], list(argv), name, memory, held)
            try:
                with seams.guarded(name) if held else contextlib.nullcontext():
                    code = seams.run(command, stdout, stderr, SECONDS)
            except subprocess.TimeoutExpired:
                code = None
            except seams.MemoryLimit:
                code = 137
        finally:
            with contextlib.suppress(OSError):
                shutil.rmtree(work)
        kept = [stream for stream, handle in (("analysis.stdout.txt", stdout), ("analysis.stderr.txt", stderr))
                if _keep(output, stream, handle)]
        found = {"exit_code": code, "output": str(output), "image_ref": identity["image_ref"], "streams_kept": kept,
                 "stdout_tail": _tail(stdout), "stderr_tail": _tail(stderr),
                 **({"stopped": f"after {SECONDS} s"} if code is None else {})}
    return found, 0 if code == 0 else 1
