"""Registration's seams: runtime images (`runtime.image`), the product checkout, market reads and export
(`market`), and stand-ins for economic-evidence qualification (`registration.availability` when none is set). What registration and replay
do with them (runner arguments, the checkout's git gates) is `registration.runner`.

`current` holds the implementations in force; tests swap them with `use(...)` (stand-in images, checkouts,
markets and qualification). Nothing here is reimplemented.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date
import functools
from pathlib import Path
import subprocess
import uuid

from runtime import container
from runtime.identity import IDENTITY_FIELDS
from shared import paths
from shared.errors import Refusal
from shared.refusals import refuse


# Runtime (runtime.resolve, runtime.inspect_runtime, runtime.planned, runtime.declared_warmup, runtime.require_ci_build,
# runtime.require_main_build); in a product image the paired runtime stands for CI's and main's (runtime.pairing)


def _resolve_runtime(reference: str | None) -> dict:
    from runtime import image, pairing
    if reference is None and pairing.in_image():  # the image's default is its paired runtime, not the main tag
        reference = pairing.paired()
    return image.resolve(reference)


def probe_memory(runner_argv: list[str], inputs: Mapping) -> int:
    """The memory limit in bytes of the identity probe that reads these exported inputs
    (runtime.container.probe_memory), never more than a replay of them reserves (replay.entry.reserved)."""
    from registration import runner
    given = runner.runner_inputs(list(runner_argv))
    window, tracks = given["window"], given["tracks"]
    return container.probe_memory(len(inputs["symbols"]), runner.busiest_day(inputs, tracks),
                                  -((window["start"] - window["end"]) // runner.DAY_NS),
                                  len(set(container.SIGNAL_TABLES).intersection(tracks)))


def _mounted(identity: dict, runner_argv: list[str], inputs: Mapping) -> tuple[dict, list[str], list]:
    """(the pinned identity, the container arguments, the mounts) of a container that reads these inputs. It opens every
    file of the export, so on Docker Desktop it reads the export's inputs volume, as the stages do (runtime.inputs, #6053),
    not its bind mount; a volume that cannot be filled (a full Docker disk) is refused RUNTIME_UNAVAILABLE."""
    from registration import runner
    from runtime import inputs as runtime_inputs
    pinned = {key: identity[key] for key in IDENTITY_FIELDS}
    argv, mounts = runner.container_runner_args(list(runner_argv), inputs)
    name = f"runtime-inputs-{uuid.uuid4().hex}"
    try:
        return pinned, argv, [(runtime_inputs.mounted(pinned, host, name) if target == runner.MARKET_ROOT else host, target,
                               readonly) for host, target, readonly in mounts]
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        raise refuse("RUNTIME_UNAVAILABLE", f"the export could not be copied into a Docker volume: {exc}",
                     missing=("docker",)) from exc


def _inspect_runtime(identity: dict, runner_argv: list[str], inputs: Mapping, limit: int | None = None,
                     held: container.Held | None = None) -> dict:
    """The probe report for the container arguments of these inputs (`_mounted`). Its memory limit is what an
    export of its size takes (`probe_memory`), at most `limit`, its stages' own when they are given less (a history
    segment's): it runs inside the room `held` for its replay (#6254)."""
    from runtime import image
    pinned, argv, probed = _mounted(identity, runner_argv, inputs)
    memory = probe_memory(runner_argv, inputs)
    # The membership's bytes enter the configuration; the probe reads the market so an unreadable export refuses here.
    return image.inspect_runtime(pinned, argv, probed, memory if limit is None else min(memory, limit), held)


def _planned(identity: dict, runner_argv: list[str], inputs: Mapping, sources: list[tuple[bytes, str]],
             held: container.Held | None = None) -> list[tuple[str, str] | None]:
    """What the runner of the image says to a replay of each (source, entry class) over these inputs, before any: None, or
    the (code, text) it would refuse it with (runtime.image.planned)."""
    from runtime import image
    pinned, argv, mounts = _mounted(identity, runner_argv, inputs)
    return image.planned(pinned, argv, sources, mounts, held)


