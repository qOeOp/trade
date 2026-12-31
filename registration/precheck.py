"""Native prechecks and independent source reviews (`registration.exposure_exempt`,
`registration.sealed_no_result`, `registration.first_precheck`, `registration.require_precheck`, `registration.record_review`,
`registration.review_records`).

A precheck is a replay declared as such before it starts (trial purpose precheck), on the runtime
image and inputs the registration will use; it never consumes a grid point. It exposes its source
only when it sealed an economic result the researcher could read: the one precheck a registration
cites does not when its trading window is short, nor an earlier short one whose review failed on activity
alone, once (registration.exposure), nor does a precheck that sealed no result at all
(it stopped before market data reached the strategy, or a short one sealed no fill and no position).
An Agent that did not write the source reviews the sealed precheck capture under four items; the
review is one source_review row of that precheck trial and its source. Passing says the source runs,
not that it is economic evidence; any failed review of the source, on any image, fails it, as does one of a source
with the same code once comments and layout are set aside (review_records, same_code).

What a precheck is compared with is an execution identity: {image_ref, market_day, universe_rule,
lifecycle_bundle, comparable_config_sha256, symbols}, the trial columns a registration fixes (its
window, export content and instruments set aside, since a precheck replays a shorter window).
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
import hashlib

from ledger import db, execution, problems, review_activity, strategies
from shared.errors import Refusal
from shared.refusals import refuse
from registration import reproduction


ITEMS = ("api", "causal", "activity", "readiness")
ITEM_STATUSES = ("passed", "failed", "unresolved")
VERDICTS = ("passed", "failed")
NOTE_LIMIT = 8000  # uncalibrated example value
# Trial columns a precheck shares with the identity it is exempted against, and those it must share to be cited.
EXEMPT_COLUMNS = ("market_day", "universe_rule", "lifecycle_bundle", "comparable_config_sha256")
PRECHECK_COLUMNS = ("market_day", "lifecycle_bundle", "comparable_config_sha256")
# The longest trading window a precheck may replay and stay exempt from exposure; an uncalibrated
# example value. A longer precheck has seen enough of the window to count as a replay of it.
PRECHECK_MAX_DAYS = 7
REVIEW_ID = ("the review_id `source review` returned for a precheck of this source on the registered image, not the "
             "precheck's trial_id")
REVIEW_HEADER = ("review_id", "trial_id", "source_sha256", "verdict", "reviewer", "created_at")
REVIEW_COLUMNS = (*REVIEW_HEADER, *(f"{item}_{part}" for item in ITEMS for part in ("status", "note")))


def digest_of(image_ref: object) -> str | None:
    return db.image_digest(image_ref) if isinstance(image_ref, str) and "@sha256:" in image_ref else None


def trial_identity(conn: db.LedgerConnection, trial_id) -> dict:
    """reproduction.trial_record (a trial row with its image digest and its instruments as `symbols`);
    TRIAL_NOT_FOUND otherwise."""
    row = reproduction.trial_record(conn, trial_id) if isinstance(trial_id, int) else None
    if row is None:
        raise refuse("TRIAL_NOT_FOUND", f"no trial {trial_id!r}", missing=(str(trial_id),))
    return row


def _capture(conn: db.LedgerConnection, trial_id: int) -> dict:
    """The original capture of a precheck; a malformed one is no precheck the registration can rely on."""
    try:
        return execution.read_capture(conn, trial_id)
    except Refusal as exc:
        if exc.code == "EXECUTION_IDENTITY":
            raise refuse("SOURCE_PRECHECK_REQUIRED", f"the capture of precheck trial {trial_id} is malformed: "
                         + exc.message, missing=(f"trial {trial_id}",)) from exc
        raise


def exposure_exempt(conn: db.LedgerConnection, trial_id: int, source_sha256: str, identity: Mapping) -> bool:
    """True when the trial is a declared native precheck matching the execution `identity` whose trading
    window is at most PRECHECK_MAX_DAYS long and whose instruments are among the identity's. (registration.exposure
    decides which trials it asks of.)"""
    trial = trial_identity(conn, trial_id)
    if (trial["purpose"] != "precheck" or trial["source_sha256"] != source_sha256
            or trial["image_digest"] != digest_of(identity.get("image_ref"))
            or trial["trade_end"] - trial["trade_start"] > timedelta(days=PRECHECK_MAX_DAYS)
            or any(trial[key] != identity.get(key) for key in EXEMPT_COLUMNS)
            or not set(trial["symbols"]) <= set(identity.get("symbols") or ())):
        return False
    return _capture(conn, trial_id)["status"] == "captured"


def sealed_no_result(conn: db.LedgerConnection, trial_id: int, source_sha256: str) -> bool:
    """True when the trial is a declared precheck of this source that sealed no economic result to
    choose from (on any image, inputs or window): its runner stopped before market data reached the
    strategy (every runtime failure problems.before_strategy), or it traded at most
    PRECHECK_MAX_DAYS and its complete capture fingerprints 0 fills and 0 positions. Such a precheck
    does not expose the source."""
    trial = trial_identity(conn, trial_id)
    if trial["purpose"] != "precheck" or trial["source_sha256"] != source_sha256:
        return False
    try:
        capture = execution.read_capture(conn, trial_id)
    except Refusal as exc:
        if exc.code == "EXECUTION_IDENTITY":
            return False
        raise
    if capture["status"] != "captured":
        return False
    stages = capture.get("stages")
    native = stages.get("native") if isinstance(stages, Mapping) else None
    native = native if isinstance(native, Mapping) else {}
    failures = capture["runtime_failures"]
    if (native.get("state") == "exited" and native.get("exit_code") not in (0, None) and failures
            and all(problems.before_strategy(failure) for failure in failures)):
        return True
    if trial["trade_end"] - trial["trade_start"] > timedelta(days=PRECHECK_MAX_DAYS):
        return False
    rows = problems.sealed_rows(capture)
    return rows is not None and rows.get("fills") == 0 and rows.get("positions") == 0


def first_precheck(conn: db.LedgerConnection, trial_id: int) -> int:
    """The precheck whose filled orders the activity item of precheck `trial_id` counts too: the only earlier one of
    the same source that sealed a result, when it completed on the same execution identity but for its contracts, each
    within PRECHECK_MAX_DAYS. The registration judges the contracts of both: exposure.check refuses one with a contract
    it does not trade, if it trades any of that one's. The second sealed a result and shares a contract with the first,
    so a registration citing the second trades one of the first's."""
    second = trial_identity(conn, trial_id)
    source = second["source_sha256"]
    earlier = [trial_identity(conn, found) for found, in conn.rows(
        "SELECT trial_id FROM trial WHERE purpose = 'precheck' AND source_sha256 = %s AND trial_id < %s ORDER BY trial_id",
        (source, trial_id)) if not sealed_no_result(conn, found, source)]
    if (len(earlier) != 1 or sealed_no_result(conn, trial_id, source)
            or not execution.completed_cleanly(_capture(conn, earlier[0]["trial_id"]))
            or not set(earlier[0]["symbols"]) & set(second["symbols"])
            or not all(exposure_exempt(conn, row["trial_id"], source, {**second, "symbols": row["symbols"]})
                       for row in (*earlier, second))):
        raise refuse("USAGE_ERROR", f"--first-precheck: trial {trial_id} is no second precheck with a result of its "
                     "source beside one completed first one on the same image, configuration and market day and with a "
                     f"contract in common, each at most {PRECHECK_MAX_DAYS} trading days (earlier ones with a result: "
                     f"{', '.join(str(row['trial_id']) for row in earlier) or 'none'})", missing=("--first-precheck",))
    return earlier[0]["trial_id"]


