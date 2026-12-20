"""One installed custody authority, derived from existing protected release metadata, or a workstation's Demo-only
control's own snapshot (Local).

No environment/CLI override and no fallback from a release to a standalone root. Retained reads/STOP use
an authentic original snapshot; only new effects require current write authority.
"""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import stat
from typing import ClassVar

from deploy import live_configuration as installed, release_host
from live import configuration, inventory, release, state

STATE = Path("/var/lib/trade-release")


def unavailable():
    return state.fail("LIVE_RELEASE_UNAVAILABLE", "the installed Live authority is unavailable or does not match")


def _identity(root: Path) -> tuple[tuple[int, int], tuple[int, int]]:
    if not root.is_absolute() or root.resolve() != root or root.is_symlink():
        raise unavailable()
    directory, lock = root.lstat(), (root / "account.lock").lstat()
    if (not stat.S_ISDIR(directory.st_mode) or directory.st_mode & 0o077
            or not stat.S_ISREG(lock.st_mode) or lock.st_mode & 0o077 or lock.st_uid != directory.st_uid):
        raise unavailable()
    return (directory.st_dev, directory.st_ino), (lock.st_dev, lock.st_ino)


def path(binding: release.Binding) -> Path:
    if binding.state != STATE:  # Binding itself refuses a web_name that is no release Web
        raise unavailable()
    return STATE / "live" / binding.web_name.removeprefix(release_host.WEB) / "configuration.json"


@dataclass(frozen=True)
class _Scope:
    """A snapshot read once (`original`) with its root and lock identities: retained reads need them unchanged, a new
    effect also needs this scope's own admission and, outside maintenance, a clear container inventory."""

    config: configuration.Configuration
    original: dict
    root_identity: tuple[int, int]
    lock_identity: tuple[int, int]
    demo_only: ClassVar[bool] = False

    @property
    def root(self) -> Path:
        return self.config.root

    def _snapshot(self) -> dict:
        raise NotImplementedError

    def _admit(self, *, maintenance: bool) -> None:
        """This scope's own admission of a new effect beyond its retained snapshot."""

    def retained(self) -> None:
        """Original snapshot, directory and lock, without requiring current write ownership."""
        try:
            if self._snapshot() != self.original or _identity(self.root) != (self.root_identity, self.lock_identity):
                raise unavailable()
        except (OSError, ValueError, RuntimeError, KeyError, TypeError):
            raise unavailable() from None

    def admit_locked(self, root: Path, *, maintenance: bool = False) -> None:
        self.retained()
        if root != self.root:
            raise unavailable()
        try:
            self._admit(maintenance=maintenance)
        except (OSError, ValueError, RuntimeError, KeyError, TypeError):
            raise unavailable() from None
        if not maintenance:
            inventory.require_clear(root)

    @contextmanager
    def serialized(self, root: Path):
        if root != self.root:
            raise unavailable()
        with state.existing(root, exclusive=True) as locked:
            self.retained()
            yield locked

    @contextmanager
    def mutation(self, *, maintenance: bool = False):
        with self.serialized(self.root) as root:
            self.admit_locked(root, maintenance=maintenance)
            yield root


@dataclass(frozen=True)
class Authority(_Scope):
    binding: release.Binding

    def _snapshot(self) -> dict:
        return _release_snapshot(self.binding)

    def _admit(self, *, maintenance: bool) -> None:
        release.admission_locked(self.binding, maintenance=maintenance)


@dataclass(frozen=True)
class Local(_Scope):
    """A workstation's Demo-only control (deploy/live_demo.py, docs/plans/live-demo-local-control-20261129.zh.md): no
    release binding, its own snapshot and root, never a release state's. It admits only `demo` (control.execute
    refuses the rest, LIVE_DEMO_ONLY); with no release handover, a new effect needs only the snapshot, the root and
    its lock unchanged and the container inventory clear."""

    file: Path
    demo_only: ClassVar[bool] = True

    def _snapshot(self) -> dict:
        return installed.local_snapshot(self.file)


@dataclass(frozen=True)
class Admission(_Scope):
    """A workstation's research-only control (deploy/compose.yaml `live`): its snapshot is its own, and it admits no
    effect at all (control.execute refuses every account action, LIVE_ADMISSION_ONLY, before asking)."""

    file: Path

    def _snapshot(self) -> dict:
        return installed.admission_snapshot(self.file)

    def _admit(self, *, maintenance: bool) -> None:
        raise unavailable()


def _release_snapshot(binding: release.Binding) -> dict:
    file = path(binding)
    return installed.snapshot(file, file.parent / "socket/control.sock")


def _load(read: Callable[[], dict], config: configuration.Configuration | None) -> tuple[
        configuration.Configuration, dict, tuple[int, int], tuple[int, int]]:
    """A scope's fields from the snapshot `read` returns, read once; it must equal `config` when one is given."""
    try:
        value = read()
        found = configuration.parse(value)
        if config is not None and found != config:
            raise unavailable()
        return found, value, *_identity(found.root)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        raise unavailable() from None


def local(file: Path, config: configuration.Configuration | None) -> Local:
    """The Demo-only snapshot `file`, read once; it must equal `config` when one is given."""
    return Local(*_load(lambda: installed.local_snapshot(file), config), file)


def retained(config: configuration.Configuration | None,
             binding: release.Binding | None) -> Authority | Local:
    """The binding's installed snapshot, read once; it must equal `config` when one is given. Without a binding, only
    the Demo-only snapshot beside `config`'s root (Local) gives authority."""
    if binding is None:
        if config is None:
            raise unavailable()
        return local(config.root.parent / "configuration.json", config)
    return _installed(config, binding)


def _installed(config: configuration.Configuration | None, binding: release.Binding) -> Authority:
    return Authority(*_load(lambda: _release_snapshot(binding), config), binding)


def from_file(file: Path, binding: release.Binding | None) -> Authority | Local | Admission:
    if binding is None:
        if installed.read_object(file).get("format") == installed.ADMISSION:
            return Admission(*_load(lambda: installed.admission_snapshot(file), None), file)
        return local(file, None)
    return _bound(file, binding)


def _bound(file: Path, binding: release.Binding) -> Authority:
    if file != path(binding):
        raise unavailable()
    return _installed(None, binding)


def inspection(file: Path) -> Authority:
    """Host release already holds the account lock; do not acquire it in its helper."""
    try:
        return _bound(file, release.Binding(STATE, release_host.WEB + file.parent.name))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        raise unavailable() from None
