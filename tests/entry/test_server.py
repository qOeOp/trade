"""The entry server: lists the research tools the services serve, live, and tells the client when they change;
forwards a call to services of any release version, refuses retryably while they upgrade, reads the release list
before registration, replay and the history test, and joins the services' network."""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest import mock

import anyio
import mcp
from mcp.server.lowlevel import Server
import mcp_types as types

from entry import server as entry


TOOLS = [{"name": "research_status", "description": "Research status.", "writes": False,
          "input_schema": {"type": "object", "properties": {"line": {"type": "string"}}}},
         {"name": "registration_add", "description": "Register.", "writes": True,
          "input_schema": {"type": "object", "properties": {}}}]


def services(version: str, calls: list, delay: float = 0, tools: list | None = None) -> Server:
    """Stand-in services: answer every tool with its name and arguments, after `delay` seconds."""
    async def call_tool(context, params):
        calls.append((params.name, dict(params.arguments or {})))
        await anyio.sleep(delay)
        value = {"tool": params.name, "arguments": dict(params.arguments or {})}
        return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(value))],
                                    structured_content=value)

    async def list_tools(context, params):
        return types.ListToolsResult(tools=[
            types.Tool(name=tool["name"], description=tool["description"], input_schema=tool["input_schema"],
                       annotations=types.ToolAnnotations(read_only_hint=not tool["writes"]))
            for tool in (TOOLS if tools is None else tools)])
    return Server("trade-research", version=version, on_call_tool=call_tool, on_list_tools=list_tools)


def down():
    raise entry.Refused(entry.refusal("SERVICES_NOT_READY", "the services' network does not exist yet"))


