"""Refuse skill text and package docs that name product things which do not exist
(docs/plans/skill-continuous-audit.zh.md).

Rule 1, on the checked-out tree (the Atelier plugin's skill included): a command-line call written in a skill (a code span, or a fenced line starting
`python -m cli.main`) resolves in `cli.main`'s parser and, when it passes a value, passes every required option; an
MCP tool it names is one the service lists, and an argument it gives one (`tool(arg=...)`, or `tool` with `arg`) is
in that tool's schema; a relative link or references/, templates/ or assets/ path in a skill names a file, and a link's #fragment a heading
of the Markdown file it names.
Rule 2, with --base: no name that skill or eval text cites stops occurring in the repository's other files
between the base commit and HEAD (a rename or removal that leaves the skills behind); names of the external host
transcript format (`EXTERNAL`) are not followed.
Rule 3, on the checked-out tree: in the package READMEs, the governance docs (AGENTS.md, CONTRIBUTING.md, SECURITY.md,
.agents/README.md) and docs/operator, a command-line call and a relative link resolve as in rule 1, a repository path
exists and an identifier names something the repository's code holds (0.5.0 re-judge A-81; docs/rd, the design site,
is a specification and is not checked).
Rule 4, on the checked-out tree: a skill's other files point down or across, never back up: none names its own
`SKILL.md`, a Markdown or JSON one names not its own skill, and its Markdown files and those of other skills they name
form no cycle (.agents/README.md).
Rule 5, with --base: a change to skill text edits or removes no existing case's grader unless it also changes product
code the grader may cite; a new case's graders are free (AGENTS.md, .agents/README.md). A skill change whose pull
request description ($PR_BODY) names no eval is only warned of.

Run from the repository root under the project environment: `uv run --frozen python .github/scripts/skill-names.py
[--base COMMIT]`. Exit status 1 lists each finding as `path:line: name: reason`.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Iterator
import functools
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile

SKILLS = ".agents/skills/"
EVALS = ".agents/evals/"
PLUGIN_SKILLS = "deploy/atelier/plugins/**/SKILL.md"
PREFIX = re.compile(r"^(?:uv run (?:--frozen )?)?python3? -m cli\.main(?:\s+|$)")
VERB = re.compile(r"[a-z][a-z-]+")
SPAN = re.compile(r"`([^`]+)`")
LINK = re.compile(r"\]\(([\w./#~:-]+)\)")
SKILL_PATH = re.compile(r"(?:references|templates|assets)/[\w./-]+")
# Rule 2 follows names of these shapes; prose, commands and placeholders are left to rule 1 and to review.
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
FLAG = re.compile(r"--[a-z0-9][a-z0-9-]*")
WORD = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z_][A-Za-z0-9_]*)*|--[a-z0-9][a-z0-9-]*")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def blank(match: re.Match[str]) -> str:
    return re.sub(r"[^\n]", " ", match.group(0))


def unfenced(text: str) -> str:
    """The text with fenced code blocks blanked, line numbers kept."""
    return re.sub(r"```.*?```", blank, text, flags=re.S)


def spans(text: str) -> Iterator[tuple[int, str]]:
    """(line, text) of each inline code span outside fenced blocks; a span may wrap onto the next line."""
    body = unfenced(text)
    for match in SPAN.finditer(body):
        if "\n\n" not in match.group(1):
            yield body.count("\n", 0, match.start()) + 1, " ".join(match.group(1).split())


# Rule 1

Required = dict[str, list[set[str]]]


def command_tree() -> tuple[dict[str, dict[str, set[str]]], set[str], set[str], Required]:
    """Nouns to verbs to options, the runner verbs, the runner options a call may pass after `--`, and per
    `noun verb` the options it requires: each set is one requirement, met by any of its options (a required
    mutually exclusive group is one set)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # this checkout's product, whatever the cwd
    from cli import main as cli
    from engine import config
    from registration import runner

    def children(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                return dict(action.choices)
        return {}

    def options(parser: argparse.ArgumentParser) -> set[str]:
        return {option for action in parser._actions for option in action.option_strings}

    tree: dict[str, dict[str, set[str]]] = {}
    runners: set[str] = set()
    required: Required = {}
    for noun, noun_parser in children(cli.build_parser()).items():
        tree[noun] = {}
        for verb, verb_parser in children(noun_parser).items():
            tree[noun][verb] = options(verb_parser)
            grouped = {id(action) for group in verb_parser._mutually_exclusive_groups for action in group._group_actions}
            required[f"{noun} {verb}"] = [set(action.option_strings) for action in verb_parser._actions
                                          if action.required and action.option_strings and id(action) not in grouped] + [
                {option for action in group._group_actions for option in action.option_strings}
                for group in verb_parser._mutually_exclusive_groups if group.required]
            if verb_parser.get_default("takes_runner"):
                runners.add(f"{noun} {verb}")
    runner_options = (options(config.build_parser()) | set(runner.ENTRY_OPTIONS) | set(runner.ENTRY_FLAGS)) - set(
        runner.RESERVED_RUNNER_OPTIONS)
    return tree, runners, runner_options, required


def check_call(span: str, tree: dict[str, dict[str, set[str]]], runners: set[str], runner_options: set[str],
               required: Required | None = None) -> str | None:
    """Why a command-line call does not resolve, None when it does or when the span is not a call."""
    prefixed = PREFIX.match(span)
    words = span[prefixed.end():].split() if prefixed else span.split()
    flagged = any(word.startswith("-") for word in words)
    if not words or words[0] not in tree:
        placeholder = not words or "<" in words[0] or words[0].isupper()
        return None if not prefixed or placeholder else f"no command `{words[0]}`"
    if not prefixed and (len(words) < 2 or not VERB.fullmatch(words[1]) or (len(words) > 3 and not flagged)):
        return None
    noun = words[0]
    if len(words) == 1:
        return None
    if words[1].startswith("-"):
        return None if words[1] in ("-h", "--help") else f"`{noun}` takes a verb before {words[1]}"
    if "<" in words[1] or words[1].isupper():
        return None
    if words[1] not in tree[noun]:
        return f"no verb `{noun} {words[1]}`"
    own, runner = words[2:], []
    if "--" in own:
        own, runner = own[:own.index("--")], own[own.index("--") + 1:]
    allowed = tree[noun][words[1]] | {"-h", "--help"}
    bad = [word for word in own if re.match(r"-[-a-z]", word) and word.split("=")[0] not in allowed]
    if runner:
        if f"{noun} {words[1]}" not in runners:
            return f"`{noun} {words[1]}` takes no runner arguments"
        bad += [word for word in runner if word.startswith("--") and word.split("=")[0] not in runner_options]
    if bad:
        return f"`{noun} {words[1]}` has no {', '.join(bad)}"
    given = {word.split("=")[0] for word in own}
    # a call passes a value; a span naming one option of a command (`replay run --output`) is not a call
    valued = any("=" in word or not word.startswith("-") for word in own)
    if required and (prefixed or valued) and not given & {"-h", "--help"}:
        missing = [" or ".join(sorted(need)) for need in required.get(f"{noun} {words[1]}", []) if not need & given]
        if missing:
            return f"`{noun} {words[1]}` requires {', '.join(missing)}"
    return None


TOOL = re.compile(r"[a-z]+(?:_[a-z0-9]+)+")
TOOL_CALL = re.compile(rf"({TOOL.pattern})\((.*)\)")
ARGUMENT = r"`[a-z_]+(?:(?:: |=)[^`]*)?`"  # `line`, or with its value `holdout: true`, `holdout=true`
GIVEN = re.compile(rf"`({TOOL.pattern})`\s+with\s+({ARGUMENT}(?:(?:,\s+(?:(?:and|or)\s+)?|\s+(?:and|or)\s+){ARGUMENT}(?!\s+with\s))*)")


def served_tools() -> tuple[dict[str, set[str]], set[str]]:
    """Each tool the MCP service lists to a client with its arguments, and the product commands it does not serve,
    under the names their tools would have."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    import anyio
    import mcp
    from cli.main import COMMANDS
    from mcp_service import server

    async def listed() -> dict[str, set[str]]:
        async with mcp.Client(server.build(Path(tempfile.gettempdir()))) as client:
            return {tool.name: set(tool.input_schema["properties"]) for tool in (await client.list_tools()).tools}
    tools = anyio.run(listed)
    return tools, {f"{command.noun}_{command.verb}".replace("-", "_") for command in COMMANDS} - set(tools)


def check_tools(text: str, tools: dict[str, set[str]], unserved: set[str], words: set[str]) -> Iterator[tuple[int, str, str]]:
    """(line, span, reason) of each tool or argument the service does not list. A name whose first word starts a
    tool's (`research_...`) is taken as a tool's unless the repository's code (`words`) holds it as something else (a
    column); the name of a command the service does not serve is refused either way. What follows `tool` with is taken as its arguments: other text is worded another way."""
    nouns = {name.split("_")[0] for name in tools}
    for line, span in spans(text):
        call = TOOL_CALL.fullmatch(span)
        name = call[1] if call else span
        if name in tools:
            bad = [given for given in re.findall(r"(?:^|,)\s*([a-z_]+)=", re.sub(r"""(["']).*?\1""", "", call[2]) if call else "")
                   if given not in tools[name]]
            if bad:
                yield line, span, f"the tool `{name}` takes no {', '.join(bad)}"
        elif name in unserved or (TOOL.fullmatch(name) and name.split("_")[0] in nouns and name not in words):
            yield line, span, f"no tool `{name}`"
    body = unfenced(text)
    for match in GIVEN.finditer(body):
        bad = [given for given in re.findall(r"`([a-z_]+)", match[2]) if given not in tools.get(match[1], {given})]
        if bad:
            yield body.count("\n", 0, match.start()) + 1, match[1], f"the tool takes no {', '.join(bad)}"


