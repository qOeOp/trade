"""The release control's handoff: each admitted version is released by its own control code.

The host runs `deploy/remote/trade-release-tick`, which starts `python3 -m deploy.release tick` in
`/var/lib/trade-release/control/current`, or in the bootstrap copy `install-release.sh` put at `/opt/trade-release`
until the first handoff. A tick whose admitted `deploy-ready` revision is newer than the running control's, first and
even with a release transaction pending (deploy/release.py Release.tick), copies `/opt/trade/deploy/*.py` out of that version's service image, which CI built and `deploy-ready` pins by digest,
without running the image, then points `current` at it and ends; the launcher runs the tick again under it.

Every later version's handoff runs through this code of the version before it: keep it small and keep its
contract (`deploy.release` and `deploy.control` importable with the host's python3, exit status HANDOFF).
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys

from .durable import durable_copy, sync_directory
from .release_host import REVISION, SERVICE_REF, DockerHost


CONTROLS = "control"  # under the release state
CURRENT = "current"
HANDOFF = 3  # the exit status of a tick that handed control over: the launcher runs one more tick
NOTICED = 4  # the exit status of a tick that failed after its own notices (Notices.ended does not tell it again)
IMPORTS = ("deploy.release", "deploy.control")
CHECK = ("import importlib, sys\n"
         "root = sys.argv[1]\n"
         "sys.path.insert(0, root)\n"
         "for name in sys.argv[2:]:\n"
         "    if not importlib.import_module(name).__file__.startswith(root + '/'):\n"
         "        raise SystemExit(name + ' did not load from the staged control')\n")


def running(state: Path, code: Path = Path(__file__)) -> str | None:
    """The revision of the control this process runs: the name of its directory under `state/control`. The
    bootstrap copy has none."""
    root = code.resolve().parent.parent
    if root.parent == (state / CONTROLS).resolve() and REVISION.fullmatch(root.name):
        return root.name
    return None


def mounted(host: DockerHost, controls: Path) -> set[str]:
    """The control directories some container, running or stopped, bind mounts a file from: before 0.11
    the public entry's containers (oauth2, edge) took their settings from the version that last moved them, and the
    operator removes them by hand. A restart mounts the files again, so they are kept until no container names them."""
    containers = host.docker("ps", "-aq").split()
    if not containers:
        return set()
    # One removed since `ps` fails the call but not the others' lines: a container gone mounts nothing.
    sources = host.docker("inspect", "--format",
                          '{{range .Mounts}}{{if eq .Type "bind"}}{{println .Source}}{{end}}{{end}}', *containers,
                          check=False)
    names = set()
    for line in sources.splitlines():
        for root in {controls, controls.resolve()}:
            if line.startswith(f"{root}/"):
                names.add(line.removeprefix(f"{root}/").split("/", 1)[0])
    return names


def hand_off(host: DockerHost, target: dict, current: str | None, python: str = sys.executable) -> None:
    """Install the control code of `target`'s service image as `control/<revision>` and point `current` at it.
    Nothing it does touches a route or a release container; a failure leaves `current` where it was."""
    sha = target["revision"]
    service = target["service"]
    if not REVISION.fullmatch(sha) or not isinstance(service, str):
        raise RuntimeError("admitted control has no revision or service image")
    controls = host.state / CONTROLS
    if os.path.islink(controls / CURRENT) and os.readlink(controls / CURRENT) == sha:
        print(f"Release control {sha} is already current", flush=True)  # the installer run again
        return
    keep = {CURRENT, sha, current or "", *mounted(host, controls)}  # before any change: a failure changes nothing
    host.pull(service, SERVICE_REF, sha)  # amd64, this repository, this revision, the admitted digest
    controls.mkdir(mode=0o700, exist_ok=True)
    staged = controls / f"{sha}.new"
    shutil.rmtree(staged, ignore_errors=True)  # an interrupted handoff's copy
    staged.mkdir(mode=0o700)
    host.extract(service, staged / "image")
    modules = staged / "deploy"
    modules.mkdir()
    for path in sorted((staged / "image").iterdir()):
        if path.suffix == ".py" and path.is_file() and not path.is_symlink():
            durable_copy(path, modules / path.name)
    shutil.rmtree(staged / "image")
    sync_directory(modules)
    sync_directory(staged)
    checked = subprocess.run([python, "-I", "-B", "-c", CHECK, str(staged), *IMPORTS],
                             capture_output=True, text=True, timeout=120, check=False)
    if checked.returncode:
        raise RuntimeError("the admitted control does not import with the host's python3; keeping the current control")
    installed = controls / sha
    if installed.exists():
        shutil.rmtree(installed)  # a copy an interrupted handoff renamed but never pointed `current` at
    staged.rename(installed)
    link = controls / f"{CURRENT}.new"
    if os.path.lexists(link):
        link.unlink()
    link.symlink_to(sha)
    link.replace(controls / CURRENT)
    sync_directory(controls)
    for path in controls.iterdir():  # keep the new control, the one handing over, which is still running, and mounted ones
        if path.name not in keep:
            if path.is_symlink() or not path.is_dir():
                path.unlink()
            else:
                shutil.rmtree(path)
    print(f"Handed release control from {current or 'the bootstrap copy'} to {sha}; "
          "the next tick runs under it", flush=True)
