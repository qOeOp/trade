"""ledger: the research ledger's administration and reads (init, service, temp, sql, looks, review,
export, publish, mirror, sync)."""

from __future__ import annotations

from pathlib import Path

from cli.common import AT, LEDGER, command, option, research_profile
from ledger import admin, control, db, sql
from ledger import publish as publication
from shared import profiles
from shared.refusals import refuse


NOUNS = {"ledger": "the research ledger"}


def ledger_sql(args) -> dict:
    """ledger sql: one read statement with the reader account, pinned to an exact version."""
    if args.line is not None:
        if args.at is not None:
            raise refuse("USAGE_ERROR", "--line reads its archive's head: no --at", missing=("--at",))
        return sql.read_line(research_profile(args), args.line, args.query)
    return sql.read(research_profile(args), args.query, args.at)


def ledger_init(args):
    return control.init(args.name, args.kind, args.service_root, args.backup_root, args.holds)


SERVICE_PORT = 13330
# The options of `ledger service` each action reads; any other given is refused, not ignored.
SERVICE_OPTIONS = {"start": ("ledger",), "stop": ("ledger",), "status": ("ledger",), "check": ("ledger", "controllers"),
                   "run": ("service_root", "data_dir", "backup_root", "credentials", "research_origin", "port",
                           "readers", "controllers", "researchers", "setup", "backup_media")}


def ledger_service(args):
    from ledger import service
    unread = [name for names in SERVICE_OPTIONS.values() for name in names
              if name not in SERVICE_OPTIONS[args.action] and getattr(args, name) is not None]
    if unread:
        raise refuse("USAGE_ERROR", f"ledger service {args.action} reads no "
                                    f"{', '.join(sorted({'--' + name.replace('_', '-') for name in unread}))}")
    if args.action == "check":
        return service.check(db.profile(args.ledger, holds=None), args.controllers)  # each database its own schema
    if args.action == "run":
        if not (args.service_root and args.data_dir and args.backup_root):
            raise refuse("USAGE_ERROR", "ledger service run needs --service-root, --data-dir and --backup-root")
        return service.run(args.service_root, args.data_dir, args.backup_root, args.credentials, args.research_origin,
                           SERVICE_PORT if args.port is None else args.port, args.readers, args.setup, args.controllers,
                           args.researchers, args.backup_media)
    profile = db.profile(args.ledger, holds=None)  # a profile of either content
    return {"start": control.start, "stop": control.stop, "status": control.status}[args.action](profile)


def ledger_mirror(args):
    from ledger import replica
    return replica.run(args.service_root, args.data_dir, args.backup_root, args.research_origin, args.port,
                       args.readers, args.controllers, args.http_host, args.http_port, args.hosts)


def ledger_sync(args):
    from ledger import replica
    return replica.sync(research_profile(args))


def ledger_temp(args):
    return control.temp(args.root)


def ledger_looks(args):
    """What a later version line's ledger is told of this one: its counted trials by window and contracts."""
    from report import testing
    with db.read_as_of(research_profile(args), args.at) as conn:
        return {"ledger_commit": db.head_commit(conn), "looks": testing.looks(conn)}


def ledger_review(args):
    """The review at one exact version of the commits after --since; findings only."""
    from report import review
    with db.connect(research_profile(args), "reader") as conn:
        found = review.review_all(conn, args.at, args.since)
    return found, 0 if found["ok"] else 1


def ledger_export(args):
    return admin.export(research_profile(args))


def ledger_publish(args):
    """Push the research branch to origin (named once with --remote)."""
    profile = research_profile(args)
    if args.remote is None:
        return {**publication.publish(profile), "remote_set": None}
    published, named = publication.name_and_publish(profile, args.remote)
    return {**published, "remote_set": named}


