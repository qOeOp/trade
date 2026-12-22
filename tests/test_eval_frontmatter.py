"""Every frontmatter under `.agents/` stays loadable YAML: one bad case makes `claude plugin eval .agents` refuse
the whole suite (#5924). The project has no YAML parser, so this checks the error class that reached main: a
one-line unquoted (plain) value that YAML reads as a nested mapping or a comment, or that starts with an indicator."""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
LINE = re.compile(r"([A-Za-z_][\w-]*):(?: (.*))?$")


def plain_scalar_error(value):
    value = value.strip()
    if not value or value[0] in "'\"[{|>":
        return None
    if value[0] in ",]}#&*!%@`" or (value[0] in "-?:" and value[1:2] in ("", " ")):
        return f"starts with {value[0]!r}"
    if ": " in value or value.endswith(":"):
        return "holds ': ' (quote the value)"
    if " #" in value:
        return "holds ' #', read as a comment (quote the value)"
    return None


def frontmatter_errors(text):
    if not text.startswith("---\n"):
        return []
    end = text.find("\n---\n", 4)
    if end < 0:
        return ["frontmatter has no closing ---"]
    errors = []
    for number, line in enumerate(text[4:end].split("\n"), start=2):
        match = LINE.match(line)
        if line.strip() and not line[0].isspace() and not line.startswith(("- ", "#")) and not match:
            errors.append(f"line {number}: not `key: value`")
        elif match and match.group(2) and (error := plain_scalar_error(match.group(2))):
            errors.append(f"line {number}: {match.group(1)} {error}")
    return errors


class FrontmatterTests(unittest.TestCase):
    def test_every_frontmatter_loads(self):
        files = sorted((ROOT / ".agents").rglob("*.md"))
        self.assertGreater(len(files), 100)
        bad = {str(f.relative_to(ROOT)): e for f in files if (e := frontmatter_errors(f.read_text(encoding="utf-8")))}
        self.assertEqual(bad, {})

    def test_refuses_an_unquoted_colon(self):
        self.assertEqual(frontmatter_errors("---\ndescription: Rule check: a timer.\n---\n"),
                         ["line 2: description holds ': ' (quote the value)"])


if __name__ == "__main__":
    unittest.main()