def anchors(text: str) -> set[str]:
    """The fragments a Markdown file's headings answer to, as GitHub renders them: the heading text without its
    markup, lowercased, punctuation dropped, spaces turned into hyphens, a repeat suffixed -1, -2; plus explicit
    `<a id>`/`name` targets."""
    found: set[str] = set(re.findall(r"<a\s+(?:id|name)=\"([^\"]+)\"", text))
    seen: dict[str, int] = {}
    for line in unfenced(text).splitlines():
        heading = re.match(r" {0,3}#{1,6}\s+(.*?)(?:\s+#+)?\s*$", line)
        if not heading:
            continue
        words = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading.group(1))
        words = re.sub(r"(?<!\w)([*_]{1,3})(\S(?:.*?\S)?)\1(?!\w)", r"\2", words)  # emphasis, not snake_case
        slug = re.sub(r"[^\w\- ]", "", re.sub(r"<[^>]+>", "", words).lower()).replace(" ", "-")
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        found.add(f"{slug}-{count}" if count else slug)
    return found


def check_path(target: str, source: Path) -> str | None:
    """Why a relative link or path written in a skill names no file, or no heading of a Markdown file: relative to
    the file, or to its skill's directory."""
    path, _, fragment = target.partition("#")
    path = path.rstrip("/")
    if re.match(r"[a-z]+:|/|~|\$", target) or "<" in path or "*" in path or not (path or fragment):
        return None
    skill = Path(*source.parts[:3])
    found = next((candidate for candidate in (source.parent / path, skill / path) if candidate.exists()), None) \
        if path else source
    if found is None:
        return "no such file"
    if fragment and found.suffix == ".md" and fragment not in anchors(found.read_text(encoding="utf-8")):
        return f"no heading #{fragment}"
    return None


