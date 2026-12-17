"""Input coverage at ingest (`ledger.verify_coverage`, `ledger.original_coverage`).

Before a replay starts, its coverage receipt (input-coverage.json: export receipts, input
identity, effective configuration) is fixed and sealed with the execution. At ingest only the
receipt and native summary of the trial's original capture count: they must agree in format,
input interval, market day and instrument set. The lifecycle events were rebuilt and checked against the native
counts by the auditor in the run's image; ingest only reads the settlement closes from the receipt (ceremony audit
C3). Coverage facts (gaps, zero-volume minutes) pass through and
never make a run invalid. Nothing here writes.
"""

from __future__ import annotations

from collections.abc import Mapping
import hashlib

from ledger import execution, problems
from shared import clock
from shared.refusals import refuse


FORMAT = "execution-input-coverage-v1"


def _instant(value):
    try:
        return clock.utc_ns(value)
    except (TypeError, ValueError):
        return None


def window_closes(receipts: list[Mapping], bundle: bool, start: int, end: int) -> tuple[dict, ...]:
    """The InstrumentClose events in [start, end) of the export receipts' episodes, read as the receipts hold them
    and only where engine.lifecycle_events reads them (with a lifecycle `bundle`, or a derived piece's),
    by clock: what the metrics read (ledger.metrics.expiry_plan_owners). The auditor rebuilt and checked every
    lifecycle event natively in the run's own image (engine.lifecycle_events), and ingest reads only a run whose audit
    passed, so ingest neither rebuilds them with the host's Nautilus nor checks them again (ceremony audit C3)."""
    def read(pieces: list) -> list:
        if bundle:
            return pieces
        from engine.load import derived_instruments
        derived = derived_instruments(pieces)
        return [piece for piece in pieces if piece["instrument_id"] in derived]
    found = [{"type": "InstrumentClose", "instrument_id": piece["instrument_id"], "ts_event": event["ts_event"],
              "close_price": event["close_price"]}
             for receipt in receipts for piece in read(receipt["pieces"])
             for event in ((piece.get("episode") or {}).get("events") or ())
             if event.get("type") == "InstrumentClose" and start <= event["ts_event"] < end]
    return tuple(sorted(found, key=lambda value: (value["ts_event"], value["instrument_id"])))


def _instruments(receipt: Mapping) -> list[str]:
    """The native instrument IDs of a contract's export receipt: one per exported piece."""
    pieces = receipt.get("pieces")
    if not isinstance(pieces, list) or not pieces or any(
            not isinstance(piece, Mapping) or not isinstance(piece.get("instrument_id"), str) for piece in pieces):
        return []
    return [piece["instrument_id"] for piece in pieces]


def verify_coverage(coverage, summary) -> tuple[dict, ...]:
    """The settlement closes of a replay (`window_closes`) once its coverage receipt agrees with its native summary."""
    identity = coverage.get("input_identity") if isinstance(coverage, Mapping) else None
    symbols = identity.get("symbols") if isinstance(identity, Mapping) else None
    receipts = coverage.get("export_receipts") if isinstance(coverage, Mapping) else None
    if (not isinstance(coverage, Mapping) or coverage.get("format") != FORMAT or not isinstance(identity, Mapping)
            or not identity.get("market_day") or not isinstance(symbols, list) or not symbols
            or not isinstance(receipts, Mapping)
            or any(not isinstance(receipts.get(symbol), Mapping) or receipts[symbol].get("status") == "missing"
                   or not _instruments(receipts[symbol]) for symbol in symbols)):
        raise refuse("COVERAGE_RECEIPT_INVALID", "the coverage receipt is not an execution-input-coverage-v1 "
                                                 "receipt with a market day, instruments and a receipt for each",
                     expected=FORMAT)
    if not isinstance(summary, Mapping):
        raise refuse("COVERAGE_MISMATCH", "there is no native summary to check the coverage receipt against",
                     missing=("summary",))
    covered = {instrument for symbol in symbols for instrument in _instruments(receipts[symbol])}
    native = {coin.get("instrument") for coin in summary.get("per_coin") or () if isinstance(coin, Mapping)}
    config = given if isinstance(given := coverage.get("effective_config"), Mapping) else {}
    receipt_bounds = (_instant(config.get("start")), _instant(config.get("end")))
    summary_bounds = (_instant(summary.get("input_start_utc")), _instant(summary.get("period_end_utc")))
    conflicts = []
    if covered != native:
        conflicts.append("instruments")
    if summary.get("market_day") != identity.get("market_day"):
        conflicts.append("market_day")
    if None in receipt_bounds or receipt_bounds != summary_bounds:
        conflicts.append("input_interval")
    if conflicts:
        raise refuse("COVERAGE_MISMATCH", "the coverage receipt and the native summary differ in "
                     + ", ".join(conflicts), missing=tuple(conflicts))
    return window_closes([receipts[symbol] for symbol in symbols], bool(identity.get("lifecycle_bundle")), *receipt_bounds)


def original_coverage(capture: Mapping, trial_id: int) -> tuple[dict, ...]:
    """The settlement closes read only from the trial's original capture as ingest read it (captured, every stage
    exited 0, the native summary captured): the coverage receipt the container read must be the start receipt's."""
    sealed = execution.listed_sha256(capture, problems.COVERAGE)
    if sealed is None:
        raise refuse("CAPTURE_INCOMPLETE", f"the original capture of trial {trial_id} lists no hashed coverage receipt",
                     missing=(f"trial-{trial_id}-execution",))
    if hashlib.sha256(capture["input_coverage_bytes"]).hexdigest() != sealed:
        raise refuse("COVERAGE_MISMATCH", f"the sealed coverage receipt of trial {trial_id} is not the one its start "
                                          "receipt holds", missing=(problems.COVERAGE,))
    return verify_coverage(capture["input_coverage"], problems.json_object(problems.sealed(capture, problems.SUMMARY)))
