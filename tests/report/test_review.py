"""The whole-ledger review, export and backup and the cross-image comparison on throwaway ledgers, including
ledgers tampered with through the administrator account the way the review exists to find. Never the active
ledger."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from ledger import admin, db, execution
from shared import paths
from replay import entry
from report import review
from shared.errors import Refusal
from shared.refusals import refuse
from tests.ledger.dolt import BINARY, MARKET_DAY, SKIP, source
from tests.registration.world import RUNNER_ARGV, World
from tests.replay.world import ReplayWorld, registered_grid
from tests.helpers import refused, tempdir


FINGERPRINT = {"fills": {"rows": 2, "sha256": "1" * 64}}


def codes(found: dict) -> list[str]:
    return sorted({item["code"] for item in found["findings"]})


@unittest.skipUnless(BINARY, SKIP)
class TamperTests(unittest.TestCase):
    """A registration world: a fixture run without a capture, a backup, and then the administrator's
    tampering."""

    @classmethod
    def setUpClass(cls):
        cls.world = world = World("tamper")
        cls.addClassCleanup(world.close)
        cls.registration = world.register(world.body(["rsi@1"], {"rsi@1": world.prechecked(source("root"))}))[
            "registration_id"]
        cls.fixture_run = world.seal_run(world.research_trial(cls.registration, source("root")))
        cls.backups = tempdir(cls.addClassCleanup, prefix="backups-", dir="/tmp")
        cls.profile = replace(world.profile, backup_root=cls.backups / "export")

    def setUp(self):
        self.world = self.__class__.world

    def reader(self):
        return db.connect(self.profile, "reader")

    def admin_sql(self, *statements: str) -> None:
        conn = self.world.service.admin(self.world.profile)
        try:
            with conn.cursor() as cursor:
                for statement in statements:
                    cursor.execute(statement)
        finally:
            conn.close()

    def test_1_the_review_reports_what_the_records_lack_and_the_export_writes_the_manifest(self):
        with self.reader() as conn:
            found = review.review_all(conn)
        self.assertEqual(found["history"]["status"], "no_backup")
        self.assertEqual(found["limitations"], [review.HISTORY_UNCHECKED])
        self.assertEqual(codes(found), ["CAPTURE_MISSING"])
        self.assertEqual((found["runs_checked"], found["registrations_checked"]), (1, 1))
        with db.connect(self.profile, "writer") as writer:
            self.assertEqual(refused(review.review_all, writer).code, "LEDGER_PERMISSION")
        backed_up = admin.back_up(self.profile, self.profile.backup_root)
        self.assertEqual(admin.backup_head(Path(backed_up["backup_path"])), backed_up["ledger_commit"])
        with self.reader() as conn:
            backed = review.review_all(conn)
        self.assertEqual((backed["history"]["status"], backed["limitations"]), ("current", []))
        self.assertNotIn("BACKUP_BEHIND", codes(backed))
        self.admin_sql("CALL DOLT_COMMIT('--allow-empty', '-m', 'a later commit')")
        with self.reader() as conn:
            later = review.review_all(conn)
        self.assertEqual((later["history"]["status"], later["history"]["commits_behind"]), ("behind", 1))
        self.assertIn("BACKUP_BEHIND", codes(later), "U2: a backup behind the head is a finding")

    def test_2_a_backup_goes_outside_checkouts_and_refuses_a_broken_backup(self):
        inside = paths.REPOSITORY / "export-here"
        self.assertEqual(refused(admin.back_up, self.profile, inside).code, "EXPORT_PATH_INVALID")
        foreign = self.backups / "foreign"
        foreign.mkdir()
        self.assertEqual(refused(admin.back_up, self.profile, foreign).code, "EXPORT_PATH_INVALID")
        (foreign / "backup.partial").mkdir()
        self.assertEqual(refused(admin.back_up, self.profile, foreign).code, "EXPORT_PATH_INVALID")
        unreadable = self.backups / "unreadable" / "backup"
        unreadable.mkdir(parents=True)
        unreadable.chmod(0)
        self.addCleanup(unreadable.chmod, 0o700)
        self.assertEqual(refused(admin.back_up, self.profile, unreadable.parent).code, "EXPORT_PATH_INVALID",
                         "#4207: a backup directory this user cannot read")
        broken = self.backups / "broken" / "backup"
        broken.mkdir(parents=True)
        (broken / "chunk").write_text("not a Dolt store")
        self.assertEqual(refused(admin.back_up, self.profile, broken.parent).code, "DOLT_BACKUP")

    def test_2b_a_commit_landing_during_a_backup_is_backed_up_and_a_foreign_head_is_refused(self):
        """#5183: the head read before the sync is in the history of the newer head the backup holds."""
        syncing, destination = admin.sync_backup, self.backups / "racing"

        def racing(profile, target, head):
            self.admin_sql("CALL DOLT_COMMIT('--allow-empty', '-m', 'a concurrent commit')")
            return syncing(profile, target, head)

        with patch.object(admin, "sync_backup", racing):
            try:
                backed_up = admin.back_up(self.profile, destination)
            except Refusal as exc:
                self.fail(f"a backup holding the head read was refused: {exc}")
        with self.reader() as conn:
            self.assertEqual(backed_up["ledger_commit"], db.head_commit(conn))
        self.assertEqual(admin.backup_head(Path(backed_up["backup_path"])), backed_up["ledger_commit"])
        caught = refused(admin.sync_backup, self.profile, Path(backed_up["backup_path"]), "0" * 32)
        self.assertEqual(caught.code, "DOLT_BACKUP", "a head the backup's history lacks is still refused")

    def test_4_a_registration_added_in_its_trials_own_commit_is_found(self):
        with self.reader() as conn:
            self.assertNotIn("REGISTRATION_AFTER_TRIAL", codes(review.review_all(conn)))  # the product's order
        registration = ("line_id, retry_of, control_trial_id, method, block_days, resamples, inner_resamples, seed, alpha, "
                        "minimum_effect, design_reason, image_ref, market_day, "
                        "universe_rule, lifecycle_bundle, export_sha256, comparable_config_sha256, body")
        trial = ("purpose, source_sha256, line_id, image_ref, platform, build_revision, market_day, "
                 "universe_rule, lifecycle_bundle, export_sha256, comparable_config_sha256, execution, "
                 "starting_balance, input_start, trade_start, trade_end, runner_argv")
        self.admin_sql(
            f"INSERT INTO research_registration ({registration}, op_id) SELECT {registration}, 'tamper:registration' "
            f"FROM research_registration WHERE registration_id = {self.registration}",
            "INSERT INTO registration_grid_point (registration_id, source_sha256, source_review_id) SELECT "
            "(SELECT registration_id FROM research_registration WHERE op_id = 'tamper:registration'), source_sha256, "
            f"source_review_id FROM registration_grid_point WHERE registration_id = {self.registration}",
            f"INSERT INTO trial ({trial}, research_registration_id, op_id) SELECT {trial}, (SELECT registration_id FROM "
            "research_registration WHERE op_id = 'tamper:registration'), 'tamper:trial' FROM trial WHERE trial_id = "
            f"{self.fixture_run}",
            "CALL DOLT_COMMIT('-a', '-m', 'tamper: a registration and its trial in one commit')")
        with self.reader() as conn:
            found = review.review_all(conn)
        same = [item for item in found["findings"] if item["code"] == "REGISTRATION_AFTER_TRIAL"]
        self.assertEqual(len(same), 1, same)
        self.assertIn("same commit", same[0]["detail"])

    def test_5_tampering_through_the_administrator_is_found(self):
        (rsi,), = self.world.service.sql(self.world.profile, "SELECT source_sha256 FROM candidate WHERE strategy_id = "
                                                             "'rsi' AND revision = 1")
        self.admin_sql("UPDATE candidate SET description = 'rewritten' WHERE strategy_id = 'rsi' AND revision = 1",
                       "CALL DOLT_COMMIT('-a', '-m', 'tamper: change a row')")
        backed = admin.back_up(self.profile, self.profile.backup_root)["ledger_commit"]
        self.admin_sql("CALL DOLT_COMMIT('--amend', '--allow-empty', '-m', 'tamper: amend the backed-up head')")
        self.admin_sql("SET FOREIGN_KEY_CHECKS = 0",
                       "INSERT INTO trial_instrument (trial_id, symbol) VALUES (9999, 'AAAUSDT')",
                       "CALL DOLT_COMMIT('-a', '-m', 'tamper: a dangling instrument', '--skip-verification')")
        with self.reader() as conn:
            found = review.review_all(conn)
        self.assertIn("ROW_CHANGED", codes(found))
        self.assertIn("CONSTRAINT_VIOLATED", codes(found))
        self.assertEqual((found["history"]["status"], "HISTORY_REWRITTEN" in codes(found)), ("not_ancestor", True))
        changed = next(item for item in found["findings"] if item["code"] == "ROW_CHANGED")
        self.assertEqual((changed["table"], changed["record_id"]), ("candidate", rsi))
        # the backup of the amended head is evidence: the next backup sync refuses rather than overwrite it
        self.assertEqual(refused(admin.back_up, self.profile, self.profile.backup_root).code, "BACKUP_DIVERGED")
        self.assertEqual(admin.backup_head(admin.backup_path(self.profile)), backed)
        with self.reader() as conn:
            again = review.review_all(conn)
        self.assertEqual((again["history"]["status"], "HISTORY_REWRITTEN" in codes(again)), ("not_ancestor", True))


