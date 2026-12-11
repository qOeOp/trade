"""ledger: the research ledger's administration and reads (init, service, temp, sql, witness, review, export,
publish, mirror, sync)."""

from __future__ import annotations

from pathlib import Path

from cli.common import AT, LEDGER, command, option, research_profile
from ledger import admin, control, db, sql, witness
from ledger import publish as publication
from shared import profiles
from shared.refusals import refuse


NOUNS = {"ledger": "the research ledger"}


def ledger_sql(args) -> dict:
    """ledger sql: one read statement with the reader account, pinned to an exact version."""
    return sql.read(research_profile(args), args.query, args.at)


def ledger_init(args):
    return control.init(args.name, args.kind, args.service_root, args.backup_root, args.holds)


SERVICE_PORT = 13330
# The options of `ledger service` each action reads; any other given is refused, not ignored.
SERVICE_OPTIONS = {"start": ("ledger",), "stop": ("ledger",), "status": ("ledger",), "check": ("ledger", "controllers"),
                   "run": ("service_root", "data_dir", "backup_root", "credentials", "research_origin", "port",
                           "readers", "controllers", "setup")}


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
                           SERVICE_PORT if args.port is None else args.port, args.readers, args.setup, args.controllers)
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


def ledger_witness(args):
    """Timestamp every out-of-sample registration commit that has none yet."""
    with db.connect(research_profile(args), "writer") as conn:
        synced = witness.sync_witness(conn, args.tsa_url)
    found = {"checked": len(synced["witnessed"]) + synced["already"] + len(synced["failed"]), **synced}
    return found, 1 if found["failed"] else 0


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
        "the profile directory; a Dolt 2.7.2 binary (RESEARCH_DOLT_BINARY or PATH); ledger/schema.sql, or "
        "ledger/paper.sql with --holds paper",
        "the database (--name with - as _), its writer and reader accounts and the schema commit; the Dolt "
        "service under --service-root, started and left running when new; the profile file",
        "profile, name, database, kind, holds, service_root, accounts, branch_grant, schema_version, ledger_commit",
        "PROFILE_EXISTS (a profile file of that name exists); LEDGER_EXISTS (active ledger or database exists); "
        "ISOLATION_BREACH (--kind active without "
        "--backup-root, or its service or backup in the checkout or a temporary root); LEDGER_KIND (--kind active "
        "with --holds paper); INVALID_NAME; DOLT_BINARY; PATH_EXISTS (--service-root holds files but no "
        "service); LEDGER_START"),
         option("--name", required=True, help="profile name; the database is the name with - as _"),
         option("--kind", required=True, choices=profiles.KINDS, help="active, isolated or temporary"),
         option("--holds", choices=tuple(db.SCHEMAS), default="research",
                help="research (ledger/schema.sql, the default) or paper (ledger/paper.sql: Paper's execution "
                     "records, never published, never active)"),
         option("--service-root", required=True, type=Path, help="directory of the Dolt service"),
         option("--backup-root", type=Path, help="dolt_backup directory (required for --kind active)")),
    command(ledger_service, "ledger", "service", "start, stop or read the ledger's database service; run it under compose",
         (
        "the service's service.json; start, status and check read the research branch head (reader); run reads its "
        "arguments, the DoltHub key directory and the ledger's public copy",
        "start launches the Dolt service, stop stops it (every database on that service root); a service compose "
        "runs (no socket in service.json) is only waited for by start; status and check write nothing; run (the "
        "compose service) serves in the foreground, on first start bootstrapping the service, the ledger cloned "
        "from its public copy, its accounts and profile; with --readers, at "
        "every start before serving, <readers>/service.json holding only the port and the reader accounts; with "
        "--controllers, <controllers>/ holding the Paper controller's service.json (Paper's accounts and the research "
        "reader) and profiles; with --setup, a first start that lacks or fails on the repository or the key waits on the IDE's page "
        "(a key is made in an empty key directory; a new ledger is published when that page or the configuration "
        "names an empty repository); run publishes every 5 minutes when origin is behind; otherwise never publishes",
        "action, running; start and status add pid, address, branch, ledger_commit (status gives running false "
        "when the ledger is not readable, and adds remote: where it is published, null when nowhere, and unpublished: "
        "whether that copy's last known head lacks a commit of the ledger's, behind_seconds: the age of the oldest "
        "commit it lacks, and diverged: its head is not an ancestor of the ledger's); check adds ledger_commit; "
        "run adds server_exit",
        "LEDGER_NOT_INITIALIZED (start: the service holds no such ledger); LEDGER_START; SERVICE_START_FAILED "
        "(started but the ledger is not readable; stopped again unless compose runs it); SERVICE_MANAGED (stop: "
        "compose runs it); run: BOOTSTRAP_REFUSED, BOOTSTRAP_FAILED, DOLTHUB_CREDENTIALS, SERVICE_CHECK_FAILED, "
        "ISOLATION_BREACH, USAGE_ERROR (--readers or --controllers is the service directory; --setup without --credentials or not "
        "host:port); with --setup a first start's refusals go to the page, with REMOTE_INVALID and PUBLISH_FAILED; "
        "check: any refusal of reading either database"),
         option("action", choices=("start", "stop", "status", "check", "run"),
                help="start, stop or status; check (the ledger readable); run (the compose service)"),
         LEDGER, option("--service-root", type=Path, help="run: the service directory"),
         option("--data-dir", type=Path, help="run: the Dolt data directory (a volume under compose)"),
         option("--backup-root", type=Path, help="run: the directory holding each database's backup"),
         option("--credentials", type=Path, help="run: a `dolt login` ~/.dolt holding the DoltHub key"),
         option("--research-origin", help="run: on first start, the DoltHub repository the ledger is cloned from, or, when it is empty, published to; its main is the ledger in use, and each earlier line's ledger is kept as the branch of its name (v0.<minor>, from 1.0 v<major>)"),
         option("--port", type=int, help=f"run: the port to listen on (default: {SERVICE_PORT})"),
         option("--readers", type=Path, help="run: a directory for the reader-only service.json of "
                "containers that only read"),
         option("--controllers", type=Path, help="run: a directory for the Paper controller's service.json "
                "and profiles (its accounts and the research reader only); check: also read both databases with "
                "that service.json's accounts, as the Paper controller does"),
         option("--setup", metavar="HOST:PORT", help="run: how the IDE reaches this service's first-start "
                "port, opened only while there is no service.json")),
    command(ledger_mirror, "ledger", "mirror", "serve a public research replica and a separate Paper execution database",
         (
        "a public research origin and new service/data/profile directories, or an intact existing mirror",
        "serves a reader-only research mirror, a separate isolated Paper database and internal sync API; never publishes",
        "action, server_exit",
        "REPLICA_REQUIRED; REMOTE_MISMATCH; BOOTSTRAP_REFUSED; BOOTSTRAP_FAILED; SERVICE_CHECK_FAILED; USAGE_ERROR"),
         *(option(f"--{name}", required=True, type=Path, help=text) for name, text in (
             ("service-root", "directory of the Dolt service"),
             ("data-dir", "the Dolt data directory (a volume under compose)"),
             ("backup-root", "the directory holding each database's backup"),
             ("readers", "a directory for the reader-only service.json of containers that only read"),
             ("controllers", "a private directory for the Paper controller's service and profile files"))),
         option("--research-origin", required=True,
                help="the public DoltHub repository whose main, the ledger in use, the research mirror follows "
                     "(file:// for isolated verification)"),
         option("--port", type=int, default=13330, help="the Dolt port to listen on (default: 13330)"),
         option("--http-host", default="127.0.0.1", help="address of the internal sync API (default: 127.0.0.1)"),
         option("--http-port", type=int, default=8769, help="port of the internal sync API (default: 8769)"),
         option("--allow-host", action="append", default=[], dest="hosts",
                help="Host header a sync request may carry (default: 127.0.0.1 and localhost at "
                     "HTTP_PORT); repeatable")),
    command(ledger_sync, "ledger", "sync", "fetch and validate the configured public research replica", (
        "the configured origin of a reader-only research replica; its administrator account",
        "fetches origin, validates the immutable research commit and fast-forwards the replica only; never publishes",
        "database, origin, previous_commit, ledger_commit, changed",
        "REPLICA_REQUIRED; REMOTE_UNSET; REPLICA_BUSY; DIRTY_WORKING_SET; REPLICA_INVALID; REPLICA_SYNC_FAILED"), LEDGER),
    command(ledger_temp, "ledger", "temp", "an isolated temporary ledger under the temporary root", (
        "the temporary root",
        "a new directory (--root, default <tmp>/ledger-<hex>) holding a temporary ledger's profile file and its "
        "running service, as ledger init; the service runs until `ledger service stop --ledger <profile>`",
        "profile (pass it as --ledger to later commands), root, address, accounts, ledger_commit",
        "NOT_TEMPORARY_PATH (--root outside the temporary root); PATH_EXISTS; DOLT_BINARY; LEDGER_START"),
         option("--root", help="new directory under the temporary root (default: a fresh one)")),
    command(ledger_sql, "ledger", "sql", "one read-only query with the reader account", (
        "the ledger at --at (default: the research branch head) with the reader account",
        "nothing",
        "at, ledger_commit, columns, rows (binary values as {bytes: N})",
        "WRITE_VIA_SQL (not exactly one statement starting with a read keyword, a /*! or /*+ comment, "
        "INTO OUTFILE, INTO DUMPFILE, LOAD_FILE or GET_LOCK); "
        "INVALID_REF, UNKNOWN_REF (--at); SQL_STATEMENT_FAILED (the server's error)"), LEDGER,
         option("query", help="one SELECT, SHOW, DESCRIBE, EXPLAIN, WITH, TABLE or VALUES statement"), AT),
    command(ledger_witness, "ledger", "witness", "timestamp out-of-sample registrations without a witness", (
        "out-of-sample registration commits and witness rows (writer); the pinned TSA roots",
        "sends each unwitnessed registration commit's hash to the RFC 3161 authority and records the verified "
        "token as one ledger commit each",
        "checked, already, witnessed [{commit, registration_ids, stamped_at}], failed [{commit, reason, "
        "registration_ids}]; exit 1 when any failed (an unreachable authority, or WITNESS_INVALID: a token does "
        "not verify or its time is out of range; later commits are still tried and earlier tokens stay)",
        "nothing"), LEDGER,
         option("--tsa-url", help="the only RFC 3161 timestamp authority to ask (default: DigiCert, "
                                  "then Sectigo when DigiCert grants no token)")),
    command(ledger_review, "ledger", "review", "the review at one exact version of the commits after --since", (
        "the ledger at --at (reader, which must hold no write privilege): the commits after --since (every commit "
        "without it), their row changes, constraint checks, readings, witnesses, runs and captures; the backup's "
        "head, read through linked table files",
        "nothing",
        "at, since, commit, tables_checked, *_checked counts, history, ok, findings [{code, table, record_id, commit, "
        "detail}] (a changed or removed commitment row, a reading replaced outside a reseal commit, a witness "
        "commit that adds no registration of its own, a run whose stored facts differ from its capture; "
        "HISTORY_REWRITTEN when --since is no ancestor, and then every commit is checked), "
        "limitations (HISTORY_UNCHECKED without a backup); exit 1 when not ok",
        "LEDGER_PERMISSION (the reader holds a write privilege); INVALID_REF, UNKNOWN_REF (--at); backup "
        "problems are findings, not refusals"), LEDGER,
         option("--since", help="the commit an earlier review checked (default: every commit)"), AT),
    command(ledger_export, "ledger", "export", "sync the full-history backup", (
        "the ledger head (reader) and the profile's backup directory",
        "<backup directory>/backup: dolt_backup of the full history, synced to the head; no ledger write",
        "ledger_commit, backup_path",
        "BACKUP_TARGET_UNSET; EXPORT_PATH_INVALID (the backup directory is in the service directory, the checkout or "
        "a Git work tree, or exists without a backup); BACKUP_DIVERGED; DOLT_BACKUP; LEDGER_UNAVAILABLE, "
        "LEDGER_PERMISSION (the service administrator cannot connect, backup)"), LEDGER),
    command(ledger_publish, "ledger", "publish", "push the ledger to its public DoltHub copy (administrator)", (
        "the administrator connection from service.json (the service must be running); origin, branches",
        "with --remote: origin (DoltHub only for the active ledger, file:// for any); the research branch to "
        "origin; no ledger commit",
        "database, remote, branch, head, previous_head, remote_set",
        "REMOTE_UNSET; REMOTE_MISMATCH (origin points elsewhere); PUBLISH_FORBIDDEN (DoltHub for a non-active "
        "ledger); DOLTHUB_CREDENTIALS; PUBLISH_REJECTED (remote changed elsewhere); PUBLISH_FAILED"), LEDGER,
         option("--remote", help="the DoltHub repository URL, set once "
                                 "(https://doltremoteapi.dolthub.com/<owner>/<repository>)"),
         epilog="Pushes the research branch and checks the remote head by a fetch. Never forces: a remote changed "
                "elsewhere is PUBLISH_REJECTED. Commands that change the ledger only commit locally; the ledger service "
                "under compose publishes every 5 minutes, and this publishes at once. --remote names origin once and "
                "installs the `dolt login` key in the service's Dolt home."),
]
