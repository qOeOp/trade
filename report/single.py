"""`replay report`: a sealed run's report with its annual return interval and drill-down tables, a precheck's
technical report or reviewer directory, or an unsealed directory's report marked unverified (report.runs holds each;
this reads a sealed run's parts on one pinned version)."""

from __future__ import annotations

from pathlib import Path

from ledger import db
from registration import reproduction as reproduced
from report import comparison, runs
from shared.refusals import refuse


@db.reusing_pinned_reads()  # one read of the run across the report, its interval and its tables
def report(ledger, trial_id: int | None, directory: str | None = None, at: str | None = None, tables: bool = False,
           reproduction: str | None = None, reproduction_trial: int | None = None, account: bool = False,
           exposures: bool = False, review: str | None = None,
           window: tuple[int | None, int | None] = (None, None), first_precheck: str | None = None) -> dict:
    """`replay report`: a sealed run's report (with `tables` its drill-down tables, native ones from the run's kept
    directory or a verified reproduction), a precheck's technical report or reviewer directory, or an unsealed
    directory's report marked unverified. A sealed run's report, interval and tables read one pinned version."""
    since, until = window
    if first_precheck is not None and review is None:
        raise refuse("USAGE_ERROR", "--first-precheck adds the first precheck to a second one's --review: give it too")
    if directory is not None and trial_id is None:
        given = [flag for flag, value in (("--review", review), ("--reproduction", reproduction),
                                          ("--reproduction-trial", reproduction_trial), ("--at", at)) if value is not None]
        given += [flag for flag, value in (("--tables", tables), ("--exposures", exposures)) if value]
        given += [flag for flag, value in (("--exposures-from", since), ("--exposures-to", until)) if value is not None]
        if given:
            raise refuse("USAGE_ERROR", f"{', '.join(given)} read a sealed run: give its --trial-id with --directory")
        return {"source": "directory", **runs.directory_report(Path(directory), account=account)}
    if trial_id is None:
        raise refuse("USAGE_ERROR", "give --trial-id or --directory")
    if window != (None, None) and not exposures:
        raise refuse("USAGE_ERROR", "--exposures-from and --exposures-to bound the rows of --exposures: give it too")
    if since is not None and until is not None and since >= until:  # no row, which would read as bars that ended flat
        raise refuse("USAGE_ERROR", "--exposures-from must be before --exposures-to")
    profile = db.profile(ledger)
    cache_directory = directory or reproduction
    found, read = None, None
    with db.read_as_of(profile, at) as conn:
        at = conn.resolved_commit  # CF-11: every part of the report reads this one version
        trial = reproduced.trial_record(conn, trial_id)
        precheck = trial is not None and trial["purpose"] == "precheck"
        if directory and reproduction:
            raise refuse("USAGE_ERROR", "give either --directory (original cache) or --reproduction (regenerated "
                                        "cache)")
        if review is not None:
            if not precheck or cache_directory is None:
                raise refuse("USAGE_ERROR", "--review writes a precheck's reviewer directory: give its --trial-id "
                                            "and --directory, or --reproduction with --reproduction-trial")
        elif not precheck:
            found = {"source": "sealed", **runs.report_of(conn, trial_id)}
            if found["headline"] is not None:
                found["annual_return_interval"] = comparison.annual_return_interval(conn, trial_id)
            if tables or exposures or account or cache_directory or reproduction_trial is not None:
                read = runs.table_facts(conn, trial_id)
    if review is not None:
        assert cache_directory is not None  # refused above
        return {"source": "review", **runs.review_directory(profile, trial_id, Path(cache_directory), Path(review), at,
                                                            Path(first_precheck) if first_precheck is not None else None,
                                                            reproduction_trial)}
    if found is None:
        return {"source": "precheck", **runs.precheck_report(
            profile, trial_id, at, directory=Path(cache_directory) if cache_directory else None,
            reproduction=reproduction_trial, account=account, exposures=exposures, window=window)}
    found = runs.evidence_at_head(profile, trial_id, found)
    if read is not None:
        found["tables"] = runs.tables_of(profile, trial_id, read, account, exposures,
                                         Path(cache_directory) if cache_directory else None, reproduction_trial,
                                         window)
    return found