@unittest.skipUnless(BINARY, SKIP)
class SealedTamperTests(unittest.TestCase):
    """Two passed, fingerprinted runs through the replay entry, then the administrator's edits of what
    the sealed result does not hold itself: a cycle amended into the ingest commit, a reading replaced."""

    @classmethod
    def setUpClass(cls):
        cls.world = world = ReplayWorld("sealed-tamper")
        cls.addClassCleanup(world.close)
        world.fingerprint = FINGERPRINT
        registration, (control,) = registered_grid(world, ["control"])
        cls.control = entry.run(world.profile, world.market, MARKET_DAY, control, None, RUNNER_ARGV,
                                registration=registration)
        world.judge("interpretation", subjects=[{"role": "about", "trial_id": cls.control["trial_id"]}])
        registration, (late,) = registered_grid(world, ["late"])
        cls.late = entry.run(world.profile, world.market, MARKET_DAY, late, None, RUNNER_ARGV,
                             registration=registration)
        cls.backups = tempdir(cls.addClassCleanup, prefix="sealed-backups-", dir="/tmp")

    def setUp(self):
        self.world = self.__class__.world

    def review(self, profile=None) -> dict:
        with db.connect(profile or self.world.profile, "reader") as conn:
            return review.review_all(conn)

    def admin_sql(self, *statements, params=None) -> None:
        conn = self.world.service.admin(self.world.profile)
        try:
            with conn.cursor() as cursor:
                for statement in statements:
                    cursor.execute(statement, params if "%s" in statement else None)
        finally:
            conn.close()

    def test_1_a_clean_ledger_without_a_backup_says_rewritten_history_was_not_checked(self):
        with patch.object(execution, "read_capture", side_effect=AssertionError("one capture read at a time")):
            found = self.review()
        self.assertEqual((found["findings"], found["runs_checked"]), ([], 2))
        self.assertEqual((found["history"]["status"], found["limitations"]), ("no_backup", [review.HISTORY_UNCHECKED]))

    def test_2_an_unreadable_backup_is_a_finding_not_an_exception(self):
        profile = replace(self.world.profile, backup_root=self.backups / "broken")
        (profile.backup_root / "backup").mkdir(parents=True)
        (profile.backup_root / "backup" / "garbage").write_text("not a dolt backup")
        listing = subprocess.CompletedProcess([], 0, stdout="not json", stderr="")
        for label, effect in (("restore fails", None), ("timeout", subprocess.TimeoutExpired("dolt", 600)),
                              ("listing is no JSON", lambda *args, **kwargs: listing)):
            with self.subTest(case=label):
                if effect is None:
                    found = self.review(profile)
                else:
                    with patch.object(admin.subprocess, "run", side_effect=effect):
                        found = self.review(profile)
                self.assertEqual(codes(found), ["BACKUP_UNREADABLE"])
                self.assertEqual((found["history"]["status"], found["limitations"]),
                                 ("unreadable", [review.HISTORY_UNCHECKED]))

    def test_4_a_cycle_amended_into_the_ingest_commit_is_found(self):
        (message,), = self.world.service.sql(self.world.profile, "SELECT message FROM dolt_log LIMIT 1")
        self.assertTrue(message.startswith("ingest_run:"), "the late run's ingest is the head commit")
        self.admin_sql(f"UPDATE run_cycle SET realized_pnl = realized_pnl + 5 WHERE trial_id = {self.late['trial_id']}",
                       "CALL DOLT_COMMIT('-a', '--amend', '-m', %s)", params=(message,))
        found = self.review()
        changed = [(item["code"], item["table"], item["record_id"]) for item in found["findings"]]
        self.assertEqual(changed, [("READING_MISMATCH", "run_cycle", str(self.late["trial_id"]))],
                         "the profit bridge no longer adds up to the sealed equity change")
        self.assertIn("CYCLE_REALIZED_MISMATCH", found["findings"][0]["detail"])

    def test_4b_a_cycle_stripped_of_its_plan_tag_is_found(self):
        (message,), = self.world.service.sql(self.world.profile, "SELECT message FROM dolt_log LIMIT 1")
        self.admin_sql(f"UPDATE run_cycle SET plan_tag = NULL WHERE trial_id = {self.late['trial_id']}",
                       "CALL DOLT_COMMIT('-a', '--amend', '-m', %s)", params=(message,))
        found = self.review()
        details = [item["detail"] for item in found["findings"]
                   if (item["code"], item["table"], item["record_id"]) ==
                   ("READING_MISMATCH", "run_cycle", str(self.late["trial_id"]))]
        # the ledger keeps the earlier test's tampering, so other findings of this run may be present
        self.assertEqual(sum("carry no plan tag" in detail for detail in details), 1, found["findings"])

    def test_5_a_replaced_reading_is_a_changed_row(self):
        trial_id = self.control["trial_id"]
        self.admin_sql("UPDATE run SET product_commit = REPEAT('e', 40) WHERE trial_id = %s",
                       "CALL DOLT_COMMIT('-a', '-m', 'tamper: a reading')", params=(trial_id,))
        found = [(item["code"], item["table"], item["record_id"]) for item in self.review()["findings"]
                 if item["table"] == "run"]
        self.assertEqual(found, [("ROW_CHANGED", "run", str(trial_id))])

    def test_6_a_capture_the_server_cannot_read_is_its_own_runs_finding(self):
        real, late = execution.read_captures, self.late["trial_id"]

        def read(conn, trial_ids, **kwargs):
            if late in trial_ids:
                raise refuse("DOLT_SQL_ERROR", "a chunk cannot be read")
            return real(conn, trial_ids, **kwargs)

        with patch.object(execution, "read_captures", read):
            found = self.review()
        self.assertEqual([item["record_id"] for item in found["findings"] if item["code"] == "CAPTURE_UNREADABLE"],
                         [str(late)])

    def test_7_a_captured_file_no_reading_uses_is_still_checked(self):
        bundle = f"trial-{self.late['trial_id']}-capture"
        self.admin_sql("SET FOREIGN_KEY_CHECKS = 0", "DELETE FROM evidence_content WHERE sha256 = (SELECT sha256 FROM "
                       "evidence WHERE bundle = %s AND path = 'reports/summary.json')",
                       "CALL DOLT_COMMIT('-a', '-m', 'tamper: captured bytes')", params=(bundle,))
        found = [item["record_id"] for item in self.review()["findings"] if item["code"] == "CAPTURE_UNREADABLE"]
        self.assertIn(str(self.late["trial_id"]), found)

    def test_8_a_passed_run_emptied_of_its_reading_past_the_schema_is_found(self):
        trial_id, conn = self.control["trial_id"], self.world.service.admin(self.world.profile)
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT constraint_name FROM information_schema.check_constraints WHERE "
                               "constraint_schema = DATABASE() AND check_clause LIKE '%report%'")
                names = [name for (name,) in cursor.fetchall()]
        finally:
            conn.close()
        self.assertTrue(names)
        self.admin_sql(*(f"ALTER TABLE run DROP CHECK `{name}`" for name in names),
                       "UPDATE run SET report = NULL, product_commit = NULL WHERE trial_id = %s",
                       "CALL DOLT_COMMIT('-a', '-m', 'tamper: a reading emptied')", params=(trial_id,))
        found = [item["record_id"] for item in self.review()["findings"] if item["code"] == "SEALED_RESULT_MISSING"]
        self.assertEqual(found, [str(trial_id)])
