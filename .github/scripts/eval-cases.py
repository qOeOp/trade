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
from difflib import SequenceMatcher
from pathlib import Path
import re
import subprocess
import sys

SKILLS = ".agents/skills/"
EVALS = Path(".agents/evals")
SPAN = re.compile(r"`([^`\n]+)`")
NAME = re.compile(r"--[a-z0-9][a-z0-9-]*|[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+|[A-Za-z_]*_[A-Za-z0-9_]*")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def paragraphs(text: str) -> list[tuple[int, str]]:
    """The blank-line-separated paragraphs of `text`, each with its 1-based first line."""
    return [(text.count("\n", 0, match.start()) + 1, match[0]) for match in re.finditer(r"\S.*(?:\n.*\S.*)*", text)]


def frontmatter(text: str) -> str:
    """`text`'s leading `---` block, both fences included; empty without one."""
    found = re.match(r"---\n(?:.*\n)*?---(?=\n|$)", text)
    return found[0] if found else ""


def changed(base: str) -> tuple[dict[str, set[str]], set[str]]:
    """The backticked names (flags, dotted or snake_case identifiers) of each changed paragraph by its place
    (`path:line`, or `path:line before` for its earlier text), and the skills whose SKILL.md frontmatter changed. The
    earlier text of a rewritten paragraph has the later one's place; a heading alone and frontmatter have none (``)."""
    found: dict[str, set[str]] = defaultdict(set)
    triggers: set[str] = set()
    merge_base = git("merge-base", base, "HEAD").strip()
    for path in git("diff", "--name-only", merge_base, "HEAD", "--", SKILLS).split():
        texts = []
        for rev in (merge_base, "HEAD"):
            try:
                texts.append(git("show", f"{rev}:{path}"))
            except subprocess.CalledProcessError:  # added or deleted on this side
                texts.append("")
        if Path(path).name == "SKILL.md" and frontmatter(texts[0]) != frontmatter(texts[1]):
            triggers.add(Path(path).parent.name)
        old, new = (paragraphs(text) for text in texts)
        diff = SequenceMatcher(None, [text for _, text in old], [text for _, text in new], autojunk=False)
        for kind, i, j, k, m in diff.get_opcodes():
            if kind != "equal":
                places = [f"{path}:{line}" for line, _ in new[k:m]]
                places += [f"{path}:{line} before" for line, _ in old[i + len(places):j]]
                for place, (_, text) in [*zip(places, new[k:m], strict=False), *zip(places, old[i:j], strict=False)]:
                    found["" if re.fullmatch(r"#.*|---\n(?s:.*)", text) else place] |= {span for span in SPAN.findall(text) if NAME.fullmatch(span)}
    return found, triggers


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
    found, triggers = changed(args.base)
    selected, common = cases(set().union(*found.values()), triggers, args.most)
    for case, cited in selected.items():
        print(f"{case}: {', '.join(sorted(cited))}")
    selecting = {name for cited in selected.values() for name in cited}
    for place, names in found.items():
        if place and not names & selecting:
            left_out = ", ".join(sorted(names & common))
            print(f"{place}: no case selected" + (f" (too common: {left_out})" if left_out else ""), file=sys.stderr)


if __name__ == "__main__":
    main()
