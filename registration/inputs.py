"""Input identity (`registration.market_inputs`, `registration.export_fingerprint`,
`registration.load_lifecycle`, `registration.record_lifecycle`).

A replay's market inputs are exported AS OF one pinned market day into an immutable directory,
with a membership file holding only the exported instruments. Their identity is content, not
location: the export content hash covers what a replay reads and nothing else, so neither where and
when it was exported nor the market day it was exported at changes it while the window's data stays
the same, and the exporter hash the market adapter reports names the code that exported it, wherever it
ran (provenance only). Registration and replay each export once and compare the same identity. Nothing
here writes the ledger, drops an instrument, shortens a window or fills data.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
import hashlib
import json
import os
from pathlib import Path
import tempfile

from ledger import db, evidence
from shared import leftovers, pools
from shared.errors import Refusal
from shared.refusals import refuse
from registration import seams
from runtime import inputs as runtime_inputs


MEMBERSHIP = "membership.json"
RECEIPT = "export.json"
LIFECYCLE = "lifecycle.json"
LIFECYCLE_EVIDENCE = "lifecycle-evidence/"  # the export's copy of the bundle: a replay reads no file of it
MINUTE = "1m"


def _encoded(value) -> bytes:
    return db.canonical_json(value).encode("utf-8")


def _invalid(message: str, item: str) -> Refusal:
    return refuse("EXPORT_CONTENT_INVALID", message, missing=(item,))


def _read_facts(name: str, data: bytes) -> bytes:
    """What a replay takes from a receipt or the membership file: the assumed fees and margins (engine.fee_model),
    each piece's lifecycle episode, the membership. The rest only checks or describes the data files."""
    try:
        value = json.loads(data.decode("utf-8"))
        if name == MEMBERSHIP:
            return _encoded(value["membership"])
        return _encoded({"assumed": value["assumed"], "episodes": [piece["episode"] for piece in value["pieces"]]})
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        raise _invalid(f"{name} in the export root holds no replay facts", name) from exc


def _on_demand(name: str) -> str | None:
    """The interval of an export's file of klines the market holds only once someone imports it (market.klines.PREPARED
    lists the others); None for any other file."""
    from market import klines
    return next((interval for interval, period in klines.PERIODS.items() if interval not in klines.PREPARED
                 and any(part.endswith(f"-{period}-LAST-EXTERNAL") for part in name.split("/"))), None)


def export_fingerprint(inputs: Mapping, semantic: bool, klines: Callable[[], Collection[str]] = tuple) -> dict:
    """{export_content_sha256} of the selected contracts' directories and the lifecycle evidence under the export
    root, plus the membership file: with `semantic` what a replay reads (the input identity), without it every byte
    of every file (a check that nothing changed during a replay). A cached export root is shared with other
    selections, so other contracts' directories in it are not part of the identity; nor are klines imported on demand
    whose interval `klines` (market_inputs) does not name."""
    content, raw = _fingerprints(inputs, semantic, klines)
    return {"export_content_sha256": content if semantic else raw}


def _fingerprints(inputs: Mapping, semantic: bool, klines: Callable[[], Collection[str]]) -> tuple[str, str]:
    """(export_fingerprint's semantic hash, or "" without `semantic`; its every-byte hash), read in one pass."""
    root, membership = Path(inputs["root"]), Path(inputs["membership_file"])
    if root.is_symlink() or not root.is_dir():
        raise _invalid(f"the export root {root} is a link or not a directory", str(root))
    if membership.is_symlink() or not membership.is_file():
        raise _invalid(f"the membership file {membership} is missing or a link", MEMBERSHIP)
    entries: list[tuple[str, Path]] = []
    for top in (*inputs["symbols"], LIFECYCLE_EVIDENCE.rstrip("/")):
        if (root / top).is_symlink():
            raise _invalid(f"{top} in the export root is a link", top)
        for directory, names, files in os.walk(root / top, followlinks=False):
            for name in sorted(names) + sorted(files):
                path = Path(directory) / name
                if path.is_symlink():
                    raise _invalid(f"{path.relative_to(root)} in the export root is a link",
                                   str(path.relative_to(root)))
            entries += [((Path(directory) / name).relative_to(root).as_posix(), Path(directory) / name)
                        for name in files if (Path(directory) / name).is_file()]
    entries.append((MEMBERSHIP, membership))
    content, raw = hashlib.sha256(), hashlib.sha256()
    declared: Collection[str] | None = None

    def add(total, name: str, digest: bytes) -> None:
        encoded = name.encode("utf-8")
        total.update(len(encoded).to_bytes(8, "big"))
        total.update(encoded)
        total.update(digest)
    for name, path in sorted(entries, key=lambda item: item[0]):
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").digest()
        add(raw, name, digest)
        if semantic and (interval := _on_demand(name)) is not None:
            declared = klines() if declared is None else declared  # asked only of an export that holds one
            if interval not in declared:
                continue
        if semantic and Path(name).name in (RECEIPT, MEMBERSHIP) and not name.startswith(LIFECYCLE_EVIDENCE):
            add(content, name, hashlib.sha256(_read_facts(name, path.read_bytes())).digest())
        elif semantic and not name.startswith(LIFECYCLE_EVIDENCE):
            add(content, name, digest)
    return (content.hexdigest() if semantic else ""), raw.hexdigest()