def _probe_runtime(identity: dict, argv: list[str]) -> dict:
    """The probe report for container arguments that mount nothing (no --universe or --lifecycle-bundle)."""
    from runtime import image
    return image.inspect_runtime({key: identity[key] for key in IDENTITY_FIELDS}, argv)


def _declared_warmup(identity: dict, source: bytes, entry_class: str) -> dict[str, int]:
    from runtime import image
    return image.declared_warmup({key: identity[key] for key in IDENTITY_FIELDS}, source, entry_class)


def _declared_metrics(identity: dict, source: bytes, entry_class: str) -> str:
    from runtime import image
    return image.declared({key: identity[key] for key in IDENTITY_FIELDS}, source, entry_class)[1]


def _build_identity(identity: dict) -> dict:
    fields = (*IDENTITY_FIELDS, *(("build_revision",) if identity.get("build_revision") else ()))
    return {key: identity[key] for key in fields}


def _require_ci_build(identity: dict, inspection: dict) -> str:
    from runtime import image, pairing
    if pairing.in_image():
        return pairing.require_paired(_build_identity(identity))
    return image.require_ci_build(_build_identity(identity), inspection)


def _require_main_build(identity: dict, inspection: dict) -> str:
    from runtime import image, pairing
    if pairing.in_image():
        return pairing.require_paired(_build_identity(identity))
    return image.require_main_build(_build_identity(identity), inspection)


def _checkout() -> Path:
    return paths.REPOSITORY


# Market (market.resolve_day, market.membership_path, market.export_catalogs, market.validate_lifecycle)

class Market:
    """The market directory behind the registration interface, named by its profile's name: each method one
    designed market function, its refusals in the registration codes."""

    def __init__(self, profile: dict):
        self.profile = profile
        self.name = profile["name"]

    def _open(self):
        from market import files
        return files.open_market(self.profile, "reader")

    def resolve_day(self, at: str | None) -> str:
        from market import files
        try:
            return files.resolve_day(self._open(), at)
        except Refusal as exc:
            raise refuse("MARKET_DAY_UNRESOLVED", f"market reference {at!r} did not resolve ({exc.code})",
                         missing=(str(at),)) from exc

    def _freshness(self, market_day: str) -> dict:
        from market import read
        try:
            return read.freshness(self.profile, market_day)
        except Refusal as exc:
            raise refuse("MARKET_DAY_UNRESOLVED", f"market day {market_day} has no complete day ({exc.code})",
                         missing=(str(market_day),)) from exc

    def days(self, market_day: str):
        """(first day of the market's first universe month, latest complete UTC day) at `market_day`."""
        found = self._freshness(market_day)
        return date.fromisoformat(found["universe_months"][0] + "-01"), found["latest_complete_day"]

    def universe_rule(self, market_day: str) -> str:
        from market import universe
        return universe.rule_of(self._open(), market_day)

    def universe_month(self, market_day: str) -> list[tuple[str, str]]:
        from market import universe
        found = universe.months_of(self._open(), market_day)
        return [(month.isoformat()[:7], symbol) for month, symbol in found]

    def track_months(self, market_day: str, table: str) -> list[tuple[str, str]]:
        from market import files
        return files.track_months(self._open(), market_day, table)

    def klines_unimported(self, market_day: str, end_ms: int, symbols: list[str], intervals=None) -> dict[str, list[date]]:
        """market.klines.unimported, of the intervals a market keeps unasked unless others are given."""
        from market import klines
        return klines.unimported(self._open(), market_day, end_ms, klines.PREPARED if intervals is None else intervals, symbols)

    def listed_day(self, market_day: str, symbol: str) -> date | None:
        from market import coverage
        return coverage.listed_day(self._open(), market_day, symbol)

    def membership_path(self, market_day: str, window_end: int) -> dict:
        from market import universe
        try:
            return universe.membership_path(self._open(), market_day, window_end)
        except Refusal as exc:
            if exc.code != "UNIVERSE_EMPTY_AT_DAY":
                raise
            raise refuse("UNIVERSE_EMPTY", exc.message, missing=exc.missing) from exc

    def export_catalogs(self, market_day: str, symbols: list[str], start_ns: int, end_ns: int, episodes, lifecycle_files,
                        fresh: bool, *, root: Path | None = None, tracks: tuple[str, ...] = (), split_halts: bool = True,
                        terms_day: str | None = None, settlements=None, notices=None, bars=None) -> dict:
        """{root, receipts}; under `root` a cached export lies in the cache's own directory, as under the temporary one."""
        from market import export
        if root is not None and not fresh:
            root = root / export.default_cache().name
        done = export.export_catalogs(self.profile, market_day, symbols, start_ns, end_ns, episodes, lifecycle_files,
                                      fresh, root, tracks=tracks, split_halts=split_halts, terms_day=terms_day,
                                      settlements=settlements, notices=notices, bars=bars)
        return {"root": Path(done["root"]), "receipts": done["receipts"]}

    def trade_halts(self, market_day: str) -> dict[str, list[tuple[int, int | None]]]:
        """market.trade_halts of every contract the universe held through `market_day`."""
        from market import export, history, universe
        from shared import pools
        market = self._open()
        symbols = sorted({symbol for _, symbol in universe.months_of(market, market_day)})
        # As many of an export's workers as the container's memory holds (#5929, #6182).
        with pools.room(export.SCAN_MEMORY, export.usable_workers(), "the halts scan") as count, \
                pools.worker_pool(count, computes=True) as pool:
            return history.trade_halts(market, market_day, symbols, pool)

    def validate_lifecycle(self, body: dict, market_day: str, files: Mapping[str, bytes]) -> dict:
        """market.validate_lifecycle (LIFECYCLE_INPUT)."""
        from market import lifecycle
        return lifecycle.validate_lifecycle(body, market_day, files)


