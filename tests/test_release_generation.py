"""release-generation.py: a version that changes the ledger schema generation or the universe rule must raise the minor (0.x) or major
version; any other version passes."""

from pathlib import Path
import unittest
from unittest import mock

from tests.helpers import load_script

ROOT = Path(__file__).resolve().parents[1]
guard = load_script(".github/scripts/release-generation.py")

SAME = {"SCHEMA_VERSION": 2, "PAPER_SCHEMA_VERSION": 1, "RULE": "usdt-perp-listed30d-v1"}
RESEARCH = {**SAME, "SCHEMA_VERSION": 3}
PAPER = {**SAME, "PAPER_SCHEMA_VERSION": 2}
RULE = {**SAME, "RULE": "usdt-perp-listed30d-v2"}


class GenerationGuardTests(unittest.TestCase):
    def test_a_patch_that_changes_either_generation_is_refused_before_1_0(self):
        for after in (RESEARCH, PAPER, RULE):
            reason = guard.refusal("0.5.2", "0.5.1", SAME, after)
            self.assertIn("release 0.6.0", reason)

    def test_a_minor_or_major_version_may_change_it_before_1_0(self):
        self.assertIsNone(guard.refusal("0.6.0", "0.5.1", SAME, RESEARCH))
        self.assertIsNone(guard.refusal("1.0.0", "0.5.1", SAME, PAPER))

    def test_from_1_0_only_a_major_version_may_change_it(self):
        self.assertIn("release 2.0.0", guard.refusal("1.1.0", "1.0.3", SAME, RESEARCH))
        self.assertIn("release 2.0.0", guard.refusal("1.0.4", "1.0.3", SAME, PAPER))
        self.assertIsNone(guard.refusal("2.0.0", "1.0.3", SAME, RESEARCH))

    def test_any_version_keeps_an_unchanged_generation(self):
        self.assertIsNone(guard.refusal("0.5.2", "0.5.1", SAME, dict(SAME)))

    def test_the_generations_are_read_from_ledger_db_without_importing_it(self):
        self.assertEqual(guard.generations((ROOT / "ledger/db.py").read_text()).keys(), {"SCHEMA_VERSION",
                                                                                          "PAPER_SCHEMA_VERSION"})
        self.assertEqual(guard.generations((ROOT / "market/universe.py").read_text(), "market/universe.py").keys(),
                         {"RULE"})
        with self.assertRaises(SystemExit):
            guard.generations("RULE = 2\n", "market/universe.py")
        with self.assertRaises(SystemExit):
            guard.generations("SCHEMA_VERSION = 2\n")
        with self.assertRaises(SystemExit):
            guard.generations("SCHEMA_VERSION = '2'\nPAPER_SCHEMA_VERSION = 1\n")


class PreviousVersionTests(unittest.TestCase):
    def test_a_version_is_compared_with_its_own_line_and_the_earlier_ones(self):
        generations = {"v0.9.11": 2, "v0.10.0": 3, "v0.10.1": 3}
        def git(*args):
            if args[0] == "tag":
                return "\n".join([*generations, "v0.9", "other"])
            if args[0] == "ls-tree":
                return ""
            ref, path = args[1].split(":")
            return ("RULE = 'r'\n" if path == "market/universe.py" else "# Changelog\n" if path == "CHANGELOG.md" else
                    f"SCHEMA_VERSION = {generations.get(ref, int(ref) if ref.isdigit() else 0)}\nPAPER_SCHEMA_VERSION = 1\n")
        with mock.patch.object(guard, "git", git), mock.patch("builtins.print"):
            for version, schema in (("0.9.12", "2"), ("0.10.2", "3"), ("0.11.0", "4")):
                guard.main(version, schema)
            for version, schema, why in (("0.9.12", "3", "release 0.10.0"), ("0.9.11", "2", "not above .* 0.9.11"),
                                         ("0.9.10", "2", "not above"), ("0.10.1", "3", "not above .* 0.10.1"),
                                         ("0.8.7", "2", None)):
                with self.subTest(version):
                    if why is None:
                        guard.main(version, schema)  # no release of its line or an earlier one here
                    else:
                        with self.assertRaisesRegex(SystemExit, why):
                            guard.main(version, schema)


class BreakingPaperTests(unittest.TestCase):
    ENTRY = "- Breaking — Paper, Live (fix): Binance's send time is journalled as one row per close (#5172).\n"

    def test_a_patch_holding_a_breaking_paper_entry_is_refused(self):
        self.assertIn("release 0.8.0", guard.breaking_paper("0.7.4", "0.7.3", "- Paper (fix): x\n" + self.ENTRY))
        self.assertIn("release 2.0.0", guard.breaking_paper("1.1.0", "1.0.3", "- Breaking (replay, Paper, Live): y"))
        for text in ("- Breaking: Paper's journal records a late_aggregate row", "- Breaking (paper journal): x"):
            self.assertIn("release 0.8.0", guard.breaking_paper("0.7.4", "0.7.3", text), text)

    def test_a_breaking_entry_naming_paper_on_a_continuation_line_is_refused(self):
        """#5532: changelog entries continue on indented lines; Paper named on the second one still counts."""
        wrapped = "- Breaking (journal): old runner journals are dropped\n  by the Paper controller.\n"
        self.assertIn("release 0.9.0", guard.breaking_paper("0.8.6", "0.8.5", wrapped))
        apart = "- Breaking (journal): old runner journals are dropped.\n- Paper (fix): x\n"
        self.assertIsNone(guard.breaking_paper("0.8.6", "0.8.5", apart), "the next entry is not a continuation")

    def test_a_new_line_or_a_breaking_entry_without_paper_passes(self):
        self.assertIsNone(guard.breaking_paper("0.8.0", "0.7.3", self.ENTRY))
        for text in ("- Breaking (replay): z", "- Paper (fix): a breaking change for z", "- Live: Breaking paper"):
            self.assertIsNone(guard.breaking_paper("0.7.4", "0.7.3", text), text)

    def test_the_entries_are_the_versions_section_and_the_pending_files(self):
        changelog = "# Changelog\n\n## Unreleased\n\n## 0.7.4 (2026-12-13)\n\n- A\n\n## 0.7.3 (2026-12-11)\n\n- B\n"
        files = {"HEAD:CHANGELOG.md": changelog, "HEAD:changelog.d/c.md": "- C\n"}
        def git(*args):
            return "changelog.d/c.md\nchangelog.d/README\n" if args[0] == "ls-tree" else files[args[1]]
        with mock.patch.object(guard, "git", git):
            found = guard.entries("0.7.4", "HEAD")
        self.assertEqual((("- A" in found, "- B" in found, "- C" in found)), (True, False, True))


if __name__ == "__main__":
    unittest.main()