class EntryTests(unittest.TestCase):
    def entry(self, services_version="0.9.0", *, own="0.9.0", released=lambda: [(0, 9, 0)], join=lambda: None,
              setup=lambda: False):
        self.calls: list = []
        target = services(services_version, self.calls)
        return entry.Entry(own, service=lambda: target, join=join, listed=released, setup=setup)

    def run_client(self, built: entry.Entry, body, **options):
        async def session():
            async with mcp.Client(entry.build(built), **options) as client:
                return await body(client)
        return anyio.run(session)

    def call(self, built, name, arguments=None):
        result = self.run_client(built, lambda client: client.call_tool(name, arguments or {}))
        return result.is_error, json.loads(result.content[0].text)

    def test_it_lists_the_services_tools_as_they_serve_them(self):
        listed = self.run_client(self.entry(), lambda client: client.list_tools())
        self.assertEqual([tool.name for tool in listed.tools], ["status", "research_status", "registration_add"])
        self.assertEqual([tool.annotations.read_only_hint for tool in listed.tools], [True, True, False])
        self.assertEqual(listed.tools[1].input_schema, TOOLS[0]["input_schema"])

    def test_while_the_services_do_not_answer_it_lists_only_its_own_tools_and_research_waits(self):
        for setup, code, error in ((lambda: True, "UPGRADING", False), (lambda: False, "SERVICES_NOT_READY", True)):
            with self.subTest(code):
                built = self.entry(join=down, setup=setup)
                listed = self.run_client(built, lambda client: client.list_tools())
                self.assertEqual([tool.name for tool in listed.tools], ["status"])
                self.assertEqual(self.call(built, "research_status"), (error, mock.ANY))
                self.assertEqual(self.call(built, "research_status")[1]["code"], code)
                self.assertEqual(self.call(built, "status")[1]["services_refusal"]["code"], code)

    def test_a_first_listing_waits_only_briefly_for_the_services(self):
        built = self.entry(join=lambda: time.sleep(3))
        started = time.monotonic()
        with mock.patch.object(entry, "LIST_SECONDS_FIRST", 0.3):
            listed = self.run_client(built, lambda client: client.list_tools())
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertEqual([tool.name for tool in listed.tools], ["status"])

    def test_the_client_hears_when_the_services_come_up_or_change_version(self):
        """Both ways: on the connection (handshake era) and on a subscriptions/listen stream (2026-07-28)."""
        current = {"server": None}
        calls: list = []
        built = entry.Entry("0.9.0", service=lambda: current["server"], listed=lambda: [(0, 9, 0)],
                            join=lambda: None if current["server"] else down(), setup=lambda: False)
        heard: list = []

        async def handler(message):
            if isinstance(message, types.ServerNotification) or hasattr(message, "method"):
                heard.append(getattr(message, "method", None) or type(message).__name__)

        async def legacy(client):
            first = await client.list_tools()
            current["server"] = services("0.9.0", calls)
            await entry.watch_once(built)
            await anyio.sleep(0.1)
            second = await client.list_tools()
            current["server"] = services("0.9.1", calls, tools=TOOLS[:1])
            await entry.watch_once(built)
            await entry.watch_once(built)  # nothing changed: no notice
            await anyio.sleep(0.1)
            third = await client.list_tools()
            return [len(first.tools), len(second.tools), len(third.tools)]

        self.assertEqual(self.run_client(built, legacy, mode="legacy", message_handler=handler), [1, 3, 2])
        self.assertEqual(len(heard), 2, heard)

        current["server"], built.known = None, None

        async def modern(client):
            events = []
            async with client.listen(tools_list_changed=True) as subscription:
                current["server"] = services("0.9.2", calls)
                await entry.watch_once(built)
                with anyio.move_on_after(2):
                    async for event in subscription:
                        events.append(event)
                        break
            return events

        self.assertEqual(len(self.run_client(built, modern, mode="2026-07-28")), 1)

    def test_a_call_reaches_the_services_with_its_arguments(self):
        built = self.entry()
        error, answer = self.call(built, "research_status", {"line": "ema"})
        self.assertFalse(error)
        self.assertEqual(answer, {"tool": "research_status", "arguments": {"line": "ema"}})

    def test_services_of_any_release_version_run_the_call_and_others_nothing(self):
        for services_version in ("0.8.5", "0.9.1", "0.10.0"):
            with self.subTest(services_version):
                self.assertFalse(self.call(self.entry(services_version), "research_status")[0])
        for services_version in ("main", "0.9.0.dev0", ""):
            with self.subTest(services_version):
                built = self.entry(services_version)
                error, answer = self.call(built, "research_status")
                self.assertEqual((error, answer["code"]), (True, "SERVICES_VERSION_UNKNOWN"))
                self.assertEqual(self.calls, [])

    def test_registration_runs_on_the_newest_release_of_the_services_line_only(self):
        cases = {"the newest": ([(0, 9, 0), (0, 8, 5)], None), "nothing of its line": ([(0, 8, 9)], "RELEASE_NOT_LISTED"),
                 "a newer patch": ([(0, 9, 1), (0, 9, 0)], "UPGRADE_REQUIRED"),
                 # A new line waits for the user's confirmation (§4.7): research goes on on the old line's newest.
                 "a newer line only": ([(0, 10, 0), (0, 9, 0)], None),
                 "a newer line and patch": ([(0, 10, 0), (0, 9, 1), (0, 9, 0)], "UPGRADE_REQUIRED")}
        for case, (found, code) in cases.items():
            with self.subTest(case):
                error, answer = self.call(self.entry(released=lambda found=found: found), "registration_add")
                self.assertEqual(answer.get("code"), code)
                self.assertEqual(error, code is not None)
        # The services' version decides, not this entry's.
        self.assertFalse(self.call(self.entry("0.9.1", own="0.9.0", released=lambda: [(0, 9, 1)]),
                                   "registration_add")[0])

        def offline():
            raise OSError("no route to host")
        error, answer = self.call(self.entry(released=offline), "registration_add")
        self.assertEqual((error, answer["code"]), (True, "RELEASE_LIST_UNREADABLE"))
        self.assertEqual(self.calls, [])
        # A read is not checked: research_status reaches the services without the release list.
        self.assertFalse(self.call(self.entry(released=offline), "research_status")[0])

    def test_a_version_ahead_of_the_listed_patches_of_its_line_passes(self):
        error, answer = self.call(self.entry("0.9.2", own="0.9.2", released=lambda: [(0, 9, 1), (0, 10, 0)]),
                                  "registration_add")
        self.assertFalse(error, answer)

    def test_a_call_the_services_do_not_answer_in_time_is_refused(self):
        self.calls = []
        slow = services("0.9.0", self.calls, delay=5)
        built = entry.Entry("0.9.0", service=lambda: slow, join=lambda: None, listed=lambda: [(0, 9, 0)],
                            setup=lambda: False)
        with mock.patch.object(entry, "CALL_SECONDS", 0.5):
            error, answer = self.call(built, "research_status")
        self.assertEqual((error, answer["code"]), (True, "SERVICES_FAILED"))

    def test_a_slow_docker_join_is_bounded_too(self):
        built = self.entry(join=lambda: time.sleep(3))
        started = time.monotonic()
        with mock.patch.object(entry, "CALL_SECONDS", 0.5), mock.patch.object(entry, "LIST_SECONDS_FIRST", 0.3):
            error, answer = self.call(built, "research_status")
            status_error, status = self.call(built, "status")
        self.assertEqual((error, answer["code"]), (True, "SERVICES_FAILED"))
        self.assertFalse(status_error, "status reports what it reached")
        self.assertEqual((status["services"], status["services_refusal"]["code"], status["newest_in_line"]),
                         (None, "SERVICES_NOT_READY", "0.9.0"), "the release list still answers")
        self.assertLess(time.monotonic() - started, 2.5)

    def test_a_hung_release_read_hides_neither_the_services_version_nor_blames_them(self):
        built = self.entry(released=lambda: time.sleep(3) or [(0, 9, 0)])
        started = time.monotonic()
        with mock.patch.object(entry, "CALL_SECONDS", 0.5):
            error, status = self.call(built, "status")
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertFalse(error)
        self.assertEqual((status["services"], status["research"], status["release_refusal"]["code"]),
                         ("0.9.0", "ready", "RELEASE_LIST_UNREADABLE"))
        self.assertNotIn("services_refusal", status)

    def test_status_says_when_the_list_names_nothing_of_this_line(self):
        status = self.call(self.entry(released=lambda: [(0, 8, 9)]), "status")[1]
        self.assertEqual(status["release_refusal"]["code"], "RELEASE_NOT_LISTED")

    def test_one_read_of_the_release_list_serves_ten_minutes(self):
        reads, now = [], [0.0]
        built = self.entry(released=lambda: reads.append(1) or [(0, 9, 0)])
        built.clock = lambda: now[0]
        for at in (0, 300, 600, 601):
            now[0] = at
            built.newest("0.9.0")
        self.assertEqual(len(reads), 2)

    def test_status_reports_the_three_versions_and_the_services_line(self):
        self.assertEqual(self.call(self.entry(released=lambda: [(0, 10, 0), (0, 9, 0)]), "status")[1],
                         {"version": "0.9.0", "services": "0.9.0", "newest_in_line": "0.9.0",
                          "newest_release": "0.10.0", "research": "ready"})
        built = self.entry("0.10.1", released=lambda: [(0, 10, 2), (0, 9, 0)])
        self.call(built, "status")  # the first reads the services' version
        newer = self.call(built, "status")[1]
        self.assertEqual((newer["services"], newer["newest_in_line"], newer["research"]), ("0.10.1", "0.10.2", "ready"))

    def test_a_tool_the_services_no_longer_have_is_refused_as_gone_and_one_never_listed_as_unknown(self):
        calls: list = []
        current = {"server": services("0.9.0", calls)}
        built = entry.Entry("0.9.0", service=lambda: current["server"], listed=lambda: [(0, 9, 0)],
                            join=lambda: None, setup=lambda: False)
        self.run_client(built, lambda client: client.list_tools())
        current["server"] = services("0.9.1", calls, tools=TOOLS[:1])
        error, answer = self.call(built, "registration_add")  # the call that finds the change
        self.assertEqual((error, answer["code"]), (True, "TOOL_GONE"))
        self.assertEqual(self.call(built, "candidate_delete")[1]["code"], "USAGE_ERROR")
        self.assertEqual(calls, [])

    def test_a_read_that_finishes_after_a_later_one_is_dropped(self):
        built, heard = self.entry(), []
        built.changed = lambda: heard.append(1) or anyio.sleep(0)
        older, newer = built.begin(), built.begin()
        now = entry.Listing("0.9.1", ())
        anyio.run(built.saw, now, newer)
        anyio.run(built.saw, entry.Listing("0.9.0", ()), older)
        self.assertEqual((built.known, heard), (now, [1]))


