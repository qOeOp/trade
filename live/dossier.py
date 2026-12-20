"""A Live run's research material (docs/plans/remote-execution-ssh-20261220.zh.md §4.2): what preparation reads from
the research ledger and the market directory. One function builds it wherever it is read: a full control (a
workstation's, or a release host's that is not execution only) builds and stages it itself (runs.stage), and the
workstation builds it for an execution-only control, which has no ledger or market directory and stages it after
checking what it can (stage). Either keeps it whole in the run's inputs/dossier.json."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import re

from ledger import db, strategies
from shared.errors import Refusal
from live import admission, configuration, state

FIELDS = frozenset({"research_at", "candidate", "source", "source_text", "universe", "market", "runtime", "leverage",
                    "evidence", "history"})
# An execution-only control refuses material whose market day is older than this before today, UTC: a stale market
# directory on the workstation must not open positions on an earlier month's contracts (LIVE_MARKET_TERMS).
MARKET_DAYS = 2
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


def candidate(research: db.LedgerProfile, research_at: str, ref: str) -> dict:
    """The candidate at research_at; Live runs its own source and nothing else (no adapted file)."""
    from live import runs
    with db.read_as_of(research, research_at) as reader:
        return runs.runnable(reader, ref)


def market_terms(market_root: Path, symbols: list[str]) -> dict:
    """The market's latest market day and each contract's terms there, which the runner compares with exchangeInfo
    before each entry (TERMS_CHANGED)."""
    from market import files, instrument
    try:
        opened = files.open_market({"root": str(market_root)}, "reader")
        market_day = files.resolve_day(opened, None)
        return {"market_day": market_day,
                "terms": {symbol: instrument.terms(opened, market_day, symbol) for symbol in symbols}}
    except Refusal as exc:
        raise state.fail("LIVE_MARKET_TERMS", exc.message) from None


def build(research: db.LedgerProfile, research_at: str, found: dict, symbols: list[str], universe: dict, runtime: str,
          inspection: dict, describe: list[str], leverage: str, market_root: Path, rescaled: Callable,
          image_ref: str) -> dict:
    """The material of a run of the candidate `found` (candidate(), read first: an unloadable source is refused
    before any image is probed) at research_at on `symbols` with membership `universe` at `leverage`: its source, its
    closing history test (admission.unfalsified, which refuses one it did not pass), the replays that back it on the
    execution image `runtime`, whose --describe probe (`describe`) reported `inspection` (runs._evidence, with
    `rescaled`'s replays at a wallet on `image_ref`), and the market's terms."""
    from live import runs
    history = admission.unfalsified(research, research_at, found["source_sha256"], market_root)
    wallet = (rescaled(found["source_sha256"], symbols), image_ref)
    evidence = runs._evidence(research, research_at, found["source_sha256"], symbols, inspection, describe, leverage,
                              wallet)
    return {"research_at": research_at, "candidate": {name: found[name] for name in ("strategy_id", "revision")},
            "source": {name: found[name] for name in ("source_sha256", "entry_class")},
            "source_text": found["source"].decode(), "universe": universe, "market": market_terms(market_root, symbols),
            "runtime": runtime, "leverage": leverage, "evidence": evidence,
            "history": {"state": "passed", "line": history["line"], "judged_on": history["judged_on"]}}


def _shaped(value) -> bool:
    if not isinstance(value, dict) or set(value) != FIELDS:
        return False
    found, source, market, history = value["candidate"], value["source"], value["market"], value["history"]
    return (isinstance(value["research_at"], str) and bool(db.COMMIT_HASH.fullmatch(value["research_at"]))
            and isinstance(found, dict) and set(found) == {"strategy_id", "revision"}
            and isinstance(found["strategy_id"], str) and type(found["revision"]) is int
            and isinstance(source, dict) and set(source) == {"source_sha256", "entry_class"}
            and isinstance(source["source_sha256"], str) and bool(configuration.DIGEST.fullmatch(source["source_sha256"]))
            and isinstance(source["entry_class"], str) and isinstance(value["source_text"], str)
            and isinstance(value["universe"], dict) and isinstance(value["runtime"], str)
            and isinstance(market, dict) and set(market) == {"market_day", "terms"}
            and isinstance(market["market_day"], str) and bool(DAY.fullmatch(market["market_day"]))
            and isinstance(market["terms"], dict)
            and isinstance(history, dict) and set(history) == {"state", "line", "judged_on"}
            and isinstance(value["evidence"], list) and all(_backing(row) for row in value["evidence"]))


def _backing(row) -> bool:
    if not isinstance(row, dict) or set(row) != {"trial_id", "starting_balance_usdt", "image_ref"}:
        return False
    try:
        balance = Decimal(row["starting_balance_usdt"])
    except (InvalidOperation, TypeError):
        return False
    return (type(row["trial_id"]) is int and isinstance(row["image_ref"], str) and isinstance(row["starting_balance_usdt"], str)
            and balance.is_finite() and balance > 0)


def check(value, ref: str, symbols: list[str], leverage: str, runtime: str, now: datetime) -> dict:
    """What an execution-only control can check of material it did not read: its shape, and that it is of candidate
    `ref` on `symbols` at `leverage`, the request's (LIVE_CONFIG), that its source
    loads (LIVE_SOURCE_MISSING) and is the one it names, and that it backs a run on this control's execution image
    (LIVE_IDENTITY_CHANGED), that its closing history test passed (LIVE_CANDIDATE_FALSIFIED, LIVE_HISTORY_UNDECIDED)
    and that its market day is at most MARKET_DAYS old (LIVE_MARKET_TERMS); that its membership is of the run's
    contracts, which staging reads as the runner will (LIVE_UNIVERSE)."""
    if (not _shaped(value) or set(value["market"]["terms"]) != set(symbols) or value["leverage"] != leverage
            or f"{value['candidate']['strategy_id']}@{value['candidate']['revision']}" != ref):
        raise configuration.fail()
    membership = value["universe"].get("membership")
    if not isinstance(membership, dict) or set(membership) != set(symbols):
        raise state.fail("LIVE_UNIVERSE", "the material's membership is not of the run's contracts")
    source = value["source_text"].encode()
    try:
        strategies.check_source(source, value["source"]["entry_class"])
    except Refusal as exc:
        raise state.fail("LIVE_SOURCE_MISSING", f"the material's source does not load ({exc.code})") from None
    if hashlib.sha256(source).hexdigest() != value["source"]["source_sha256"]:
        raise state.fail("LIVE_IDENTITY_CHANGED", "the material's source is not the source it names")
    if value["runtime"] != runtime:
        raise state.fail("LIVE_IDENTITY_CHANGED", "the material backs a run on another execution image")
    if value["history"]["state"] == "falsified":
        raise state.fail("LIVE_CANDIDATE_FALSIFIED", "the material's closing history test failed this candidate")
    if value["history"]["state"] != "passed":
        raise state.fail("LIVE_HISTORY_UNDECIDED", "the material's closing history test did not decide this candidate")
    oldest = (now - timedelta(days=MARKET_DAYS)).astimezone(UTC).date().isoformat()
    if value["market"]["market_day"] < oldest:
        raise state.fail("LIVE_MARKET_TERMS", f"the material's market day {value['market']['market_day']} is older "
                                              f"than {oldest}; update the workstation's market directory")
    return value


def review(directory: Path, manifest: dict) -> dict:
    """An execution-only control's review before preflight: the run's own inputs, its source checked against the hash
    it was prepared with (there is no ledger to read the candidate from)."""
    if hashlib.sha256((directory / "inputs" / "strategy.py").read_bytes()).hexdigest() != manifest["source"]["source_sha256"]:
        raise state.fail("LIVE_IDENTITY_CHANGED", "the prepared source is not this run's")
    source = manifest["source"]
    return {"research_at": manifest["research_at"], "candidate": manifest["candidate"],
            "source_sha256": source["source_sha256"], "entry_class": source["entry_class"],
            "image_ref": manifest["runtime"]["image_ref"], "evidence": manifest["evidence"]}