def fenced_calls(text: str) -> Iterator[tuple[int, str]]:
    """(line, call) of each `python -m cli.main` call inside fenced blocks, its backslash-continued lines joined."""
    for match in re.finditer(r"```.*?```", text, flags=re.S):
        first = text.count("\n", 0, match.start()) + 1
        rows = match.group(0).split("\n")[1:-1]
        for offset, row in enumerate(rows):
            if PREFIX.match(row.strip()):
                call, end = row, offset
                while call.rstrip().endswith("\\") and end + 1 < len(rows):
                    end += 1
                    call = call.rstrip()[:-1] + " " + rows[end]
                yield first + 1 + offset, " ".join(call.rstrip().rstrip("\\").split())


def rule_one(files: Iterable[Path]) -> list[str]:
    tree, runners, runner_options, required = command_tree()
    tools, unserved = served_tools()
    words = words_at("HEAD", tests=False)  # a test names tools that do not exist
    findings = []
    for source in files:
        text = source.read_text(encoding="utf-8")
        for line, call in fenced_calls(text):
            reason = check_call(call, tree, runners, runner_options, required)
            if reason:
                findings.append(f"{source}:{line}: {call}: {reason}")
        for line, span in spans(text):
            reason = check_call(span, tree, runners, runner_options, required)
            if reason is None and " " not in span and SKILL_PATH.fullmatch(span):
                reason = check_path(span, source)
            if reason:
                findings.append(f"{source}:{line}: {span}: {reason}")
        findings += [f"{source}:{line}: {span}: {reason}" for line, span, reason in check_tools(text, tools, unserved, words)]
        findings += links(source, text)
    return findings


