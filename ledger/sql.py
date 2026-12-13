"""`ledger sql`: one read statement with the reader account, pinned to an exact version.

The reader account on a pinned revision database is the write boundary. The check here keeps statements such as
SET PERSIST off the reader path (any account could run it on Dolt 2.4.2; 2.7.2 asks for SUPER, measured 2026-11-11),
the server's files out of reach (the service config refuses them too: ledger.server.NO_FILE_IO) and named locks out
of a read, so a reader cannot hold the lock `ledger publish` or `ledger sync` waits on. Nothing inside a string,
a quoted name or a comment is scanned for keywords, except a quoted name the server would call.
"""

from __future__ import annotations

from decimal import Decimal
import re

import pymysql

from ledger import db
from shared.refusals import refuse


# Statement kinds: reads only, by the first word.
READ_FIRST = ("SELECT", "SHOW", "DESCRIBE", "DESC", "EXPLAIN", "WITH", "TABLE", "VALUES")
# Reserved words that make a statement led by one of those a write: `WITH ... DELETE`, `EXPLAIN ANALYZE UPDATE` (which
# runs it). Reserved, so never an unquoted name; `SELECT ... FOR UPDATE` is refused with them.
WRITES = {"DELETE", "INSERT", "UPDATE"}


# Strings, quoted names and comments in one left-to-right pass, as the server lexes them: whichever starts first owns
# the text to its end, so a quote inside a comment or a comment marker inside a string hides nothing from the check.
# Dolt 2.7.2 takes `--` as a comment with or without a space after it (`SELECT 2 --1` answers 2, measured 2026-12-12;
# MySQL wants the space), so this does too.
LEXEMES = re.compile(r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.)*\"|`[^`]*`|--[^\n]*|#[^\n]*|/\*.*?\*/", re.S)


# Dolt executes the body of a /*! */ comment (measured: `/*!SET PERSIST max_connections = */ (SELECT 7)` sets it on
# 2.4.2; on 2.7.2 a reader gets the SET's privilege error, 2026-11-11), and /*+ */ carries optimizer hints; neither is
# a comment to it, so neither is accepted anywhere outside a string.
EXECUTABLE_COMMENT = re.compile(r"/\*[!+]")


SERVER_FILES = {"OUTFILE", "DUMPFILE", "LOAD_FILE"}  # server file writes and reads
LOCKS = {"GET_LOCK"}  # a named lock held for the connection's life


# Dolt calls a built-in function through a quoted name too (`` `LOAD_FILE`('/etc/hosts') `` reads the file, measured on
# 2.7.2, 2026-12-12), so a quoted name of a refused function followed by `(` counts as that function.
CALLED = re.compile(r"\s*\(")


def statement_words(query: str) -> tuple[str, list[str], bool]:
    """The query with strings, quoted names and comments blanked (same length), its words in upper case (a quoted
    name of a refused function that is called among them), and whether it holds an executable comment."""
    executable = False
    called: list[tuple[int, str]] = []

    def blank(lexeme: re.Match) -> str:
        nonlocal executable
        text = lexeme.group()
        if text[0] in "-#/" and EXECUTABLE_COMMENT.search(text):
            executable = True
        if text[0] == "`" and text[1:-1].upper() in SERVER_FILES | LOCKS:
            called.append((lexeme.end(), text[1:-1].upper()))
        return " " * len(text)

    stripped = LEXEMES.sub(blank, query)
    executable = executable or bool(EXECUTABLE_COMMENT.search(stripped))  # an unclosed /*! is no comment either
    words = re.findall(r"[A-Za-z_]+", stripped.upper())
    words += [name for end, name in called if CALLED.match(stripped, end)]
    return stripped, words, executable


def check(query: str) -> list[str]:
    """The statement's words, or WRITE_VIA_SQL unless it is exactly one read that reaches no server file or lock."""
    stripped, words, executable = statement_words(query or "")
    body = stripped.strip().rstrip(";").strip()
    if not words or words[0] not in READ_FIRST or ";" in body or executable or WRITES.intersection(words):
        raise refuse("WRITE_VIA_SQL", "only one " + ", ".join(READ_FIRST) + " statement is accepted",
                     expected="a single read statement")
    if SERVER_FILES.intersection(words):
        raise refuse("WRITE_VIA_SQL", "INTO OUTFILE, INTO DUMPFILE and LOAD_FILE reach server files and are not accepted",
                     expected="a single read statement")
    if LOCKS.intersection(words):
        raise refuse("WRITE_VIA_SQL", "GET_LOCK holds a named lock the ledger's writers wait on and is not accepted",
                     expected="a single read statement")
    return words


def read(profile: db.LedgerProfile, query: str, at: str | None = None) -> dict:
    """The rows of one checked read statement at `at` (default: the research branch head)."""
    words = check(query)
    with db.read_as_of(profile, at) as conn:
        if words[0] == "EXPLAIN":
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