COMMANDS = [
    command(ledger_init, "ledger", "init", "initialize a new research ledger or Paper database profile", (
        "the database (--name with - as _), its writer and reader accounts and the schema commit; the Dolt "
        "service under --service-root, started and left running when new; the profile file",
        "profile, name, database, kind, holds, service_root, accounts, branch_grant, schema_version, ledger_commit"),
         option("--name", required=True,
                help="profile name, new: no profile file or database of that name; the database is the name with "
                     "- as _"),
         option("--kind", required=True, choices=profiles.KINDS,
                help="active (only while no active ledger exists; needs --backup-root), isolated or temporary"),
         option("--holds", choices=tuple(db.SCHEMAS), default="research",
                help="research (ledger/schema.sql, the default) or paper (ledger/paper.sql: Paper's execution "
                     "records, never published, never active)"),
         option("--service-root", required=True, type=Path,
                help="directory of the Dolt service: an existing service, or one holding no files; for --kind active "
                     "outside the checkout and the temporary root"),
         option("--backup-root", type=Path,
                help="dolt_backup directory (required for --kind active, outside the checkout and the temporary "
                     "root)"),
         epilog="Needs a Dolt 2.7.2 binary (RESEARCH_DOLT_BINARY or PATH)."),
    command(ledger_service, "ledger", "service", "start, stop or read the ledger's database service; run it under compose",
         (
        "start launches the Dolt service, stop stops it (every database on that service root); a service compose "
        "runs (no socket in service.json) is only waited for by start; a start whose ledger is not readable stops "
        "the service again unless compose runs it; status and check write nothing; run (the "
        "compose service) serves in the foreground, on first start bootstrapping the service, the ledger cloned "
        "from its public copy, its accounts and profile; with --readers, at "
        "every start before serving, <readers>/service.json holding only the port and the reader accounts; with "
        "--controllers, <controllers>/ holding the Paper controller's service.json (Paper's accounts and the research "
        "reader) and profiles; with --researchers, <researchers>/service.json holding only the port and the research "
        "ledger's writer and reader; with --setup, a first start that lacks or fails on the repository or the key waits on the IDE's page "
        "(a key is made in an empty key directory; a new ledger is published when that page or the configuration "
        "names an empty repository; the page, or --research-origin=local, can instead keep a new ledger on this computer "
        "only, with no repository or key), and that start's refusals go to the page; run publishes every 5 minutes "
        "when origin is behind and fetches it otherwise, to find another writer there, or, with no origin, syncs the research ledger's backup when its head moved; otherwise "
        "never publishes",
        "action, running; start and status add pid, address, branch, ledger_commit (read from the research branch "
        "head; status gives running false "
        "when the ledger is not readable, and adds remote: where it is published, null when nowhere, and unpublished: "
        "whether that copy's last known head lacks a commit of the ledger's, behind_seconds: the age of the oldest "
        "commit it lacks, and diverged: its head is not an ancestor of the ledger's, so another writer changed it); check adds ledger_commit, paper_backup_behind_seconds and origin_diverged; "
        "run adds server_exit"),
         option("action", choices=("start", "stop", "status", "check", "run"),
                help="start (a ledger the service holds: ledger init), stop (not a service compose runs) or status; "
                     "check (the ledger readable); run (the compose service)"),
         LEDGER, option("--service-root", type=Path, help="run: the service directory (required)"),
         option("--data-dir", type=Path, help="run: the Dolt data directory (a volume under compose; required)"),
         option("--backup-root", type=Path, help="run: the directory holding each database's backup (required)"),
         option("--credentials", type=Path, help="run: a `dolt login` ~/.dolt holding the DoltHub key"),
         option("--research-origin", help="run: on first start, the DoltHub repository the ledger is cloned from, or, when it is empty, published to; its main is the ledger in use, and each earlier line's ledger is kept as the branch of its name (v0.<minor>, from 1.0 v<major>); local: a new ledger on this computer only, with no remote and no DoltHub key"),
         option("--port", type=int, help=f"run: the port to listen on (default: {SERVICE_PORT})"),
         option("--readers", type=Path, help="run: a directory for the reader-only service.json of "
                "containers that only read"),
         option("--controllers", type=Path, help="run: a directory for the Paper controller's service.json "
                "and profiles (its accounts and the research reader only); check: also read both databases with "
                "that service.json's accounts, as the Paper controller does"),
         option("--researchers", type=Path, help="run: a directory for the service.json of the service that "
                "writes research (the research ledger's writer and reader only)"),
         option("--backup-media", type=lambda text: Path(text) if text else None, help="run: the directory removable disks are mounted under, at the "
                "path the host has it; a second backup location named on the IDE's page must be a directory under it"),
         option("--setup", metavar="HOST:PORT", help="run: how the IDE reaches this service's setup port, as "
                "host:port: its first start while there is no service.json, then the running ledger's page (connecting "
                "DoltHub later); needs --credentials"),
         epilog="Each action takes only its own options: start, stop and status --ledger, check --ledger and "
                "--controllers, run the run: ones. --readers, --controllers and --researchers each name a directory "
                "of its own: not the service directory, and none inside another."),
    command(ledger_mirror, "ledger", "mirror", "serve a public research replica and a separate Paper execution database",
         (
        "serves a reader-only research mirror, a separate isolated Paper database and internal sync API; never publishes",
        "action, server_exit"),
         *(option(f"--{name}", required=True, type=Path, help=text) for name, text in (
             ("service-root", "directory of the Dolt service"),
             ("data-dir", "the Dolt data directory (a volume under compose)"),
             ("backup-root", "the directory holding each database's backup"),
             ("readers", "a directory for the reader-only service.json of containers that only read"),
             ("controllers", "a private directory for the Paper controller's service and profile files"))),
         option("--research-origin", required=True,
                help="the public DoltHub repository whose main, the ledger in use, the research mirror follows "
                     "(file:// for isolated verification); an existing mirror's origin must be this one"),
         option("--port", type=int, default=13330, help="the Dolt port to listen on (default: 13330)"),
         option("--http-host", default="127.0.0.1", help="address of the internal sync API (default: 127.0.0.1)"),
         option("--http-port", type=int, default=8769, help="port of the internal sync API (default: 8769)"),
         option("--allow-host", action="append", default=[], dest="hosts",
                help="Host header a sync request may carry (default: 127.0.0.1 and localhost at "
                     "HTTP_PORT); repeatable"),
         epilog="The service, data and profile directories are new, or hold an intact existing mirror."),
    command(ledger_sync, "ledger", "sync", "fetch and validate the configured public research replica", (
        "fetches origin, validates the immutable research commit and fast-forwards the replica only; never publishes",
        "database, origin, previous_commit, ledger_commit, changed"), LEDGER,
         epilog="--ledger names a reader-only research replica (ledger mirror) with its origin configured and a "
                "clean working set; it is read with its administrator account, one sync at a time."),
    command(ledger_temp, "ledger", "temp", "an isolated temporary ledger under the temporary root", (
        "a new directory (--root, default <tmp>/ledger-<hex>) holding a temporary ledger's profile file and its "
        "running service, as ledger init (a Dolt 2.7.2 binary); the service runs until "
        "`ledger service stop --ledger <profile>`",
        "profile (pass it as --ledger to later commands), root, address, accounts, ledger_commit"),
         option("--root", help="new directory under the temporary root (default: a fresh one)")),
    command(ledger_sql, "ledger", "sql", "one read-only query with the reader account", (
        "nothing",
        "at, ledger_commit, columns, rows (binary values as {bytes: N}); a statement the server refuses is refused "
        "with its error"), LEDGER,
         option("query", help="one SELECT, SHOW, DESCRIBE, EXPLAIN, WITH, TABLE or VALUES statement (its first "
                              "word), naming no GET_LOCK"), AT,
         option("--line", help="an earlier version line (v0.5) to read instead: the head of its archive branch on the "
                               "ledger's DoltHub copy, which the ledger service fetches; its own schema, unchecked"),
         epilog="A query stopped before it answers (an interrupt, a tool's time limit) goes on in the ledger's server until "
                "it ends by itself: Dolt ends one sooner only when the server stops. Bound a query that joins or scans large "
                "tables before running it."),
    command(ledger_looks, "ledger", "looks", "the trials that count as looks, by trading window and contracts", (
        "nothing",
        "ledger_commit, looks [{line, trade_start, trade_end, symbols, trials}]: first the rows it holds of earlier version lines, then its own, every "
        "trial `research status` counts as a test, whatever its purpose"), LEDGER, AT,
         epilog="For the ledger of the next version line, which cannot read this one's tables, to count the trials that "
                "already looked at a holdout."),
    command(ledger_review, "ledger", "review", "the review at one exact version of the commits after --since", (
        "nothing",
        "at, since, commit, tables_checked, *_checked counts, history, ok, findings [{code, table, record_id, commit, "
        "detail}] (over the commits' row changes, constraint checks, readings, runs and captures, and the backup's "
        "head read through linked table files: a changed or removed commitment row or reading, "
        "a run whose stored facts differ from its capture; "
        "HISTORY_REWRITTEN when --since is no ancestor, and then every commit is checked), "
        "limitations (HISTORY_UNCHECKED without a backup); backup problems are findings, not refusals; exit 1 when "
        "not ok"), LEDGER,
         option("--since", help="the commit an earlier review checked (default: every commit)"), AT,
         epilog="Reads with the reader account."),
    command(ledger_export, "ledger", "export", "sync the full-history backup", (
        "<backup directory>/backup: dolt_backup of the full history, synced to the head; no ledger write",
        "ledger_commit, backup_path"), LEDGER,
         epilog="Needs the profile's backup directory, outside the service directory, the checkout and any Git work "
                "tree, new or holding this ledger's backup, and the service administrator's connection."),
    command(ledger_publish, "ledger", "publish", "push the ledger to its public DoltHub copy (administrator)", (
        "with --remote: origin (DoltHub only for the active ledger, file:// for any); the research branch to "
        "origin; no ledger commit",
        "database, remote, branch, head, previous_head, remote_set"), LEDGER,
         option("--remote", help="the DoltHub repository URL, set once "
                                 "(https://doltremoteapi.dolthub.com/<owner>/<repository>); needed until origin is "
                                 "set, and then the same origin"),
         epilog="The service must be running: publishes with the administrator connection from its service.json. "
                "Pushes the research branch and checks the remote head by a fetch. Never forces: a remote changed "
                "elsewhere is PUBLISH_REJECTED. Commands that change the ledger only commit locally; the ledger service "
                "under compose publishes every 5 minutes, and this publishes at once. --remote names origin once and "
                "installs the `dolt login` key in the service's Dolt home."),
]
