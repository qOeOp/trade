"""A replay's market export in a Docker volume on Docker Desktop (`mounted`, `release`; `python -m runtime.inputs`).

On Docker Desktop a bind mount reaches the VM through VirtioFS, and a native stage reading its export there takes
about twice its CPU time in wall time (#5907, measured with the owner's history tests running beside it: 30 against
14 min for one 525-contract replay, 178 against 94 s for 66 contracts, the same CPU time). Where this process's
TMPDIR is a Docker Desktop share (a macOS host, or a fakeowner bind mount in a container: mcp's), an export root is
copied once into an inputs volume (runtime.container.INPUTS_VOLUME) through a fill container that is never started
(`docker cp`, 30 s for 3.2 GB), and the identity probe and the stages mount that volume read-only. The segments of a
history test that share an export share its volume. The volume goes when the export's last user releases it
(registration.inputs cleanup), and when this process ends without that, however it ends (shared.leftovers runs this
module's main).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

from runtime import container
from shared import leftovers, locks

VOLUME_RM_SECONDS = 600  # a kill's guard waits this long for the stages (replay.watchdog stops them) to let go
REFUSED = "DOCKER_API_REFUSED"  # deploy/docker-api's answer: one older than the inputs volumes refuses the fill
_held: dict[str, Path | container.Volume] = {}
_filling: dict[str, threading.Lock] = {}
_lock = threading.Lock()


def wanted() -> bool:
    """Whether stages read exports from a volume: on Docker Desktop, where TMPDIR reaches the VM through VirtioFS."""
    return sys.platform == "darwin" or locks.mount_type(Path(tempfile.gettempdir())) == container.DESKTOP_SHARE


def mounted(identity: Mapping, root: Path, stage: str, run: Callable = subprocess.run) -> Path | container.Volume:
    """The mount source of the export at `root` for the stage container `stage`: `root` itself, or on Docker
    Desktop its inputs volume, filled on the first call for `root` (the fill container is `stage`-fill). Where
    docker-api refuses the fill (its pinned image predates the volumes), the stages read `root` as before."""
    if not wanted():
        return Path(root)
    key = str(root)
    with _lock:
        filling = _filling.setdefault(key, threading.Lock())
    with filling:
        if key in _held:
            return _held[key]
        volume = container.Volume(container.inputs_volume_name())
        fill = stage + container.FILL_SUFFIX
        leftovers.guard(volume.name, __name__, fill, volume.name)
        source: Path | container.Volume = volume
        try:
            for command in container.fill_commands(dict(identity), volume, Path(root), fill):
                done = run(command, capture_output=True, text=True, check=False, timeout=3600)
                if done.returncode != 0 and REFUSED in done.stderr and command[1] == "create":
                    print(f"the stages read {root} through its bind mount: docker-api refused the inputs volume "
                          f"({done.stderr.strip()[-300:]})", file=sys.stderr)
                    leftovers.end(volume.name)
                    source = Path(root)
                    break
                if done.returncode != 0:
                    raise RuntimeError(f"{' '.join(command[:3])} failed: {done.stderr.strip()[-500:]}")
        except BaseException:
            leftovers.end(volume.name)
            raise
        _held[key] = source
        return source


def release(root: Path) -> None:
    """Remove the inputs volume of the export at `root`, if it has one."""
    with _lock:
        volume = _held.pop(str(root), None)
        _filling.pop(str(root), None)
    if isinstance(volume, container.Volume):
        leftovers.end(volume.name)


def main(argv: list[str]) -> int:
    """The guard's removal: once its input ends, the fill container and then the volume, retried while a stage
    still holds it."""
    fill, volume = argv
    leftovers.detach()
    sys.stdin.buffer.read()
    with suppress(OSError, subprocess.SubprocessError):
        subprocess.run(["docker", "rm", "--force", fill], capture_output=True, timeout=120, check=False)
    deadline = time.monotonic() + VOLUME_RM_SECONDS
    while True:
        with suppress(OSError, subprocess.SubprocessError):
            done = subprocess.run(["docker", "volume", "rm", volume], capture_output=True, text=True, timeout=120,
                                  check=False)
            if done.returncode == 0 or "no such volume" in done.stderr.lower():
                return 0
        if time.monotonic() > deadline:
            return 1
        time.sleep(5)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