class JoinTests(unittest.TestCase):
    def docker(self, status: int, body: str):
        """A Docker API on a Unix socket that answers one request; returns its path and the request it read."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = os.path.join(directory.name, "docker.sock")
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(path)
        listener.listen(1)
        seen: list[bytes] = []

        def answer():
            connection, _ = listener.accept()
            with connection:
                data = b""
                while b"\r\n\r\n" not in data or not data.endswith(b"}"):
                    chunk = connection.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                seen.append(data)
                connection.sendall(f"HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\n\r\n{body}".encode())
            listener.close()
        threading.Thread(target=answer, daemon=True).start()
        return path, seen

    def test_it_connects_this_container_to_the_services_network(self):
        path, seen = self.docker(200, "")
        entry.join_network(path, "trade-ide_mcp", "abc123")
        request = seen[0].decode()
        self.assertTrue(request.startswith("POST /networks/trade-ide_mcp/connect "), request)
        self.assertTrue(request.endswith('{"Container": "abc123"}'), request)

    def test_already_connected_is_fine_and_a_missing_network_is_not_ready(self):
        path, _ = self.docker(403, '{"message":"endpoint with name x already exists in network trade-ide_mcp"}')
        entry.join_network(path, "trade-ide_mcp", "abc123")
        path, _ = self.docker(404, '{"message":"network trade-ide_mcp not found"}')
        with self.assertRaises(entry.Refused) as raised:
            entry.join_network(path, "trade-ide_mcp", "abc123")
        self.assertEqual(raised.exception.answer["code"], "SERVICES_NOT_READY")

    def test_a_container_docker_does_not_know_is_unreachable_not_unready(self):
        path, _ = self.docker(404, '{"message":"No such container: abc123"}')
        with self.assertRaises(entry.Refused) as raised:
            entry.join_network(path, "trade-ide_mcp", "abc123")
        self.assertEqual(raised.exception.answer["code"], "SERVICES_UNREACHABLE")

    def test_no_docker_connection_is_unreachable(self):
        with self.assertRaises(entry.Refused) as raised:
            entry.join_network("/nonexistent/docker.sock", "trade-ide_mcp", "abc123")
        self.assertEqual(raised.exception.answer["code"], "SERVICES_UNREACHABLE")


class ReleaseTests(unittest.TestCase):
    def test_the_release_list_is_its_published_version_tags(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps([
            {"tag_name": "v0.9.1", "draft": True}, {"tag_name": "v0.9.0", "prerelease": False},
            {"tag_name": "v0.10.0-rc1", "prerelease": True}, {"tag_name": "archive/metrics"},
            {"tag_name": "v0.8.5"}]).encode()
        with mock.patch("urllib.request.urlopen", return_value=response) as opened:
            self.assertEqual(entry.releases(), [(0, 9, 0), (0, 8, 5)])
        self.assertEqual(opened.call_args.args[0].full_url, entry.RELEASES)
        response.read.return_value = b'[{"tag_name": "archive/metrics"}]'
        with mock.patch("urllib.request.urlopen", return_value=response), self.assertRaises(ValueError):
            entry.releases()

    def test_a_line_is_the_minor_version_before_1_0(self):
        self.assertEqual(entry.line((0, 9, 3)), (0, 9))
        self.assertEqual(entry.line((1, 2, 3)), (1,))

    def test_versions_compare_by_number(self):
        self.assertGreater(entry.parse("v0.10.0"), entry.parse("0.9.9"))
        for bad in ("0.9", "v0.9.0-rc1", ""):
            with self.subTest(bad), self.assertRaises(ValueError):
                entry.parse(bad)


class TimeLeftTests(unittest.TestCase):
    """A thread a timed-out call leaves behind ends with the call: its socket waits no longer than the time left."""

    def silent(self, family, address):
        server = socket.socket(family, socket.SOCK_STREAM)
        self.addCleanup(server.close)
        server.bind(address)
        server.listen()
        accepted: list = []
        threading.Thread(target=lambda: accepted.append(server.accept()), daemon=True).start()
        self.addCleanup(lambda: [connection.close() for connection, _ in accepted])
        return server.getsockname()

    def bounded(self, call):
        token = entry.DEADLINE.set(time.monotonic() + 0.5)
        started = time.monotonic()
        try:
            with self.assertRaises((OSError, entry.Refused)):
                call()
        finally:
            entry.DEADLINE.reset(token)
        return time.monotonic() - started

    def test_the_release_read_waits_no_longer_than_the_call_has_left(self):
        host, port = self.silent(socket.AF_INET, ("127.0.0.1", 0))
        self.assertLess(self.bounded(lambda: entry.releases(f"http://{host}:{port}/releases")), 2)

    def test_the_docker_join_waits_no_longer_than_the_call_has_left(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "docker.sock")
            self.silent(socket.AF_UNIX, path)
            self.assertLess(self.bounded(lambda: entry.join_network(path, container="c")), 2)

    def test_no_time_left_is_a_timeout_and_without_a_call_the_caps_hold(self):
        self.assertEqual(entry._left(15), 15)
        token = entry.DEADLINE.set(time.monotonic() - 1)
        try:
            with self.assertRaises(TimeoutError):
                entry._left(15)
        finally:
            entry.DEADLINE.reset(token)


class VersionTests(unittest.TestCase):
    def test_the_version_is_the_given_one_else_the_image_s_file(self):
        with tempfile.TemporaryDirectory() as directory:
            written = Path(directory) / "VERSION"
            self.assertEqual(entry.version_of("v0.8.6", written), "0.8.6")
            with self.assertRaisesRegex(ValueError, "not a release version"):
                entry.version_of(" ", written)  # blank, and no file
            written.write_text("0.8.5\n")
            self.assertEqual(entry.version_of("", written), "0.8.5")
            self.assertEqual(entry.version_of("  ", written), "0.8.5", "a blank TRADE_VERSION names nothing")
            self.assertEqual(entry.version_of("0.9.0", written), "0.9.0", "the given one wins")


class ListingTests(unittest.TestCase):
    def test_the_release_checked_tools_are_registration_replay_and_history(self):
        # The services serve them as tasks (mcp_service/tools.py LONG): the entry reads the release list before it
        # forwards the call that submits one. A name that is no served tool would leave registration unchecked.
        from cli.main import COMMANDS, build_parser
        from mcp_service import tools
        self.assertLessEqual(entry.RELEASE_CHECKED, set(tools.registry(COMMANDS, build_parser())))


class IsolationTests(unittest.TestCase):
    def test_the_entry_package_imports_no_product_package(self):
        source = "\n".join(path.read_text() for path in Path(entry.__file__).parent.glob("*.py"))
        for package in ("cli", "shared", "mcp_service", "ledger", "deploy", "runtime"):
            self.assertNotRegex(source, rf"(?m)^\s*(from|import) {package}\b", package)


if __name__ == "__main__":
    unittest.main()
