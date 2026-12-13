"""Sealed runs read back from the ledger (`ledger.load_run`, `ledger.load_runs`): the run, its trial, its sealed
reading, daily series and position cycles, and its capture; its native reports are not in the ledger.
"""

from __future__ import annotations

from collections.abc import Iterable
import hashlib

from ledger import db, execution, problems
from shared.errors import Refusal
from shared.refusals import refuse


# A trial row with its image digest (load_runs).
TRIAL_COLUMNS = f"*, {db.IMAGE_DIGEST}"
# A closed cycle's price PnL (fill cash flow) as Nautilus' realized PnL + commissions - funding; read,
# not stored.
PRICE_PNL = "realized_pnl + commissions - funding AS price_pnl"
CYCLE_COLUMNS = ("trial_id, seq, instrument_id, side, ts_opened_ns, ts_closed_ns, realized_pnl, commissions, funding, "
                 f"{PRICE_PNL}, open_unrealized, plan_tag, closing_order_type, closing_order_tag")


@db.pinned_read
def load_run(conn: db.LedgerConnection, trial_id: int):
    """One sealed run by `trial_id` on `conn`.

    It gives {run, trial, sealed (the current reading with its product_commit, None for an invalid run),
    returns, cycles, capture, evidence};
    its native reports are not in the ledger (replay.reproduce gives them back). A passed run whose
    original capture is missing is named in `evidence.unavailable` (the qualification view marks it
    unusable); a coverage receipt naming other inputs than the stored
    input identity refuses.
    """
    found = load_runs(conn, (trial_id,))[trial_id]
    if isinstance(found, Refusal):
        raise found
    return found


def load_runs(conn: db.LedgerConnection, trial_ids: Iterable[int], *, series: bool = True,
              listing: bool = False) -> dict[int, dict | Refusal]:
    """load_run of each trial, by trial ID, in one read of each table per db.IN_BATCH trials; a run load_run
    refuses maps to its refusal. Without `series` the results leave out `returns` and `cycles`, the two reads that
    grow with a run's days and positions, for a caller that reads neither. A `listing` read reads the captures as a
    listing (execution.read_captures): enough for availability and the derived measures, not for a run's report."""
    ids = sorted(set(trial_ids))
    runs: dict[int, dict] = {}
    trials: dict[int, dict] = {}
    readings: dict[int, dict] = {}
    returns: dict[int, list] = {trial_id: [] for trial_id in ids}
    cycles: dict[int, list] = {trial_id: [] for trial_id in ids}
    for row in conn.rows_in("SELECT trial_id, status, failure_reasons, fingerprints, sealed_seq, created_at FROM run "
                            "WHERE trial_id IN ()", ids, dicts=True):
        runs[row["trial_id"]] = row
    for row in conn.rows_in(f"SELECT {TRIAL_COLUMNS} FROM trial WHERE trial_id IN ()", ids, dicts=True):
        trials[row["trial_id"]] = row
    for trial_id, symbol in conn.rows_in("SELECT trial_id, symbol FROM trial_instrument WHERE trial_id IN () "
                                         "ORDER BY trial_id, symbol", ids):
        trials[trial_id].setdefault("instruments", []).append(symbol)
    for row in conn.rows_in("SELECT trial_id, report, product_commit FROM run_reading WHERE trial_id IN ()", ids,
                            dicts=True):
        readings[row["trial_id"]] = {**db.json_column(row["report"]), "product_commit": row["product_commit"]}
    if series:
        for trial_id, ts, value, mean in conn.rows_in(
                "SELECT trial_id, ts_event_ns, native_return, mean_gross_notional FROM run_return WHERE trial_id IN () "
                "ORDER BY trial_id, ts_event_ns", ids):
            returns[trial_id].append((ts, value, mean))
        for row in conn.rows_in(f"SELECT {CYCLE_COLUMNS} FROM run_cycle WHERE trial_id IN () ORDER BY trial_id, seq",
                                ids, dicts=True):
            cycles[row["trial_id"]].append(row)
    captures = execution.read_captures(conn, [trial_id for trial_id in ids if trial_id in runs], listing=listing)
    found: dict[int, dict | Refusal] = {}
    for trial_id in ids:
        try:
            found[trial_id] = _loaded(trial_id, runs.get(trial_id), trials.get(trial_id), captures.get(trial_id),
                                      readings.get(trial_id), returns[trial_id] if series else None,
                                      cycles[trial_id] if series else None)
        except Refusal as exc:
            found[trial_id] = exc
    return found


def _loaded(trial_id: int, run: dict | None, trial: dict | None, capture, sealed: dict | None, returns: list | None,
            cycles: list | None) -> dict:
    if run is None:
        raise refuse("UNKNOWN_RUN", f"no run {trial_id!r} on this ledger version", missing=(str(trial_id),))
    if trial is not None:
        trial.setdefault("instruments", [])
    for key in ("failure_reasons", "fingerprints"):
        run[key] = db.json_column(run[key])
    if isinstance(capture, Refusal):
        raise capture
    stored_identity = capture["start"].get("input_identity")
    receipts = [capture.get("input_coverage")]
    started = capture.get("input_coverage_bytes")
    if capture["status"] == "captured" and (started is None or execution.listed_sha256(capture, problems.COVERAGE)
                                            != hashlib.sha256(started).hexdigest()):
        receipts.append(None)  # the receipt the container read is not the start receipt's
    if any(not isinstance(item, dict) or item.get("input_identity") != stored_identity for item in receipts):
        raise refuse("EXECUTION_IDENTITY", f"the coverage receipts of run {trial_id} name other inputs than its stored "
                                           "input identity", missing=(problems.COVERAGE,))
    unavailable = []
    if run["status"] == "passed" and capture["status"] != "captured":
        unavailable.append(f"CAPTURE_MISSING: {capture.get('reason')}")
    drawn = {} if returns is None else {"returns": returns, "cycles": cycles}
    return {"run": run, "trial": trial, "sealed": sealed, **drawn, "capture": capture,
            "evidence": {"capture": capture["status"],
                         "fingerprints": "missing" if run["fingerprints"] is None else "recorded",
                         "unavailable": unavailable}}