def links(source: Path, text: str) -> list[str]:
    """Each relative Markdown link outside code that names no file or heading."""
    prose = SPAN.sub(blank, unfenced(text))
    return [f"{source}:{prose.count(chr(10), 0, match.start()) + 1}: {match.group(1)}: {reason}"
            for match in LINK.finditer(prose) if (reason := check_path(match.group(1), source))]


# Rule 2

# Names rule 2 does not follow, each because it is an external host transcript format field, not a product
# identifier: Codex rollouts, Claude Code sessions and Antigravity logs, which product-doctor's hosts.md and its evals cite exactly
# because agents query them. No repository file needs to hold them.
EXTERNAL = {"assistant", "custom_tool_call", "function_call", "parent_thread_id", "session_meta", "tool_calls", "tool_use"}


def followed(span: str) -> str | None:
    """The name rule 2 follows in a span: an identifier (`tables()` counts as `tables`) or a long option."""
    name = span.removesuffix("()")
    return name if IDENTIFIER.fullmatch(name) or FLAG.fullmatch(name) else None


def outside_skill_text(path: str) -> bool:
    """Files whose words keep a name alive: everything but skill and eval text, design pages and other Markdown."""
    if path.startswith((EVALS, "docs/")) or (path.startswith(SKILLS) and path.endswith(".md")):
        return False
    return not path.endswith(".md") or path.startswith("cli/templates/")


@functools.cache
def words_at(commit: str, tests: bool = True) -> set[str]:
    """Every identifier, dotted name and long option in the commit's files outside skill text, `tests` or not."""
    batch = ""
    for entry in git("ls-tree", "-r", "-z", commit).split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            if meta.split()[1] == "blob" and outside_skill_text(path) and (tests or not path.startswith("tests/")):
                batch += meta.split()[2] + "\n"
    blobs = subprocess.run(["git", "cat-file", "--batch"], input=batch.encode(), check=True, capture_output=True).stdout
    words: set[str] = set()
    position = 0
    while position < len(blobs):
        header_end = blobs.index(b"\n", position)
        size = int(blobs[position:header_end].split()[2])
        body = blobs[header_end + 1:header_end + 1 + size]
        position = header_end + 2 + size
        if b"\0" not in body[:8000]:
            for word in WORD.findall(body.decode("utf-8", "replace")):
                words.add(word)
                words.update(word.split("."))
                words.update(p for i in range(1, word.count(".") + 1) for p in [word.rsplit(".", i)[0]])
    return words


def rule_two(base: str, head: str) -> list[str]:
    cited: dict[str, list[str]] = {}
    for path in git("ls-tree", "-r", "--name-only", "-z", head, "--", SKILLS, EVALS).split("\0"):
        if not path or (path.startswith(SKILLS) and not path.endswith(".md")):
            continue
        text = git("show", f"{head}:{path}")
        for line, span in spans(text):
            name = followed(span)
            if name and name not in EXTERNAL:
                cited.setdefault(name, []).append(f"{path}:{line}")
    before, after = words_at(base), words_at(head)
    return [f"{place}: {name}: no longer in the repository outside skill text (present at {base[:12]})"
            for name, places in sorted(cited.items()) if name in before and name not in after for place in places]


# Rule 3

DOC_FILE = re.compile(r"[\w-][\w.-]*\.(?:py|md|mdx|jsonl?|toml|ya?ml|sh|mjs|ts|tsx|css|lock|html|sql|csv|gz|txt)")
CODE_FILE = re.compile(r"[\w-][\w.-]*\.(?:py|mjs|ts|tsx|css|sh|mdx)")
REPO_PATH = re.compile(r"(?:\.{1,2}/)?[\w.*-]+(?:/[\w.*-]+)+/?")
DOTTED = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+")
SNAKE = re.compile(r"[A-Za-z0-9]*_[A-Za-z0-9_]*")


GOVERNANCE = ("AGENTS.md", "CONTRIBUTING.md", "SECURITY.md", ".agents/README.md")


def doc_files() -> list[Path]:
    """The package READMEs, the governance docs and the operator guide (docs/rd, the design site, is a
    specification, not checked)."""
    return sorted(Path(path) for path in git("ls-files", "-z", "--", "*README.md", "docs/operator/*.md", *GOVERNANCE)
                  .split("\0") if path and (path in GOVERNANCE or not path.startswith(".agents/")))


