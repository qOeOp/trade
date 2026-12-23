"""`replay source`: read the replay code inside a runtime image a run recorded (MCP `replay_source`).

A Live step checks a run's or a candidate's code against the runtime it ran on, which need not be the runtime this
service pairs with: a line registered on an older pair keeps that image. The image is one of two only: the paired
runtime (in a product image), or a digest reference of the runtime repository that a trial or a research registration
of the research ledger recorded. The file is read inside that image by the analysis container (replay.analysis: no
network, a read-only root, nothing mounted but the reader and its /reports), from its code root (engine/run.py,
pyproject.toml, uv.lock) or its Nautilus package (nautilus_trader/…). Nothing is written but a temporary copy.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import tempfile

from ledger import db
from replay import analysis
from runtime import image, pairing
from shared.refusals import refuse

LINES, MAX_LINES = 400, 2000
FILE_BYTES = 4 * 1024 * 1024
# The reader's memory limit: it holds one file of FILE_BYTES, so it runs beside the host's replays without a
# reservation of the stage limit (replay.room, #6187).
MEMORY = 256 * 2**20
SUFFIXES = (".py", ".pyi", ".pyx", ".pxd", ".toml", ".lock", ".md", ".txt", ".json", ".cfg")
# Runs inside the image: reads one file below the code root or the Nautilus package, or lists one directory there,
# into /reports/source.json.
READER = r'''
import importlib.util, json, os, sys
from pathlib import Path
path, suffixes, limit = sys.argv[1], tuple(sys.argv[2].split(",")), int(sys.argv[3])
nautilus = Path(importlib.util.find_spec("nautilus_trader").submodule_search_locations[0]).resolve()
root = nautilus.parent if path.split("/")[0] == "nautilus_trader" else Path.cwd().resolve()
target = (root / path).resolve() if path else root
if target != root and root not in target.parents:  # resolved: a link leaving the root is refused
    answer = {"refused": "outside"}
elif target.is_dir():
    answer = {"entries": sorted(child.name + ("/" if child.is_dir() else "") for child in target.iterdir()
                                if child.is_dir() or child.suffix in suffixes)}
elif target.is_file() and target.suffix in suffixes and target.stat().st_size <= limit:
    answer = {"text": target.read_text(encoding="utf-8", errors="replace")}
else:
    answer = {"refused": "not a readable source file"}
Path("/reports/source.json").write_text(json.dumps(answer))
'''


def allowed(profile: db.LedgerProfile, reference: str) -> None:
    """The paired runtime or an image reference the ledger recorded, else IMAGE_NOT_RECORDED."""
    if pairing.in_image() and reference == pairing.paired():
        return
    if image.repository(reference) != image.REPOSITORY or "@sha256:" not in reference:
        raise refuse("IMAGE_NOT_RECORDED", f"{reference} is no digest reference of {image.REPOSITORY}",
                     missing=(reference,))
    with db.connect(profile, "reader") as conn:
        if conn.rows("SELECT 1 FROM trial WHERE image_ref = %s LIMIT 1", (reference,)) or conn.rows(
                "SELECT 1 FROM research_registration WHERE image_ref = %s LIMIT 1", (reference,)):
            return
    raise refuse("IMAGE_NOT_RECORDED", f"{reference} is neither the paired runtime nor an image a trial or "
                 "registration of this ledger recorded", missing=(reference,))


def source(profile: db.LedgerProfile, reference: str, path: str, offset: int = 1, limit: int = LINES) -> dict:
    """The lines `offset` to `offset + limit - 1` of `path` in the runtime image `reference` (a directory: its
    entries), and the file's line count."""
    if path.startswith("/") or ".." in Path(path).parts or "," in path:
        raise refuse("USAGE_ERROR", f"{path!r} is not a relative path in the image", missing=("path",))
    if offset < 1 or not 1 <= limit <= MAX_LINES:
        raise refuse("USAGE_ERROR", f"offset is from 1 and limit from 1 to {MAX_LINES}", missing=("limit",))
    allowed(profile, reference)
    identity = image.resolve(reference)
    work = Path(tempfile.mkdtemp(prefix="analysis-"))
    try:
        (work / "reader.py").write_text(READER)
        found, code = analysis.run(identity, work / "reader.py", None, work / "out",
                                   [path, ",".join(SUFFIXES), str(FILE_BYTES)], MEMORY)
        if code != 0:
            raise refuse("TOOL_FAILED", f"the reader in {reference} failed: {found['stderr_tail'][-500:]}")
        try:
            descriptor = os.open(work / "out" / "source.json", os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(descriptor, "rb") as handle:
                answer = json.loads(handle.read(FILE_BYTES * 8))
        except (OSError, ValueError) as exc:
            raise refuse("TOOL_FAILED", f"the reader in {reference} left no answer: {exc}") from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if "refused" in answer:
        raise refuse("USAGE_ERROR", f"{path!r} in {reference}: {answer['refused']} (a file of {', '.join(SUFFIXES)} "
                     f"under the code root or nautilus_trader/, at most {FILE_BYTES} bytes)", missing=("path",))
    if "entries" in answer:
        return {"image_ref": identity["image_ref"], "path": path, "entries": answer["entries"]}
    lines = answer["text"].splitlines()
    return {"image_ref": identity["image_ref"], "path": path, "line_count": len(lines), "offset": offset,
            "lines": lines[offset - 1:offset - 1 + limit]}
