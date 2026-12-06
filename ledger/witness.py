"""External time witness for validation registrations (`ledger.witness`, `ledger.sync_witness`,
`ledger.token_time`, `ledger.stamped_at`).

After a validation registration's commit lands, the SHA-256 of its 32-character commit hash is
sent to a public RFC 3161 timestamp authority; only that digest leaves the machine. The returned
TimeStampToken is verified offline with `openssl ts -verify` against the pinned roots, as of its
own genTime, and stored by a second write in `witness` beside the registration that commit added.
The token's genTime is the only time it proves: the registration existed then.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
import hashlib
import http.client
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request

from ledger import db
from shared.errors import Refusal
from shared.refusals import refuse


# The default authorities, tried in order until one grants a token: each chains to a root pinned in
# `tsa-roots.pem` (DigiCert Trusted Root G4, USERTrust RSA). DigiCert serves RFC 3161 only over plain HTTP (its
# port 443 refuses), the one http endpoint admitted: a token's trust is its signature against the pinned roots.
DIGICERT_HTTP = "http://timestamp.digicert.com"
TSA_URLS = (DIGICERT_HTTP, "https://timestamp.sectigo.com")
ROOTS = Path(__file__).with_name("tsa-roots.pem")
ROOTS_SHA256 = "133af3571b9f12e4bd82b95ebbda550f7fbc47705c72bc5265495a270c03997e"
COMMIT = re.compile(r"[0-9a-v]{32}\Z")
CLOCK_TOLERANCE = timedelta(seconds=300)  # uncalibrated example value
# The whole wait for one authority; a socket timeout bounds each operation and each address, not the request.
TSA_DEADLINE = 30.0  # seconds, uncalibrated example value
_TIME = re.compile(r"Time stamp: (\w{3})\s+(\d+) (\d\d:\d\d:\d\d)(?:\.(\d+))? (\d{4}) GMT")
_NONCE = re.compile(r"Nonce: 0x([0-9A-Fa-f]+)")


def _openssl(*argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(["openssl", *argv], capture_output=True, text=True, check=False, timeout=60)


def _invalid(commit: str, why: str) -> Refusal:
    return refuse("WITNESS_INVALID", f"the timestamp token for {commit} {why}", missing=(str(commit),))


def _roots() -> Path:
    if hashlib.sha256(ROOTS.read_bytes()).hexdigest() != ROOTS_SHA256:
        raise refuse("WITNESS_INVALID", "the shipped timestamp roots differ from their pinned hash")
    return ROOTS


def token_time(token: bytes, commit: str, expected_nonce: int | None = None) -> datetime:
    """Verify a TimeStampToken (DER) for `commit` offline against the pinned roots; return its genTime (UTC)."""
    if not isinstance(token, bytes) or not token or not isinstance(commit, str) or not COMMIT.fullmatch(commit):
        raise _invalid(str(commit), "or its commit is malformed")
    roots = _roots()
    with tempfile.TemporaryDirectory() as directory:
        data, path = Path(directory, "commit"), Path(directory, "token.der")
        data.write_text(commit, encoding="ascii")
        path.write_bytes(token)
        text = _openssl("ts", "-reply", "-in", str(path), "-token_in", "-text")
        found = _TIME.search(text.stdout)
        if text.returncode or not found or "Hash Algorithm: sha256" not in text.stdout:
            raise _invalid(commit, "is unreadable or not a SHA-256 TSTInfo")
        month, day, clock, fraction, year = found.groups()
        moment = datetime.strptime(f"{month} {day} {clock} {year}", "%b %d %H:%M:%S %Y").replace(tzinfo=UTC)
        if fraction:
            moment = moment.replace(microsecond=int(fraction.ljust(6, "0")[:6]))
        if expected_nonce is not None:
            nonce = _NONCE.search(text.stdout)
            if nonce is None or int(nonce.group(1), 16) != expected_nonce:
                raise _invalid(commit, "does not carry the request's nonce")
        checked = _openssl("ts", "-verify", "-in", str(path), "-token_in", "-data", str(data), "-CAfile", str(roots),
                           "-attime", str(int(moment.timestamp())))
        if checked.returncode or "Verification: OK" not in checked.stdout:
            raise _invalid(commit, "does not verify against the commit and the pinned roots")
    return moment


def _query(commit: str) -> tuple[bytes, int]:
    """A TimeStampReq for SHA-256(commit) with a random nonce and certReq; returns (DER, nonce)."""
    with tempfile.TemporaryDirectory() as directory:
        data, query = Path(directory, "commit"), Path(directory, "query.tsq")
        data.write_text(commit, encoding="ascii")
        made = _openssl("ts", "-query", "-data", str(data), "-sha256", "-cert", "-out", str(query))
        text = _openssl("ts", "-query", "-in", str(query), "-text")
        nonce = _NONCE.search(text.stdout)
        if made.returncode or text.returncode or nonce is None:
            raise RuntimeError("openssl cannot build a timestamp query")
        return query.read_bytes(), int(nonce.group(1), 16)


def _post(url: str, query: bytes) -> bytes:
    request = urllib.request.Request(url, data=query, headers={"Content-Type": "application/timestamp-query"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def _ask(url: str, query: bytes) -> bytes:
    """`_post` bounded by TSA_DEADLINE as a whole; a stalled authority is abandoned as a TimeoutError."""
    outcome: dict = {}

    def run() -> None:
        try:
            outcome["response"] = _post(url, query)
        except BaseException as exc:  # handed to the caller below
            outcome["error"] = exc

    thread = threading.Thread(target=run, name=f"tsa {url}", daemon=True)
    thread.start()
    thread.join(TSA_DEADLINE)
    if thread.is_alive():
        raise TimeoutError(f"{url} gave no timestamp response within {TSA_DEADLINE:g} s")
    if "error" in outcome:
        raise outcome["error"]
    return outcome["response"]


def _granted_token(response: bytes) -> bytes | None:
    """The TimeStampToken of a granted TimeStampResp, else None."""
    with tempfile.TemporaryDirectory() as directory:
        reply, token = Path(directory, "reply.tsr"), Path(directory, "token.der")
        reply.write_bytes(response)
        text = _openssl("ts", "-reply", "-in", str(reply), "-text")
        if text.returncode or not re.search(r"Status: Granted", text.stdout):
            return None
        out = _openssl("ts", "-reply", "-in", str(reply), "-token_out", "-out", str(token))
        return token.read_bytes() if out.returncode == 0 and token.exists() else None


def _registered(conn: db.LedgerConnection, commit: str) -> tuple[int, datetime] | None:
    """(registration_id, created_at) of the one validation registration `commit` added."""
    found = conn.rows("SELECT to_registration_id, to_created_at FROM dolt_diff_validation_registration WHERE "
                      "to_commit = %s AND diff_type = 'added'", (commit,))
    return (found[0][0], found[0][1]) if len(found) == 1 else None


def _stored(conn: db.LedgerConnection, commit: str) -> dict | None:
    return conn.one("SELECT token FROM witness WHERE commit_hash = %s", (commit,))


def _authorities(tsa_url: str | None) -> tuple[str, ...]:
    urls = (tsa_url,) if tsa_url else TSA_URLS
    if not all(url.startswith("https://") or url == DIGICERT_HTTP for url in urls):
        raise refuse("USAGE_ERROR", f"the timestamp authority endpoint must be https or {DIGICERT_HTTP}",
                     missing=("--tsa-url",))
    return urls


def witness(conn: db.LedgerConnection, commit: str | None, tsa_url: str | None = None) -> dict:
    """Timestamp one validation registration commit and store the token; idempotent per commit.

    Without `tsa_url` the default authorities are asked in order and the first granted token is
    verified and kept; an unreachable or refusing authority passes to the next.
    """
    urls = _authorities(tsa_url)
    registered = None
    if isinstance(commit, str) and COMMIT.fullmatch(commit):
        registered = _registered(conn, commit)
    if commit is None or registered is None:
        raise refuse("NOT_REGISTRATION_COMMIT", f"commit {commit!r} added no validation registration",
                     missing=(str(commit),))
    result: dict = {"commit": commit, "reason": None}
    stored = _stored(conn, commit)
    if stored is not None:
        return {**result, "status": "already_stamped", "stamped_at": token_time(bytes(stored["token"]), commit)}
    query, nonce = _query(commit)
    token = None
    for url in urls:
        try:
            token = _granted_token(_ask(url, query))
        except (OSError, urllib.error.URLError, http.client.HTTPException):
            token = None
        if token is not None:
            break
    if token is None:
        return {**result, "status": "failed", "stamped_at": None, "reason": "WITNESS_UNAVAILABLE"}
    moment = token_time(token, commit, nonce)
    registration_id, created_at = registered
    # Both bounds allow CLOCK_TOLERANCE: created_at is the Dolt server's clock and the upper bound the CLI host's,
    # clocks the operator controls. The ordering guarantee is the authority's signature over the commit hash, which
    # cannot exist before the commit.
    earliest = created_at.replace(tzinfo=UTC) - CLOCK_TOLERANCE
    if moment < earliest or moment > datetime.now(UTC) + CLOCK_TOLERANCE:
        raise _invalid(commit, "has a genTime before the registration or after the local clock")

    def insert(c, op):
        c.rows("INSERT INTO witness (commit_hash, registration_id, token) VALUES (%s, %s, %s)",
               (op, registration_id, token))
        return {"commit_hash": op}

    try:
        written = db.write(conn, "witness", {"commit": commit}, "witness", insert, op_id=commit, key="commit_hash")
    except Refusal as exc:
        if exc.code == "CONCURRENT_WRITE" and _stored(conn, commit) is not None:
            return witness(conn, commit, tsa_url)
        raise
    if written["replayed"]:
        return witness(conn, commit, tsa_url)
    return {**result, "status": "stamped", "stamped_at": moment}


def stamped_at(conn: db.LedgerConnection, commit: str) -> datetime | None:
    """The verified genTime of the commit's stored token, or None when it has none."""
    stored = _stored(conn, commit)
    return None if stored is None else token_time(bytes(stored["token"]), commit)


