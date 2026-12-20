"""`ledger sql`: one read statement with the reader account, pinned to an exact version.

The server refuses writes: the reader account holds SELECT only, the pinned `database/<commit>` revision cannot
change, the service config refuses server file reads and writes (ledger.server.NO_FILE_IO), and the client sends one
statement at a time (no multi-statement flag). tests.ledger.test_sql and the `ledger sql` command test measure this on
the pinned Dolt: the reader is refused the Dolt procedures that change a branch, tag, remote, backup or storage, and
SET GLOBAL or SET PERSIST also inside a `/*!` comment (Dolt 2.4.2 let any account set them; 2.7.2 asks for SUPER); a
second statement after `;` does not run; no server file is read or written.

So the check here only names the statement kind by its first word, which keeps the refusal plain, and refuses GET_LOCK,
the one thing the server lets a SELECT-only account do that the ledger minds: a named lock outlives the statement,
and `ledger publish` and `ledger sync` wait on one.
"""

from __future__ import annotations

from decimal import Decimal
import re

import pymysql

from ledger import db
from shared.refusals import refuse


READ_FIRST = ("SELECT", "SHOW", "DESCRIBE", "DESC", "EXPLAIN", "WITH", "TABLE", "VALUES")
WORD = re.compile(r"[A-Za-z_]+")

# Anywhere in the text, quoted or not, as the server also runs `` `GET_LOCK`('x', 0) ``: a string or a comment that
# contains one is refused with it.
LOCK = re.compile(r"GET_LOCK", re.I)


def first_word(query: str) -> str:
    """The first word after leading spaces, opening parentheses and plain comments, in capitals ('' when none)."""
    at = 0
    while at < len(query):
        if query[at].isspace() or query[at] == "(":
            at += 1
        elif query.startswith(("--", "#"), at):
            newline = query.find("\n", at)
            at = len(query) if newline < 0 else newline + 1
        elif query.startswith("/*", at) and not query.startswith(("/*!", "/*+"), at):  # those two the server runs
            close = query.find("*/", at + 2)
            at = len(query) if close < 0 else close + 2
        else:
            break
    word = WORD.match(query, at)
    return word.group(0).upper() if word else ""


def check(query: str) -> str:
    """The statement's first word, or WRITE_VIA_SQL unless it is a read keyword and the text names no GET_LOCK.
    Everything else is the server's to refuse."""
    word = first_word(query or "")
    if word not in READ_FIRST:
        raise refuse("WRITE_VIA_SQL", "a statement starts with one of " + ", ".join(READ_FIRST),
                     expected="a single read statement")
    if LOCK.search(query):
        raise refuse("WRITE_VIA_SQL", "GET_LOCK holds a named lock the ledger's writers wait on and is not accepted",
                     expected="a single read statement")
    return word


def read_line(profile: db.LedgerProfile, line: str, query: str) -> dict:
    """The rows of one checked read statement on an earlier line's ledger, at the head of its archive branch the
    service fetched (ledger.publish.fetch_archives): LINE_NOT_FETCHED without one. Its schema is that line's own, so
    no schema version is checked: the rows inform a hypothesis, and nothing reads them as this line's records."""
    from ledger import publish
    check(query)
    if line not in publish.earlier_lines():
        raise refuse("LINE_NOT_FETCHED", f"{line!r} is not a line before {publish.LINE}",
                     expected=", ".join(publish.earlier_lines()) or "none")
    with db.connect(profile, "reader") as conn:
        found = conn.rows("SELECT hash FROM dolt_remote_branches WHERE name = %s", (publish.archive_ref(line),))
        if not found:
            raise refuse("LINE_NOT_FETCHED", f"the ledger service holds no archive of line {line}: it fetches the "
                         "earlier lines' branches of a DoltHub origin at its rounds", missing=(line,))
        (commit,), = found
        if not publish.COMMIT.fullmatch(commit):
            raise ValueError(f"{commit!r} is not a Dolt commit")
        conn.rows(f"USE `{profile.database}/{commit}`")
        with conn.raw.cursor() as cursor:
            try:
                cursor.execute(query.strip().rstrip(";"))
            except pymysql.MySQLError as exc:
                raise db.sql_error(exc, statement=True) from exc
            columns = [column[0] for column in cursor.description or ()]
            rows = [list(row) for row in cursor.fetchall()]
    return {"line": line, "ledger_commit": commit, "columns": columns, "rows": rows}


def read(profile: db.LedgerProfile, query: str, at: str | None = None) -> dict:
    """The rows of one checked read statement at `at` (default: the research branch head)."""
    word = check(query)
    with db.read_as_of(profile, at) as conn:
        if word == "EXPLAIN":
            # Dolt sends unavailable plan estimates as literal NULL in numeric fields (2.4.2; 2.7.2 too, 2026-11-11).
            # Scope the compatibility decoding to this read connection's EXPLAIN result.
            conn.raw.decoders = {
                kind: (lambda value, convert=convert: None if value == "NULL" else convert(value))
                if convert in (int, float, Decimal) else convert
                for kind, convert in conn.raw.decoders.items()}
        with conn.raw.cursor() as cursor:
            try:
                cursor.execute(query.strip().rstrip(";"))
            except pymysql.MySQLError as exc:
                raise db.sql_error(exc, statement=True) from exc
            columns = [column[0] for column in cursor.description or ()]
            found = [list(row) for row in cursor.fetchall()]
        return {"at": at, "ledger_commit": conn.resolved_commit, "columns": columns, "rows": found}