def record_lifecycle(profile, market, at: str | None, codes: list[str], check: bool = False) -> dict:
    """Write the lifecycle evidence bundle lifecycle-<market_day> of one market day from Binance's notices
    (market.notice_episodes): the announcements `codes` and every announcement the newest earlier lifecycle bundle
    cites, read again from the exchange and matched against the halts of the market day's stored trades and the delisting
    times of Binance's exchangeInfo; a contract that shows delisted without its announcement read is refused. The manifest
    (lifecycle.json, native-lifecycle-v1) and the notice files it cites are validated by market.validate_lifecycle
    before anything is written; `check` writes nothing. The bundle is immutable; a correction is a new market day's
    bundle. Halts whose clocks the notices do not give are reported uncovered, and the spans of trading they start or end
are left out (the export derives them)."""
    from market import notices
    adapter = seams.current.market(market)
    market_day = adapter.resolve_day(at)
    bundle = f"lifecycle-{market_day}"
    for code in codes or ():
        if not notices.CODE.fullmatch(code):
            raise refuse("LIFECYCLE_INPUT", f"{code!r} is not a Binance announcement code (32 hexadecimal digits)",
                         missing=(code,))
    with db.connect(profile, "reader") as conn:
        extends = evidence.latest_before(conn, "lifecycle", "lifecycle-", bundle)
        held = evidence.load_bundle(conn, extends)["files"] if extends else {}
    earlier = sorted(match.group(1) for name in held if (match := notices.FILE.fullmatch(name)))
    wanted = list(dict.fromkeys([*earlier, *(codes or ())]))
    read = notices.read_notices([*wanted, notices.DELIVERIES])
    deliveries = read.pop(notices.DELIVERIES)
    found = notices.notice_episodes(adapter.trade_halts(market_day), read, deliveries, market_day)
    if found["manifest"] is None:  # `missing` names every halted contract no notice covers, each needing a code
        raise refuse("LIFECYCLE_INPUT", "the notices cover no halted contract of the market day" + (
            "" if wanted else ": this ledger has no earlier lifecycle bundle and no --notice-code was given"),
                     missing=tuple(sorted(found["uncovered"])) or ("--notice-code",))
    if found["unnoticed"]:
        raise refuse("LIFECYCLE_INPUT", "Binance's exchangeInfo shows contracts delisted whose delisting announcement was "
                     "not read: " + ", ".join(f"{symbol} at {at}" for symbol, at in sorted(found["unnoticed"].items())),
                     missing=tuple(sorted(found["unnoticed"])))
    files = {LIFECYCLE: (json.dumps(found["manifest"], indent=1, sort_keys=True) + "\n").encode("utf-8"),
             **found["files"]}
    episodes = adapter.validate_lifecycle(found["manifest"], market_day, files)
    digests = evidence.digests(files)
    written = {"write_status": "not_written", "commit": None}
    if not check:
        with db.connect(profile, "writer") as conn:
            written = db.write(conn, "record_lifecycle", {"bundle": bundle, "files": digests}, "evidence_bundle",
                               lambda c, op: evidence.write_files(c, bundle, files, kind="lifecycle", op_id=op))
    return {"bundle": bundle, "market_day": market_day, "extends": extends, "files": digests,
            "episodes": {symbol: len(items) for symbol, items in episodes.items()},
            "uncovered": found["uncovered"], "unused_notices": found["unused"],
            "write_status": written["write_status"], "ledger_commit": written["commit"]}


def cleanup(inputs: Mapping | None) -> None:
    """Remove what market_inputs created: the membership directory, and a fresh export root with its inputs volume.
    A cached export's volume stays with it, for the next replay of it (runtime.inputs)."""
    if not inputs:
        return
    if inputs.get("membership_file"):
        leftovers.release(Path(inputs["membership_file"]).parent)
    if inputs.get("root"):
        runtime_inputs.release(Path(inputs["root"]), kept=not inputs.get("fresh"))
    if inputs.get("fresh") and inputs.get("root"):
        leftovers.release(Path(inputs["root"]))


