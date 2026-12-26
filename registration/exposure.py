"""Which trials of a grid source count as a run of it before its registration (`registration.exposure.check`)."""

from __future__ import annotations

from collections.abc import Mapping

from ledger import db
from shared.refusals import refuse
from registration import precheck, reproduction


# What two trials of one source share when they ran the same thing on two images (_repeats_elsewhere). Not the export
# hash: a release's exporter may write the same market day's data in other bytes (the owner's decision, #6446).
REPEATED = ("symbols", "input_start", "trade_start", "trade_end", "market_day", "universe_rule", "lifecycle_bundle",
            "comparable_config_sha256")


def _repeats_elsewhere(conn: db.LedgerConnection, trial_id: int, anchors: list[int], ran: Mapping[int, Mapping]) -> bool:
    """Condition (5) of check for the unregistered trial `trial_id`; `ran`: the source's trials by ID. A
    registered trial after it, and a later verified reproduction of it, are no second run beside it."""
    trial = ran[trial_id]
    same = [other for other, row in ran.items() if other != trial_id and all(row[key] == trial[key] for key in REPEATED)]
    return (any(ran[other]["image_digest"] != trial["image_digest"] for other in same if other in anchors)
            and not any(ran[other]["image_digest"] == trial["image_digest"]
                        and (other < trial_id or ran[other]["registration"] is None)
                        and not reproduction.matches(conn, other, trial_id) for other in same))


def _prechecked_again(conn: db.LedgerConnection, execution: Mapping, sources: tuple[str, ...],
                      ran: Mapping[int, Mapping], registered: bool) -> int | None:
    """Condition (6) of check: the first trial of `sources` (a source and its copies), when it is a precheck like (3)
    but for its image and window, no other trial has a failed review and its own failed before the next precheck ran.
    That review failed on activity alone: precheck.require_precheck refused any other failure for the cited precheck.
    For a source not `registered` yet, a precheck on other contracts only was the one more already, unless it sealed no
    result (#6448)."""
    if not registered and any(
            trial_id not in ran and not precheck.sealed_no_result(conn, trial_id, source)
            for trial_id, source in conn.rows("SELECT trial_id, source_sha256 FROM trial WHERE purpose = 'precheck' AND "
                                              "source_sha256 IN (" + db.marks(sources) + ")", sources)):
        return None
    first, *later = sorted(trial_id for trial_id in ran if trial_id == min(ran) or ran[trial_id]["purpose"] == "precheck")
    failed = [record for record in precheck.review_records(conn, sources[0])
              if record["verdict"] == "failed" and record["trial_id"] in ran]
    if ({record["trial_id"] for record in failed} == {first} and later
            and failed[0]["created_at"] < ran[later[0]]["created_at"]
            and precheck.exposure_exempt(conn, first, ran[first]["source_sha256"],
                                         {**execution, "image_ref": ran[first]["image_ref"]})):
        return first
    return None