def _record(row: Mapping) -> dict:
    """A source_review row as a review record: its items as {status, note}, the image digest of its trial."""
    record = {key: row[key] for key in REVIEW_HEADER}
    record.update({item: {"status": row[f"{item}_status"], "note": row[f"{item}_note"]} for item in ITEMS})
    record["image_digest"] = row["image_digest"]
    return record


def _reviews(conn: db.LedgerConnection, where: str = "", args: tuple = ()) -> list[dict]:
    columns = ", ".join(f"r.{column}" for column in REVIEW_COLUMNS)
    return [_record(row) for row in conn.dicts(f"SELECT {columns}, {db.TRIAL_IMAGE_DIGEST} FROM source_review r "
                                               f"JOIN trial t ON t.trial_id = r.trial_id{where} ORDER BY r.review_id",
                                               args)]


_DIGESTS: dict[str, str] = {}  # source_sha256: the digest of its syntax tree (a hash names one source for good)


def code_digests(conn: db.LedgerConnection, shas: Iterable[str]) -> dict[str, str]:
    """The digest of the syntax tree (ast.dump, docstrings included) of each stored source named, by source hash: two
    sources have the same code when their digests are equal; bytes that do not parse, or nest too deep to, are only
    equal to themselves. An exploration's unpublished source is read from its start bundle's content. Each source is
    read and parsed once per process, the missing ones in one read."""
    named = set(shas)
    missing = sorted(named - _DIGESTS.keys())
    if missing:
        for row in conn.rows_in("SELECT source_sha256, source FROM candidate WHERE source_sha256 IN () UNION ALL "
                                "SELECT sha256, content FROM evidence_content WHERE sha256 IN ()", missing, dicts=True):
            sha = row["source_sha256"]
            try:
                _DIGESTS[sha] = hashlib.sha256(ast.dump(ast.parse(bytes(row["source"]))).encode()).hexdigest()
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                _DIGESTS[sha] = sha
    return {sha: _DIGESTS[sha] for sha in named if sha in _DIGESTS}