def load_lifecycle(profile: db.LedgerProfile, bundle: str, market_day: str, *, market) -> tuple[dict, dict[str, bytes]]:
    """(episodes, files) of the lifecycle evidence bundle lifecycle-<market_day>, validated against the
    pinned market day.

    `profile` is the research ledger profile; `market` the market adapter whose validate_lifecycle
    checks the manifest.
    """
    if bundle != f"lifecycle-{market_day}":  # the market command writes lifecycle-<market_day> for each market day
        raise refuse("LIFECYCLE_INPUT", f"{bundle!r} is not the lifecycle bundle lifecycle-{market_day} of the pinned "
                                        "market day", missing=(str(bundle),), expected=f"lifecycle-{market_day}")
    try:
        with db.connect(profile, "reader") as conn:
            loaded = evidence.load_bundle(conn, bundle)
    except Refusal as exc:
        if exc.code in ("UNKNOWN_BUNDLE", "LEDGER_CORRUPT", "INVALID_BUNDLE_NAME"):
            raise refuse("LIFECYCLE_INPUT", f"lifecycle bundle {bundle!r} is unreadable ({exc.code})",
                         missing=(str(bundle),)) from exc
        raise
    files = loaded["files"]
    if LIFECYCLE not in files:
        raise refuse("LIFECYCLE_INPUT", f"{bundle} holds no {LIFECYCLE}", missing=(f"{bundle}/{LIFECYCLE}",))
    try:
        body = json.loads(files[LIFECYCLE].decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise refuse("LIFECYCLE_INPUT", f"{bundle}/{LIFECYCLE} is not JSON", missing=(f"{bundle}/{LIFECYCLE}",)) from exc
    return market.validate_lifecycle(body, market_day, files), dict(files)


def _intersects(intervals, start: int, end: int) -> bool:
    return any(lo < end and start < hi for lo, hi in intervals)


def _clipped(intervals, start: int, end: int) -> list[list[int]]:
    return [[max(lo, start), min(hi, end)] for lo, hi in intervals if lo < end and start < hi]


def _exported_on_demand(root: Path) -> list[str]:
    """The intervals beyond those a market keeps unasked whose klines the export `root` holds."""
    from market import klines
    return [interval for interval, period in klines.PERIODS.items() if interval not in klines.PREPARED
            and next(Path(root).glob(f"**/*-{period}-LAST-EXTERNAL"), None) is not None]


@pools.coded()  # the guards of its directories are processes too
def market_inputs(market, at: str | None, window: Mapping, selection: Mapping, lifecycle_bundle: str | None,
                  fresh: bool, research=None, *, klines: Callable[[], Collection[str]], tracks: tuple[str, ...] = (), membership_end: int | None = None, terms_day: str | None = None,
                  settlements: Mapping[str, tuple[int, str]] | None = None, notices: Mapping[str, int] | None = None,
                  bars: Mapping[str, Mapping[int, Mapping | None]] | None = None) -> dict:
    """Export the inputs of one replay AS OF the pinned market day and assemble their identity.

    `market` is the market profile (the seam turns it into an adapter); `window` holds start,
    trade_start and end in UTC nanoseconds; `selection` is {"universe": True} or {"symbols": [...]}; `tracks` are
    market.tracks names. `klines` gives the intervals imported on demand (3m, 5m) that the replayed sources declare
    (registration.warmup.declared_klines): one no source declares is exported and stays out of the identity (#6591).
    Returns {identity, root, membership_file, symbols, fresh, export_bytes_sha256, klines_unimported} (the last two, every byte
    as exported and what registration.warmup.require_klines refuses by, are no part of the identity); the membership path handed to the strategy is the
    membership file, cut to the input window, or from its start to `membership_end` when a comparison's replay
    gives the strategy the membership its Paper or Live run had (crosscheck.rerun.replay), whose contracts also
    stay whole across a halt, as the run traded them; `terms_day` the market day whose contract terms the instruments
    take (market.export_catalogs), a Live run's own; `settlements` the contracts a Paper run settled itself, each at its
    time and price, and `notices` when a run gave each contract's PRE_CLOSE (market.export_catalogs), which the identity
    names (run_settlements, run_notices): the engine and the audit take an inferred price, or a PRE_CLOSE without a
    lifecycle bundle, from nowhere else (engine.load.derived_instruments); `bars` a run's own one-minute bars where
    they were not the archive's, which its comparison's second replay reads and the identity names (run_bars). The export receipts stay under root (<symbol>/RECEIPT).
    """
    universe = isinstance(selection, Mapping) and selection.get("universe") is True
    symbols = selection.get("symbols") if isinstance(selection, Mapping) else None
    if (not isinstance(selection, Mapping) or set(selection) - {"universe", "symbols"} or universe == (symbols is not None)
            or (symbols is not None and (not isinstance(symbols, list) or not symbols
                                         or any(not isinstance(item, str) or not item for item in symbols)
                                         or len(set(symbols)) != len(symbols)))):
        raise refuse("SYMBOL_SELECTION_INVALID", "give exactly one of universe or symbols, without repeats",
                     expected='{"universe": true} or {"symbols": [unique names]}')
    adapter = seams.current.market(market)
    market_day = adapter.resolve_day(at)
    rule = adapter.universe_rule(market_day)
    if not adapter.universe_month(market_day):
        raise refuse("UNIVERSE_EMPTY", f"market day {market_day} has no universe members", missing=(market_day,))
    path = adapter.membership_path(market_day, window["end"])["membership"]
    if universe:
        symbols = sorted(symbol for symbol, intervals in path.items()
                         if _intersects(intervals, window["trade_start"], window["end"]))
        if not symbols:
            raise refuse("UNIVERSE_EMPTY", f"no member of {market_day} intersects the trading window", missing=(market_day,))
    episodes, lifecycle_files = None, None
    if lifecycle_bundle is not None:
        episodes, lifecycle_files = load_lifecycle(research, lifecycle_bundle, market_day, market=adapter)
    assert symbols is not None  # the selection check above refused a selection without universe or symbols
    # On Docker Desktop a service that sets TRADE_EXPORTS exports there, in its own file system: in a shared directory each
    # file holds a host file open (#6550). Its stages read the export from an inputs volume all the same.
    own = os.environ.get("TRADE_EXPORTS") if runtime_inputs.wanted() else None
    end_ms = window["end"] // 1_000_000
    unimported = adapter.klines_unimported(market_day, end_ms, symbols)  # before the export, which a later import would not be in
    exported = adapter.export_catalogs(market_day, list(symbols), window["start"], window["end"], episodes,
                                       lifecycle_files, fresh, root=Path(own) if own else None, tracks=tracks,
                                       split_halts=membership_end is None, terms_day=terms_day, settlements=settlements,
                                       notices=notices, bars=bars)
    inputs = {"root": Path(exported["root"]), "fresh": fresh, "symbols": list(symbols)}
    try:
        receipts = exported["receipts"]
        for symbol in symbols:
            if (receipts.get(symbol) or {}).get("timeframe") != MINUTE:
                raise refuse("EXPORT_TIMEFRAME", f"the export receipt of {symbol} is not of 1-minute bars",
                             missing=(symbol,), expected=MINUTE)
        membership = {symbol: [list(interval) for interval in path.get(symbol, [])] for symbol in symbols}
        membership_file = Path(tempfile.mkdtemp(prefix="registration-inputs-")) / MEMBERSHIP
        leftovers.guard(membership_file.parent)
        inputs["membership_file"] = membership_file
        # The file a strategy reads holds the input window only (what lies outside it changes with the market day),
        # or runs on to `membership_end`, the end of a month the market day already holds.
        end =window["end"] if membership_end is None else max(membership_end, window["end"])
        membership_file.write_bytes(_encoded({"market_day": market_day, "universe_rule": rule, "membership": {
            symbol: _clipped(intervals, window["start"], end) for symbol, intervals in membership.items()}}))
        content, raw = _fingerprints(inputs, True, klines)
        if held := _exported_on_demand(Path(exported["root"])):
            unimported |= adapter.klines_unimported(market_day, end_ms, symbols, held)
    except BaseException:
        cleanup(inputs)
        raise
    inputs = {"root": inputs["root"], "membership_file": inputs["membership_file"]}
    chosen: dict[str, bool | list[str]] = {"universe": True} if universe else {"symbols": list(symbols)}
    identity = {"market_name": adapter.name, "market_day": market_day, "universe_rule": rule,
                "selection": chosen, "symbols": list(symbols), "export_content_sha256": content}
    if lifecycle_bundle is not None:
        identity["lifecycle_bundle"] = lifecycle_bundle
    if settlements:
        identity["run_settlements"] = {symbol: [at_ns, price] for symbol, (at_ns, price) in sorted(settlements.items())}
    if notices:
        identity["run_notices"] = dict(sorted(notices.items()))
    if bars:
        identity["run_bars"] = {symbol: {str(close): values for close, values in sorted(given.items())}
                                for symbol, given in sorted(bars.items())}
    # Every byte as exported: a sealed replay compares the export with it once its stages ran (replay.entry.seal).
    return {"identity": identity, **inputs, "symbols": list(symbols), "fresh": fresh, "export_bytes_sha256": raw,
            "klines_unimported": unimported}