def registration_stamp(conn: db.LedgerConnection, registration_id: int) -> tuple[str, datetime] | None:
    """(commit, verified genTime) of the witness of a validation registration, or None when it has none: a
    witness row counts only when its commit is the one that added this registration."""
    found = registration_stamps(conn, (registration_id,))[registration_id]
    if isinstance(found, Refusal):
        raise found
    return found


def registration_stamps(conn: db.LedgerConnection,
                        registration_ids: Iterable[int]) -> dict[int, tuple[str, datetime] | None | Refusal]:
    """registration_stamp of each registration, by ID, from one read of the witness rows and one of the commits that
    added them; a token that does not verify maps to its refusal."""
    ids = sorted(set(registration_ids))
    rows = conn.rows_in("SELECT registration_id, commit_hash, token FROM witness WHERE registration_id IN ()", ids)
    added: dict[str, list[int]] = {}
    for commit, registration_id in conn.rows_in(
            "SELECT to_commit, to_registration_id FROM dolt_diff_validation_registration WHERE diff_type = 'added' "
            "AND to_commit IN ()", [commit for _, commit, _ in rows]):
        added.setdefault(commit, []).append(registration_id)
    found: dict[int, tuple[str, datetime] | None | Refusal] = dict.fromkeys(ids)
    for registration_id, commit, token in rows:
        if added.get(commit) == [registration_id]:  # the one registration its commit added
            try:
                found[registration_id] = commit, token_time(bytes(token), commit)
            except Refusal as exc:
                found[registration_id] = exc
    return found