def check(conn: db.LedgerConnection, execution: Mapping, points: list[dict], chain: list[dict],
          exclude: int | None, transitions: list[dict]) -> None:
    """A grid source has already run, and cannot be registered as new, when a trial sealed an economic result of it, or
    of a copy with the same code (precheck.same_code: a changed comment is no new source), the researcher could read on
    a contract this registration trades (a trial with no recorded contract counts on every one). For a source
    registered already, when its run is bound or retried, a copy's trial counts only when it was opened after that
    registration and is no registration's run or cited precheck: those could stand then. Not counted: (1) the earlier
    trials of the registration being bound and of its retry chain; (2) a precheck that sealed no result
    (precheck.sealed_no_result); (3) the cited short precheck matching the registration's identity, and the one a
    linked runtime rebuild cited, matched against that rebuild's identity; (4) a verified reproduction
    (reproduction.matches; a copy's run is none) of a trial not counted by (1) to (3), on any image: it rereads bytes
    already accounted for; (5) an unregistered trial that ran on another image what a passed run of (1) or a precheck
    of (3) ran (REPEATED: contracts, window, market day, configuration), unless its own image ran that too in another
    trial: a second run on one image stays an exposure (#6446); (6) the precheck whose failed review the source was
    prechecked once more for (_prechecked_again)."""
    retried = {item["registration_id"] for item in chain} | ({exclude} if exclude is not None else set())
    for point in points:
        source = point["source_sha256"]
        held = [prior["registration_id"] for prior in chain if source in {item["source_sha256"] for item in prior["grid"]}]
        held += [exclude] if exclude is not None else []
        since = min((at for at, in conn.rows("SELECT created_at FROM research_registration WHERE registration_id IN ("
                                             + db.marks(held) + ")", held)), default=None) if held else None
        sources = (source, *precheck.same_code(conn, source, precheck.tried_sources(conn, since)))
        cited: dict[int, list[Mapping]] = {point["precheck_trial"]: [execution]}
        for prior in transitions:
            review = {item["source_sha256"]: item["source_review_id"] for item in prior["grid"]}.get(source)
            if review is not None:
                previous = {**prior["execution"], "symbols": execution["symbols"]}  # the same export content
                cited.setdefault(precheck.require_precheck(conn, review, source, previous), []).append(previous)
        uncounted, counted, anchors, ran = [], [], [], {}
        symbols = sorted(set(execution["symbols"]))
        on_contracts = (" AND (NOT EXISTS (SELECT 1 FROM trial_instrument i WHERE i.trial_id = t.trial_id) OR "
                        "EXISTS (SELECT 1 FROM trial_instrument i WHERE i.trial_id = t.trial_id AND i.symbol IN ("
                        + db.marks(symbols) + ")))") if symbols else ""
        for trial_id, registration, purpose, trade_start, trade_end in conn.rows(
                "SELECT t.trial_id, t.research_registration_id, t.purpose, t.trade_start, t.trade_end FROM trial t "
                "WHERE t.source_sha256 IN (" + db.marks(sources) + ") AND (t.source_sha256 = %s OR %s IS NULL OR "
                "t.research_registration_id IS NULL AND t.created_at > %s AND NOT EXISTS (SELECT 1 FROM source_review r "
                "JOIN registration_grid_point g ON g.source_review_id = r.review_id WHERE r.trial_id = t.trial_id))"
                + on_contracts + " ORDER BY t.trial_id",
                (*sources, source, since, since, *symbols)):
            ran[trial_id] = {**precheck.trial_identity(conn, trial_id), "registration": registration}
            if registration in retried or any(precheck.exposure_exempt(conn, trial_id, source, identity)
                                              for identity in cited.get(trial_id, ())):
                uncounted.append(trial_id)
                if registration is None or conn.one("SELECT 1 FROM run WHERE trial_id = %s AND status = 'passed'",
                                                    (trial_id,)):
                    anchors.append(trial_id)  # an attempt that sealed no valid result excuses none: a repeat shows more
            elif purpose == "precheck" and precheck.sealed_no_result(conn, trial_id, ran[trial_id]["source_sha256"]):
                uncounted.append(trial_id)
                del ran[trial_id]  # it showed nothing, so it neither excuses nor repeats a run
            else:
                counted.append((trial_id, registration, purpose, trade_start, trade_end))
        for trial_id, registration, purpose, trade_start, trade_end in counted:
            if purpose == "explore" and any(reproduction.matches(conn, trial_id, original) for original in uncounted):
                continue
            if (registration is None and _repeats_elsewhere(conn, trial_id, anchors, ran)
                    or trial_id == _prechecked_again(conn, execution, sources, ran, since is not None)):
                uncounted.append(trial_id)
                continue
            detail = (f"consumed by registration {registration}" if registration is not None else
                      f"an unregistered {purpose}; no registration consumed it, so retry_of does not apply")
            if purpose == "precheck":
                days = (trade_end - trade_start).total_seconds() / 86_400
                detail += (f"; {days:g} trading days and a sealed result; of prechecks of at most "
                           f"{precheck.PRECHECK_MAX_DAYS} days with matching execution identity, only the cited one and "
                           "a first one whose review had failed on activity alone are not counted, the latter only when "
                           "the source had no other traded precheck, on any contract")
            if ran[trial_id]["source_sha256"] != source:
                detail += "; its source differs from this one only in comments or layout"
            raise refuse("SOURCE_ALREADY_EXPOSED", f"grid source of {point['candidate']} already ran in trial "
                                                   f"{trial_id} ({detail})", missing=(point["candidate"],))
