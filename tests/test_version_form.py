"""The product version form X.Y.Z: deploy.release_host.FORM, and every copy of it pinned to it (#5959)."""

from pathlib import Path
import unittest

from deploy.release_host import FORM, VERSION
from entry import releases
from ide.research_graph import released

ROOT = Path(__file__).resolve().parents[1]


class VersionFormTests(unittest.TestCase):
    def test_the_form_takes_ascii_digits_without_leading_zeros(self):
        for version in ("0.0.0", "0.10.0", "10.2.30"):
            self.assertIsNotNone(VERSION.fullmatch(version), version)
        for version in ("01.2.3", "1.02.3", "1.2.03", "1.2", "1.2.3.4", "v1.2.3", "1.2.٣", "1.2.3\n"):
            self.assertIsNone(VERSION.fullmatch(version), version)

    def test_every_copy_is_the_form(self):
        # entry and ide import no product package (tests/test_package_layers.py), and the workflow scripts are
        # other languages, so each keeps a copy.
        self.assertEqual(releases.VERSION.pattern, f"v?{FORM}\\Z")
        self.assertEqual(released.VERSION.pattern, f"v({FORM})")
        self.assertIn(f"const VERSION = /^v{FORM}$/;", (ROOT / ".github/scripts/release-ready.cjs").read_text())
        workflow = (ROOT / ".github/workflows/release.yml").read_text()
        self.assertIn(f'[[ "$VERSION" =~ ^{FORM}$ ]]', workflow)
        self.assertIn(f"grep -E '^v{FORM}$'", workflow)


if __name__ == "__main__":
    unittest.main()
