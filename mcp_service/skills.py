"""The skills, served from this image over MCP (docs/plans/product-distribution-20261208.zh.md §15.2): the MCP Skills
extension (io.modelcontextprotocol/skills: skills/list, skills/get, and each file by resources/read at
skill://<name>/<path>), and the skill_read tool for a client without the extension.

What is served is `.agents/skills/` as this image holds it, read once at start: a skill is a directory holding
SKILL.md, whose frontmatter (flat `key: value` lines) names it; every regular file below it is one of its resources,
with the SHA-256 of its bytes and its size, as the extension's manifest requires. The skills change only with the
image, so a host may keep an entry for TTL_MS; a service upgraded in place serves the new ones after that.
"""

from __future__ import annotations

import base64
import hashlib
import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp_service import tools
from shared.refusals import refuse

EXTENSION = "io.modelcontextprotocol/skills"
ROOT = Path(__file__).resolve().parents[1] / ".agents" / "skills"
SCHEME = "skill://"
TTL_MS = 10 * 60 * 1000  # the release list is read again after ten minutes too (§15.2)
CACHE_SCOPE = "public"  # the same for every caller: the skills are the image's
TEXT = {".md": "text/markdown", ".py": "text/x-python", ".json": "application/json", ".jq": "text/plain",
        ".lua": "text/x-lua", ".swift": "text/x-swift", ".sh": "text/x-shellscript"}

# The skill_read tool, beside the command tools: (description, input schema, what it does).
TOOL = ("Read the research skills this service serves, for a client that does not load skills from MCP servers: "
        "without `skill`, each skill's name, description and files; with `skill`, one of its files (`path`, default "
        "SKILL.md) as text. Read a skill's SKILL.md before the work its description names, and a file it refers to "
        "when it says so. A link in a file starts from that file's directory: `../NAME/PATH` in a SKILL.md and "
        "`../../NAME/PATH` in a file one directory down are `skill` NAME, `path` PATH (without its `#heading`).",
        {"type": "object", "properties": {
            "skill": {"type": "string", "description": "a skill's name"},
            "path": {"type": "string", "description": "a file of the skill, relative to it (default SKILL.md)"}},
         "additionalProperties": False}, tools.READS)


class Unknown(LookupError):
    """A skill or file this service does not serve."""


@dataclass(frozen=True)
class File:
    path: str  # relative to the skill
    data: bytes

    def manifest(self, skill: str) -> dict[str, Any]:
        return {"uri": f"{SCHEME}{skill}/{self.path}", "digest": f"sha256:{hashlib.sha256(self.data).hexdigest()}",
                "size": len(self.data)}

    def content(self, skill: str) -> dict[str, Any]:
        """A resources/read content item: text where the file is UTF-8, else base64."""
        uri = f"{SCHEME}{skill}/{self.path}"
        suffix = Path(self.path).suffix
        try:
            return {"uri": uri, "mimeType": TEXT.get(suffix, "text/plain"), "text": self.data.decode("utf-8")}
        except UnicodeDecodeError:
            return {"uri": uri, "mimeType": mimetypes.guess_type(self.path)[0] or "application/octet-stream",
                    "blob": base64.b64encode(self.data).decode("ascii")}


@dataclass(frozen=True)
class Skill:
    name: str
    frontmatter: dict[str, str]
    files: tuple[File, ...]  # SKILL.md first

    def entry(self) -> dict[str, Any]:
        return {"uri": f"{SCHEME}{self.name}/SKILL.md", "frontmatter": dict(self.frontmatter),
                "resources": [file.manifest(self.name) for file in self.files]}