def sync_witness(conn: db.LedgerConnection, tsa_url: str | None = None) -> dict:
    """Timestamp the commit of every validation registration that has no token yet, oldest first; each
    witnessed or failed commit (a refused one with its refusal code) comes with the registration it added."""
    _authorities(tsa_url)  # a disallowed endpoint is refused even when nothing is pending
    pending = conn.rows(
        "SELECT d.to_commit, d.to_registration_id FROM dolt_diff_validation_registration d WHERE d.diff_type = 'added' "
        "AND NOT EXISTS (SELECT 1 FROM witness w WHERE w.registration_id = d.to_registration_id) "
        "ORDER BY d.to_registration_id")
    (already,), = conn.rows("SELECT COUNT(*) FROM witness")
    witnessed, failed = [], []
    for commit, registration_id in pending:
        try:
            outcome = witness(conn, commit, tsa_url)
        except Refusal as exc:  # the refusal stays this commit's; later registrations still get their witness
            outcome = {"status": "failed", "reason": exc.code}
        if outcome["status"] == "stamped":
            witnessed.append({"commit": commit, "registration_ids": [registration_id],
                              "stamped_at": outcome["stamped_at"]})
        elif outcome["status"] == "already_stamped":
            already += 1
        else:
            failed.append({"commit": commit, "reason": outcome["reason"], "registration_ids": [registration_id]})
    return {"witnessed": witnessed, "already": already, "failed": failed}