class Repository:
    """The checked-out tree's tracked paths, directory names and code words (rule 2's words, at HEAD)."""

    def __init__(self) -> None:
        self.paths = [path for path in git("ls-files", "-z").split("\0") if path]
        self.directories = {part for path in self.paths for part in path.split("/")[:-1]}
        self.names = {path.rsplit("/", 1)[-1] for path in self.paths}
        self.tails = {"/".join(parts[i:j]) for parts in (path.split("/") for path in self.paths)
                      for i in range(len(parts)) for j in range(i + 1, len(parts) + 1)}
        self.words = words_at("HEAD")

    def ignored(self, path: str) -> bool:
        return any(subprocess.run(["git", "check-ignore", "-q", "--no-index", candidate]).returncode == 0
                   for candidate in (path, f"{path}/x"))

    def path_reason(self, doc: Path, span: str) -> str | None:
        """Why a repository path a doc names does not exist: tracked (whole, or the tail of a tracked path, as a
        README names files of its package), on disk or ignored. A path whose first part is no repository directory
        (a URL path, a platform, a branch) and a bare file name other than source code are not followed."""
        path = span.rstrip("/")
        if path.startswith(("/", "~", "$")) or "<" in path or path.split("/")[0].isupper() \
                or (path.startswith(".") and "/" not in path):
            return None
        if "/" not in path:
            return None if not CODE_FILE.fullmatch(path) or path in self.names else "no such file"
        first = path.removeprefix("./").split("/")[0]
        if first not in self.directories and not (doc.parent / first).exists():
            return None
        if "*" in path:
            found = list(doc.parent.glob(path)) or list(Path().glob(path))
            return None if found or any(PurePosixPath(tracked).match(path) for tracked in self.paths) else "no such path"
        relative = os.path.normpath(doc.parent / path)
        if path.removeprefix("./") in self.tails or Path(relative).exists() or Path(path).exists() \
                or self.ignored(path) or self.ignored(relative):
            return None
        return "no such path"

    def name_reason(self, span: str) -> str | None:
        """Why an identifier a doc names occurs nowhere: a dotted name rooted in a module of this repository names
        something that module's file holds (a package's, any of its modules, as `engine.write_reports` names
        engine/report.py's); another dotted name's last part, or a snake_case name, occurs in the repository
        outside Markdown."""
        if DOTTED.fullmatch(span):
            parts = span.split(".")
            for end in range(len(parts), 0, -1):
                for module in (Path(*parts[:end]).with_suffix(".py"), Path(*parts[:end], "__init__.py")):
                    if str(module) in self.paths:
                        rest = parts[end:]
                        text = "\n".join(path.read_text(encoding="utf-8") for path in (
                            sorted(module.parent.rglob("*.py")) if module.name == "__init__.py" else [module]))
                        return None if not rest or re.search(rf"\b{re.escape(rest[0])}\b", text) else \
                            f"{module} has no {rest[0]}"
            return None if parts[-1] in self.words else "no such name"
        return None if not SNAKE.fullmatch(span) or span in self.words else "no such name"


def alternatives(span: str) -> list[str]:
    """`noun a|b|c ...` as one call per verb."""
    match = re.match(r"(.*?\S+ )([a-z-]+(?:\|[a-z-]+)+)(.*)", span)
    return [match[1] + verb + match[3] for verb in match[2].split("|")] if match else [span]


def rule_three(files: Iterable[Path]) -> list[str]:
    tree, runners, runner_options, _ = command_tree()
    repository = Repository()
    findings = []
    for doc in files:
        text = doc.read_text(encoding="utf-8")
        own = set(WORD.findall(" ".join(re.findall(r"```.*?```", text, flags=re.S))))  # names its own scripts set
        for line, span in spans(text):
            reason = next(filter(None, (check_call(call, tree, runners, runner_options) for call in alternatives(span))),
                          None)
            name = span.removesuffix("()")
            if reason is None and " " not in name:
                if REPO_PATH.fullmatch(name) or DOC_FILE.fullmatch(name):
                    reason = repository.path_reason(doc, name)
                elif name not in own:
                    reason = repository.name_reason(name)
            if reason:
                findings.append(f"{doc}:{line}: {span}: {reason}")
        findings += links(doc, text)
    return findings


# Rule 4

