"""`replay analyze` (replay.analysis): one Agent-written Python script in an isolated container of the replay runtime (distribution
plan §5.5, decision 12.6; native probes, research-round's scenarios.py, the recovery check, report analysis).

The container is a replay stage's (runtime.container.analysis_command): the paired runtime image in a product image
(runtime.pairing), else the one --runtime names; no network, a read-only root, every capability dropped, the stage's
memory and process limits. It reads a private copy of the script, of --inputs and of the product's own `market` and
`shared` packages, which the runtime image lacks, at /work (read-only), and writes only /reports, which is --output.
The service image and the paired runtime share uv.lock (a replay input), so those packages run on the libraries they
were written for. Nothing it writes reaches the ledger. Its stdout and stderr are kept in --output.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile

from replay import seams
from runtime import container, image, pairing
from shared import paths
from shared.refusals import refuse

ROOT = Path(__file__).resolve().parents[1]
LIBRARIES = ("market", "shared")
SECONDS = 4 * 3600  # an analysis running longer is stopped: a scenario scan takes minutes, a probe seconds
TAIL = 4000


def _tail(path: Path) -> str:
    with open(path, "rb") as handle:
        handle.seek(max(0, path.stat().st_size - TAIL))
        return handle.read().decode("utf-8", errors="replace")


def analyze(script: Path, inputs: Path | None, output: Path, runtime: str | None, argv: list[str]) -> tuple[dict, int]:
    """Run `script` with `argv` (exit 1 when it fails); the answer names its exit code, its kept output and the image."""
    output = paths.temporary_path(output)
    if not script.is_file():
        raise refuse("USAGE_ERROR", f"--script {script} is not a file", missing=(str(script),))
    if inputs is not None and not inputs.is_dir():
        raise refuse("USAGE_ERROR", f"--inputs {inputs} is not a directory", missing=(str(inputs),))
    identity = image.resolve(pairing.paired() if pairing.in_image() else runtime)
    pairing.check(identity)
    output.mkdir()
    work = Path(tempfile.mkdtemp(prefix="analysis-"))  # under the temporary root, which docker-api-mcp mounts from
    try:
        shutil.copyfile(script, work / "script.py")
        if inputs is not None:
            shutil.copytree(inputs, work / "inputs", symlinks=True)
        for package in LIBRARIES:
            shutil.copytree(ROOT / package, work / "lib" / package, ignore=shutil.ignore_patterns("__pycache__"))
        name = f"replay-analysis-{secrets.token_hex(6)}"
        command = container.analysis_command(identity, [(work, "/work", True), (output, container.REPORTS, False)],
                                             list(argv), name)
        out, err = output / "analysis.stdout.txt", output / "analysis.stderr.txt"
        with open(out, "wb") as stdout, open(err, "wb") as stderr:
            try:
                code = seams.current.run(command, stdout, stderr, SECONDS)
            except subprocess.TimeoutExpired:
                code = None
            except seams.MemoryLimit:
                code = 137
    finally:
        with contextlib.suppress(OSError):
            shutil.rmtree(work)
    found = {"exit_code": code, "output": str(output), "image_ref": identity["image_ref"],
             "stdout_tail": _tail(out), "stderr_tail": _tail(err),
             **({"stopped": f"after {SECONDS} s"} if code is None else {})}
    return found, 0 if code == 0 else 1
