"""A Live run's research material (docs/plans/remote-execution-ssh-20261220.zh.md §4.2): what preparation reads from
the research ledger and the market directory. One function builds it wherever it is read: a full control (a
workstation's, or a release host's that is not execution only) builds and stages it itself, and the workstation builds
it for an execution-only control, which has no ledger or market directory and stages it after checking what it can
(check). Either stages it the same way (runs.stage): its source, membership and manifest. Its
closing history verdict is checked here and kept nowhere, as a full control keeps it nowhere."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import re
from typing import Any

from ledger import db, strategies
from runtime import image, pairing
from shared.errors import Refusal
from live import admission, configuration, state

FIELDS = frozenset({"research_at", "candidate", "source", "source_text", "universe", "market", "runtime", "leverage",
                    "evidence", "history"})
# An execution-only control refuses material whose market day is older than this before today, UTC: a stale market
# directory on the workstation must not open positions on an earlier month's contracts (LIVE_MARKET_TERMS).
MARKET_DAYS = 2
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


# The refusals of ledger.strategies.read_runnable that say the reference names no candidate a run can load.
NOT_RUNNABLE = frozenset({"BAD_REF", "UNKNOWN_CANDIDATE", "SOURCE_SIZE", "ENTRY_CLASS_INVALID", "SOURCE_SYNTAX",
                          "ENTRY_CLASS_NOT_UNIQUE"})


def runnable(reader: db.LedgerConnection, candidate: str) -> dict:
    """The candidate on the reader's commit whose source loads (ledger.strategies.read_runnable), as Paper takes it;
    LIVE_SOURCE_MISSING when it is absent there or its source does not load."""
    try:
        return strategies.read_runnable(reader, candidate)
    except Refusal as exc:
        if exc.code in NOT_RUNNABLE:
            raise state.fail("LIVE_SOURCE_MISSING", f"{candidate} is no runnable candidate here ({exc.code})") from None
        raise


def candidate(research: db.LedgerProfile, research_at: str, ref: str) -> dict:
    """The candidate at research_at; Live runs its own source and nothing else (no adapted file)."""
    with db.read_as_of(research, research_at) as reader:
        return runnable(reader, ref)


def evidence(research: db.LedgerProfile, research_at: str, source_sha256: str, symbols: list[str],
              probe: admission.Probe, leverage: str, rescaled: Sequence[dict] = ()) -> list[dict]:
    """The replays at research_at that back running this source live: on exactly Live's instruments, in the bars
    environment, either a passed sealed run or a completed explore whose audit passed (`replay explore` of the
    candidate at the wallet's balance) trading only inside the window of a research trial of this source in any
    environment (a window it already saw: no new exposure, no holdout spent), on an image whose replay code
    (admission.REPLAY_CODE) equals this execution image's (`probe`). A sealed run on other replay code still counts through an
    explore that reproduces it on matching code. Only replays at `leverage` (their effective configuration's) back a run at it (re-judge C-083).
    `rescaled`: the control's passed replays at a wallet on this execution image, on Live's instruments (live.wallet_replay),
    in bars, of a passed sealed run on any instruments and in either environment (#7050)."""
    from ledger import execution
    from registration import reproduction
    with db.read_as_of(research, research_at) as reader:
        rows = reader.dicts("SELECT t.trial_id, t.purpose, t.execution, t.image_ref, t.starting_balance, t.trade_start, "
                            "t.trade_end, r.status FROM trial t LEFT JOIN run r ON r.trial_id = t.trial_id "
                            "WHERE t.source_sha256 = %s ORDER BY t.trial_id", (source_sha256,))
        instruments = admission.instruments(reader, source_sha256)
        seen = [(row["trade_start"], row["trade_end"]) for row in rows if row["purpose"] == "research"]
        backing = []
        for row in rows:
            if row["execution"] != "bars" or instruments.get(row["trial_id"]) != set(symbols):
                if row["status"] != "passed" or all(item["trial_id"] != row["trial_id"] for item in rescaled):
                    continue
                images = []  # its own replay backs nothing here, only the control's on these instruments in bars
            elif row["status"] == "passed":
                images = [row["image_ref"], *(item["image_ref"]
                                              for item in reproduction.reproductions(reader, row["trial_id"]))]
            elif (row["purpose"] == "explore"
                  and any(start <= row["trade_start"] and row["trade_end"] <= end for start, end in seen)
                  and reproduction.fingerprint_hash(execution.read_capture(reader, row["trial_id"])) is not None):
                images = [row["image_ref"]]
            else:
                continue
            backing.append((row, images))
        captures: dict[int, Any] = execution.read_captures(reader, [row["trial_id"] for row, _ in backing], listing=True)
    described: dict[str, bool] = {}

    def same_code(image_ref: str) -> bool:
        if image_ref not in described:
            described[image_ref] = admission.replay_code(image_ref, probe.argv) == probe.replay_code
        return described[image_ref]

    result = []
    for row, images in backing:
        traded = admission.leverage(captures.get(row["trial_id"]))
        if traded is None:  # an unreadable capture or a configuration without a leverage backs nothing
            continue
        matching = next((ref for ref in dict.fromkeys(images) if same_code(ref)), None)
        if matching is not None and leverage == traded:
            balance = format(Decimal(row["starting_balance"]).normalize(), "f")
            result.append({"trial_id": row["trial_id"], "starting_balance_usdt": balance, "image_ref": matching})
        if row["status"] == "passed" and leverage == traded:  # {trial_id, starting_balance_usdt} each (live.wallet_replay.ask)
            result += [{**item, "image_ref": probe.identity["image_ref"]} for item in rescaled
                       if item["trial_id"] == row["trial_id"]]
    return result


def replay_evidence(research: db.LedgerProfile, research_at: str, source_sha256: str, symbols: list[str],
                    runtime: str, leverage: str) -> list[dict]:
    """The replays a preparation would record for this source at `leverage` (evidence), read ahead so the page can
    show them before a run is prepared. Read only; preparation still checks again and refuses as before."""
    identity, argv = image.resolve(runtime), admission.describe(symbols)
    probe = admission.Probe(identity, image.inspect_runtime(identity, argv), argv)
    return evidence(research, research_at, source_sha256, symbols, probe, leverage)


def market_terms(market_root: Path, symbols: list[str]) -> dict:
    """The market's latest market day and each contract's terms there, which the runner compares with exchangeInfo
    at the first start (TERMS_CHANGED)."""
    from market import files, instrument
    try:
        opened = files.open_market({"root": str(market_root)}, "reader")
        market_day = files.resolve_day(opened, None)
        return {"market_day": market_day,
                "terms": {symbol: instrument.terms(opened, market_day, symbol) for symbol in symbols}}
    except Refusal as exc:
        raise state.fail("LIVE_MARKET_TERMS", exc.message) from None


def build(research: db.LedgerProfile, research_at: str, found: dict, symbols: list[str], universe: dict, runtime: str,
          probe: admission.Probe, leverage: str, market_root: Path,
          rescaled: Callable[[str, list[str]], Sequence[dict]] = lambda *_: ()) -> dict:
    """The material of a run of the candidate `found` (candidate(), read first: an unloadable source is refused
    before any image is probed) at research_at on `symbols` with membership `universe` at `leverage`: its source, its
    closing history test (admission.unfalsified, which refuses one it did not pass), the replays that back it on the
    execution image `runtime` (`probe`; evidence(), with `rescaled`'s replays at a wallet), and the market's terms."""
    history = admission.unfalsified(research, research_at, found["source_sha256"], market_root)
    backing = evidence(research, research_at, found["source_sha256"], symbols, probe, leverage,
                       rescaled(found["source_sha256"], symbols))
    return {"research_at": research_at, "candidate": {name: found[name] for name in ("strategy_id", "revision")},
            "source": {name: found[name] for name in ("source_sha256", "entry_class")},
            "source_text": found["source"].decode(), "universe": universe, "market": market_terms(market_root, symbols),
            "runtime": runtime, "leverage": leverage, "evidence": backing,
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
    """One replay evidence() would record. Its image is this repository's runtime, pinned by digest (a version's index or
    one CPU's image), which this host pulls and probes (on_image)."""
    if not isinstance(row, dict) or set(row) != {"trial_id", "starting_balance_usdt", "image_ref"}:
        return False
    try:
        balance = Decimal(row["starting_balance_usdt"])
    except (InvalidOperation, TypeError):
        return False
    return (type(row["trial_id"]) is int and isinstance(row["image_ref"], str)
            and bool(pairing.REFERENCE.fullmatch(row["image_ref"])) and isinstance(row["starting_balance_usdt"], str)
            and balance.is_finite() and balance > 0)


def check(value, ref: str, symbols: list[str], leverage: str, now: datetime) -> dict:
    """What an execution-only control can check of material it did not read: its shape, and that it is of candidate
    `ref` on `symbols` at `leverage`, the request's (LIVE_CONFIG), that its source loads (LIVE_SOURCE_MISSING) and is the
    one it names (LIVE_IDENTITY_CHANGED), that its closing history test passed (LIVE_CANDIDATE_FALSIFIED,
    LIVE_HISTORY_UNDECIDED) and that its market day is at most MARKET_DAYS old (LIVE_MARKET_TERMS); that its membership
    is of the run's contracts, which staging reads as the runner will (LIVE_UNIVERSE). Its execution image: on_image."""
    if (not _shaped(value) or set(value["market"]["terms"]) != set(symbols) or value["leverage"] != leverage
            or f"{value['candidate']['strategy_id']}@{value['candidate']['revision']}" != ref):
        raise configuration.fail()
    membership = value["universe"].get("membership")
    if not isinstance(membership, dict) or set(membership) != set(symbols):
        raise state.fail("LIVE_UNIVERSE", "the material's membership is not of the run's contracts")
    try:
        source = value["source_text"].encode()
        strategies.check_source(source, value["source"]["entry_class"])
    except UnicodeEncodeError:
        raise state.fail("LIVE_SOURCE_MISSING", "the material's source is not UTF-8 text") from None
    except Refusal as exc:
        raise state.fail("LIVE_SOURCE_MISSING", f"the material's source does not load ({exc.code})") from None
    if hashlib.sha256(source).hexdigest() != value["source"]["source_sha256"]:
        raise state.fail("LIVE_IDENTITY_CHANGED", "the material's source is not the source it names")
    if value["history"]["state"] == "falsified":
        raise state.fail("LIVE_CANDIDATE_FALSIFIED", "the material's closing history test failed this candidate")
    if value["history"]["state"] != "passed":
        raise state.fail("LIVE_HISTORY_UNDECIDED", "the material's closing history test did not decide this candidate")
    today = now.astimezone(UTC).date()
    try:
        day = date.fromisoformat(value["market"]["market_day"])
    except ValueError:
        day = None
    if day is None or not today - timedelta(days=MARKET_DAYS) <= day <= today:
        raise state.fail("LIVE_MARKET_TERMS", f"the material's market day {value['market']['market_day']} is not one "
                                              f"of the last {MARKET_DAYS} days; update the workstation's market")
    return value


def _named(reference: str, identity: dict) -> bool:
    """Whether `reference` names the execution image `identity`: by its own digest, or by the platform index a release
    publishes it in, which a workstation names (runtime.image.same)."""
    if reference == identity["image_ref"]:
        return True
    if not pairing.REFERENCE.fullmatch(reference):  # the host pulls it
        return False
    try:
        return image.same(image.resolve(reference, execution=True), identity)
    except Refusal as exc:
        if exc.code == "RUNTIME_UNAVAILABLE":  # not known, and it may be read when asked again
            raise state.fail("LIVE_DOCKER_UNAVAILABLE", "the execution image the material names could not be read now") from None
        return False


def on_image(value: dict, probe: admission.Probe) -> dict:
    """The material, refused unless it was read for this execution image (LIVE_IDENTITY_CHANGED: the
    workstation and the host run the same version), with only the evidence whose image runs this execution image's
    (`probe`'s) replay code: what evidence() keeps on a full control. Without any, a run can still check the account but
    never starts (LIVE_EVIDENCE_MISSING)."""
    if not _named(value["runtime"], probe.identity):
        raise state.fail("LIVE_IDENTITY_CHANGED", "the material backs a run on another execution image")
    codes = {ref: admission.replay_code(ref, probe.argv) for ref in {row["image_ref"] for row in value["evidence"]}}
    return {**value, "evidence": [row for row in value["evidence"] if codes[row["image_ref"]] == probe.replay_code]}
