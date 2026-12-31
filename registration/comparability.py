"""Comparability (`registration.check_comparable`, `registration.comparable_identity`).

Two sides are comparable when they ran the same runtime image (by content digest), the same effective
configuration once host locations, window and instruments are removed (`comparable_config_sha256`), the
same export content and the same window. The market day, universe rule and selection stay recorded and
are not compared: content equal, inputs equal. A run also holds the identity of each trial that reproduced
it (`reproduction.reproductions`): the same result under that identity. Read only; nothing is written.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

from shared.refusals import refuse


# The trial columns two comparable sides share; a registration's execution identity gives the same keys.
IDENTITY = ("image_digest", "comparable_config_sha256", "export_sha256", "input_start", "trade_start", "trade_end")
COMPARABLE_PURPOSES = ("research",)


def comparable_identity(row: Mapping) -> dict:
    """The IDENTITY values of a trial row read with its image digest (or of an execution identity)."""
    return {key: row.get(key) for key in IDENTITY}


def _conflicts(identity: Mapping, execution: Mapping, keys: Collection[str]) -> list[str]:
    """Which identity columns of `keys` differ from the execution's; a missing image digest always differs."""
    return [key for key in keys if identity.get(key) is None or identity.get(key) != execution.get(key)]


def export_changed(repair: str) -> str:
    """What a refusal over the export's content hash says beside the field's name: the causes and the `repair` of imported data."""
    return (". The market export's content differs. First give the same market day and runner arguments (contracts, window, "
            "tracks, lifecycle bundle). With those equal, data imported since entered it, the sources declare "
            f"klines of 3m or 5m that the other side's do not, or the market was rebuilt or the product upgraded: {repair}")


def check_comparable(run: Mapping, execution: Mapping, before_export: bool = False) -> None:
    """Refuse unless `run` is a passed research run sharing the IDENTITY of `execution`, itself
    or through one of its `reproductions`. Over other export content the refusal gives the whole command that repairs it:
    `execution` holds the image_ref and, at a registration, the `klines` imported on demand that its sources declare.
    `before_export`: only the columns it holds are compared, the others once they are known (#6824)."""
    if run.get("status") != "passed" or run.get("purpose") not in COMPARABLE_PURPOSES:
        raise refuse("RUN_NOT_PASSED", f"run {run.get('trial_id')} is {run.get('status') or 'unfinished'} with purpose "
                                       f"{run.get('purpose')}", expected="a passed research run",
                     missing=(str(run.get("trial_id")),))
    keys = [key for key in IDENTITY if key in execution or not before_export]
    conflicts = min((_conflicts(identity, execution, keys) for identity in (run, *run.get("reproductions", ()))), key=len)
    if conflicts:
        klines = "".join(f" {interval}" for interval in execution.get("klines") or ())
        raise refuse("COMPARABILITY_MISMATCH", "the two sides differ in " + ", ".join(conflicts) + (export_changed(
            f"`replay reproduce --trial-id {run['trial_id']} --image {execution['image_ref']}{klines and ' --klines' + klines} "
            f"--output DIR` (DIR a new directory) gives run {run['trial_id']} the new identity; then "
            "give this command again") if "export_sha256" in conflicts else
            "; the market export and the configuration were not compared yet. A reproduction of the control also needs "
            "`--klines` with the 3m or 5m klines a grid source declares" if before_export else ""),
                     missing=tuple(conflicts))