def failed_sources(conn: db.LedgerConnection) -> set[str]:
    """The source hashes with a failed review."""
    return {sha for sha, in conn.rows("SELECT DISTINCT source_sha256 FROM source_review WHERE verdict = 'failed'")}


def tried_sources(conn: db.LedgerConnection, since: datetime | None = None) -> set[str]:
    """The source hashes with a trial, or with an unregistered one opened after `since`."""
    after = " WHERE research_registration_id IS NULL AND created_at > %s" if since else ""
    return {sha for sha, in conn.rows("SELECT DISTINCT source_sha256 FROM trial" + after, (since,) if since else ())}


def same_code(conn: db.LedgerConnection, source_sha256: str, among: set[str] | None = None) -> list[str]:
    """The other sources `among` these (by default those with a failed review) whose syntax tree equals this source's
    (code_digests), its docstrings included, in hash order: a comment or layout rewrite repairs none of api, causal or
    readiness, and is no source that has not run."""
    others = (failed_sources(conn) if among is None else among) - {source_sha256}
    codes = code_digests(conn, others | {source_sha256})
    own = codes.get(source_sha256)
    return [] if own is None else sorted(sha for sha in others if codes.get(sha) == own)


def review_records(conn: db.LedgerConnection, source_sha256: str | None = None) -> list[dict]:
    """Every source review (or those of one source and of the sources with its code, same_code), oldest first, as
    review records."""
    if source_sha256 is None:
        return _reviews(conn)
    shas = (source_sha256, *same_code(conn, source_sha256))
    return _reviews(conn, " WHERE r.source_sha256 IN (" + ", ".join(["%s"] * len(shas)) + ")", shas)


def read_review(conn: db.LedgerConnection, review_id) -> dict:
    """One source review record; SOURCE_PRECHECK_REQUIRED when there is none."""
    found = _reviews(conn, " WHERE r.review_id = %s", (review_id,)) \
        if isinstance(review_id, int) and not isinstance(review_id, bool) else []
    if not found:
        raise refuse("SOURCE_PRECHECK_REQUIRED", f"no source review {review_id!r}", missing=(str(review_id),),
                     expected=REVIEW_ID)
    return found[0]


