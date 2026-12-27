"""What an earlier run of this service left in its temporary directory, removed at its start (--sweep-temporary).

The service's TMPDIR (in compose `$TRADE_DATA/mcp-tmp`, its alone) is host disk that outlives its container. A call
or task removes its own directories when it ends, but one the service was stopped or killed in leaves them. Nothing of
an earlier run is in use once this one starts, before it serves a call, so every directory there goes but:

- one that holds a replay (a kept `replay-run-*`, an --output in a call's private directory): it goes once its trial is
  sealed (seal) and it is older than KEPT_DAYS, so one kept just before a restart can still be read (run_files);
- the market export cache, of which an entry goes when another exporter made it (its key names the exporter's hash:
  market/export.py export_catalogs, so no export reads it again) or it was made over CACHE_DAYS ago; a window still
  wanted is exported again;
- a hidden one, since HOME is the same directory (Docker's config), an export's own (market/export.py WORK) excepted.

Where TRADE_EXPORTS names the place of the exports and their cache (registration/inputs.py), it is swept the same way.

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

import contextlib
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

CALLS = "mcp-call-"  # tools.py's private directories
KEPT_DAYS = 7
CACHE_DAYS = 30
DAY = 86400
ENGINE_SECONDS = 30
LATER_SECONDS = 10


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


def _made(root: Path) -> list[Path]:
    """The directories the service's commands made under `root`, the export cache aside."""
    from market import export  # only here: the service itself never exports

    return [path for path in root.iterdir() if path.is_dir(follow_symlinks=False)
            and path.name != export.default_cache().name
            and (path.name.startswith(export.WORK) or not path.name.startswith("."))]


def unsealed(root: Path) -> list[Path]:
    """The working directories under `root` of the replays whose trials an earlier run may have left unsealed (#6303,
    #6313)."""
    from ledger import execution  # only here: as replay/entry.py names it

    return sorted(marker.parent for made in _made(root) for marker in made.rglob(execution.WORKDIR_MARKER))


def seal(root: Path, replays: list[Path], ledger: str | None, run=subprocess.run) -> None:
    """Have the trials of `replays` (unsealed) sealed as interrupted, waiting for the ledger; then remove those kept
    longer than KEPT_DAYS, and a call's at once, which nothing else reads. Runs beside the calls served, so the caller lists `replays` before a task makes one."""
    done = run([sys.executable, "-m", "replay.watchdog", "--left", ledger or "", *map(str, replays)],
               cwd=Path(__file__).resolve().parents[1], check=False)
    for kept in {root / replay.relative_to(root).parts[0] for replay in replays} if done.returncode == 0 else ():
        if kept.name.startswith(CALLS) or time.time() - kept.lstat().st_mtime > KEPT_DAYS * DAY:
            shutil.rmtree(kept, ignore_errors=True)


def sweep(root: Path, now: float | None = None) -> dict[str, int]:
    """Remove from `root` what an earlier run left there; how many directories and cache entries were removed."""
    from market import export

    replays, cache = unsealed(root), root / export.default_cache().name
    days = [] if cache.is_symlink() else [day for day in cache.glob("*") if day.is_dir(follow_symlinks=False)]
    own, oldest = f"-x{export.exporter_sha256()[:16]}-", (time.time() if now is None else now) - CACHE_DAYS * DAY
    left = {"directories": [path for path in _made(root)  # seal removes those that hold a replay
                            if not any(path in (workdir, *workdir.parents) for workdir in replays)],
            "exports": [entry for day in days for entry in day.iterdir() if own not in entry.name
                        or entry.name.startswith(export.WORK) or entry.lstat().st_mtime < oldest]}
    for path in (*left["directories"], *left["exports"]):
        if path.is_dir(follow_symlinks=False):
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
    for day in days:
        with contextlib.suppress(OSError):  # an entry stays in it
            day.rmdir()
    return {kind: sum(not os.path.lexists(path) for path in paths) for kind, paths in left.items()}