def coverage(market, market_day: str) -> dict:
    """What ledger.lines.run_covered reads of `market` (a Market) at `market_day`: `members`, its universe
    (YYYY-MM, symbol) rows, `tracks(table)`, the months a contract table holds, and `listed(symbol)`, the first day
    a contract traded before its first universe month (each read once)."""
    return {"members": market.universe_month(market_day),
            "tracks": functools.cache(lambda table: market.track_months(market_day, table)),
            "listed": functools.cache(lambda symbol: market.listed_day(market_day, symbol))}


@dataclass(frozen=True)
class Seams:
    resolve_runtime: Callable[[str | None], dict]
    inspect_runtime: Callable[..., dict]
    planned: Callable[..., list[tuple[str, str] | None]]
    probe_runtime: Callable[[dict, list[str]], dict]
    declared_warmup: Callable[[dict, bytes, str], dict[str, int]]
    declared_metrics: Callable[[dict, bytes, str], str]
    require_ci_build: Callable[[dict, dict], str]
    require_main_build: Callable[[dict, dict], str]
    checkout: Callable[[], Path]
    market: Callable[[dict], Market]
    # Economic-evidence qualification (registration.require, registration.assess); None is
    # registration.availability's own, which reads this module's checkout and so cannot be named here.
    qualification_require: Callable[[object, Mapping], dict] | None
    qualification_assess: Callable[..., dict] | None


DEFAULT = Seams(resolve_runtime=_resolve_runtime, inspect_runtime=_inspect_runtime, planned=_planned,
                probe_runtime=_probe_runtime,
                declared_warmup=_declared_warmup, declared_metrics=_declared_metrics, require_ci_build=_require_ci_build, require_main_build=_require_main_build, checkout=_checkout,
                market=Market, qualification_require=None, qualification_assess=None)
current = DEFAULT


@contextmanager
def use(**overrides) -> Iterator[Seams]:
    """Replace some implementations for the duration of the block (tests)."""
    global current
    previous = current
    current = replace(current, **overrides)
    try:
        yield current
    finally:
        current = previous