def require_precheck(conn: db.LedgerConnection, review_id: int, source_sha256: str, identity: Mapping,
                     columns: tuple[str, ...] = PRECHECK_COLUMNS) -> int:
    """The precheck trial ID when the review and its native capture bind this source, the image, market
    commit, lifecycle and comparable configuration of `identity`, and both passed; any mismatch is a refusal:
    a review of the precheck reviews the configuration it ran. Any failed review of the cited precheck, or of
    another precheck of the source on any image, fails it too (api, causal and readiness judge the source, not one
    run or runtime), and so do the reviews of a source with the same code (same_code), except an activity-only
    failure a later traded precheck on any image resolved (review_activity.resolved). `columns`: the identity's
    PRECHECK_COLUMNS compared (none before the export, when the identity holds only the image)."""
    record = read_review(conn, review_id)
    trial = trial_identity(conn, record["trial_id"])
    digest = digest_of(identity.get("image_ref"))
    if record["source_sha256"] != source_sha256 or trial["image_digest"] != digest:
        raise refuse("SOURCE_PRECHECK_REQUIRED", f"source review {review_id} does not review a precheck of this "
                                                 f"source on {digest}", missing=(str(review_id),), expected=REVIEW_ID)
    if not execution.completed_cleanly(_capture(conn, trial["trial_id"])):
        raise refuse("SOURCE_PRECHECK_FAILED", f"precheck trial {trial['trial_id']} did not complete cleanly",
                     missing=(f"trial {trial['trial_id']}",))
    differs = [key for key in columns if trial[key] != identity.get(key)]
    if differs:
        raise refuse("SOURCE_PRECHECK_REQUIRED", f"precheck trial {trial['trial_id']} used other inputs or "
                                                 "configuration: " + ", ".join(differs), missing=tuple(differs))
    if record["verdict"] != "passed":
        raise refuse("SOURCE_PRECHECK_FAILED", f"source review {review_id} did not pass: "
                     + ", ".join(item for item in ITEMS if record[item]["status"] != "passed"),
                     missing=(str(review_id),))
    reviewed = review_records(conn, source_sha256)
    failed = [str(item["review_id"]) for item in reviewed if item["verdict"] == "failed"
              and (item["trial_id"] == trial["trial_id"] or not review_activity.resolved(conn, item, reviewed))]
    if failed:
        raise refuse("SOURCE_PRECHECK_FAILED", "the source, or one with the same code, has failed reviews: "
                     + ", ".join(failed), missing=tuple(failed))
    return trial["trial_id"]


def brief_code(trial_id: int, source_sha256: str) -> str:
    """The code a source review of this precheck is recorded with. Only the brief the product writes for the reviewer
    states it (report.runs.review_directory), so a reviewer sent an author's own brief has to read that one first
    (#4061). Derived, not stored, and no secret: it shows which brief was read, not who read it."""
    return hashlib.sha256(f"source review brief {trial_id} {source_sha256}".encode()).hexdigest()[:12]


def _check_body(body) -> None:
    def invalid(why: str, *missing: str):
        return refuse("REVIEW_INVALID", why, missing=missing,
                      expected="{trial_id, verdict, api, causal, activity, readiness}")
    if not isinstance(body, Mapping) or set(body) != {"trial_id", "verdict", *ITEMS}:
        extra = sorted(set(body) - {"trial_id", "verdict", *ITEMS}) if isinstance(body, Mapping) else []
        lacking = sorted({"trial_id", "verdict", *ITEMS} - set(body)) if isinstance(body, Mapping) else []
        raise invalid("the review body must hold exactly six fields", *lacking, *extra)
    if not isinstance(body["trial_id"], int) or isinstance(body["trial_id"], bool):
        raise invalid("trial_id must be an integer", "trial_id")
    if body["verdict"] not in VERDICTS:
        raise invalid("verdict must be passed or failed", "verdict")
    for item in ITEMS:
        value = body[item]
        if (not isinstance(value, Mapping) or set(value) != {"status", "note"} or value["status"] not in ITEM_STATUSES
                or not isinstance(value["note"], str) or not value["note"].strip() or len(value["note"]) > NOTE_LIMIT):
            raise invalid(f"{item} must be {{status, note}} with a status of {ITEM_STATUSES} and a nonempty note", item)
    if (body["verdict"] == "passed") != all(body[item]["status"] == "passed" for item in ITEMS):
        raise invalid("the verdict is passed exactly when every item is passed", "verdict")


