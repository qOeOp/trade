"""List the eval cases a skill change should also run: the cases whose `prompt.md` or a grader cite a backticked
name from a paragraph the change touches (docs/plans/probes-0.5-20261121.zh.md, C-005).

A snake_case name also matches with spaces for underscores, since cases often cite an MCP tool by its command
(`hypothesis_compare` as "hypothesis compare"). A change to a SKILL.md's frontmatter selects that suite's trigger
cases (name `description`). A name cited by more than `--max` cases is too common to select by: only the cases
citing it exactly are selected if they are few enough, and stderr says which form was left out. A changed paragraph
whose names select no case is named on stderr: its cases are the author's to pick (.agents/README.md).
Run from the repository root: `python .github/scripts/eval-cases.py [--base origin/main] [--max 5]`; prints
`suite/case: name, ...` per case.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
import re
import subprocess
import sys

SKILLS = ".agents/skills/"
EVALS = Path(".agents/evals")
SPAN = re.compile(r"`([^`\n]+)`")
NAME = re.compile(r"--[a-z0-9][a-z0-9-]*|[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+|[A-Za-z_]*_[A-Za-z0-9_]*")
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def paragraphs(text: str, lines: set[int]) -> dict[int, str]:
    """The blank-line-separated paragraphs of `text` holding any of the 1-based `lines`, by their first line."""
    picked: dict[int, str] = {}
    block: list[str] = []
    touched = False
    for number, line in enumerate([*text.split("\n"), ""], 1):
        if line.strip():
            block.append(line)
            touched |= number in lines
        else:
            if touched:
                picked[number - len(block)] = "\n".join(block)
            block, touched = [], False
    return picked


def frontmatter(text: str) -> set[int]:
    """The 1-based lines of `text`'s leading `---` block, both fences included; none without one."""
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        return set()
    return set(range(1, lines.index("---", 1) + 2))


def changed(base: str) -> tuple[dict[str, set[str]], set[str], set[str]]:
    """The backticked names (flags, dotted or snake_case identifiers) of each changed paragraph (`path:line`; one
    HEAD no longer holds as `path:line before`), the paragraphs to name when they select no case (a heading alone,
    frontmatter and the earlier text of a rewritten paragraph are not), and the skills whose SKILL.md frontmatter
    changed."""
    found: dict[str, set[str]] = {}
    named: set[str] = set()
    triggers: set[str] = set()
    merge_base = git("merge-base", base, "HEAD").strip()
    for path in git("diff", "--name-only", merge_base, "HEAD", "--", SKILLS).split():
        texts = {}
        for rev in (merge_base, "HEAD"):
            try:
                texts[rev] = git("show", f"{rev}:{path}")
            except subprocess.CalledProcessError:  # added or deleted on this side
                texts[rev] = ""
        for old, old_n, new, new_n in HUNK.findall(git("diff", "-U0", merge_base, "HEAD", "--", path)):
            sides = {}
            for rev, start, count in ((merge_base, old, old_n), ("HEAD", new, new_n)):
                # a side with no lines (count 0) names the line before the change, kept with its paragraph
                lines = set(range(int(start), int(start) + max(int(count or 1), 1)))
                front = frontmatter(texts[rev]) if Path(path).name == "SKILL.md" else set()
                if lines & front:
                    triggers.add(Path(path).parent.name)
                mark = "" if rev == "HEAD" else " before"
                blocks = paragraphs(texts[rev], lines)
                found.update({f"{path}:{first}{mark}": {span for span in SPAN.findall(text) if NAME.fullmatch(span)}
                              for first, text in blocks.items()})
                sides[rev] = [f"{path}:{first}{mark}" for first, text in blocks.items() if first not in front
                              and count != "0" and path.endswith(".md") and ("\n" in text or not text.startswith("#"))]
            # the earlier text only where the hunk leaves fewer paragraphs: one of them is gone
            named.update(sides["HEAD"], sides[merge_base] if len(sides[merge_base]) > len(sides["HEAD"]) else [])
    return found, named, triggers


def cases(names: set[str], triggers: set[str], most: int) -> tuple[dict[str, list[str]], set[str]]:
    """Each case citing a name that at most `most` cases cite, with those names, and the trigger cases of the
    `triggers` suites (`description`); and the names too common to select by."""
    exact: dict[str, set[str]] = defaultdict(set)
    spaced: dict[str, set[str]] = defaultdict(set)
    for case in sorted(path.parent for path in EVALS.glob("*/*/prompt.md")):
        text = "\n".join(path.read_text(encoding="utf-8") for path in [case / "prompt.md",
                                                                       *(case / "graders").glob("*.md")])
        for name in names:
            for citing, pattern in ((exact, re.escape(name)), (spaced, re.escape(name).replace("_", "[_ ]"))):
                if re.search(rf"(?<![\w-]){pattern}(?![\w-])", text):
                    citing[name].add(f"{case.parent.name}/{case.name}")
    selected: dict[str, list[str]] = defaultdict(list)
    common: set[str] = set()
    for name in sorted(spaced):
        # the spaced form only adds cases: past --max with it, the exact form alone selects as before
        found = spaced[name] if len(spaced[name]) <= most else exact[name] if len(exact[name]) <= most else set()
        for case_name in found:
            selected[case_name].append(name)
        if not found:
            common.add(name)
            print(f"left out, cited by {len(spaced[name])} cases: {name}", file=sys.stderr)
        elif found != spaced[name]:
            print(f"spaced form left out, cited by {len(spaced[name])} cases; exact form kept, {len(found)}: {name}",
                  file=sys.stderr)
    for suite in sorted(triggers):
        for case in sorted((EVALS / suite).glob("trigger*/prompt.md")):
            selected[f"{suite}/{case.parent.name}"].append("description")
    return dict(sorted(selected.items())), common


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--max", type=int, default=5, dest="most")
    args = parser.parse_args()
    found, named, triggers = changed(args.base)
    selected, common = cases(set().union(*found.values()), triggers, args.most)
    for case, cited in selected.items():
        print(f"{case}: {', '.join(sorted(cited))}")
    selecting = {name for cited in selected.values() for name in cited}
    for place, names in found.items():
        if place in named and not names & selecting:
            left_out = ", ".join(sorted(names & common))
            print(f"{place}: no case selected" + (f" (too common: {left_out})" if left_out else ""), file=sys.stderr)


if __name__ == "__main__":
    main()
