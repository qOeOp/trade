"""The entry server: lists the research tools the services serve, live, and tells the client when they change;
forwards a call to services of any release version, refuses retryably while they upgrade, reads the release list
before registration, replay and the history test, and joins the services' network."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import socket
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock

import anyio
import mcp
from mcp.server.lowlevel import Server
import mcp_types as types

from entry import docker_api, releases as listing, server as entry


TOOLS = [{"name": "research_status", "description": "Research status.", "writes": False,
          "input_schema": {"type": "object", "properties": {"line": {"type": "string"}}}},
         {"name": "registration_add", "description": "Register.", "writes": True,
          "input_schema": {"type": "object", "properties": {}}}]


def R(version: str, withdrawn: bool = False) -> entry.Release:  # noqa: N802 - reads as the entry it stands for
    """A release list entry of `version`."""
    return entry.Release(entry.parse(version), {**ENTRY, "version": version,
                                                "line": entry.line_name(entry.parse(version))}, withdrawn)


ENTRY = {"version": "0.9.0", "revision": "a" * 40, "line": "v0.9",
         "TRADE_IDE_IMAGE": "ghcr.io/qoeop/trade-ide@sha256:" + "1" * 64,
         "TRADE_SERVICE_IMAGE": "ghcr.io/qoeop/trade-service@sha256:" + "2" * 64,
         "TRADE_RUNTIME_IMAGE": "ghcr.io/qoeop/trade-runtime@sha256:" + "3" * 64}


def services(version: str, calls: list, delay: float = 0, tools: list | None = None,
             tasks: list | None = None, min_entry: str | None = None) -> Server:
    """Stand-in services: answer every tool with its name and arguments, after `delay` seconds; task_status with
    `tasks`."""
    async def call_tool(context, params):
        calls.append((params.name, dict(params.arguments or {})))
        await anyio.sleep(delay)
        value = {"tool": params.name, "arguments": dict(params.arguments or {})}
        if params.name == "task_status":
            value = {"tasks": tasks or []}
        return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(value))],
                                    structured_content=value)

    async def list_tools(context, params):
        return types.ListToolsResult(tools=[
            types.Tool(name=tool["name"], description=tool["description"], input_schema=tool["input_schema"],
                       annotations=types.ToolAnnotations(read_only_hint=not tool["writes"]))
            for tool in (TOOLS if tools is None else tools)])
    server = Server("trade-research", version=version, on_call_tool=call_tool, on_list_tools=list_tools)
    if min_entry:
        server.extensions = {entry.ENTRY_EXTENSION: {"minEntryVersion": min_entry}}
    return server


def down():
    raise entry.Refused(entry.refusal("SERVICES_NOT_READY", "the services' network does not exist yet"))


OWN = [tool.name for tool in entry.OWN]  # the entry's own tools, listed first


def setUpModule():  # no test reaches a real Docker: what a test does not stand in for finds no socket
    patcher = mock.patch.object(docker_api, "SOCKET", "/nonexistent/docker.sock")
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


class EntryTests(unittest.TestCase):
    def entry(self, services_version="0.9.0", *, own="0.9.0", released=lambda: [R("0.9.0")], join=lambda: None,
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
        self.assertEqual([tool.name for tool in listed.tools], [*OWN, "research_status", "registration_add"])
        served = listed.tools[len(OWN):]
        self.assertEqual([tool.annotations.read_only_hint for tool in served], [True, False])
        self.assertEqual(served[0].input_schema, TOOLS[0]["input_schema"])

    def test_while_the_services_do_not_answer_it_lists_only_its_own_tools_and_research_waits(self):
        for setup, code, error in ((lambda: True, "UPGRADING", False), (lambda: False, "SERVICES_NOT_READY", True)):
            with self.subTest(code):
                built = self.entry(join=down, setup=setup)
                listed = self.run_client(built, lambda client: client.list_tools())
                self.assertEqual([tool.name for tool in listed.tools], OWN)
                self.assertEqual(self.call(built, "research_status"), (error, mock.ANY))
                self.assertEqual(self.call(built, "research_status")[1]["code"], code)
                self.assertEqual(self.call(built, "status")[1]["services_refusal"]["code"], code)

    def test_its_instructions_name_the_tools_it_lists_while_the_services_are_down(self):
        self.assertTrue(all(f"`{name}`" in entry.INSTRUCTIONS for name in OWN))

    def test_a_first_listing_waits_only_briefly_for_the_services(self):
        built = self.entry(join=lambda: time.sleep(3))
        started = time.monotonic()
        with mock.patch.object(entry, "LIST_SECONDS_FIRST", 0.3):
            listed = self.run_client(built, lambda client: client.list_tools())
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertEqual([tool.name for tool in listed.tools], OWN)

    def test_the_client_hears_when_the_services_come_up_or_change_version(self):
        """Both ways: on the connection (handshake era) and on a subscriptions/listen stream (2026-07-28)."""
        current = {"server": None}
        calls: list = []
        built = entry.Entry("0.9.0", service=lambda: current["server"], listed=lambda: [R("0.9.0")],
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

        self.assertEqual(self.run_client(built, legacy, mode="legacy", message_handler=handler),
                         [len(OWN), len(OWN) + 2, len(OWN) + 1])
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
        cases = {"the newest": ([R("0.9.0"), R("0.8.5")], None), "nothing of its line": ([R("0.8.9")], "RELEASE_NOT_LISTED"),
                 "a newer patch": ([R("0.9.1"), R("0.9.0")], "UPGRADE_REQUIRED"),
                 # A new line waits for the user's confirmation (§4.7): research goes on on the old line's newest.
                 "a newer line only": ([R("0.10.0"), R("0.9.0")], None),
                 "a newer line and patch": ([R("0.10.0"), R("0.9.1"), R("0.9.0")], "UPGRADE_REQUIRED"),
                 # Withdrawn with nothing newer in its line: research still stops on it (§15.3).
                 "withdrawn itself": ([R("0.8.5"), R("0.9.0", withdrawn=True)], "RELEASE_WITHDRAWN")}
        for case, (found, code) in cases.items():
            with self.subTest(case):
                error, answer = self.call(self.entry(released=lambda found=found: found), "registration_add")
                self.assertEqual(answer.get("code"), code)
                self.assertEqual(error, code is not None)
        # The services' version decides, not this entry's.
        self.assertFalse(self.call(self.entry("0.9.1", own="0.9.0", released=lambda: [R("0.9.1")]),
                                   "registration_add")[0])

        def offline():
            raise OSError("no route to host")
        error, answer = self.call(self.entry(released=offline), "registration_add")
        self.assertEqual((error, answer["code"]), (True, "RELEASE_LIST_UNREADABLE"))
        self.assertEqual(self.calls, [])
        # A read is not checked: research_status reaches the services without the release list.
        self.assertFalse(self.call(self.entry(released=offline), "research_status")[0])

    def test_a_version_ahead_of_the_listed_patches_of_its_line_passes(self):
        error, answer = self.call(self.entry("0.9.2", own="0.9.2", released=lambda: [R("0.9.1"), R("0.10.0")]),
                                  "registration_add")
        self.assertFalse(error, answer)

    def test_a_call_the_services_do_not_answer_in_time_is_refused(self):
        self.calls = []
        slow = services("0.9.0", self.calls, delay=5)
        built = entry.Entry("0.9.0", service=lambda: slow, join=lambda: None, listed=lambda: [R("0.9.0")],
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
        built = self.entry(released=lambda: time.sleep(3) or [R("0.9.0")])
        started = time.monotonic()
        with mock.patch.object(entry, "CALL_SECONDS", 0.5):
            error, status = self.call(built, "status")
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertFalse(error)
        self.assertEqual((status["services"], status["research"], status["release_refusal"]["code"]),
                         ("0.9.0", "ready", "RELEASE_LIST_UNREADABLE"))
        self.assertNotIn("services_refusal", status)

    def test_status_says_when_the_list_names_nothing_of_this_line(self):
        status = self.call(self.entry(released=lambda: [R("0.8.9")]), "status")[1]
        self.assertEqual(status["release_refusal"]["code"], "RELEASE_NOT_LISTED")

    def test_one_read_of_the_release_list_serves_ten_minutes(self):
        reads, now = [], [0.0]
        built = self.entry(released=lambda: reads.append(1) or [R("0.9.0")])
        built.clock = lambda: now[0]
        for at in (0, 300, 600, 601):
            now[0] = at
            built.newest("0.9.0")
        self.assertEqual(len(reads), 2)

    def test_status_reports_the_three_versions_and_the_services_line(self):
        self.assertEqual(self.call(self.entry(released=lambda: [R("0.10.0"), R("0.9.0")]), "status")[1],
                         {"version": "0.9.0", "services": "0.9.0", "newest_in_line": "0.9.0",
                          "newest_release": "0.10.0", "research": "ready", "upgrade_refusal": mock.ANY})
        built = self.entry("0.10.1", released=lambda: [R("0.10.2"), R("0.9.0")])
        self.call(built, "status")  # the first reads the services' version
        newer = self.call(built, "status")[1]
        self.assertEqual((newer["services"], newer["newest_in_line"], newer["research"]), ("0.10.1", "0.10.2", "ready"))

    def test_the_services_move_to_their_lines_newest_release_once_no_task_runs(self):
        tasks: list = [{"task_id": "t-1", "state": "running"}]
        started: list = []
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", [], tasks=tasks), join=lambda: None,
                            listed=lambda: [R("0.9.0"), R("0.9.2", withdrawn=True), R("0.9.1"), R("0.10.0")],
                            setup=lambda: False, start=lambda release, task: started.append((release, task)))
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, [], "nothing read the release list yet: the watch reads none itself")
        status = self.call(built, "status")[1]
        self.assertEqual((status["newest_in_line"], status["upgrade_refusal"]["code"]), ("0.9.1", "CONFIRM_IN_IDE"))
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, [], "a running task is waited for")
        tasks[0]["state"] = "finished"
        anyio.run(entry.watch_once, built)
        anyio.run(entry.watch_once, built)
        (release, task), = started  # once per read of the list: a refused start is tried on the next read
        self.assertEqual((release.text, release.release["version"]), ("0.9.1", "0.9.1"))
        self.assertNotIn("withdrawn", release.release)
        self.assertRegex(task, r"^upgrade-0\.9\.1-\d+$")
        built.clock = lambda: time.monotonic() + entry.RELEASE_SECONDS + 1
        anyio.run(entry.watch_once, built)
        self.assertEqual(len(started), 1, "a list older than ten minutes moves nothing until a call reads it again")

    def test_a_due_move_holds_the_running_tasks_and_lists_the_hold_to_no_client(self):
        """#5898: a line history of days kept the services busy, so their upgrade never started. If this fails, the
        entry waits for a task that starts segment after segment, or a client sees the entry's own hold tool."""
        tasks: list = [{"task_id": "t-1", "state": "running"}]
        calls: list = []
        hold = {"name": entry.HOLD, "description": "Hold.", "writes": True,
                "input_schema": {"type": "object", "properties": {}}}
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", calls, tools=[*TOOLS, hold], tasks=tasks),
                            join=lambda: None, listed=lambda: [R("0.9.0"), R("0.9.1")], setup=lambda: False,
                            start=lambda release, task: None)
        self.call(built, "status")
        anyio.run(entry.watch_once, built)
        self.assertIn((entry.HOLD, {}), calls, "a move waiting for a task holds the services")
        listed = self.run_client(built, lambda client: client.list_tools())
        self.assertNotIn(entry.HOLD, [tool.name for tool in listed.tools])
        self.assertEqual(self.call(built, entry.HOLD)[1]["code"], "USAGE_ERROR", "nor may a client call it")
        tasks[0]["state"] = "finished"
        calls.clear()
        anyio.run(entry.watch_once, built)
        self.assertNotIn((entry.HOLD, {}), calls, "idle services move, unheld")

    def test_a_refused_move_is_said_by_status_and_the_release_check_and_tried_at_the_next_read(self):
        """#5828: the setup container refused the services' move to their line's newest release (a schema change
        within a line, or BUSY while a Paper run runs). If this fails, `status` says ready while registration and
        replays wait for a move that never comes, or a refusal that passed is never tried again."""
        started: list = []
        listed = [[R("0.9.0"), R("0.9.1")]]
        ended = [{"task": "upgrade-0.9.1-1", "version": "0.9.1", "state": "refused", "code": "LEDGER_UNCHECKED",
                  "message": "another schema generation", "steps": []}]
        now = [0.0]
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None,
                            listed=lambda: listed[0], setup=lambda: False, outcome=lambda: ended[0],
                            start=lambda release, task: started.append(release.text), clock=lambda: now[0])
        status = self.call(built, "status")[1]
        self.assertEqual((status["research"], status["upgrade_refusal"]["code"]), ("waiting", "UPGRADE_REFUSED"))
        self.assertIn("LEDGER_UNCHECKED: another schema generation", status["upgrade_refusal"]["message"])
        error, answer = self.call(built, "registration_add")
        self.assertEqual((error, answer["code"]), (True, "UPGRADE_REFUSED"))
        anyio.run(entry.watch_once, built)
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, ["0.9.1"], "tried once per read of the list: a refusal may pass")
        ended[0] = {**ended[0], "state": "failed", "code": "SETUP_FAILED"}  # a failure is said too
        self.assertEqual(self.call(built, "registration_add")[1]["code"], "UPGRADE_REFUSED")
        ended[0] = {**ended[0], "state": "done"}
        self.assertEqual(self.call(built, "registration_add")[1]["code"], "UPGRADE_REQUIRED")
        ended[0] = {**ended[0], "state": "refused"}
        listed[0] = [R("0.9.0"), R("0.9.1"), R("0.9.2")]  # a later release of the line: not the one refused
        now[0] += entry.RELEASE_SECONDS + 1
        status = self.call(built, "status")[1]
        self.assertEqual((status["research"], status.get("upgrade_refusal")), ("ready", None))
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, ["0.9.1", "0.9.2"])

    def test_a_start_that_failed_is_said_and_a_hung_outcome_read_delays_no_status(self):
        def unpulled(release, task):
            raise RuntimeError("the pull failed: manifest unknown")
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None,
                            listed=lambda: [R("0.9.0"), R("0.9.1")], setup=lambda: False, start=unpulled,
                            outcome=lambda: None)
        self.call(built, "status")
        anyio.run(entry.watch_once, built)
        refused = self.call(built, "status")[1]["upgrade_refusal"]
        self.assertEqual(refused["code"], "UPGRADE_REFUSED")
        self.assertIn("manifest unknown", refused["message"])
        hung = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None,
                           listed=lambda: [R("0.9.0"), R("0.9.1")], setup=lambda: False,
                           outcome=lambda: time.sleep(5))
        with mock.patch.object(entry, "CALL_SECONDS", 0.5):
            began = time.monotonic()
            status = self.call(hung, "status")[1]
        self.assertLess(time.monotonic() - began, 2)
        self.assertEqual((status["services"], status["newest_in_line"]), ("0.9.0", "0.9.1"))
        # Another session's start of the move runs: this session's failed start no longer speaks.
        built.outcome = lambda: {"state": "running"}
        self.assertNotIn("upgrade_refusal", self.call(built, "status")[1])
        # A later line is out too: its page stays given beside the refusal.
        built.outcome, built._unstarted = lambda: None, None
        built.listed = lambda: [R("0.9.0"), R("0.9.1"), R("0.10.0")]
        built._release = None
        self.call(built, "status")  # reads the list again
        anyio.run(entry.watch_once, built)
        refused = self.call(built, "status")[1]["upgrade_refusal"]
        self.assertEqual(refused["code"], "UPGRADE_REFUSED")
        self.assertIn("?confirm=cutover&version=0.10.0", refused["next_actions"][-1])

    def test_a_later_line_moves_only_on_the_users_confirmation_of_that_release_and_status_links_its_page(self):
        started: list = []
        confirmed: list = [None]
        reads: list = []
        now = [0.0]
        built = entry.Entry("0.9.1", service=lambda: services("0.9.1", []), join=lambda: None,
                            listed=lambda: [R("0.9.1"), R("0.10.0"), R("0.10.1"), R("0.11.0", withdrawn=True)],
                            setup=lambda: False, start=lambda release, task: started.append(release.text),
                            confirmed=lambda: reads.append(1) or confirmed[0], port=lambda: "8800",
                            clock=lambda: now[0])
        refused = self.call(built, "status")[1]["upgrade_refusal"]
        self.assertEqual(refused["code"], "CONFIRM_IN_IDE")
        self.assertIn("http://127.0.0.1:8800/?confirm=cutover&version=0.10.1", refused["next_actions"][0])
        for agreed in (None, {"version": "0.10.0", "line": "v0.10", "from_line": "v0.9"},
                       {"version": "0.10.1", "line": "v0.11", "from_line": "v0.9"},
                       {"version": "0.10.1", "line": "v0.10", "from_line": "v0.8"}):
            confirmed[0] = agreed
            anyio.run(entry.watch_once, built)
            now[0] += entry.CONFIRM_SECONDS + 1
        self.assertEqual(started, [], "no confirmation of this very release from this line: nothing starts")
        confirmed[0] = {"version": "0.10.1", "line": "v0.10", "from_line": "v0.9", "confirmed_at": "2026-12-20T00:00Z"}
        anyio.run(entry.watch_once, built)
        anyio.run(entry.watch_once, built)
        self.assertEqual(len(reads), 5, "read at most once a minute")
        self.assertEqual(started, ["0.10.1"])

    def test_a_hung_ide_port_read_delays_no_status_answer(self):
        built = entry.Entry("0.9.1", service=lambda: services("0.9.1", []), join=lambda: None,
                            listed=lambda: [R("0.9.1"), R("0.10.0")], setup=lambda: False,
                            port=lambda: time.sleep(5) or "8800")
        with mock.patch.object(entry, "CALL_SECONDS", 0.5):
            began = time.monotonic()
            status = self.call(built, "status")[1]
        self.assertLess(time.monotonic() - began, 2)
        self.assertEqual(status["services"], "0.9.1")
        self.assertIn(f"http://127.0.0.1:{docker_api.IDE_PORT}/?confirm=cutover", status["upgrade_refusal"]["next_actions"][0])

    def test_prepare_starts_the_newest_release_in_the_background_and_says_how_it_ended(self):
        started: list = []
        ended: list = [None]
        built = entry.Entry("0.9.0", service=lambda: down(), join=down, setup=lambda: False,
                            listed=lambda: [R("0.9.1"), R("0.10.0"), R("0.11.0", withdrawn=True)],
                            start=lambda *args: started.append(args), finished=lambda action: ended[0])
        refused = self.call(built, "prepare")
        self.assertEqual((refused[0], refused[1]["code"]), (True, "USAGE_ERROR"), "no services to read the data from")
        for wrong in ({"data": "relative/path", "uid": 1, "gid": 1}, {"data": "/Users/o/data"},
                      {"data": "/Users/o/../etc", "uid": 1, "gid": 1}, {"data": "/Users/o/data", "uid": True, "gid": 20},
                      {"data": "/Users/o/data", "uid": -1, "gid": 20}):
            self.assertEqual(self.call(built, "prepare", wrong)[1]["code"], "USAGE_ERROR", wrong)
        answer = self.call(built, "prepare", {"data": "/Users/o/data", "uid": 502, "gid": 20})[1]
        self.assertEqual((answer["state"], answer["version"]), ("starting", "0.10.0"), "the newest, never withdrawn")
        built._starting[0].join(5)
        (release, task, home, kept, action), = started
        self.assertEqual((release.text, task, home, kept, action),
                         ("0.10.0", answer["task"], (Path("/Users/o/data"), "502:20"), True, "prepare"))
        ended[0] = {"state": "running"}
        self.assertEqual(self.call(built, "prepare")[1]["state"], "running")
        ended[0] = {"state": "refused", "code": "NOT_MANAGED_HERE", "message": "m"}
        self.assertEqual(self.call(built, "prepare"), (True, ended[0]))
        self.assertEqual(len(started), 1, "a call that finds a setup container starts none")
        # check_environment: the same, as setup's check; its outcome a plan, not an error.
        ended[0] = None
        answer = self.call(built, "check_environment", {"data": "/Users/o/data", "uid": 502, "gid": 20})[1]
        built._starting[0].join(5)
        self.assertEqual((answer["action"], answer["task"].split("-")[0], started[-1][4]), ("check", "check", "check"))
        ended[0] = {"state": "done", "action": "check", "message": "adopt"}
        self.assertEqual(self.call(built, "check_environment"), (False, ended[0]))
        # Each tool's outcome is its own: `prepare` never answers check's plan as having adopted anything.
        for state in ("running", "ended"):
            ended[0] = {"state": state, "action": "check"}
            refused = self.call(built, "prepare")
            self.assertEqual((refused[0], refused[1]["code"]), (True, "SETUP_BUSY"), state)
            self.assertIn("`check_environment`", refused[1]["next_actions"][0])

    def test_a_tool_starting_its_setup_holds_the_other_tool_off(self):
        go = threading.Event()
        built = entry.Entry("0.9.0", service=lambda: down(), join=down, setup=lambda: False,
                            listed=lambda: [R("0.9.1")], start=lambda *args: go.wait(5), finished=lambda action: None)
        home = {"data": "/Users/o/data", "uid": 502, "gid": 20}
        self.assertEqual(self.call(built, "check_environment", home)[1]["state"], "starting")
        self.assertEqual(self.call(built, "check_environment")[1], {"state": "starting", "action": "check"})
        self.assertEqual(self.call(built, "prepare", home)[1]["code"], "SETUP_BUSY")
        go.set()
        built._starting[0].join(5)
        # The other way round, `prepare` is the owner's: check's caller is never sent to it unasked.
        go.clear()
        built._starting = None
        self.assertEqual(self.call(built, "prepare", home)[1]["state"], "starting")
        refused = self.call(built, "check_environment", home)[1]
        self.assertEqual(refused["code"], "SETUP_BUSY")
        self.assertTrue(refused["next_actions"][0].startswith("Call `check_environment` again later"))
        self.assertIn("ask the owner", refused["next_actions"][0])
        go.set()
        built._starting[0].join(5)

    def test_a_failed_start_is_said_only_to_the_tool_that_made_it(self):
        def start(*args):
            raise RuntimeError("Docker answered POST /images/create with 500")
        built = entry.Entry("0.9.0", service=lambda: down(), join=down, setup=lambda: False,
                            listed=lambda: [R("0.9.1")], start=start, finished=lambda action: None)
        home = {"data": "/Users/o/data", "uid": 502, "gid": 20}
        self.call(built, "check_environment", home)
        built._starting[0].join(5)
        self.assertEqual(self.call(built, "prepare", home)[1]["state"], "starting", "check's failure is not its own")
        built._starting[0].join(5)
        self.assertEqual(self.call(built, "prepare")[1]["code"], "SETUP_FAILED", "its own failure")

    def test_prepare_with_the_services_running_takes_their_line_and_home_and_says_a_failed_start(self):
        started: list = []
        def start(*args):
            started.append(args)
            raise RuntimeError("Docker answered POST /images/create with 500")
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None, setup=lambda: False,
                            listed=lambda: [R("0.9.0"), R("0.9.1"), R("0.10.0")], start=start, finished=lambda action: None)
        self.call(built, "status")
        self.assertEqual(self.call(built, "prepare")[1]["version"], "0.9.1")
        built._starting[0].join(5)
        self.assertEqual(started[0][2:], (None, True, "prepare"))
        failed = self.call(built, "prepare")
        self.assertEqual((failed[0], failed[1]["code"]), (True, "SETUP_FAILED"))
        self.assertIn("500", failed[1]["message"])

    def test_prepare_moves_to_a_later_line_only_once_the_user_confirmed_that_release(self):
        for name, confirmed, version in (("unconfirmed", None, "0.9.1"),
                                         ("another release", {"version": "0.10.1", "line": "v0.10", "from_line": "v0.9"},
                                          "0.9.1"),
                                         ("confirmed", {"version": "0.10.0", "line": "v0.10", "from_line": "v0.9"},
                                          "0.10.0")):
            with self.subTest(name):
                built = entry.Entry("0.9.0", service=lambda: services("0.9.1", []), join=lambda: None,
                                    setup=lambda: False, listed=lambda: [R("0.9.1"), R("0.10.0")],
                                    start=lambda *args: None, finished=lambda action: None,
                                    confirmed=lambda confirmed=confirmed: confirmed)
                self.call(built, "status")
                self.assertEqual(self.call(built, "prepare")[1]["version"], version)

    def test_prepare_as_a_sessions_first_call_reads_the_running_services_first(self):
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None, setup=lambda: False,
                            listed=lambda: [R("0.9.0"), R("0.9.1")], start=lambda *args: None,
                            finished=lambda action: None)
        heard: list = []
        async def changed():
            heard.append(1)
        built.changed = changed
        self.assertEqual(anyio.run(entry._prepare, built, {}, "prepare")[1], False)
        self.assertEqual((built.known.version, heard), ("0.9.0", [1]), "the client hears the services' tools came")

    def test_a_newer_release_of_the_line_goes_before_a_later_line(self):
        started: list = []
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None,
                            listed=lambda: [R("0.9.0"), R("0.9.1"), R("0.10.0")], setup=lambda: False,
                            start=lambda release, task: started.append(release.text),
                            confirmed=lambda: {"version": "0.10.0", "line": "v0.10", "from_line": "v0.9"})
        self.call(built, "status")
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, ["0.9.1"])

    def test_nothing_moves_while_setup_runs_on_the_newest_or_an_unreadable_list(self):
        for name, listed, setup in (("setup runs", lambda: [R("0.9.1")], True), ("newest", lambda: [R("0.9.0")], False),
                                    ("unreadable", lambda: (_ for _ in ()).throw(OSError("offline")), False)):
            with self.subTest(name):
                started: list = []
                built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None, listed=listed,
                                    setup=lambda setup=setup: setup, start=lambda *args: started.append(args))
                self.call(built, "status")
                anyio.run(entry.watch_once, built)
                self.assertEqual(started, [])

    def test_a_tool_the_services_no_longer_have_is_refused_as_gone_and_one_never_listed_as_unknown(self):
        calls: list = []
        current = {"server": services("0.9.0", calls)}
        built = entry.Entry("0.9.0", service=lambda: current["server"], listed=lambda: [R("0.9.0")],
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


class SkillsTests(unittest.TestCase):
    """The services' skills reach the Agent through the entry as the services serve them (§15.2)."""

    def run_both(self, body):
        from mcp_service import server as served  # the real services' skills, read directly and through the entry
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        target = served.build(Path(workspace.name))
        built = entry.Entry("0.9.0", service=lambda: target, join=lambda: None, listed=lambda: [R("0.9.0")],
                            setup=lambda: False)

        async def session():
            async with mcp.Client(target) as direct, mcp.Client(entry.build(built)) as through:
                return await body(direct, through)
        return anyio.run(session)

    def test_skills_and_their_files_are_forwarded_as_served(self):
        async def body(direct, through):
            ask = lambda client, method, params: client.session.send_request(  # noqa: E731
                entry.Forward(method=method, params=params), entry.ANSWER)
            listed = await ask(through, "skills/list", {})
            first = listed["skills"][0]
            return (through.server_capabilities.extensions, listed, await ask(direct, "skills/list", {}),
                    await ask(through, "skills/get", {"uri": first["uri"]}), await ask(direct, "skills/get", {"uri": first["uri"]}),
                    await ask(through, "resources/read", {"uri": first["uri"]}),
                    await ask(direct, "resources/read", {"uri": first["uri"]}))

        extensions, listed, direct, got, got_direct, read, read_direct = self.run_both(body)
        self.assertIn(entry.SKILLS, extensions)
        self.assertTrue(listed["skills"])
        self.assertEqual((listed, got, read), (direct, got_direct, read_direct))

    def test_an_unserved_skill_is_the_services_error_and_no_services_an_internal_one(self):
        async def body(direct, through):
            try:
                await through.session.send_request(entry.Forward(method="skills/get", params={
                    "uri": "skill://nope/SKILL.md"}), entry.ANSWER)
            except mcp.MCPError as error:
                return error.error.code
        self.assertEqual(self.run_both(body), -32602)
        built = entry.Entry("0.9.0", join=down, listed=lambda: [R("0.9.0")], setup=lambda: False)

        async def session():
            async with mcp.Client(entry.build(built)) as client:
                try:
                    await client.session.send_request(types.Request(method="skills/list", params={}), entry.ANSWER)
                except mcp.MCPError as error:
                    return error.error.code, error.error.message
        code, message = anyio.run(session)
        self.assertEqual(code, entry.INTERNAL_ERROR)
        self.assertIn("call `status`", message)

    def test_an_entry_older_than_the_services_speak_to_still_forwards_and_status_asks_for_the_update(self):
        for oldest, asked in (("0.9.1", True), ("0.9.0", False), (None, False)):
            with self.subTest(oldest=oldest):
                calls: list = []
                target = services("0.9.1", calls, min_entry=oldest)
                built = entry.Entry("0.9.0", service=lambda target=target: target, join=lambda: None,
                                    listed=lambda: [R("0.9.1")], setup=lambda: False)

                async def session(built=built):
                    async with mcp.Client(entry.build(built)) as client:
                        status = await client.call_tool("status", {})
                        forwarded = await client.call_tool("research_status", {})
                        return status.structured_content, forwarded.is_error
                status, error = anyio.run(session)
                self.assertEqual("plugin_refusal" in status, asked, status)
                if asked:
                    self.assertEqual(status["plugin_refusal"]["code"], "PLUGIN_UPDATE")
                self.assertFalse(error)
                self.assertEqual(calls, [("research_status", {})])


class SetupStartTests(unittest.TestCase):
    def start(self, created=(201, '{"Id": "c1"}'), pulled='{"status": "Downloaded newer image"}', env=None,
              held="running", started=(204, ""), home=None, kept=False, label="upgrade", action="prepare",
              finished="2026-12-21T02:29:27.786455254Z"):
        """start_setup against a stand-in Docker API: the requests it made, in order."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        sock = os.path.join(directory.name, "docker.sock")
        Path(sock).write_text("")
        services = {"Config": {"User": "501:20", "Labels": {
            "com.docker.compose.project.environment_file": env or "/Users/u/trade/deploy/.env"}}}
        own = {"Mounts": [{"Source": "/var/run/docker.sock.raw", "Destination": sock}]}
        seen: list = []
        self.seen = seen
        creates = [created, (201, '{"Id": "c1"}')]  # a name freed by a removal is created again
        def docker(path, method, url, body=None, seconds=docker_api.JOIN_SECONDS):
            seen.append((method, url, body))
            route = url.split("?")[0]
            if method == "DELETE":
                return 204, ""
            if route == "/containers/create":
                return creates.pop(0)
            return {f"/containers/{docker_api.SERVICES_CONTAINER}/json": (200, json.dumps(services)),
                    "/containers/self/json": (200, json.dumps(own)), "/images/create": (200, pulled),
                    f"/containers/{docker_api.SETUP}/json": (200, json.dumps(
                        {"Id": "old", "State": {"Status": held, "FinishedAt": finished},
                         "Config": {"Labels": {docker_api.KIND: label}}})),
                    "/containers/c1/start": started}[route]
        with mock.patch.object(docker_api, "_docker", docker), mock.patch("socket.gethostname", return_value="self"):
            docker_api.start_setup(sock, R("0.9.1"), "upgrade-0.9.1-1", home, kept, action)
        return seen, os.stat(sock).st_gid

    def test_it_starts_the_releases_service_image_as_setup_as_the_data_owner(self):
        seen, gid = self.start()
        self.assertEqual([(method, url.split("?")[0]) for method, url, _ in seen][2:],
                         [("POST", "/images/create"), ("POST", "/containers/create"), ("POST", "/containers/c1/start")])
        self.assertIn("fromImage=ghcr.io%2Fqoeop%2Ftrade-service&tag=sha256%3A" + "2" * 64, seen[2][1])
        self.assertTrue(seen[3][1].endswith("?name=trade-setup"))
        body = seen[3][2]
        self.assertEqual((body["Image"], body["User"], body["Entrypoint"]), (ENTRY["TRADE_SERVICE_IMAGE"], "501:20",
                                                                            ["python"]))
        self.assertEqual(body["Cmd"][:8], ["-m", "deploy.setup", "prepare", "--data", "/Users/u/trade", "--task",
                                           "upgrade-0.9.1-1", "--release"])
        self.assertEqual(json.loads(body["Cmd"][8]), {**ENTRY, "version": "0.9.1"}, "an argument: the root is read-only")
        self.assertEqual(body["HostConfig"], {
            "GroupAdd": [str(gid)], "CapDrop": ["ALL"], "SecurityOpt": ["no-new-privileges"],
            "ReadonlyRootfs": True, "Tmpfs": {"/tmp": ""}, "Binds": ["/var/run/docker.sock.raw:/var/run/docker.sock"],
            "Mounts": [{"Type": "bind", "Source": "/Users/u/trade", "Target": "/Users/u/trade"}]})
        self.assertEqual(body["Labels"], {docker_api.KIND: "upgrade"})

    def test_prepare_s_start_takes_the_home_it_is_given_and_stays_to_be_read(self):
        seen, _ = self.start(home=(Path("/Users/o/data"), "502:20"), kept=True, action="check")
        self.assertNotIn(("GET", f"/containers/{docker_api.SERVICES_CONTAINER}/json"),
                         [(method, url) for method, url, _ in seen], "no services to read it from")
        body = next(body for method, url, body in seen if url.startswith("/containers/create"))
        self.assertEqual((body["User"], body["Cmd"][2], body["Cmd"][4], body["Labels"]),
                         ("502:20", "check", "/Users/o/data", {docker_api.KIND: "check"}))
        self.assertEqual(body["HostConfig"]["Mounts"][0]["Source"], "/Users/o/data")

    def test_a_taken_name_is_another_sessions_upgrade_and_a_refused_step_is_an_error(self):
        taken = (409, '{"message": "Conflict. The container name is already in use"}')
        seen, _ = self.start(created=taken)
        self.assertEqual(seen[-1][:2], ("GET", f"/containers/{docker_api.SETUP}/json"), "its upgrade runs or ran: left")
        # One that never started (a session that ended between create and start), or a `prepare` that ended unread,
        # would hold the name for good.
        for held in ("created", "exited"):
            seen, _ = self.start(created=taken, held=held)
            self.assertEqual([(method, url.split("?")[0]) for method, url, _ in seen][-4:],
                             [("GET", f"/containers/{docker_api.SETUP}/json"), ("DELETE", "/containers/old"),
                              ("POST", "/containers/create"), ("POST", "/containers/c1/start")], held)
        # An entry tool's ended setup is its outcome, unread: it stays for that tool, against the services' own
        # upgrade only for KEPT_SECONDS, since nothing else makes the tool read it (#5842).
        ended = 1797820000.0  # 2026-12-21T02:26:40Z
        for label in ("prepare", "check"):
            for kept, after, taken_over in ((True, 10**6, False), (False, 60, False),
                                            (False, 601, True)):
                with self.subTest(label=label, kept=kept, after=after), \
                        mock.patch.object(docker_api.time, "time", return_value=ended + after):
                    seen, _ = self.start(created=taken, held="exited", label=label, kept=kept,
                                         finished="2026-12-21T02:26:40.000000001Z")
                    calls = [(method, url.split("?")[0]) for method, url, _ in seen]
                    self.assertEqual(calls[-1] == ("POST", "/containers/c1/start"), taken_over)
        with self.assertRaises(RuntimeError):
            self.start(started=(500, "{}"))
        self.assertEqual(self.seen[-1][:2], ("DELETE", "/containers/c1?force=1"), "nothing left holding the name")
        for name, change in (("pull", {"pulled": '{"error": "manifest unknown"}'}),
                             ("create", {"created": (500, "{}")}),
                             ("not the setup's services", {"env": "/Users/u/checkout/deploy/.env.local"})):
            with self.subTest(name), self.assertRaises(RuntimeError):
                self.start(**change)


class DockerReadTests(unittest.TestCase):
    def read(self, routes: dict):
        def docker(path, method, url, body=None, seconds=docker_api.JOIN_SECONDS, raw=False):
            self.seen.append(url)
            return routes.get(url.split("?")[0], (404, b"" if raw else ""))
        self.seen: list = []
        with mock.patch.object(docker_api, "_docker", docker):
            return docker_api.confirmation("/s"), docker_api.ide_port("/s")

    def test_the_confirmation_is_read_through_the_ledgers_container_and_the_port_from_the_ides(self):
        value = {"version": "0.10.0", "line": "v0.10", "from_line": "v0.9"}
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            text = json.dumps(value).encode()
            info = tarfile.TarInfo("cutover-confirmed.json")
            info.size = len(text)
            tar.addfile(info, io.BytesIO(text))
        services = {"Config": {"User": "501:20", "Labels": {
            "com.docker.compose.project.environment_file": "/Users/u/trade/deploy/.env"}}}
        ide = {"HostConfig": {"PortBindings": {"8765/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8800"}]}}}
        found = self.read({f"/containers/{docker_api.SERVICES_CONTAINER}/json": (200, json.dumps(services)),
                           f"/containers/{docker_api.LEDGER_CONTAINER}/archive": (200, archive.getvalue()),
                           f"/containers/{docker_api.IDE_CONTAINER}/json": (200, json.dumps(ide))})
        self.assertEqual(found, (value, "8800"))
        self.assertIn(urllib.parse.quote("/Users/u/trade/dolt/cutover-confirmed.json", safe=""), self.seen[1])

    def test_none_confirmed_and_the_default_port_where_nothing_can_be_read(self):
        self.assertEqual(self.read({}), (None, docker_api.IDE_PORT))


class MainTests(unittest.TestCase):
    def test_every_docker_read_takes_the_connection_it_is_given(self):
        built: list = []
        with mock.patch.object(entry, "build", side_effect=lambda value: built.append(value)), \
                mock.patch.object(entry.anyio, "run"):
            entry.main(["--version", "0.9.0", "--docker-socket", "/given.sock"])
        given = built[0]
        for name, call in (("join_network", given.join), ("setup_running", given.setup),
                           ("finished_setup", lambda: given.finished("check")), ("confirmation", given.confirmed),
                           ("upgrade_outcome", given.outcome),
                           ("ide_port", given.port), ("start_setup", lambda: given.start(R("0.9.1"), "t"))):
            target = entry if name == "join_network" else docker_api
            with self.subTest(name), mock.patch.object(target, name) as read:
                call()
                self.assertEqual(read.call_args.args[0], "/given.sock")


class FinishedSetupTests(unittest.TestCase):
    def finished(self, held: dict | None, log: bytes = b"", action: str = "prepare"):
        def docker(path, method, url, body=None, seconds=docker_api.JOIN_SECONDS, raw=False):
            self.seen.append((method, url.split("?")[0]))
            if url.startswith(f"/containers/{docker_api.SETUP}/json"):
                return (200, json.dumps(held)) if held else (404, "")
            return (200, log) if "/logs" in url else (204, "")
        self.seen: list = []
        with mock.patch.object(docker_api, "_docker", docker):
            return docker_api.finished_setup("/s", action)

    @staticmethod
    def frame(stream: int, text: str) -> bytes:
        payload = text.encode()
        return bytes([stream, 0, 0, 0]) + len(payload).to_bytes(4, "big") + payload

    def test_prepare_s_container_says_it_runs_then_how_it_ended_once_and_is_removed(self):
        labels = {"Labels": {docker_api.KIND: "prepare"}}
        self.assertEqual(self.finished({"Id": "p1", "Config": labels, "State": {"Running": True}}),
                         {"state": "running", "action": "prepare"})
        ended = {"task": "prepare-0.9.1-1", "state": "refused", "code": "ADOPT_OTHER_REVISION", "message": "m"}
        ended["steps"] = [{"step": "ledger", "state": "running"}]
        log = self.frame(1, '{"step": "engine"}\n') + self.frame(2, "Cutover: a line\n") + \
            self.frame(1, json.dumps(ended) + "\n")
        found = self.finished({"Id": "p1", "Config": labels, "State": {"Running": False, "ExitCode": 2}}, log)
        self.assertEqual(found, ended)
        self.assertEqual(self.seen[-1], ("DELETE", "/containers/p1"))
        killed = self.frame(1, '{"step": "ledger", "state": "exited", "health": null}\n')  # a step, not how it ended
        for log in (b"", killed):
            found = self.finished({"Id": "p1", "Config": labels, "State": {"Running": False, "ExitCode": 137}}, log)
            self.assertEqual((found["state"], found["code"]), ("failed", "SETUP_FAILED"))

    def test_each_tool_reads_only_its_own_outcome(self):
        check = {"Id": "c1", "Config": {"Labels": {docker_api.KIND: "check"}}, "State": {"Running": False}}
        self.assertEqual(self.finished(check), {"state": "ended", "action": "check"})
        self.assertNotIn("DELETE", [method for method, _ in self.seen], "left for check_environment to read")
        ended = {"task": "check-0.9.1-1", "action": "check", "state": "done", "message": "adopt", "steps": []}
        self.assertEqual(self.finished(check, self.frame(1, json.dumps(ended) + "\n"), "check"), ended)
        self.assertEqual(self.seen[-1], ("DELETE", "/containers/c1"))

    def test_none_but_prepare_s_is_read(self):
        self.assertIsNone(self.finished(None))
        upgrade = {"Id": "u1", "Config": {"Labels": {docker_api.KIND: "upgrade"}}, "State": {"Running": True}}
        self.assertIsNone(self.finished(upgrade))
        self.assertNotIn("DELETE", [method for method, _ in self.seen])


class UpgradeOutcomeTests(unittest.TestCase):
    def outcome(self, held: dict | None, log: bytes = b""):
        def docker(path, method, url, body=None, seconds=docker_api.JOIN_SECONDS, raw=False):
            self.seen.append((method, url.split("?")[0]))
            if url.startswith(f"/containers/{docker_api.SETUP}/json"):
                return (200, json.dumps(held)) if held else (404, "")
            return 200, log
        self.seen: list = []
        with mock.patch.object(docker_api, "_docker", docker):
            return docker_api.upgrade_outcome("/s")

    def test_an_ended_upgrade_says_how_it_ended_to_every_session_and_stays(self):
        ended = {"task": "upgrade-0.9.1-1", "version": "0.9.1", "state": "refused", "code": "LEDGER_UNCHECKED",
                 "message": "m", "steps": []}
        upgrade = {"Id": "u1", "Config": {"Labels": {docker_api.KIND: "upgrade"}}, "State": {"Status": "exited"}}
        log = FinishedSetupTests.frame(1, json.dumps(ended) + "\n")
        self.assertEqual(self.outcome(upgrade, log), ended)
        self.assertEqual(self.outcome(upgrade, log), ended, "read again: it stays")
        self.assertNotIn("DELETE", [method for method, _ in self.seen])
        self.assertEqual(self.outcome({**upgrade, "State": {"Status": "running", "Running": True}}, log),
                         {"state": "running"})
        for held in (None, {**upgrade, "Config": {"Labels": {docker_api.KIND: "prepare"}}}):
            self.assertIsNone(self.outcome(held, log))


class ReleaseTests(unittest.TestCase):
    def test_the_release_list_is_read_whole_in_its_format(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        listed = [{**ENTRY, "withdrawn": False}, {**ENTRY, "version": "0.9.1", "withdrawn": True}]
        response.read.return_value = json.dumps({"releases": listed}).encode()
        with mock.patch("urllib.request.urlopen", return_value=response) as opened:
            self.assertEqual(listing.releases(), [R("0.9.0"), R("0.9.1", withdrawn=True)])
        self.assertEqual(opened.call_args.args[0].full_url, listing.RELEASES)
        for case in ({"releases": []}, {"releases": listed, "schema": 1}, [listed],
                     {"releases": [{**ENTRY, "withdrawn": "no"}]}, {"releases": [ENTRY]},
                     {"releases": [{**ENTRY, "line": "v0.8", "withdrawn": False}]}):
            with self.subTest(case=case):
                response.read.return_value = json.dumps(case).encode()
                with mock.patch("urllib.request.urlopen", return_value=response), self.assertRaises(ValueError):
                    listing.releases()

    def test_a_withdrawn_release_is_never_the_newest(self):
        found = [R("0.9.0"), R("0.9.1"), R("0.9.2", withdrawn=True), R("0.10.0", withdrawn=True)]
        self.assertEqual([release.text for release in entry.newest(found, "0.9.0")], ["0.9.1", "0.9.1"])
        with self.assertRaises(entry.Unlisted):
            entry.newest([R("0.9.0", withdrawn=True)], "0.9.0")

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
        token = listing.DEADLINE.set(time.monotonic() + 0.5)
        started = time.monotonic()
        try:
            with self.assertRaises((OSError, entry.Refused)):
                call()
        finally:
            listing.DEADLINE.reset(token)
        return time.monotonic() - started

    def test_the_release_read_waits_no_longer_than_the_call_has_left(self):
        host, port = self.silent(socket.AF_INET, ("127.0.0.1", 0))
        self.assertLess(self.bounded(lambda: listing.releases(f"http://{host}:{port}/releases")), 2)

    def test_the_docker_join_waits_no_longer_than_the_call_has_left(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "docker.sock")
            self.silent(socket.AF_UNIX, path)
            self.assertLess(self.bounded(lambda: entry.join_network(path, container="c")), 2)

    def test_no_time_left_is_a_timeout_and_without_a_call_the_caps_hold(self):
        self.assertEqual(listing._left(15), 15)
        token = listing.DEADLINE.set(time.monotonic() - 1)
        try:
            with self.assertRaises(TimeoutError):
                listing._left(15)
        finally:
            listing.DEADLINE.reset(token)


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
