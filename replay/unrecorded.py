"""Replays that are no trial (replay.entry): `Unrecorded`, what one takes, and `replay_unrecorded`, which runs it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
import hashlib
from pathlib import Path
import re
import time

from registration import inputs as registration_inputs, runner as registration_runner, seams as registration_seams, warmup
from replay import entry, seams
from runtime import container
from runtime.identity import LAYOUT
from shared import paths
from shared.errors import Refusal


@dataclass(frozen=True, kw_only=True)
class Unrecorded:
    """What a replay that is no trial replays, and how: a source's class on the image `runtime`, by the runner
    arguments `argv`, on `market` at market day `at`. `name` prefixes the stage containers; `membership_end` is where
    the strategy's membership ends (registration.inputs.market_inputs), `terms_day` the market day of its contract terms (a Live run's own,
    market.export_catalogs), `settlements` the contracts its Paper run settled, `notices` when its run
    gave each contract's PRE_CLOSE (the same), `bars` its run's own one-minute bars (the same); each stage's memory limit is `memory` bytes (default runtime.container.STAGE_MEMORY) and
    `timeout` the seconds the stages have together."""
    market: Mapping
    at: str | None
    source: bytes
    entry_class: str
    runtime: str
    argv: list[str]
    name: str
    timeout: float | None = None
    membership_end: int | None = None
    memory: int | None = None
    terms_day: str | None = None
    settlements: Mapping[str, tuple[int, str]] | None = None
    notices: Mapping[str, int] | None = None
    bars: Mapping[str, Mapping[int, Mapping | None]] | None = None

    def deadline(self) -> float | None:
        return None if self.timeout is None else time.monotonic() + self.timeout

    def export(self) -> dict:
        """Its inputs, exported fresh, so that they go with it (registration.inputs.cleanup): on the Paper host the
        temporary directory persists."""
        given = registration_runner.runner_inputs(list(self.argv))
        return registration_inputs.market_inputs(
            self.market, self.at, given["window"], given["selection"], given.get("lifecycle_bundle"), True, None,
            membership_end=self.membership_end, terms_day=self.terms_day, settlements=self.settlements, notices=self.notices,
            bars=self.bars, tracks=given["tracks"], klines=lambda: warmup.declared_klines(
                registration_seams.current.resolve_runtime(self.runtime), [(self.source, self.entry_class)]))

    def inspect(self, identity: Mapping, exported: Mapping) -> Mapping:
        return registration_seams.current.inspect_runtime(identity, list(self.argv), exported, None,
                                                          held(self.memory))

    def prepare(self, output: Path, identity: Mapping, inspection: Mapping, exported: Mapping) -> tuple[list[str], list]:
        """Its working directory `output` (replay.entry._prepare): (runner argv, runner mounts)."""
        return entry._prepare(output, self.source, self.entry_class, hashlib.sha256(self.source).hexdigest(), identity,
                              inspection, exported, self.argv)[1:]


def replay_unrecorded(given: Unrecorded, output: Path) -> dict:
    """Replay `given` into `output` (a new temporary directory) as every replay does (pinned image, exported
    inputs, probed configuration, coverage receipt, runner and auditor), but as no trial: nothing reaches a
    ledger. crosscheck.comparison calls it (`paper compare`, `live compare` and Live's daily comparison), whose
    source, image, contracts and window come from a Paper or Live run's declaration (user decision 2026-10-26), and
    live.wallet_replay, with a sealed run's window on a Live run's contracts and balance. A stage killed below the whole memory
    limit is replayed again at once at it, into `output`-full, as a research history test's segment is
    (replay.history). SIGTERM stops the running stage as SIGINT does."""
    try:
        return _unrecorded(given, output)
    except Refusal as exc:
        if exc.code != "STAGE_MEMORY_LIMIT" or given.memory is None or given.memory >= container.STAGE_MEMORY_BYTES:
            raise
    return _unrecorded(replace(given, memory=None), output.with_name(output.name + "-full"))


def held(memory: int | None) -> container.Held:
    """What the containers of an unrecorded replay whose stages are limited to `memory` bytes run in: the room no place
    has, at that limit. It holds no reservation and waits for none, and every place counts it."""
    return container.Held(container.UNRECORDED, container.STAGE_MEMORY_BYTES if memory is None else memory)


def _unrecorded(given: Unrecorded, output: Path) -> dict:
    output = paths.temporary_path(output)
    identity = registration_seams.current.resolve_runtime(given.runtime)
    with seams.stopping():
        exported = None
        try:
            exported = given.export()
            argv, mounts = given.prepare(output, identity, given.inspect(identity, exported), exported)
            deadline = given.deadline()
            native_exit = unrecorded_stage(given, output, identity, "native", mounts, argv, deadline)
            return audited(given, output, identity, native_exit, deadline)
        finally:
            registration_inputs.cleanup(exported)


def unrecorded_stage(given: Unrecorded, output: Path, identity: Mapping, stage: str, mounts: list, argv: list[str],
                     deadline: float | None) -> int:
    """Run one stage (native or audit) of an unrecorded replay in `output` to its end; its exit code."""
    left = None if deadline is None else max(1.0, deadline - time.monotonic())
    named = re.sub(r"[^A-Za-z0-9_.-]", "-", f"{given.name}-{stage}")
    module = LAYOUT["runner_module" if stage == "native" else "audit_module"]
    command = seams.current.container_command(identity, entry._inputs(identity, mounts, named), module, list(argv), named,
                                              memory=given.memory, held=held(given.memory))
    try:
        return entry._stage(command, named, output, stage, left, given.timeout)
    except seams.MemoryLimit as exc:
        raise entry._memory_refusal(stage, exc, "not_written", given.memory) from exc


def audited(given: Unrecorded, output: Path, identity: Mapping, native_exit: int | None,
            deadline: float | None) -> dict:
    """An unrecorded replay's result: its reports in `output` (with every report present) audited."""
    audit_exit = (unrecorded_stage(given, output, identity, "audit", *entry._audit_stage(output), deadline)
                  if entry._reports_complete(output) else None)
    found = entry.audit_problems(output, native_exit, audit_exit)
    return {"status": "passed" if not found else "invalid", "problems": found, "path": str(output)}
