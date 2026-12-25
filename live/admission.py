"""Live admission's research checks that preparation (live.dossier.build) makes, and the replay code a replay
or Paper run must share with the execution image to back a run."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from ledger import db
from live import state
from runtime import image
from shared.errors import Refusal

# What --describe reports of the replay closure: equal values mean the same replay code (R2, user 2026-11-12).
REPLAY_CODE = ("source_files_sha256", "audit_source_sha256", "dependency_lock_sha256")


class Probe(NamedTuple):
    """An execution image: its identity, and what its --describe probe (`argv`) reported of it."""
    identity: dict
    inspection: dict
    argv: list[str]

    @property
    def replay_code(self) -> dict:
        return {name: self.inspection[name] for name in REPLAY_CODE}


def replay_code(image_ref: str, runner_args: list[str]) -> dict | None:
    """The replay code (REPLAY_CODE) an image's --describe probe reports, or None for an image that cannot be read
    now (it backs nothing)."""
    try:
        found = image.inspect_runtime(image.resolve(image_ref), runner_args)
    except Refusal:
        return None
    return {name: found[name] for name in REPLAY_CODE}


def instruments(reader: db.ReadConnection, source_sha256: str) -> dict[int, set[str]]:
    """Each trial of this source's set of instrument symbols."""
    found: dict[int, set[str]] = {}
    for trial_id, symbol in reader.rows("SELECT i.trial_id, i.symbol FROM trial_instrument i "
                                        "JOIN trial t ON t.trial_id = i.trial_id WHERE t.source_sha256 = %s",
                                        (source_sha256,)):
        found.setdefault(trial_id, set()).add(symbol)
    return found


def leverage(capture: object) -> object | None:
    """The leverage a run's capture (ledger.execution.read_captures) traded at, its effective configuration's; None for
    an unreadable capture (a Refusal) or a configuration without one."""
    if not isinstance(capture, dict):
        return None
    try:
        return capture["input_coverage"]["effective_config"]["account"]["default_leverage"]
    except (KeyError, TypeError):
        return None


def unfalsified(research: db.LedgerProfile, research_at: str, source_sha256: str, market_root: Path) -> dict:
    """Live runs only a candidate its line's closing history test decided passes the closing rule, read at
    research_at with the test planned on the market directory `market_root` (report.history.require_unfalsified;
    20261120-06, user 2026-11-21): LIVE_CANDIDATE_FALSIFIED for one it judged failing, LIVE_HISTORY_UNDECIDED for one
    it has not decided. Returns {line, judged_on} of the line that judged it passing."""
    from report import history as closing
    with db.read_as_of(research, research_at) as reader:
        try:
            return closing.require_unfalsified(reader, source_sha256, market(market_root))
        except Refusal as exc:
            if exc.code in ("CANDIDATE_FALSIFIED", "HISTORY_UNDECIDED"):
                raise state.fail(f"LIVE_{exc.code}", exc.message) from None
            raise


def history(research: db.LedgerProfile, research_at: str, source_sha256: str, market_root: Path) -> dict:
    """The decision unfalsified() refuses on, for the launch page to show before preparation
    (report.history.decision): {state: passed | falsified | undecided, line, candidate, judged_on, missing}."""
    from report import history as closing
    with db.read_as_of(research, research_at) as reader:
        return closing.decision(source_sha256, closing.tested_lines(reader, source_sha256, market(market_root)))


def market(market_root: Path) -> dict:
    """The market profile of the directory Live mounts, named as the replay's inputs need it (registration.seams.Market):
    the closing history test, the daily comparison and the replay at a wallet read it."""
    return {"name": "live", "holds": "market", "root": str(market_root)}


def describe(symbols: list[str]) -> list[str]:
    """The runner arguments of the execution image's --describe probe, which reports its replay code."""
    return ["--market-root", "/unused", "--market-day", "live", "--symbols", *symbols,
            "--start", "2026-01-01T00:00:00Z", "--end", "2026-01-02T00:00:00Z"]