def frontmatter(text: str) -> dict[str, str]:
    """The frontmatter of a SKILL.md: its flat `key: value` lines between the opening and closing ---; a ValueError
    for any other shape, so an unreadable skill stops the service at start rather than serving half of it."""
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("no frontmatter")
    found: dict[str, str] = {}
    for line in lines[1:lines.index("---", 1)]:
        key, separator, value = line.partition(": ")
        # A plain YAML scalar only: a quoted, block or flow value would be served unparsed.
        if (not separator or not key.replace("-", "").replace("_", "").isalnum() or key in found
                or value.strip()[:1] in ("'", '"', "|", ">", "[", "{", "&", "*", "!") or " #" in value):
            raise ValueError(f"frontmatter line {line!r} is not one plain `key: value`")
        found[key] = value.strip()
    if not found.get("name") or not found.get("description"):
        raise ValueError("frontmatter lacks name or description")
    return found


def load(root: Path = ROOT) -> dict[str, Skill]:
    """The skills under `root`, by name; a ValueError when one is malformed (its directory is not its name, a link)."""
    skills = {}
    for directory in sorted(path for path in root.iterdir() if path.is_dir()):
        if directory.is_symlink():
            raise ValueError(f"{directory} is a link")
        main = directory / "SKILL.md"
        found = frontmatter(main.read_text(encoding="utf-8"))
        if found["name"] != directory.name:
            raise ValueError(f"{directory} holds the skill {found['name']!r}")
        files = []
        for path in sorted(directory.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"{path} is a link")
            if path.is_file() and not any(part == "__pycache__" or part.startswith(".")
                                          for part in path.relative_to(directory).parts):
                files.append(File(path.relative_to(directory).as_posix(), path.read_bytes()))
        files.sort(key=lambda file: file.path != "SKILL.md")
        skills[found["name"]] = Skill(found["name"], found, tuple(files))
    return skills


class Skills:
    """The extension's answers and the tool's, over the skills `load` read."""

    def __init__(self, skills: dict[str, Skill]) -> None:
        self.skills = skills

    def list(self) -> dict[str, Any]:
        return {"resultType": "complete", "skills": [skill.entry() for skill in self.skills.values()],
                "ttlMs": TTL_MS, "cacheScope": CACHE_SCOPE}

    def get(self, uri: str) -> dict[str, Any]:
        skill, path = self._split(uri)
        if path != "SKILL.md":
            raise Unknown(f"{uri} names no skill's SKILL.md")
        return {"resultType": "complete", "skill": skill.entry(), "ttlMs": TTL_MS, "cacheScope": CACHE_SCOPE}

    def read(self, uri: str) -> dict[str, Any]:
        """One file's content item (resources/read)."""
        skill, path = self._split(uri)
        return self._file(skill, path).content(skill.name)

    def tool(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """skill_read: the skills' list, or one file's text (base64 for a binary one); USAGE_ERROR for another skill or
        file, naming those there are."""
        if "skill" not in arguments:
            return {"skills": [{"name": skill.name, "description": skill.frontmatter["description"],
                                "files": [file.path for file in skill.files]} for skill in self.skills.values()]}
        skill = self.skills.get(arguments["skill"])
        if skill is None:
            raise refuse("USAGE_ERROR", f"skill_read: no skill {arguments['skill']!r}", missing=("skill",),
                         expected=", ".join(self.skills))
        path = arguments.get("path", "SKILL.md")
        try:
            content = self._file(skill, path).content(skill.name)
        except Unknown as unknown:
            raise refuse("USAGE_ERROR", f"skill_read: {unknown}", missing=("path",),
                         expected=", ".join(file.path for file in skill.files)) from None
        return {"skill": skill.name, "path": path,
                **{key: content[key] for key in ("mimeType", "text", "blob") if key in content}}

    def _split(self, uri: str) -> tuple[Skill, str]:
        name, _, path = uri.removeprefix(SCHEME).partition("/") if uri.startswith(SCHEME) else ("", "", "")
        skill = self.skills.get(name)
        if skill is None or not path:
            raise Unknown(f"{uri} is no file of a skill this service serves")
        return skill, path

    @staticmethod
    def _file(skill: Skill, path: str) -> File:
        found = next((file for file in skill.files if file.path == path), None)
        if found is None:
            raise Unknown(f"the skill {skill.name} has no file {path}")
        return found