def record_review(ledger: db.LedgerProfile, body: Mapping, reviewer: str, *, candidate: str | None = None,
                  image_digest: str | None = None, brief: str | None = None) -> dict:
    """Append an independent source review of one precheck trial as a source_review row; one commit. A passed
    review needs a precheck that completed cleanly (execution.completed_cleanly): one that did not shows no running
    source. With `candidate` and `image_digest` (what the reviewer read and ran), the trial must be a precheck of
    that candidate's source on that image (PRECHECK_NOT_FOUND) and `brief` the brief_code of one that completed
    cleanly (REVIEW_BRIEF_UNREAD)."""
    _check_body(body)
    if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 100:
        raise refuse("REVIEW_INVALID", "the reviewer is a nonempty name of at most 100 characters",
                     missing=("reviewer",))
    trial_id = body["trial_id"]
    payload = {"trial_id": trial_id, "verdict": body["verdict"], **{item: dict(body[item]) for item in ITEMS},
               "reviewer": reviewer}
    with db.connect(ledger, "writer") as conn:
        if candidate is not None:
            source = strategies.read_candidate(conn, candidate)["source_sha256"]
            found = reproduction.trial_record(conn, trial_id) if isinstance(trial_id, int) else None
            if found is None or (found["purpose"], found["source_sha256"], found["image_digest"]) != (
                    "precheck", source, image_digest):
                raise refuse("PRECHECK_NOT_FOUND", f"trial {trial_id} is no precheck of {candidate} on {image_digest}",
                             missing=(str(trial_id),))
        trial = trial_identity(conn, trial_id)
        captured = execution.read_capture(conn, trial_id)
        if trial["purpose"] != "precheck" or captured["status"] != "captured":
            raise refuse("PRECHECK_CAPTURE_MISSING", f"trial {trial_id} has no original precheck capture",
                         missing=(f"trial {trial_id}",))
        if body["verdict"] == "passed" and not execution.completed_cleanly(captured):
            raise refuse("REVIEW_INVALID", f"precheck trial {trial_id} did not complete cleanly, so its review "
                                           "cannot pass", missing=("verdict",))

        # one that did not complete cleanly can only fail, and may have no reports to write a brief from
        if candidate is not None and execution.completed_cleanly(captured) and brief != brief_code(trial_id, trial["source_sha256"]):
            raise refuse("REVIEW_BRIEF_UNREAD", f"{brief!r} is not the code in the product's brief for the review of "
                         f"precheck trial {trial_id}", missing=("--brief-code",))

        def insert(c, op):
            c.rows("INSERT INTO source_review (trial_id, source_sha256, api_status, api_note, causal_status, "
                   "causal_note, activity_status, activity_note, readiness_status, readiness_note, reviewer, op_id) "
                   "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                   (trial_id, trial["source_sha256"],
                    *(body[item][part] for item in ITEMS for part in ("status", "note")), reviewer, op))
            (review_id,), = c.rows("SELECT LAST_INSERT_ID()")
            return {"review_id": review_id}

        written = db.write(conn, "record_review", payload, "source_review", insert)
    return {"review_id": written["record"]["review_id"], "trial_id": trial_id, "source_sha256": trial["source_sha256"],
            "image_digest": trial["image_digest"], "ledger_commit": written["commit"], "replayed": written["replayed"]}


def reviewed_image(conn: db.LedgerConnection, reviews: Iterable) -> str | None:
    """The image the prechecks of `reviews` (review_ids) ran on when they share one, a registration's default runtime
    (ceremony audit B5); otherwise None, the main tag, which the registration then refuses as it would any other."""
    ids = sorted({review for review in reviews if type(review) is int})
    found = conn.rows("SELECT DISTINCT t.image_ref FROM source_review r JOIN trial t ON t.trial_id = r.trial_id "
                      f"WHERE r.review_id IN ({', '.join(['%s'] * len(ids))})", tuple(ids)) if ids else []
    return found[0][0] if len(found) == 1 else None
