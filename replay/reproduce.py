"""Reproducing a sealed run (`replay.reproduce`).

A sealed run's native reports are a cache: the ledger keeps the run's identity (source, pinned
image, market day, instruments, window) and the semantic fingerprint its image computed. To read
native detail, the run is replayed by that identity into a new temporary directory and the
directory is handed over only when the fingerprint its own fingerprint stage sealed equals the
recorded one; a refusal says when the input changed too. A product update moves a run to a new image:
replayed there, on a main build, it must give the same RESULT_TABLES (`reproduction.matches`), and later
replays use the newest image it reached. The replay writes one trial (purpose explore: the trial table has no reproduce
purpose) with its start receipt and execution capture; the directory itself is never stored. A run with no
recorded fingerprint is refused before that trial, which would expose its source to no purpose.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import datetime
from pathlib import Path

from ledger import db, execution, problems, sealed_runs, strategies, trials
from shared import clock, paths
from shared.refusals import refuse
from engine.tracks import FLAGS
from registration import inputs as registration_inputs, reproduction, seams as registration_seams, warmup
from replay import entry
from runtime import container


def _iso(moment: datetime) -> str:
    return moment.replace(tzinfo=None).isoformat() + "Z"


def stored_runner_argv(stored: Mapping, input_start: datetime, trade_start: datetime,
                       trade_end: datetime, symbols: list[str] | None = None) -> tuple[dict, list[str], tuple[str, ...]]:
    """(recorded input identity, runner argv, the tracks registration.inputs.market_inputs exports) that replay a stored
    trial's capture (`stored`: its trial and capture) by its identity over another window. On `symbols` instead of its
    own contracts, without its lifecycle bundle, which is of its own at its own market day."""
    start = stored["capture"]["start"]
    recorded = start.get("input_identity") if isinstance(start.get("input_identity"), Mapping) else {}
    coverage = stored["capture"].get("input_coverage") or {}
    given = execution.recorded_inputs(coverage)
    selection, tracks = given["selection"] if symbols is None else {"symbols": symbols}, given["tracks"]
    runner_argv = ["--start", _iso(input_start), "--trade-start", _iso(trade_start), "--end", _iso(trade_end),
                   *(["--symbols", *selection["symbols"]] if "symbols" in selection else ["--universe", "pool"])]
    if symbols is None and recorded.get("lifecycle_bundle"):
        runner_argv += ["--lifecycle-bundle", recorded["lifecycle_bundle"]]
    account = trials.config_key(coverage.get("effective_config"))["account"]
    if "quote" in tracks:
        runner_argv += ["--execution", "quotes", "--initial-margin", account["initial_margin_rate"],
                        "--maintenance-margin", account["maintenance_margin_rate"]]
    runner_argv += [FLAGS[name] for name in tracks if name in FLAGS]
    runner_argv += ["--starting-balance", account["starting_balance_usdt"], "--leverage", account["default_leverage"]]
    return recorded, runner_argv, tracks


def reproduce(trial_id: int, output: Path, *, ledger: db.LedgerProfile, market, image: str | None = None,
              klines: Collection[str] = ()) -> dict:
    """Replay a sealed run by its identity into `output` on `image` (default: the newest image it reached; in the
    service image its own); refuse unless the results match. Its input identity holds the klines imported on demand
    that its source declares and those of the intervals `klines` (#6591)."""
    output = paths.temporary_path(output)
    with db.connect(ledger, "writer") as conn:
        original = reproduction.trial_record(conn, trial_id)
        if original is not None and original["purpose"] == "precheck":
            captured = execution.read_capture(conn, trial_id)
            expected, _ = problems.capture_fingerprint(captured)
            stored = {"trial": original, "capture": captured}
        else:
            stored = sealed_runs.load_run(conn, trial_id)
            expected = stored["run"]["fingerprints"]
        trial = stored["trial"]
        revision = strategies.candidate_by_sha(conn, trial["source_sha256"])
        reached = reproduction.reproductions(conn, trial_id)
    if expected is None:  # no reproduction can match: refused before its trial would expose the source
        raise refuse("TRIAL_NOT_FINGERPRINTED", f"trial {trial_id} recorded no semantic fingerprint, so no "
                                                "reproduction can match it; nothing was replayed or written",
                     missing=("fingerprints",))
    window = {"start": clock.moment_ns(trial["input_start"]), "trade_start": clock.moment_ns(trial["trade_start"]),
              "end": clock.moment_ns(trial["trade_end"])}
    recorded, runner_argv, tracks = stored_runner_argv(stored, trial["input_start"], trial["trade_start"],
                                                      trial["trade_end"])
    effective = (stored["capture"].get("input_coverage") or {}).get("effective_config")
    from runtime import pairing
    if pairing.in_image():
        pairing.paired()  # no research from an image whose build paired none (RUNTIME_UNPAIRED), own image or not
    # In the image a reproduction runs on the pair or on the run's own image; by default the run's own, never a
    # pair an earlier release reached it on.
    default = trial["image_ref"] if pairing.in_image() or not reached else reached[-1]["image_ref"]
    identity = registration_seams.current.resolve_runtime(image or default)
    same_image = identity["image_digest"] == trial["image_digest"]
    if not same_image and original is not None and original["purpose"] == "precheck":
        raise refuse("REPRODUCTION_IMAGE_DIFFERS", f"precheck {trial_id} reproduces only on its own image",
                     missing=("image",))
    exported = None
    try:
        exported = registration_inputs.market_inputs(market, recorded.get("market_day"), window,
                                                     dict(recorded["selection"]), recorded.get("lifecycle_bundle"),
                                                     True, ledger, tracks=tracks, klines=lambda: {*klines, *warmup.declared_klines(
                                                         identity, [(revision["source"], revision["entry_class"])])})
        # Reserved for the fills the run sealed; the whole stage limit when its fingerprint counts none.
        fills = (expected.get("fills") or {}).get("rows")
        need = (entry.reserved(exported, window, tracks, fills) if type(fills) is int
                else container.STAGE_MEMORY_BYTES)
        with entry.admitted(ledger, "the reproduction", need) as held:
            inspection = registration_seams.current.inspect_runtime(identity, runner_argv, exported, None, held)
            config, recorded_config = (trials.config_key(value) for value in (inspection.get("effective_config"), effective))
            if config != recorded_config:
                raise refuse("REPRODUCTION_CONFIG_DIFFERS", f"the effective configuration of trial {trial_id} differs",
                             missing=("effective_config",))
            if not same_image:
                registration_seams.current.require_main_build(dict(identity), dict(inspection))
            reproduction_id, argv, mounts = entry.stage_trial(ledger, output, "explore", revision, identity,
                                                              inspection, exported, runner_argv, window)
            native_exit, audit_exit = entry.execute(ledger, reproduction_id, identity, mounts, output, argv,
                                                    "explore", table_hashes=not same_image, held=held)
        with db.connect(ledger, "writer") as conn:
            trial_op = conn.one("SELECT op_id FROM trial WHERE trial_id = %s", (reproduction_id,))["op_id"]
            fingerprints, _ = problems.capture_fingerprint(execution.read_capture(conn, reproduction_id),
                                                           execution.read_files(output, (problems.FINGERPRINT_RESULT,)))
            identical = reproduction.matches(conn, reproduction_id, trial_id)
    finally:
        registration_inputs.cleanup(exported)
    differing = reproduction.differing_tables(fingerprints or {}, expected)
    if fingerprints is None or not identical or (same_image and fingerprints != expected):
        why = ("the runtime image computed no semantic fingerprint" if fingerprints is None else
               f"the semantic fingerprints or sealed execution facts differ (tables: {', '.join(differing) or 'none'})")
        rebuilt = exported["identity"]["export_content_sha256"]
        if rebuilt != trial["export_sha256"]:  # told only on a miss: a changed input can still give the same results
            why += (f"; its input changed too: the rebuilt export hashes {rebuilt}, the run's {trial['export_sha256']} "
                    "(usually a market rebuilt since the run, else a changed exporter)")
            if fingerprints is not None:  # without one nothing was compared: the failed stage is the cause to find
                why += ", so the difference may come from the input, not the engine"
        if set(differing) & set(reproduction.RESULT_TABLES):
            why += ("; a source whose instances act on state they share on the bar that writes it can also differ between "
                    "any two replays, on the same input and image")
        # The reproduction's own trial and capture were committed before this check.
        raise refuse("REPRODUCTION_MISMATCH", f"run {trial_id} is not reproduced in {output}: {why} (trial "
                                              f"{reproduction_id}, native exit {native_exit}, audit exit "
                                              f"{audit_exit}); the directory is kept", missing=("fingerprints",),
                     write_status="written", operation_id=trial_op)
    return {"directory": str(output), "trial_id": trial_id, "fingerprints_match": True,
            "reproduction_trial_id": reproduction_id, "image_ref": identity["image_ref"],
            "tables_differing": differing}

