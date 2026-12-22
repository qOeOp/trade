"""The skills over MCP: the service serves `.agents/skills/` as the MCP Skills extension (skills/list, skills/get, each
file by resources/read, its manifest's digests and sizes those of the bytes read), skill_read serves the same to a
client without it, and the service declares the oldest entry version it speaks to. If this fails, an Agent gets no
skill from the service, a host refuses one whose manifest does not match its files, or an old entry is not told to
update."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import tempfile
from typing import Any
import unittest

import anyio
import mcp
import mcp_types as types
from pydantic import TypeAdapter

from mcp_service import server, skills


class GetSkill(types.Request[server.SkillParams, str]):
    method: str = "skills/get"


ANSWER = TypeAdapter(dict[str, Any])


def client_run(body):
    async def session():
        async with mcp.Client(server.build(Path(tempfile.gettempdir()))) as client:
            return await body(client)
    return anyio.run(session)


class LoadTests(unittest.TestCase):
    def test_every_skill_directory_is_one_skill_with_all_its_files(self) -> None:
        found = skills.load()
        self.assertEqual(sorted(found), sorted(path.name for path in skills.ROOT.iterdir() if path.is_dir()))
        for name, skill in found.items():
            on_disk = sorted(path.relative_to(skills.ROOT / name).as_posix()
                             for path in (skills.ROOT / name).rglob("*") if path.is_file()
                             and "__pycache__" not in path.parts and not path.name.startswith("."))
            self.assertEqual(sorted(file.path for file in skill.files), on_disk, name)
            self.assertEqual(skill.files[0].path, "SKILL.md")

    def test_the_skills_fit_the_extensions_limits(self) -> None:
        listed = skills.Skills(skills.load()).list()
        self.assertLessEqual(len(listed["skills"]), 100)
        self.assertLessEqual(len(json.dumps(listed).encode()), 512 * 1024)
        for entry in listed["skills"]:
            self.assertLessEqual(len(entry["resources"]), 512)
            self.assertLessEqual(sum(item["size"] for item in entry["resources"]), 16 * 2**20)

    def test_bytecode_and_hidden_files_are_no_skill_files(self) -> None:
        # The image compiles its skills' scripts (deploy/Dockerfile), so their directories hold __pycache__ there.
        with tempfile.TemporaryDirectory() as root:
            for name in ("SKILL.md", "assets/run.py", "assets/__pycache__/run.cpython-314.pyc", ".DS_Store", ".cache/x.md"):
                path = Path(root) / "x" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("---\nname: x\ndescription: d\n---\n")
            self.assertEqual([file.path for file in skills.load(Path(root))["x"].files], ["SKILL.md", "assets/run.py"])

    def test_a_malformed_skill_stops_the_load(self) -> None:
        cases = {"no frontmatter": "# x\n", "nested": "---\nname: x\nmetadata:\n  a: b\n---\n",
                 "no description": "---\nname: x\n---\n", "another name": "---\nname: y\ndescription: d\n---\n",
                 "quoted": "---\nname: x\ndescription: \"d\"\n---\n"}
        for case, text in cases.items():
            with tempfile.TemporaryDirectory() as root:
                (Path(root) / "x").mkdir()
                (Path(root) / "x" / "SKILL.md").write_text(text)
                with self.assertRaises(ValueError, msg=case):
                    skills.load(Path(root))

    def test_a_link_in_a_skill_stops_the_load(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "x").mkdir()
            (Path(root) / "x" / "SKILL.md").write_text("---\nname: x\ndescription: d\n---\n")
            (Path(root) / "x" / "secret").symlink_to("/etc/hosts")
            with self.assertRaisesRegex(ValueError, "link"):
                skills.load(Path(root))
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as elsewhere:
            (Path(elsewhere) / "SKILL.md").write_text("---\nname: x\ndescription: d\n---\n")
            (Path(root) / "x").symlink_to(elsewhere)
            with self.assertRaisesRegex(ValueError, "link"):
                skills.load(Path(root))


class ExtensionTests(unittest.TestCase):
    def test_the_service_declares_the_extension_and_the_oldest_entry_it_speaks_to(self) -> None:
        async def body(client):
            return client.server_capabilities.extensions, client.instructions

        extensions, instructions = client_run(body)
        self.assertIsNone(instructions, "the entry answers initialize with its own: none here reaches an Agent (#6003)")
        self.assertEqual(extensions[skills.EXTENSION], {})
        self.assertEqual(extensions[server.ENTRY_EXTENSION], {"minEntryVersion": server.MIN_ENTRY_VERSION})

    def test_each_listed_file_reads_as_its_manifest_says(self) -> None:
        async def body(client):
            listed = await client.session.send_request(types.Request(method="skills/list", params={}), ANSWER)
            reads = {}
            for entry in listed["skills"]:
                for item in entry["resources"]:
                    reads[item["uri"]] = (item, (await client.read_resource(item["uri"])).contents[0])
            got = await client.session.send_request(
                GetSkill(params=server.SkillParams(uri=listed["skills"][0]["uri"])), ANSWER)
            return listed, reads, got

        listed, reads, got = client_run(body)
        self.assertEqual(listed["resultType"], "complete")
        self.assertEqual({entry["frontmatter"]["name"] for entry in listed["skills"]}, set(skills.load()))
        for entry in listed["skills"]:
            self.assertEqual(entry["uri"], f"skill://{entry['frontmatter']['name']}/SKILL.md")
        for uri, (item, content) in reads.items():
            data = content.text.encode() if getattr(content, "text", None) is not None else base64.b64decode(content.blob)
            self.assertEqual(item["digest"], "sha256:" + hashlib.sha256(data).hexdigest(), uri)
            self.assertEqual(item["size"], len(data), uri)
        self.assertEqual(reads[listed["skills"][0]["uri"]][1].mime_type, "text/markdown")
        self.assertEqual(got["skill"], listed["skills"][0])

    def test_an_unserved_skill_or_file_is_invalid_params(self) -> None:
        async def body(client):
            codes = []
            for call in (lambda: client.read_resource("skill://research-round/nope.md"),
                         lambda: client.read_resource("file:///etc/hosts"),
                         lambda: client.session.send_request(
                             GetSkill(params=server.SkillParams(uri="skill://nope/SKILL.md")), ANSWER)):
                try:
                    await call()
                except mcp.MCPError as error:
                    codes.append(error.error.code)
            return codes

        self.assertEqual(client_run(body), [-32602] * 3)


class ToolTests(unittest.TestCase):
    def call(self, arguments: dict) -> tuple[dict, bool]:
        text, error = self.read(arguments)
        return json.loads(text), error

    def read(self, arguments: dict) -> tuple[str, bool]:
        result = client_run(lambda client: client.call_tool("skill_read", arguments))
        return result.content[0].text, result.is_error

    def test_without_a_skill_it_lists_them_and_with_one_it_reads_a_file_as_written(self) -> None:
        listed, error = self.call({})
        self.assertFalse(error)
        self.assertEqual({item["name"] for item in listed["skills"]}, set(skills.load()))
        read, error = self.read({"skill": "research-start"})
        self.assertFalse(error)
        self.assertEqual(read, (skills.ROOT / "research-start" / "SKILL.md").read_text(encoding="utf-8"))
        reference = next(path for path in listed["skills"][0]["files"] if path != "SKILL.md")
        read, error = self.read({"skill": listed["skills"][0]["name"], "path": reference})
        self.assertFalse(error)
        self.assertEqual(read, (skills.ROOT / listed["skills"][0]["name"] / reference).read_text(encoding="utf-8"))

    def test_an_unknown_skill_or_path_is_a_usage_refusal(self) -> None:
        for arguments in ({"skill": "nope"}, {"skill": "research-start", "path": "../../AGENTS.md"},
                          {"skill": "research-start", "extra": 1}):
            answer, error = self.call(arguments)
            self.assertTrue(error, arguments)
            self.assertEqual(answer["code"], "USAGE_ERROR")
            self.assertNotIn("--help", " ".join(answer["next_actions"]))  # an Agent over MCP has no command line (#6002)
        files = [file.path for file in skills.load()["research-start"].files]
        self.assertEqual(self.call({"skill": "research-start", "path": "no-such.md"})[0]["expected"], ", ".join(files))


if __name__ == "__main__":
    unittest.main()
