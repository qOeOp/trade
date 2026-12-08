"""RFC 3161 witnesses: offline verification, and stamping validation registration commits without network."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from ledger import db, strategies, witness
from tests.ledger.dolt import BINARY, SKIP, Service, sha, source
from tests.ledger.tsa import LocalAuthority
from tests.helpers import refused


FIXTURE = Path(__file__).with_name("fixtures") / "digicert-witness.tsr"
FIXTURE_COMMIT = "r1hp2ilqpahb7h6dulga0lnga1q87ouf"  # the Dolt commit this DigiCert response stamps


def token_of(response: Path) -> bytes:
    with tempfile.TemporaryDirectory() as directory:
        out = Path(directory, "token.der")
        subprocess.run(["openssl", "ts", "-reply", "-in", str(response), "-token_out", "-out", str(out)], check=True,
                       capture_output=True)
        return out.read_bytes()


@unittest.skipUnless(shutil.which("openssl"), "needs openssl")
class TokenTests(unittest.TestCase):
    def setUp(self):
        self.token = token_of(FIXTURE)

    def code(self, *args, **kwargs) -> str:
        return refused(lambda: witness.token_time(*args, **kwargs)).code

    def test_a_recorded_token_verifies_offline_and_gives_its_time(self):
        self.assertEqual(witness.token_time(self.token, FIXTURE_COMMIT), datetime(2026, 10, 11, 7, 9, 27, tzinfo=UTC))
        self.assertEqual(witness.token_time(self.token, FIXTURE_COMMIT, expected_nonce=0x1CD90CF33514E16E).year, 2026)

    def test_a_token_vouches_for_one_commit_its_own_bytes_nonce_and_roots(self):
        self.assertEqual(self.code(self.token, "a" * 32), "WITNESS_INVALID")
        altered = bytearray(self.token)
        altered[-40] ^= 0xFF
        self.assertEqual(self.code(bytes(altered), FIXTURE_COMMIT), "WITNESS_INVALID")
        self.assertEqual(self.code(self.token, FIXTURE_COMMIT, expected_nonce=1), "WITNESS_INVALID")
        self.assertEqual(self.code(b"", FIXTURE_COMMIT), "WITNESS_INVALID")
        authority = LocalAuthority()
        self.addCleanup(authority.close)
        with patch.object(witness, "_roots", return_value=authority.roots):
            self.assertEqual(self.code(self.token, FIXTURE_COMMIT), "WITNESS_INVALID")
        with patch.object(witness, "ROOTS_SHA256", "0" * 64):
            self.assertEqual(self.code(self.token, FIXTURE_COMMIT), "WITNESS_INVALID")


@unittest.skipUnless(BINARY and shutil.which("openssl"), SKIP)
class WitnessLedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        cls.profile = cls.service.ledger("witness")
        cls.published = strategies.publish_candidate(cls.profile, source("validated"), "validated", "Fixture",
                                                     "root")["ledger_commit"]
        cls.authority = LocalAuthority()
        cls.addClassCleanup(cls.authority.close)

    def setUp(self):
        self.conn = db.connect(self.profile, "writer")
        self.addCleanup(self.conn.close)
        for seam in (patch.object(witness, "_post", side_effect=self.authority.respond),
                     patch.object(witness, "_roots", return_value=self.authority.roots)):
            seam.start()
            self.addCleanup(seam.stop)

    def register(self, label: str, retry_of: int | None = None, universe_rule: str = "usdt-perp-listed30d-v1") -> str:
        """A validation registration row and its comparison design written directly (not through
        registration.validation.validation_register); returns its commit."""
        start = datetime(2030, 1, 1)

        def insert(conn, op):
            conn.rows("INSERT INTO comparison_design (method, block_days, resamples, inner_resamples, seed, alpha, "
                      "minimum_effect, design_reason) VALUES ('fixture', 5, 100, 10, 1, 0.05, 0, %s)", (label,))
            (design,), = conn.rows("SELECT LAST_INSERT_ID()")
            conn.rows("INSERT INTO validation_registration (source_sha256, market_day, universe_rule, window_start, "
                      "window_end, comparison_design_id, retry_of, op_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                      (sha(source("validated")), "2026-03-01", universe_rule, start, start + timedelta(days=90), design,
                       retry_of, op))
            return {}

        return db.write(self.conn, "validation_register", {"label": label}, "validation_registration", insert)["commit"]

    def stamp(self, commit, **kwargs):
        return witness.witness(self.conn, commit, **kwargs)

    def test_a_registration_commit_is_stamped_once_and_verified_on_read(self):
        commit = self.register("once")
        stamped = self.stamp(commit)
        self.assertEqual((stamped["status"], stamped["commit"], stamped["reason"]), ("stamped", commit, None))
        self.assertLess(abs(stamped["stamped_at"] - datetime.now(UTC)), timedelta(minutes=1))
        queries = self.authority.queries
        again = self.stamp(commit)
        self.assertEqual((again["status"], again["stamped_at"]), ("already_stamped", stamped["stamped_at"]))
        self.assertEqual(self.authority.queries, queries)
        self.assertEqual(witness.stamped_at(self.conn, commit), stamped["stamped_at"])
        self.assertIsNone(witness.stamped_at(self.conn, "0" * 32))
        (registration_id,), = self.service.sql(self.profile, "SELECT registration_id FROM witness WHERE commit_hash = %s",
                                               (commit,))[0:1]
        self.assertEqual(self.service.sql(self.profile, "SELECT to_commit FROM dolt_diff_validation_registration "
                                                        "WHERE to_registration_id = %s", (registration_id,)), [(commit,)])
        self.assertEqual(witness.registration_stamp(self.conn, registration_id), (commit, stamped["stamped_at"]))
        self.assertIsNone(witness.registration_stamp(self.conn, 999_999))
        unstamped = self.service.sql(self.profile, "SELECT to_registration_id FROM dolt_diff_validation_registration "
                                                   "WHERE to_commit = %s", (self.register("unstamped"),))[0][0]
        self.assertEqual(witness.registration_stamps(self.conn, [unstamped, registration_id, 999_999]),
                         {registration_id: (commit, stamped["stamped_at"]), unstamped: None, 999_999: None},
                         "#4284: every registration's stamp from the same reads")

    def test_only_registration_commits_are_stamped(self):
        head = self.published  # a commit that added a candidate, not a registration
        queries = self.authority.queries
        for commit in (head, "not-a-commit", None):
            with self.subTest(commit=commit):
                caught = refused(self.stamp, commit)
            self.assertEqual(caught.code, "NOT_REGISTRATION_COMMIT")
        self.assertEqual(self.authority.queries, queries, "nothing is sent for a commit that registered nothing")

    def test_an_unreachable_authority_is_a_failed_status_and_a_bad_token_a_refusal(self):
        commit = self.register("unreachable")
        with patch.object(witness, "_post", side_effect=OSError("offline")):
            failed = self.stamp(commit)
        self.assertEqual((failed["status"], failed["reason"], failed["stamped_at"]),
                         ("failed", "WITNESS_UNAVAILABLE", None))
        with patch.object(witness, "_post", return_value=b"not a response"):
            self.assertEqual(self.stamp(commit)["status"], "failed")
        other = LocalAuthority()
        self.addCleanup(other.close)
        with patch.object(witness, "_roots", return_value=other.roots):
            caught = refused(self.stamp, commit)
        self.assertEqual(caught.code, "WITNESS_INVALID")
        with patch.object(witness, "CLOCK_TOLERANCE", timedelta(days=-1)):
            caught = refused(self.stamp, commit)
        self.assertEqual(caught.code, "WITNESS_INVALID")
        self.assertEqual(self.service.sql(self.profile, "SELECT COUNT(*) FROM witness WHERE commit_hash = %s",
                                          (commit,)), [(0,)])
        for url in ("http://timestamp.example.invalid", witness.DIGICERT_HTTP + ".example.invalid"):
            self.assertEqual(refused(witness.witness, self.conn, commit, tsa_url=url).code, "USAGE_ERROR")

    def test_an_unreachable_default_authority_passes_to_the_next(self):
        commit = self.register("fallback")
        asked = []

        def post(url, query):
            asked.append(url)
            if url == witness.TSA_URLS[0]:
                raise OSError("connection refused")
            return self.authority.respond(url, query)

        with patch.object(witness, "_post", side_effect=post):
            stamped = self.stamp(commit)
        self.assertEqual(stamped["status"], "stamped")
        self.assertEqual(asked, list(witness.TSA_URLS[:2]))
        self.assertEqual(witness.stamped_at(self.conn, commit), stamped["stamped_at"])
        explicit = self.register("explicit")
        with patch.object(witness, "_post", side_effect=post):
            failed = self.stamp(explicit, tsa_url=witness.TSA_URLS[0])
        self.assertEqual((failed["status"], failed["reason"]), ("failed", "WITNESS_UNAVAILABLE"))
        self.assertEqual(asked[2:], [witness.TSA_URLS[0]])

    def test_a_stalled_default_authority_is_abandoned_for_the_next(self):
        commit = self.register("stalled")
        release = threading.Event()
        self.addCleanup(release.set)
        asked: list[str] = []

        def post(url, query):
            asked.append(url)
            if url == witness.TSA_URLS[0]:
                release.wait(60)  # an authority that accepts the connection and never answers
                raise OSError("released")
            return self.authority.respond(url, query)

        ask = witness._ask

        def bounded(url, query):
            # #5133: shorten the deadline only for the stalled authority so parallel CPU load cannot cut off the next.
            deadline = 0.5 if url == witness.TSA_URLS[0] else witness.TSA_DEADLINE
            with patch.object(witness, "TSA_DEADLINE", deadline):
                return ask(url, query)

        started = time.monotonic()
        with patch.object(witness, "_post", side_effect=post), patch.object(witness, "_ask", side_effect=bounded):
            stamped = self.stamp(commit)
        self.assertEqual((stamped["status"], asked), ("stamped", list(witness.TSA_URLS[:2])))
        self.assertLess(time.monotonic() - started, 30)

    def test_a_retry_keeps_the_candidate_universe_and_window(self):
        self.register("original")
        (original,), = self.service.sql(self.profile, "SELECT MAX(registration_id) FROM validation_registration")
        self.register("retry", retry_of=original)
        seq = self.service.sql(self.profile, "SELECT seq FROM ledger_head")
        self.assertEqual(refused(self.register, "drifted retry", retry_of=original,
                                 universe_rule="pool-v2").code, "DOLT_SQL_ERROR")
        self.assertEqual(self.service.sql(self.profile, "SELECT seq FROM ledger_head"), seq)

    def test_sync_stamps_every_registration_still_missing_a_token(self):
        first, second = self.register("sync-a"), self.register("sync-b")
        self.stamp(first)
        synced = witness.sync_witness(self.conn)
        (registration_id,), = self.service.sql(self.profile, "SELECT to_registration_id FROM "
                                                             "dolt_diff_validation_registration WHERE to_commit = %s",
                                               (second,))
        self.assertIn({"commit": second, "registration_ids": [registration_id],
                       "stamped_at": witness.stamped_at(self.conn, second)}, synced["witnessed"])
        self.assertNotIn(first, [item["commit"] for item in synced["witnessed"]])
        self.assertGreaterEqual(synced["already"], 1)
        self.assertEqual(witness.sync_witness(self.conn)["witnessed"], [])
        self.assertEqual(refused(witness.sync_witness, self.conn, "http://timestamp.example.invalid").code,
                         "USAGE_ERROR")

    def ahead(self, commits: dict[str, timedelta]):
        """Patch the registration lookup so each named commit's created_at reads as its Dolt host ahead by that much."""
        real = witness._registered

        def shifted(conn, commit):
            found = real(conn, commit)
            return found if found is None else (found[0], found[1] + commits.get(commit, timedelta()))

        return patch.object(witness, "_registered", side_effect=shifted)

    def test_an_honest_token_from_a_fast_dolt_clock_is_kept_within_the_tolerance(self):
        commit = self.register("fast clock")
        with self.ahead({commit: timedelta(seconds=2)}):
            self.assertEqual(self.stamp(commit)["status"], "stamped")
        late = self.register("far ahead")
        with self.ahead({late: witness.CLOCK_TOLERANCE + timedelta(minutes=1)}):
            self.assertEqual(refused(self.stamp, late).code, "WITNESS_INVALID")

    def test_sync_records_a_refused_commit_and_goes_on_with_the_rest(self):
        witness.sync_witness(self.conn)  # earlier tests' registrations are not this test's subject
        refused_commit, later = self.register("sync-refused"), self.register("sync-later")
        with self.ahead({refused_commit: timedelta(days=1)}):
            synced = witness.sync_witness(self.conn)
        self.assertEqual([(item["commit"], item["reason"]) for item in synced["failed"]],
                         [(refused_commit, "WITNESS_INVALID")])
        self.assertEqual([item["commit"] for item in synced["witnessed"]], [later])
        self.assertIsNone(witness.stamped_at(self.conn, refused_commit))
