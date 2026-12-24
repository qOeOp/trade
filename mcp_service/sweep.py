"""What an earlier run of this service left in its temporary directory, removed at its start (--sweep-temporary).

The service's TMPDIR (in compose `$TRADE_DATA/mcp-tmp`, its alone) is host disk that outlives its container. A call
or task removes its own directories when it ends, but one the service was stopped or killed in leaves them; a failed
replay keeps its working directory for diagnosis (run_files reads it); and the market export cache keeps each window
replays read. Nothing of an earlier run is in use once this one starts, before it serves a call, so at start:

- a call's private directory (one that holds a stopped replay's --output once its trial is sealed: seal), a temporary
  ledger (its Dolt service ended with the earlier run: ledger/server.py OWNER), a command's scratch directory
  (SCRATCH) and an export's work directory (market/export.py WORK, beside a window or
  in the cache, left by an exporter killed mid-export) are removed;
- a kept replay directory goes once its trial is sealed (seal) and it is older than KEPT_DAYS, so one kept just
  before a restart can still be read;
- an export cache entry goes when another exporter made it (its key names the exporter's hash: market/export.py
  export_catalogs, so no export reads it again) or it was made over CACHE_DAYS ago; a window still wanted is exported again.

Only names these produce are touched: HOME is the same directory, and what else lives there (Docker's config) stays.

Its containers go too (containers): a stage or analysis container is kept until its replay removes it, so one the
service was stopped in stays, running or stopped, and holds memory and its mounts. Each carries the temporary directory
it was run from (runtime/container.py OWNER); only those under this root are removed, so a host checkout's replays
on the same engine, whose temporary root differs, are never touched. The inputs volumes go with them: each is mounted
by its keeper or its fill container from its first byte on (runtime/inputs.py), so none is left that no container
names, and the first replay of an export after a start copies it again. After a restart of Docker this service may
run before docker-api does, so Docker is asked again for ENGINE_SECONDS (containers_once_up), and then beside the calls
served until it answers (containers_later).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

CALLS = ("mcp-call-", "ledger-")  # tools.py's private directories; ledger/control.py temp's roots
# The temporary directories of the commands that run in this TMPDIR (the long tasks and the reads: a write's is its
# call's private one), each removed by its command when it ends.
SCRATCH = ("registration-inputs-", "trade-warmup-", "main-history-", "market-export-", "dolt-version-",
           "analysis-")
KEPT = "replay-run-"  # replay/entry.py: kept for diagnosis once its trial was written
KEPT_DAYS = 7
CACHE_DAYS = 30
DAY = 86400
ENGINE_SECONDS = 30
LATER_SECONDS = 10
EXPORTER = re.compile(r"-x([0-9a-f]{16})-")


def containers(root: Path, run=subprocess.run, before: float | None = None) -> int:
    """Remove the containers an earlier run of the service under `root` left, then the inputs volumes they mounted
    (runtime/inputs.py: a stage, a fill container or the volume's keeper); how many containers. With `before` (Unix
    seconds, this run's start) its own replays may run by now: only the stages created before it go, and the volumes,
    which those replays may read, stay with their inputs containers for the next fill's own sweep (runtime/inputs.py)."""
    from runtime import container  # only here: the service runs containers through its commands

    root = Path(os.path.realpath(root))
    listed = run(["docker", "ps", "--all", "--no-trunc", "--filter", f"label={container.OWNER}",  # whole mount names
                  "--format", "{{.Names}}\t{{.Label \"" + container.OWNER + "\"}}\t{{.Mounts}}\t{{.CreatedAt}}\t{{.Label \"" + container.KEPT + "\"}}"],
                 capture_output=True, text=True, timeout=60, check=True).stdout
    names: list[str] = []
    volumes: set[str] = set()
    for name, made, mounts, created, kept in (([*line.split("\t"), *[""] * 4])[:5] for line in listed.splitlines()):
        if before is not None and (kept or _created(created) >= int(before)):
            continue
        if name and (Path(made) == root or root in Path(made).parents):
            names.append(name)
            volumes.update(mount for mount in mounts.split(",") if before is None
                           and container.INPUTS_VOLUME.fullmatch(mount))
    if names:
        run(["docker", "rm", "--force", *names], capture_output=True, text=True, timeout=120, check=True)
    if volumes:
        run(["docker", "volume", "rm", *sorted(volumes)], capture_output=True, text=True, timeout=120, check=False)
    return len(names)


def _created(shown: str) -> float:
    """The Unix time `docker ps` shows as CreatedAt ("2026-12-25 01:02:03 +0000 UTC"), to the second."""
    return datetime.strptime(" ".join(shown.split()[:3]), "%Y-%m-%d %H:%M:%S %z").timestamp()


def containers_once_up(root: Path) -> int:
    """`containers`, asked again each second while Docker does not answer, for ENGINE_SECONDS at most."""
    end = time.monotonic() + ENGINE_SECONDS
    while True:
        try:
            return containers(root)
        except subprocess.SubprocessError:
            if time.monotonic() >= end:
                raise
        time.sleep(1)


def containers_later(root: Path, started: float, run=subprocess.run) -> None:
    """`containers` of the runs before this one, which `started` then, asked every LATER_SECONDS until they
    are gone, saying each new reason they are not."""
    said = ""
    while True:
        time.sleep(LATER_SECONDS)
        try:
            removed = containers(root, run, started)
        except subprocess.SubprocessError as failed:
            if said != (said := f"{failed} {getattr(failed, 'stderr', None) or ''}".strip()):
                print(f"containers of an earlier run are not removed yet: {said}", file=sys.stderr)
            continue
        print(f"removed {removed} containers of an earlier run, once docker-api answered", file=sys.stderr)
        return


def unsealed(root: Path) -> list[Path]:
    """The working directories under `root` of the replays whose trials an earlier run may have left unsealed (#6303,
    #6313): its own `replay-run-*`, and an --output in a call's private directory."""
    from ledger import execution  # only here: as replay/entry.py and replay/watchdog.py name them

    return sorted(marker.parent for kind in (KEPT, CALLS[0])
                  for marker in root.glob(f"{kind}*/**/{execution.WORKDIR_MARKER}") if marker.is_file())


def seal(root: Path, replays: list[Path], ledger: str | None, run=subprocess.run) -> None:
    """Have the trials of `replays` (unsealed) sealed as interrupted, waiting for the ledger; then remove those kept
    longer than KEPT_DAYS, and a call's at once, which nothing else reads. Runs beside the calls served, so the caller lists `replays` before a task makes one."""
    done = run([sys.executable, "-m", "replay.watchdog", "--left", ledger or "", *map(str, replays)],
               cwd=Path(__file__).resolve().parents[1], check=False)
    for kept in {root / replay.relative_to(root).parts[0] for replay in replays} if done.returncode == 0 else ():
        if kept.name.startswith(CALLS) or time.time() - kept.lstat().st_mtime > KEPT_DAYS * DAY:
            shutil.rmtree(kept, ignore_errors=True)


def sweep(root: Path, now: float | None = None) -> dict[str, int]:
    """Remove from `root` what an earlier run left there; how many of each were removed."""
    from market import export  # only here: the service itself never exports

    now = time.time() if now is None else now
    replays = unsealed(root)
    removed = {"calls": 0, "scratch": 0, "kept": 0, "cache": 0}
    for path in root.iterdir():
        if path.is_symlink() or not path.is_dir():
            continue
        if any(path == workdir or path in workdir.parents for workdir in replays):  # seal removes it
            continue
        kind = ("calls" if path.name.startswith(CALLS) else "scratch" if path.name.startswith((*SCRATCH, export.WORK))
                else "kept" if path.name.startswith(KEPT) and now - path.lstat().st_mtime > KEPT_DAYS * DAY else None)
        if kind:
            shutil.rmtree(path, ignore_errors=True)
            removed[kind] += not path.exists()
    cache = root / export.default_cache().name
    if cache.is_dir() and not cache.is_symlink():
        current = export.exporter_sha256()[:16]
        for day in [day for day in cache.iterdir() if day.is_dir() and not day.is_symlink()]:
            for entry in day.iterdir():
                made = EXPORTER.search(entry.name)
                if (made is None or made.group(1) != current or entry.name.startswith(export.WORK)
                        or now - entry.lstat().st_mtime > CACHE_DAYS * DAY):
                    if entry.is_dir() and not entry.is_symlink():
                        shutil.rmtree(entry, ignore_errors=True)
                    else:
                        entry.unlink(missing_ok=True)
                    removed["cache"] += not os.path.lexists(entry)
            if not any(day.iterdir()):
                day.rmdir()
    return removed