ENTRY = re.compile(r"(?:([\w-]+)/)?SKILL\.md")  # a SKILL.md under another skill's directory points across


def rule_four(paths: Iterable[Path]) -> list[str]:
    """Each place a skill's file other than its SKILL.md points back up to its own skill, and each cycle of Markdown
    files naming one another."""
    files = [path for path in paths if path.name != "SKILL.md" and "__pycache__" not in path.parts]
    findings, edges = [], {}
    pages = {path: path.parts[2] for path in files if path.suffix == ".md"}
    for source in files:
        try:
            text = source.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        skill = source.parts[2]
        own = re.compile(rf"(?<![\w/.:-]){re.escape(skill)}(?![\w/-])")
        for number, line in enumerate(text.splitlines(), 1):
            findings.extend(f"{source}:{number}: {match.group(0)}: names its own skill's entry"
                            for match in ENTRY.finditer(line) if match.group(1) in (None, skill))
            if source.suffix in {".md", ".json"} and own.search(line):
                findings.append(f"{source}:{number}: {skill}: names its own skill")
            if source in pages:
                for page, other in pages.items():
                    named = re.search(rf"(?<![\w-]){re.escape(page.name)}", line)
                    # another skill's file counts where that skill is named on the same line, a sibling's anywhere
                    if page != source and named and (other == skill or re.search(rf"(?<![\w-]){re.escape(other)}(?![\w-])", line)):
                        edges.setdefault(source, {}).setdefault(page, number)
    state: dict[Path, int] = {}

    def visit(page: Path, trail: list[Path]) -> None:
        state[page] = 1
        for nxt, number in sorted(edges.get(page, {}).items()):
            if state.get(nxt) == 1:
                loop = trail[trail.index(nxt):]
                findings.append(f"{page}:{number}: {nxt.name}: closes the cycle "
                                + " -> ".join(str(step) for step in [*loop, nxt]))
            elif not state.get(nxt):
                visit(nxt, [*trail, nxt])
        state[page] = 2

    for page in sorted(edges):
        if not state.get(page):
            visit(page, [page])
    return findings


# Rule 5

def product_code(path: str) -> bool:
    """A file of a product package; a file at the root configures the checkout."""
    return "/" in path and not path.startswith((".agents/", ".github/", "docs/", "tests/", "changelog.d/")) and not path.endswith(".md")


def rule_five(base: str) -> tuple[list[str], bool]:
    """The existing graders a skill-text change since `base` edits or removes, and whether it changes skill text."""
    rows = git("diff", "--name-status", "-M", git("merge-base", base, "HEAD").strip(), "HEAD").splitlines()
    changes = {row.split("\t")[1]: row.split("\t")[0] for row in rows}  # a renamed file under its earlier path
    skill_text = any(path.startswith(SKILLS) and path.endswith(".md") or path.startswith("deploy/atelier/") and path.endswith("/SKILL.md")
                     for path in changes)
    if not skill_text or any(product_code(path) for path in changes):
        return [], skill_text
    return [f"{path}: a grader changes in its own PR, not with skill text" for path, status in sorted(changes.items())
            if path.startswith(EVALS) and ("/graders/" in path or path.endswith("/skill-fired.md")) and status not in ("A", "R100")], skill_text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", help="rules 2 and 5: the commit HEAD is compared with (a PR's base)")
    args = parser.parse_args(argv)
    files = sorted(Path(path) for path in git("ls-files", "-z", "--", f"{SKILLS}**.md", f":(glob){PLUGIN_SKILLS}").split("\0") if path)
    docs = doc_files()
    every = sorted(Path(path) for path in git("ls-files", "-z", "--", SKILLS).split("\0") if path)
    findings = rule_one(files) + rule_three(docs) + rule_four(every)
    if args.base:
        base = git("rev-parse", "--verify", f"{args.base}^{{commit}}").strip()
        mixed, skill_text = rule_five(base)
        findings += rule_two(base, git("rev-parse", "HEAD").strip()) + mixed
        if skill_text and not re.search(
                r"\bevals?\b", re.sub(r"<!--.*?-->", "", os.environ.get("PR_BODY", "eval"), flags=re.S), re.I):
            print("::warning::this PR changes skill text and its description reports no eval run (.agents/README.md)")
    print("\n".join(findings) or f"skill names: {len(files)} skill files and {len(docs)} package and governance docs "
          f"checked" + ("" if args.base else " (rules 2 and 5 need --base)"))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
