"""The entry server: lists the research tools the services serve, live, and tells the client when they change;
forwards a call to services of any release version, refuses retryably while they upgrade, reads the release list
before registration, replay and the history test, and joins the services' network."""

from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import os
from datetime import datetime
from pathlib import Path
import re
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

from deploy.setup import Progress
from entry import docker_api, releases as listing, server as entry
from tests.helpers import http_service, tempdir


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


def held(kind: str = "upgrade", state: str = "running", **said) -> docker_api.Setup:
    """The setup container as Docker holds it, running or ended with what it `said`."""
    return docker_api.Setup("p1", kind, {"state": state, **said})


OWN = [tool.name for tool in entry.OWN]  # the entry's own tools, listed first


def setUpModule():  # no test reaches a real Docker: what a test does not stand in for finds no socket
    patcher = mock.patch.object(docker_api, "SOCKET", "/nonexistent/docker.sock")
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


class EntryTests(unittest.TestCase):
    def entry(self, services_version="0.9.0", *, own="0.9.0", released=lambda: [R("0.9.0")], join=lambda: None,
              setup=lambda: None):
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
        for setup, code, error in ((lambda: held("prepare"), "UPGRADING", False), (lambda: None, "SERVICES_NOT_READY", True),
                                   (lambda: held("prepare", "done"), "SERVICES_NOT_READY", True)):
            with self.subTest(code):
                built = self.entry(join=down, setup=setup)
                listed = self.run_client(built, lambda client: client.list_tools())
                self.assertEqual([tool.name for tool in listed.tools], OWN)
                self.assertEqual(self.call(built, "research_status"), (error, mock.ANY))
                self.assertEqual(self.call(built, "research_status")[1]["code"], code)
                status = self.call(built, "status")[1]
                self.assertEqual((status["services_refusal"]["code"], "ide" in status), (code, False))
                if error:  # the way out (#6010): the entry's own tools, on the user's yes
                    self.assertRegex(status["services_refusal"]["next_actions"][0], "`check_environment`.*`prepare`")

    def test_its_instructions_name_the_tools_it_lists_while_the_services_are_down(self):
        self.assertTrue(all(f"`{name}`" in entry.INSTRUCTIONS for name in OWN))
        self.assertIn(entry.RULES, entry.INSTRUCTIONS)  # a bare MCP client gets the rules only here (#5827)
        self.assertLessEqual(len(entry.INSTRUCTIONS), 4096)  # what Claude Code keeps (#5832)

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
                            join=lambda: None if current["server"] else down(), setup=lambda: None)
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
                            setup=lambda: None)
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
                         ("0.9.0", "waiting", "RELEASE_LIST_UNREADABLE"))
        self.assertNotIn("services_refusal", status)

    def test_status_says_when_the_list_names_nothing_of_this_line(self):
        status = self.call(self.entry(released=lambda: [R("0.8.9")]), "status")[1]
        self.assertEqual(status["release_refusal"]["code"], "RELEASE_NOT_LISTED")

    def test_a_sessions_first_status_judges_the_services_version_not_a_withdrawn_plugins(self):
        """#6017: a plugin of the withdrawn 0.9.1 with the services moved to, or still on, 0.9.0; and with none."""
        listed = lambda: [R("0.9.0"), R("0.9.1", withdrawn=True)]
        status = self.call(self.entry("0.9.0", own="0.9.1", released=listed), "status")[1]
        self.assertEqual((status["research"], status["newest_in_line"], status.get("release_refusal")),
                         ("ready", "0.9.0", None))
        status = self.call(self.entry(own="0.9.1", released=listed, join=down), "status")[1]
        self.assertEqual((status["newest_release"], status.get("release_refusal")), ("0.9.0", None))
        status = self.call(self.entry("0.9.1", own="0.9.0", released=listed), "status")[1]
        self.assertEqual(status["release_refusal"]["code"], "RELEASE_WITHDRAWN", "the services run it")

    def test_services_of_a_later_line_that_stop_answering_are_still_judged_by_their_line(self):
        """Else a 0.9.0 plugin's `status` asks the user to confirm a move to the line the services already run."""
        joins = [lambda: None, down]
        built = self.entry("0.10.0", own="0.9.0", released=lambda: [R("0.9.0"), R("0.10.0")],
                           join=lambda: joins[0]())
        self.assertEqual(self.call(built, "status")[1]["services"], "0.10.0")
        joins.pop(0)
        status = self.call(built, "status")[1]
        self.assertEqual((status["services"], status["newest_in_line"], status.get("upgrade_refusal")),
                         (None, "0.10.0", None))

    def test_a_release_list_not_read_in_time_says_so(self):
        with mock.patch.object(entry, "CALL_SECONDS", 0.5):
            status = self.call(self.entry(released=lambda: time.sleep(1) or [R("0.9.0")]), "status")[1]
        self.assertTrue(status["release_refusal"]["message"].endswith("TimeoutError"), status["release_refusal"])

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
                          "newest_release": "0.10.0", "research": "ready", "ide": mock.ANY,
                          "upgrade_refusal": mock.ANY})
        built = self.entry("0.10.1", released=lambda: [R("0.10.2"), R("0.9.0")])
        self.call(built, "status")  # the first reads the services' version
        newer = self.call(built, "status")[1]
        self.assertEqual((newer["services"], newer["newest_in_line"], newer["research"]), ("0.10.1", "0.10.2", "waiting"))
        self.assertEqual(newer["upgrade_refusal"], self.call(built, "registration_add")[1], "one answer for both")

    def test_status_names_a_plugin_older_than_the_newest_release_and_holds_nothing_up(self):
        def unreadable():
            raise OSError("no network")
        newest = [R("0.9.1"), R("0.9.8"), R("0.9.9", withdrawn=True), R("0.10.0")]
        for own, released, told in (("0.9.1", lambda: newest, True), ("0.9.8", lambda: newest, False),
                                    ("0.10.0", lambda: newest, False), ("0.9.1", unreadable, False)):
            with self.subTest(own=own, told=told):
                status = self.call(self.entry("0.9.8", own=own, released=released), "status")[1]
                self.assertEqual("plugin_notice" in status, told, status)
                self.assertNotIn("plugin_refusal", status)
                self.assertEqual(status["research"], "waiting" if released is unreadable else "ready")
        for case in ({"join": down}, {"services_version": "dev"}):  # whether they accept this plugin is unknown
            with self.subTest(case):
                self.assertNotIn("plugin_notice", self.call(
                    self.entry(own="0.9.1", released=lambda: newest, **case), "status")[1])
        lost = self.entry("0.9.8", own="0.9.1", released=lambda: time.sleep(0.5) or setattr(lost, "known", None) or newest)
        status = self.call(lost, "status")[1]  # a later read lost them, and with them the oldest plugin they accept
        self.assertEqual((status["research"], "plugin_notice" in status), ("ready", False))
        built = self.entry("0.9.8", own="0.9.1", released=lambda: newest)
        notice = self.call(built, "status")[1]["plugin_notice"]
        self.assertRegex(notice["message"], r"0\.9\.1.*0\.9\.8")
        self.assertIn(entry.PLUGIN_STEPS, notice["next_actions"][0])
        self.assertFalse(self.call(built, "registration_add")[0])
        self.assertEqual(self.calls, [("registration_add", {})])

    def test_the_services_move_to_their_lines_newest_release_once_no_task_runs(self):
        tasks: list = [{"task_id": "t-1", "state": "running"}]
        started: list = []
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", [], tasks=tasks), join=lambda: None,
                            listed=lambda: [R("0.9.0"), R("0.9.2", withdrawn=True), R("0.9.1"), R("0.10.0")],
                            setup=lambda: None, start=lambda release, task, *args: started.append((release, task)))
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, [], "nothing read the release list yet: the watch reads none itself")
        status = self.call(built, "status")[1]
        self.assertEqual((status["newest_in_line"], status["upgrade_refusal"]["code"]), ("0.9.1", "UPGRADE_REQUIRED"))
        self.assertIn("?confirm=cutover&version=0.10.0", status["upgrade_refusal"]["next_actions"][-1])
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

    def test_a_due_move_holds_the_running_tasks(self):
        """#5898: a line history of days kept the services busy, so their upgrade never started. If this fails, the
        entry waits for a task that starts segment after segment."""
        tasks: list = [{"task_id": "t-1", "state": "running"}]
        calls: list = []
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", calls, tasks=tasks),
                            join=lambda: None, listed=lambda: [R("0.9.0"), R("0.9.1")], setup=lambda: None,
                            start=lambda *args: None)
        self.call(built, "status")
        anyio.run(entry.watch_once, built)
        self.assertIn((entry.HOLD, {}), calls, "a move waiting for a task holds the services")
        self.assertEqual(self.call(built, entry.HOLD)[1]["code"], "USAGE_ERROR", "the services list it to no client")
        tasks[0]["state"] = "finished"
        calls.clear()
        anyio.run(entry.watch_once, built)
        self.assertNotIn((entry.HOLD, {}), calls, "idle services move, unheld")

    def test_a_refused_move_is_said_by_status_and_the_release_check_and_tried_at_the_next_read(self):
        """#5828: the setup container refused the services' move to their line's newest release (a schema change
        within a line, or BUSY while a replay runs). If this fails, `status` says ready while registration and
        replays wait for a move that never comes, or a refusal that passed is never tried again."""
        started: list = []
        listed = [[R("0.9.0"), R("0.9.1")]]
        ended = [{"version": "0.9.1", "state": "refused", "code": "LEDGER_UNCHECKED",
                  "message": "another schema generation"}]
        now = [0.0]
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None,
                            listed=lambda: listed[0], setup=lambda: held(**ended[0]),
                            start=lambda release, task, *args: started.append(release.text), clock=lambda: now[0])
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
        built.setup = lambda: held("prepare", **ended[0])
        self.assertEqual(self.call(built, "registration_add")[1]["code"], "UPGRADE_REQUIRED", "a tool's: not the services' own")
        built.setup = lambda: held(**ended[0])
        ended[0] = {**ended[0], "state": "done"}
        waiting = self.call(built, "registration_add")[1]
        self.assertEqual(waiting["code"], "UPGRADE_REQUIRED")
        for answer in (waiting, status["upgrade_refusal"]):  # an open Paper run with no end holds a move for good
            self.assertRegex(answer["next_actions"][0], "Paper runs .*(only the user can|ask the user to) stop them")
        ended[0] = {**ended[0], "state": "refused"}
        listed[0] = [R("0.9.0"), R("0.9.1"), R("0.9.2")]  # a later release of the line: not the one refused
        now[0] += entry.RELEASE_SECONDS + 1
        status = self.call(built, "status")[1]
        self.assertEqual((status["research"], status["upgrade_refusal"]["code"]), ("waiting", "UPGRADE_REQUIRED"))
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, ["0.9.1", "0.9.2"])
        # The refusal says who tries again (#6010): a `status` ten minutes on, never the watch by itself.
        ended[0] = {**ended[0], "version": "0.9.2"}
        now[0] += entry.RELEASE_SECONDS + 1
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, ["0.9.1", "0.9.2"])
        self.assertIn("A `status` ten minutes or more", self.call(built, "status")[1]["upgrade_refusal"]["next_actions"][0])
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, ["0.9.1", "0.9.2", "0.9.2"])

    def test_a_start_that_failed_is_said_and_a_hung_outcome_read_delays_no_status(self):
        def unpulled(*args):
            raise RuntimeError("the pull failed: manifest unknown")
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None,
                            listed=lambda: [R("0.9.0"), R("0.9.1")], setup=lambda: None, start=unpulled)
        self.call(built, "status")
        anyio.run(entry.watch_once, built)
        refused = self.call(built, "status")[1]["upgrade_refusal"]
        self.assertEqual(refused["code"], "UPGRADE_REFUSED")
        self.assertIn("manifest unknown", refused["message"])
        hung = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None,
                           listed=lambda: [R("0.9.0"), R("0.9.1")], setup=lambda: time.sleep(5))
        with mock.patch.object(entry, "CALL_SECONDS", 0.5):
            began = time.monotonic()
            status = self.call(hung, "status")[1]
        self.assertLess(time.monotonic() - began, 2)
        self.assertEqual((status["services"], status["newest_in_line"]), ("0.9.0", "0.9.1"))
        # Another session's start of the move runs: this session's failed start no longer speaks.
        built.setup = held
        self.assertEqual(self.call(built, "status")[1]["upgrade_refusal"]["code"], "UPGRADE_REQUIRED")
        # A later line is out too: its page stays given beside the refusal.
        built.setup, built.start, built._release = lambda: None, lambda *args: None, None
        self.call(built, "status")  # reads the list again
        anyio.run(entry.watch_once, built)
        self.assertEqual(self.call(built, "status")[1]["upgrade_refusal"]["code"], "UPGRADE_REQUIRED", "one started since")
        built.start = unpulled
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
                            setup=lambda: None, start=lambda release, task, *args: started.append(release.text),
                            confirmed=lambda: reads.append(1) or confirmed[0], port=lambda: "8800",
                            clock=lambda: now[0])
        status = self.call(built, "status")[1]
        refused = status["upgrade_refusal"]
        self.assertEqual((status["ide"], refused["code"]), ("http://127.0.0.1:8800/", "CONFIRM_IN_IDE"))
        self.assertIn("http://127.0.0.1:8800/?confirm=cutover&version=0.10.1", refused["next_actions"][0])
        self.assertIn("`open_lines`", refused["next_actions"][0])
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
        self.assertEqual(len(reads), 6, "by the status, then at most once a minute")
        self.assertEqual(started, ["0.10.1"])
        given = self.call(built, "status")[1]
        self.assertEqual((given["research"], given["upgrade_refusal"]["code"]), ("ready", "UPGRADE_REQUIRED"))
        self.assertNotIn("confirm=cutover", json.dumps(given["upgrade_refusal"]), "the user is not asked again")

    def test_a_line_whose_releases_are_all_withdrawn_still_leads_to_the_later_one(self):
        """#7065: `status` links the page, and the confirmed move starts by itself and by `prepare`."""
        confirmed: list = [None]
        started: list = []
        for name, own in (("withdrawn", [R("0.9.1", withdrawn=True)]), ("gone from the list", [])):
            with self.subTest(name):
                confirmed[0] = None
                started.clear()
                built = entry.Entry("0.9.1", service=lambda: services("0.9.1", []), join=lambda: None,
                                    listed=lambda own=own: [*own, R("0.10.0")], setup=lambda: None,
                                    start=lambda release, *args: started.append(release.text),
                                    confirmed=lambda: confirmed[0], port=lambda: "8800")
                status = self.call(built, "status")[1]
                self.assertEqual((status["research"], status["newest_in_line"], status["newest_release"],
                                  status["release_refusal"]["code"], status["upgrade_refusal"]["code"]),
                                 ("waiting", None, "0.10.0", "RELEASE_WITHDRAWN" if own else "RELEASE_NOT_LISTED",
                                  "CONFIRM_IN_IDE"))
                self.assertIn("?confirm=cutover&version=0.10.0", status["upgrade_refusal"]["next_actions"][0])
                self.assertEqual(self.call(built, "prepare")[1]["code"], "RELEASE_NOT_LISTED", "not confirmed")
                anyio.run(entry.watch_once, built)
                self.assertEqual(started, [])
                confirmed[0] = {"version": "0.10.0", "line": "v0.10", "from_line": "v0.9"}
                self.assertEqual(self.call(built, "status")[1]["upgrade_refusal"]["code"], "UPGRADE_REQUIRED")
                built._asked = None
                anyio.run(entry.watch_once, built)
                self.assertEqual(started, ["0.10.0"])
                self.assertEqual(self.call(built, "prepare")[1]["version"], "0.10.0")
                built._starting[0].join(5)

    def test_a_hung_ide_port_read_delays_no_status_answer(self):
        built = entry.Entry("0.9.1", service=lambda: services("0.9.1", []), join=lambda: None,
                            listed=lambda: [R("0.9.1"), R("0.10.0")], setup=lambda: None,
                            port=lambda: time.sleep(5) or "8800")
        with mock.patch.object(entry, "CALL_SECONDS", 0.5):
            began = time.monotonic()
            status = self.call(built, "status")[1]
        self.assertLess(time.monotonic() - began, 2)
        self.assertEqual(status["services"], "0.9.1")
        self.assertIn(f"http://127.0.0.1:{docker_api.IDE_PORT}/?confirm=cutover", status["upgrade_refusal"]["next_actions"][0])

    def test_prepare_starts_the_newest_release_in_the_background_and_says_how_it_ended(self):
        started: list = []
        found: list = [None]
        removed: list = []
        built = entry.Entry("0.9.0", service=lambda: down(), join=down, setup=lambda: found[0],
                            listed=lambda: [R("0.9.1"), R("0.10.0"), R("0.11.0", withdrawn=True)],
                            start=lambda *args: started.append(args), remove=removed.append,
                            earlier=lambda: None)
        refused = self.call(built, "prepare")
        self.assertEqual((refused[0], refused[1]["code"]), (True, "USAGE_ERROR"), "no services to read the data from")
        for wrong in ({"data": "relative/path", "uid": 1, "gid": 1}, {"data": "/Users/o/data"},
                      {"data": "/Users/o/../etc", "uid": 1, "gid": 1}, {"data": "/Users/o/data", "uid": True, "gid": 20},
                      {"data": "/Users/o/data", "uid": -1, "gid": 20}):
            self.assertEqual(self.call(built, "prepare", wrong)[1]["code"], "USAGE_ERROR", wrong)
        answer = self.call(built, "prepare", {"data": "/Users/o/data", "uid": 502, "gid": 20})[1]
        self.assertEqual((answer["state"], answer["version"]), ("starting", "0.10.0"), "the newest, never withdrawn")
        self.assertIn("Call `prepare` again", answer["next_actions"][0])
        built._starting[0].join(5)
        (release, task, home, action), = started
        self.assertEqual((release.text, task, home, action),
                         ("0.10.0", answer["task"], (Path("/Users/o/data"), "502:20"), "prepare"))
        for kind in ("prepare", "upgrade"):  # its own, or the services' own upgrade
            found[0] = held(kind)
            self.assertEqual(self.call(built, "prepare")[1]["state"], "running")
        found[0] = held("prepare", "refused", code="NOT_MANAGED_HERE", message="m")
        self.assertEqual((self.call(built, "prepare"), removed), ((True, found[0].state), ["p1"]), "read once")
        self.assertEqual(len(started), 1, "a call that finds a setup container starts none")
        # check_environment: the same, as setup's check; its outcome a plan, not an error.
        found[0] = None
        answer = self.call(built, "check_environment", {"data": "/Users/o/data", "uid": 502, "gid": 20})[1]
        built._starting[0].join(5)
        self.assertEqual((answer["action"], answer["task"].split("-")[0], started[-1][3]), ("check", "check", "check"))
        found[0] = held("check", "done", message="update")
        self.assertEqual(self.call(built, "check_environment"), (False, found[0].state))
        # Each tool's outcome is its own: `prepare` never answers check's plan as having moved anything.
        for state in ("running", "done"):
            found[0] = held("check", state)
            refused = self.call(built, "prepare")
            self.assertEqual((refused[0], refused[1]["code"]), (True, "SETUP_BUSY"), state)
            self.assertIn("`check_environment`", refused[1]["next_actions"][0])
        self.assertEqual(len(removed), 2, "check's outcome is left to it")
        found[0] = held("upgrade", "refused", code="BUSY")  # the services' own, ended: a new start takes its name
        self.assertEqual(self.call(built, "prepare", {"data": "/Users/o/data", "uid": 502, "gid": 20})[1]["state"], "starting")

    def test_an_old_check_is_checked_anew_and_an_old_prepare_is_still_told(self):
        """#6829: another session's unread check of days ago was told as what `prepare` would do now; #6937: it kept
        `prepare` off for good."""
        for tool, kind, age, told in (("check_environment", "check", docker_api.KEPT_SECONDS - 1, True),
                                      ("check_environment", "check", docker_api.KEPT_SECONDS + 1, False),
                                      ("prepare", "check", docker_api.KEPT_SECONDS + 1, False),
                                      ("prepare", "prepare", 10**6, True)):
            with self.subTest(tool=tool, kind=kind, age=age):
                started: list = []
                removed: list = []
                old = dataclasses.replace(held(kind, "done", version="0.9.0", message="same"), age=age)
                built = entry.Entry("0.9.0", service=lambda: down(), join=down, setup=lambda old=old: old,
                                    listed=lambda: [R("0.9.1")], start=lambda *args, seen=started: seen.append(args),
                                    remove=removed.append)
                answer = self.call(built, tool, {"data": "/Users/o/data", "uid": 502, "gid": 20})[1]
                if built._starting:
                    built._starting[0].join(5)
                self.assertEqual((answer["state"], answer["version"], len(started), removed),
                                 ("done", "0.9.0", 0, ["p1"]) if told else ("starting", "0.9.1", 1, []),
                                 "an old one is the new start's to replace")

    def test_a_tool_starting_its_setup_holds_the_other_tool_off(self):
        go = threading.Event()
        built = entry.Entry("0.9.0", service=lambda: down(), join=down, setup=lambda: None,
                            listed=lambda: [R("0.9.1")], start=lambda *args: go.wait(5))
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
        built = entry.Entry("0.9.0", service=lambda: down(), join=down, setup=lambda: None,
                            listed=lambda: [R("0.9.1")], start=start)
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
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None, setup=lambda: None,
                            listed=lambda: [R("0.9.0"), R("0.9.1"), R("0.10.0")], start=start)
        self.call(built, "status")
        self.assertEqual(self.call(built, "prepare")[1]["version"], "0.9.1")
        built._starting[0].join(5)
        self.assertEqual(started[0][2:], (None, "prepare"))
        failed = self.call(built, "prepare")
        self.assertEqual((failed[0], failed[1]["code"]), (True, "SETUP_FAILED"))
        self.assertIn("500", failed[1]["message"])
        self.assertIn("`data` still exists", failed[1]["next_actions"][0], "Docker refuses a mount that is gone")

    def test_prepare_says_a_list_it_read_names_nothing_to_run_never_to_check_the_network(self):
        home = {"data": "/Users/o/data", "uid": 502, "gid": 20}
        for name, join, listed, code in (("an unlisted line", lambda: None, [R("0.9.0")], "RELEASE_NOT_LISTED"),
                                         ("all withdrawn", down, [R("0.9.0", withdrawn=True)], "RELEASE_NOT_LISTED"),
                                         ("unread", down, None, "RELEASE_LIST_UNREADABLE")):
            with self.subTest(name):
                built = entry.Entry("0.9.0", service=lambda: services("0.10.0", []), join=join, setup=lambda: None,
                                    listed=lambda listed=listed: listed or (_ for _ in ()).throw(OSError("offline")))
                self.call(built, "status")
                answer = self.call(built, "prepare", home)[1]
                self.assertEqual((answer["code"], "network" in answer["next_actions"][0]),
                                 (code, code == "RELEASE_LIST_UNREADABLE"))

    def test_prepare_answers_a_refusal_when_docker_cannot_be_asked_or_hangs(self):
        """The first answer of a user with a wrong Docker setting: never a protocol error (#6011)."""
        for name, setup, code in (("no Docker", lambda: (_ for _ in ()).throw(OSError("no socket")),
                                      "SERVICES_UNREACHABLE"), ("hung", lambda: time.sleep(2), "SERVICES_FAILED")):
            for tool in ("prepare", "check_environment"):
                with self.subTest(name, tool=tool), mock.patch.object(entry, "CALL_SECONDS", 0.5):
                    built = entry.Entry("0.9.0", join=down, setup=setup)
                    error, answer = self.call(built, tool)
                    self.assertEqual((error, answer["code"]), (True, code))
                    if name == "hung":
                        self.assertIn(f"Call `{tool}` again", answer["next_actions"][0])

    def test_services_that_cannot_say_whether_a_task_runs_are_not_moved(self):
        started: list = []
        built = self.entry(released=lambda: [R("0.9.0"), R("0.9.1")])
        built.start = lambda *args: started.append(args)
        target = services("0.9.0", [], tasks=[{"id": "a task with no state"}])
        built.service = lambda: target
        self.call(built, "status")
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, [])

    def test_prepare_moves_to_a_later_line_only_once_the_user_confirmed_that_release(self):
        for name, confirmed, version in (("unconfirmed", None, "0.9.1"),
                                         ("another release", {"version": "0.10.1", "line": "v0.10", "from_line": "v0.9"},
                                          "0.9.1"),
                                         ("confirmed", {"version": "0.10.0", "line": "v0.10", "from_line": "v0.9"},
                                          "0.10.0")):
            with self.subTest(name):
                built = entry.Entry("0.9.0", service=lambda: services("0.9.1", []), join=lambda: None,
                                    setup=lambda: None, listed=lambda: [R("0.9.1"), R("0.10.0")],
                                    start=lambda *args: None,
                                    confirmed=lambda confirmed=confirmed: confirmed)
                self.call(built, "status")
                self.assertEqual(self.call(built, "prepare")[1]["version"], version)

    def test_with_the_services_down_the_installed_line_starts_again_past_a_later_one(self):
        """#6353: setup refuses the later line and says which release things stand on; asking again takes that line."""
        started: list = []
        now: list = [None]
        at, elsewhere = ({"data": path, "uid": 1, "gid": 1} for path in ("/d", "/other"))
        built = self.entry(join=down, released=lambda: [R("0.9.0"), R("0.9.1"), R("0.10.0")], setup=lambda: now[0])
        built.start = lambda release, *args: started.append(release.text)
        built.remove = lambda container: now.__setitem__(0, None)
        built.confirmed = lambda: None

        def ask(tool, arguments, ends="done", **said):
            """Start `tool`'s setup, which `ends` so, and read its outcome."""
            self.call(built, tool, arguments)
            built._starting[0].join(5)
            now[0] = held(tool == "prepare" and "prepare" or "check", ends, **said)
            return self.call(built, tool, arguments)

        refused, answer = ask("check_environment", at, "refused", code="CONFIRM_IN_IDE", message="why", line="v0.9",
                              version="0.10.0")
        self.assertEqual((refused, answer["code"]), (True, "CONFIRM_IN_IDE"))
        self.assertRegex(answer["next_actions"][0], "line v0.9 .*`check_environment` again")
        ask("check_environment", at)
        ask("prepare", at)
        ask("prepare", elsewhere)
        self.assertEqual(started, ["0.10.0", "0.9.1", "0.9.1", "0.10.0"], "another directory's is not known")
        ask("prepare", at, "refused", code="NEWER_INSTALLED", message="moved elsewhere", line="v0.10", version="0.9.1")
        ask("prepare", at)
        self.assertEqual(started[-1], "0.10.0", "any refusal says it")
        ask("prepare", at, "refused", code="CONFIRM_IN_IDE", message="why", line="v0.9", version="0.10.0")
        built.record(entry.Listing("0.10.0", ()), built.begin())
        built.record(None, built.begin())
        ask("prepare", at)
        self.assertEqual(started[-1], "0.10.0", "services that answered since may have moved")
        ask("prepare", at, "refused", code="CONFIRM_IN_IDE", message="why", line="v0.8", version="0.10.0")
        self.assertEqual(self.call(built, "prepare", at)[1]["code"], "RELEASE_NOT_LISTED")

    def test_prepare_as_a_sessions_first_call_reads_the_running_services_first(self):
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None, setup=lambda: None,
                            listed=lambda: [R("0.9.0"), R("0.9.1")], start=lambda *args: None)
        heard: list = []
        async def changed():
            heard.append(1)
        built.changed = changed
        self.assertEqual(anyio.run(entry._prepare, built, {}, "prepare")[1], False)
        self.assertEqual((built.known.version, heard), ("0.9.0", [1]), "the client hears the services' tools came")

    def test_a_newer_release_of_the_line_goes_before_a_later_line(self):
        started: list = []
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None,
                            listed=lambda: [R("0.9.0"), R("0.9.1"), R("0.10.0")], setup=lambda: None,
                            start=lambda release, task, *args: started.append(release.text),
                            confirmed=lambda: {"version": "0.10.0", "line": "v0.10", "from_line": "v0.9"})
        self.call(built, "status")
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, ["0.9.1"])

    def test_a_refused_move_of_the_line_does_not_hold_the_later_line_the_user_confirmed(self):
        """`status` gives the later line's page beside such a refusal: once confirmed there, that move is made, and one
        that is refused in turn is said. If this fails, the user is sent to confirm a move that never comes."""
        started: list = []
        ended: list = [None]
        agreed: list = [None]
        now = [0.0]
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None,
                            listed=lambda: [R("0.9.0"), R("0.9.1"), R("0.10.0")], setup=lambda: ended[0],
                            start=lambda release, *args: started.append(release.text), confirmed=lambda: agreed[0],
                            clock=lambda: now[0])
        self.call(built, "status")
        anyio.run(entry.watch_once, built)
        ended[0] = held(state="refused", version="0.9.1", code="BUSY", message="Paper runs cannot keep running")
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, ["0.9.1"], "not confirmed")
        agreed[0] = {"version": "0.10.0", "line": "v0.10", "from_line": "v0.9"}
        now[0] += entry.CONFIRM_SECONDS
        anyio.run(entry.watch_once, built)
        ended[0] = held(state="refused", version="0.10.0", code="PAPER_NOT_SEALED", message="run 7")
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, ["0.9.1", "0.10.0"], "each once a read of the list")
        # Both refused: the second start replaced the container that said why the first was, so this session keeps it.
        later = ("; the user confirmed release 0.10.0, and the services' move to release 0.10.0 refused in the setup "
                 "container (PAPER_NOT_SEALED: run 7). While the confirmation stands")
        refused = self.call(built, "status")[1]["upgrade_refusal"]
        self.assertEqual(refused["code"], "UPGRADE_REFUSED")
        self.assertIn("release 0.9.1 refused in the setup container (BUSY: Paper runs cannot keep running)", refused["message"])
        self.assertIn(later, refused["message"])
        self.assertNotIn("confirm=cutover", str(refused["next_actions"]), "it is given: nobody asks again")
        self.assertEqual(self.call(built, "registration_add")[1]["code"], "UPGRADE_REFUSED")
        # Tried again: this session's older word gives way to how that ends.
        now[0] += entry.RELEASE_SECONDS + 1
        self.call(built, "status")
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, ["0.9.1", "0.10.0", "0.9.1"])
        ended[0] = held(state="refused", version="0.9.1", code="BUSY", message="a replay")
        refused = self.call(built, "status")[1]["upgrade_refusal"]["message"]
        self.assertIn("(BUSY: a replay)", refused)
        self.assertIn(later, refused)
        ended[0] = held()
        self.assertEqual(self.call(built, "status")[1]["upgrade_refusal"]["code"], "UPGRADE_REQUIRED", "one runs")
        # A try that does not start speaks for its release over what the container still says of the one before it.
        ended[0], start = held(state="refused", version="0.9.1", code="BUSY", message="a replay"), built.start
        built.start = lambda release, *args: start(release) if release.text == "0.10.0" else 1 / 0
        now[0] += entry.RELEASE_SECONDS + 1
        self.call(built, "status")
        for tried in ("0.9.1", "0.10.0"):
            anyio.run(entry.watch_once, built)
            self.assertIn("did not start: division by zero", self.call(built, "status")[1]["upgrade_refusal"]["message"], tried)
        self.assertEqual(started[-1], "0.10.0")
        ended[0] = held(state="refused", version="0.10.0", code="PAPER_NOT_SEALED", message="run 7")
        built.service, built.listed, built._release = lambda: services("0.9.1", []), lambda: [R("0.9.1"), R("0.10.0")], None
        refused = self.call(built, "status")[1]["upgrade_refusal"]
        self.assertEqual(refused["code"], "UPGRADE_REFUSED")
        self.assertIn(later.removeprefix("; "), refused["message"])
        agreed[0] = None
        self.assertEqual(self.call(built, "status")[1]["upgrade_refusal"]["code"], "CONFIRM_IN_IDE", "taken back")

    def test_nothing_moves_while_setup_runs_on_the_newest_or_an_unreadable_list(self):
        for name, listed, setup in (("setup runs", lambda: [R("0.9.1")], held()), ("newest", lambda: [R("0.9.0")], None),
                                    ("unreadable", lambda: (_ for _ in ()).throw(OSError("offline")), None)):
            with self.subTest(name):
                started: list = []
                built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None, listed=listed,
                                    setup=lambda setup=setup: setup, start=lambda *args: started.append(args))
                self.call(built, "status")
                anyio.run(entry.watch_once, built)
                self.assertEqual(started, [])

    def test_a_move_waits_for_an_unread_outcome_and_starts_once_it_is_read(self):
        """#6937: a start Docker's name kept off counted as tried, so the move waited for the next release list."""
        setup = [held("check", "done", version="0.9.1", message="update")]
        started: list = []
        built = entry.Entry("0.9.0", service=lambda: services("0.9.0", []), join=lambda: None,
                            listed=lambda: [R("0.9.0"), R("0.9.1")], setup=lambda: setup[0],
                            start=lambda *args: started.append(args))
        self.call(built, "status")
        anyio.run(entry.watch_once, built)
        self.assertEqual(started, [])
        setup[0] = None
        anyio.run(entry.watch_once, built)
        self.assertEqual(len(started), 1)

    def test_a_tool_the_services_no_longer_have_is_refused_as_gone_and_one_never_listed_as_unknown(self):
        calls: list = []
        current = {"server": services("0.9.0", calls)}
        built = entry.Entry("0.9.0", service=lambda: current["server"], listed=lambda: [R("0.9.0")],
                            join=lambda: None, setup=lambda: None)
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


OURS = {docker_api.PROJECT: docker_api.PROJECTS[0]}  # the labels of a container or network of the services


def docker(test: unittest.TestCase, routes: dict) -> tuple[str, list]:
    """A Docker API on a Unix socket answering `routes` ({path without its query: (status, body)}, else 404), so the
    entry's own requests and reads run; its path and what it was asked, [method, path, body]."""
    path, seen = tempdir(test.addCleanup, dir="/tmp") / "docker.sock", []

    def answer(method, path, body, headers):
        url = path.split("?")[0]
        seen.append((method, url, body.decode()))
        status, text = routes.get(url, (404, ""))
        return status, text if isinstance(text, bytes) else text.encode()
    http_service(test.addCleanup, answer, path)
    return str(path), seen


class JoinTests(unittest.TestCase):
    def docker(self, status: int, body: str):
        return docker(self, {"/networks/atelier-mcp/connect": (status, body)})

    def test_it_connects_this_container_to_the_services_network(self):
        path, seen = self.docker(200, "")
        entry.join_network(path, "atelier-mcp", "abc123")
        self.assertEqual(seen, [("POST", "/networks/atelier-mcp/connect", '{"Container": "abc123"}')])

    def test_already_connected_is_fine_and_a_missing_network_is_not_ready(self):
        path, _ = self.docker(403, '{"message":"endpoint with name x already exists in network atelier-mcp"}')
        entry.join_network(path, "atelier-mcp", "abc123")
        path, _ = self.docker(404, '{"message":"network atelier-mcp not found"}')
        with self.assertRaises(entry.Refused) as raised:
            entry.join_network(path, "atelier-mcp", "abc123")
        self.assertEqual(raised.exception.answer["code"], "SERVICES_NOT_READY")

    def test_a_container_docker_does_not_know_is_unreachable_not_unready(self):
        path, _ = self.docker(404, '{"message":"No such container: abc123"}')
        with self.assertRaises(entry.Refused) as raised:
            entry.join_network(path, "atelier-mcp", "abc123")
        self.assertEqual(raised.exception.answer["code"], "SERVICES_UNREACHABLE")

    def test_the_network_is_the_one_labelled_mcp_that_the_mcp_service_is_on_whatever_its_name(self):
        def answers(containers):
            def docker(path, method, url, body=None, seconds=0):
                calls.append((method, url.split("?")[0]))
                return 200, json.dumps({"/networks": [{"Name": "other-mcp", "Labels": {docker_api.PROJECT: "other"}},
                                                      {"Name": "atelier-mcp", "Labels": OURS}],
                                        "/containers/json": containers}.get(url.split("?")[0], ""))
            return docker
        calls: list = []
        joined = {"atelier-default": {}, "other-mcp": {}, "atelier-mcp": {}}
        listed = [{"Id": "m", "Labels": OURS, "State": "running", "Created": 1, "NetworkSettings": {"Networks": joined}}]
        with mock.patch.object(docker_api, "_docker", answers(listed)):
            entry.join_network("/s", None, "abc123")
        self.assertEqual(calls[-1], ("POST", "/networks/atelier-mcp/connect"))
        with mock.patch.object(docker_api, "_docker", answers([])), self.assertRaises(entry.Refused) as raised:
            entry.join_network("/s", None, "abc123")
        self.assertEqual(raised.exception.answer["code"], "SERVICES_NOT_READY")
        path, _ = docker(self, {"/containers/json": (500, "{}"), "/networks": (200, "[]")})
        with self.assertRaises(entry.Refused) as raised:
            entry.join_network(path, None, "abc123")
        self.assertEqual(raised.exception.answer["code"], "SERVICES_UNREACHABLE", "unread services are not none")

    def test_no_docker_connection_is_unreachable(self):
        with self.assertRaises(entry.Refused) as raised:
            entry.join_network("/nonexistent/docker.sock", "atelier-mcp", "abc123")
        self.assertEqual(raised.exception.answer["code"], "SERVICES_UNREACHABLE")


class SkillsTests(unittest.TestCase):
    """The services' skills reach the Agent through the entry as the services serve them (§15.2)."""

    def run_both(self, body):
        from mcp_service import server as served  # the real services' skills, read directly and through the entry
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        target = served.build(Path(workspace.name))
        built = entry.Entry("0.9.0", service=lambda: target, join=lambda: None, listed=lambda: [R("0.9.0")],
                            setup=lambda: None)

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
        built = entry.Entry("0.9.0", join=down, listed=lambda: [R("0.9.0")], setup=lambda: None)

        async def session():
            async with mcp.Client(entry.build(built)) as client:
                try:
                    await client.session.send_request(types.Request(method="skills/list", params={}), entry.ANSWER)
                except mcp.MCPError as error:
                    return error.error.code, error.error.message
        code, message = anyio.run(session)
        self.assertEqual(code, -32603)
        self.assertIn("call `status`", message)

    def test_an_entry_older_than_the_services_speak_to_still_forwards_and_status_asks_for_the_update(self):
        for oldest, asked in (("0.9.1", True), ("0.9.0", False), (None, False)):
            with self.subTest(oldest=oldest):
                calls: list = []
                target = services("0.9.1", calls, min_entry=oldest)
                built = entry.Entry("0.9.0", service=lambda target=target: target, join=lambda: None,
                                    listed=lambda: [R("0.9.1")], setup=lambda: None)

                async def session(built=built):
                    async with mcp.Client(entry.build(built)) as client:
                        status = await client.call_tool("status", {})
                        forwarded = await client.call_tool("research_status", {})
                        return status.structured_content, forwarded.is_error
                status, error = anyio.run(session)
                self.assertEqual("plugin_refusal" in status, asked, status)
                if asked:
                    self.assertEqual(status["plugin_refusal"]["code"], "PLUGIN_UPDATE")
                self.assertEqual("plugin_notice" in status, not asked, "one of the two, never both")
                self.assertFalse(error)
                self.assertEqual(calls, [("research_status", {})])


class SetupStartTests(unittest.TestCase):
    def start(self, created=(201, '{"Id": "c1"}'), pulled='{"status": "Downloaded newer image"}', env=None,
              held="running", started=(204, ""), home=None, label="upgrade", action=None,
              finished="2026-12-21T02:29:27.786455254Z", made="2026-12-21T02:29:27.786455254Z", times=1):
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
        creates = [*[created] * times, (201, '{"Id": "c1"}')]  # a name freed by a removal is created again
        def docker(path, method, url, body=None, seconds=docker_api.JOIN_SECONDS):
            seen.append((method, url, body))
            route = url.split("?")[0]
            if method == "DELETE":
                return 204, ""
            if route == "/containers/create":
                return creates.pop(0)
            return {"/containers/json": (200, json.dumps([{"Id": "m1", "Labels": OURS, "State": "running", "Created": 1}])),
                    "/containers/m1/json": (200, json.dumps(services)),
                    "/containers/self/json": (200, json.dumps(own)), "/images/create": (200, pulled),
                    f"/containers/{docker_api.SETUP}/json": (404, '{"message": "No such container"}') if held is None else (200, json.dumps(
                        {"Id": "old", "Created": made, "State": {"Status": held, "FinishedAt": finished},
                         "Config": {"Labels": {docker_api.KIND: label}}})),
                    "/containers/c1/start": started}[route]
        with mock.patch.object(docker_api, "_docker", docker), mock.patch("socket.gethostname", return_value="self"):
            docker_api.start_setup(sock, R("0.9.1"), "upgrade-0.9.1-1", home, action)
        return seen, os.stat(sock).st_gid

    def test_it_starts_the_releases_service_image_as_setup_as_the_data_owner(self):
        seen, gid = self.start()
        self.assertEqual([(method, url.split("?")[0]) for method, url, _ in seen][3:],
                         [("POST", "/images/create"), ("POST", "/containers/create"), ("POST", "/containers/c1/start")])
        self.assertIn("fromImage=ghcr.io%2Fqoeop%2Ftrade-service&tag=sha256%3A" + "2" * 64, seen[3][1])
        self.assertTrue(seen[4][1].endswith("?name=trade-setup"))
        body = seen[4][2]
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
        self.assertIn("TRADE_ENTRY_FOLLOWS=1", body["Env"], "else 0.10 refuses to move a 0.9 deployment (PLUGIN_UPDATE)")

    def test_prepare_s_start_takes_the_home_it_is_given_and_stays_to_be_read(self):
        seen, _ = self.start(home=(Path("/Users/o/data"), "502:20"), action="check")
        self.assertFalse([url for _, url, _ in seen if url.startswith("/containers/json")],
                         "no services to read it from")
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
        # One another call created just now is that call's to start (#6825).
        at = datetime.fromisoformat("2026-12-21T02:29:27+00:00").timestamp()
        for after, left in ((0, True), (docker_api.START_SECONDS - 1, True), (docker_api.START_SECONDS + 1, False)):
            with self.subTest(created_before=after), mock.patch.object(docker_api.time, "time", return_value=at + after):
                seen, _ = self.start(created=taken, held="created")
                self.assertEqual(not any(method == "DELETE" for method, _, _ in seen), left)
                self.assertEqual(seen[-1][1] == "/containers/c1/start", not left)
        # An entry tool's ended setup is its outcome, unread: it stays for that tool, against the services' own
        # upgrade only for KEPT_SECONDS, since nothing else makes the tool read it (#5842).
        ended = 1797820000.0  # 2026-12-21T02:26:40Z
        for label in ("prepare", "check"):
            for action, after, taken_over in (("prepare", 10**6, label == "check"), (None, 60, False),
                                              (None, 601, True), ("check", 60, False), ("check", 601, label == "check"),
                                              ("prepare", 60, False), ("prepare", 601, label == "check")):
                with self.subTest(label=label, action=action, after=after), \
                        mock.patch.object(docker_api.time, "time", return_value=ended + after):
                    seen, _ = self.start(created=taken, held="exited", label=label, action=action,
                                         finished="2026-12-21T02:26:40.000000001Z")
                    calls = [(method, url.split("?")[0]) for method, url, _ in seen]
                    self.assertEqual(calls[-1] == ("POST", "/containers/c1/start"), taken_over)
        # A name another session gives up meanwhile is asked for again, never taken for its holder's (#6979).
        with mock.patch.object(docker_api.time, "sleep"):
            for held in (None, "removing"):
                with self.subTest(held=held):
                    seen, _ = self.start(created=taken, held=held, times=2)
                    self.assertEqual(seen[-1][1], "/containers/c1/start")
                    self.assertFalse([url for method, url, _ in seen if method == "DELETE"])
            with self.assertRaisesRegex(RuntimeError, "stays taken"):
                self.start(created=taken, held=None, times=docker_api.NAME_TRIES + 1)
        with self.assertRaises(RuntimeError):
            self.start(started=(500, "{}"))
        self.assertEqual(self.seen[-1][:2], ("DELETE", "/containers/c1?force=1"), "nothing left holding the name")
        for name, change in (("pull", {"pulled": '{"error": "manifest unknown"}'}),
                             ("create", {"created": (500, "{}")}),
                             ("not the setup's services", {"env": "/Users/u/checkout/deploy/.env.local"})):
            with self.subTest(name), self.assertRaises(RuntimeError):
                self.start(**change)


class DockerReadTests(unittest.TestCase):
    # A move to another line in progress: both projects' containers are there. The running one answers, else the newest.
    LISTED = [{"Id": "mcp-old", "State": "exited", "Created": 1}, {"Id": "mcp-new", "State": "created", "Created": 2},
              {"Id": "ledger-old", "State": "running", "Created": 1}, {"Id": "ledger-new", "State": "created", "Created": 2},
              {"Id": "ide-new", "State": "running", "Created": 2},
              {"Id": "ide-of-another-product", "State": "running", "Created": 3, "project": "other"}]

    def read(self, routes: dict):
        def docker(path, method, url, body=None, seconds=docker_api.JOIN_SECONDS, raw=False):
            self.seen.append(url)
            if url.startswith("/containers/json?"):
                labels = json.loads(urllib.parse.parse_qs(url.split("?")[1])["filters"][0])["label"]
                name = labels[0].removeprefix(f"{docker_api.SERVICE}=")
                return 200, json.dumps([item | {"Labels": {docker_api.PROJECT: item.get("project", "atelier")}}
                                        for item in self.LISTED if item["Id"].startswith(name)] if routes else [])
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
        found = self.read({"/containers/mcp-new/json": (200, json.dumps(services)),
                           "/containers/ledger-old/archive": (200, archive.getvalue()),
                           "/containers/ide-new/json": (200, json.dumps(ide))})
        self.assertEqual(found, (value, "8800"))
        self.assertIn(urllib.parse.quote("/Users/u/trade/dolt/cutover-confirmed.json", safe=""), "".join(self.seen))

    def test_none_confirmed_and_the_default_port_where_nothing_can_be_read(self):
        self.assertEqual(self.read({}), (None, docker_api.IDE_PORT))


class WiringTests(unittest.TestCase):
    def test_every_docker_read_of_the_entry_is_the_one_it_is_named_for(self):
        built = entry.Entry("0.9.0")
        for name, call in (("setup_container", built.setup), ("remove_setup", lambda: built.remove("p1")),
                           ("start_setup", lambda: built.start(R("0.9.1"), "t")), ("confirmation", built.confirmed),
                           ("earlier_home", built.earlier),
                           ("ide_port", built.port)):
            with self.subTest(name), mock.patch.object(docker_api, name) as read:
                call()
                self.assertEqual(read.call_args.args[0], docker_api.SOCKET)


class EarlierHomeTests(unittest.TestCase):
    """#6023: with the services down, `prepare` names the directory an earlier deployment left in Docker, else says to
    ask; an Agent that picks one of its own leaves the market data there unused."""

    def answer(self, routes: dict) -> dict:
        path, _ = docker(self, routes)
        built = entry.Entry("0.9.0", join=down, setup=lambda: None,
                            earlier=lambda: docker_api.earlier_home(path))
        answer, error = anyio.run(entry._prepare, built, {}, "check")
        self.assertTrue(error)
        return answer

    def step(self, routes: dict) -> str:
        answer = self.answer(routes)
        self.assertEqual(answer["code"], "USAGE_ERROR")
        return answer["next_actions"][0]

    def test_a_stopped_deployment_names_its_directory_else_the_user_is_asked(self):
        services = {"Config": {"User": "501:20", "Cmd": ["-m", "mcp_service", "--workspace=/Users/u/trade/workspace"], "Labels": {
            "com.docker.compose.project.environment_file": "/Users/u/checkout/deploy/.env"}}}
        for project, named in (("atelier", True), ("trade-ide", True), ("someone-elses", False)):
            with self.subTest(project):
                listed = [{"Id": "m", "Labels": {docker_api.PROJECT: project}, "State": "exited", "Created": 1}]
                self.assertIn("/Users/u/trade, owner 501:20" if named else "installed on this computer before", self.step(
                    {"/containers/json": (200, json.dumps(listed)), "/containers/m/json": (200, json.dumps(services))}))
        self.assertIn("installed on this computer before", self.step({"/containers/json": (200, "[]")}))
        compose = (Path(entry.__file__).parents[1] / "deploy/compose.yaml").read_text()
        self.assertIn('"--workspace=${TRADE_DATA}/workspace"', compose, "what names the directory above")

    def test_a_deployment_that_cannot_be_read_is_never_taken_for_none(self):
        """#6056: the user would be offered a new install beside the one Docker failed to show."""
        listed = [{"Id": "m", "Labels": OURS, "State": "exited", "Created": 1}]
        for routes in ({"/containers/json": (500, "{}")},
                       {"/containers/json": (200, json.dumps(listed)), "/containers/m/json": (500, "{}")}):
            with self.subTest(routes):
                self.assertEqual(self.answer(routes)["code"], "SERVICES_UNREACHABLE")


class SetupContainerTests(unittest.TestCase):
    """What the setup container says, read over a Docker API socket: a wrong read tells research during an upgrade to
    set up the services, or loses how a setup ended."""

    def held(self, label: str, status: str = "exited", printed: str = "", code: int = 0) -> str:
        """A setup container that printed `printed` on stdout; the Docker API that holds it."""
        value = {"Id": "p1", "Config": {"Labels": {docker_api.KIND: label},
                                        "Cmd": ["--release", json.dumps(R("0.9.1").release)]},
                 "State": {"Running": status == "running", "Status": status, "ExitCode": code,
                           "FinishedAt": "2026-12-21T02:26:40.000000001Z"}}
        log = b"".join(bytes([stream, 0, 0, 0]) + len(text).to_bytes(4, "big") + text for stream, text in
                       ((1, printed.encode()), (2, b"Cutover: a line\n")))
        path, self.seen = docker(self, {f"/containers/{docker_api.SETUP}/json": (200, json.dumps(value)),
                                        "/containers/p1/logs": (200, log), "/containers/p1": (204, "")})
        return path

    @staticmethod
    def printed(action: str, state: str | None = None, code: str | None = None) -> str:
        """What the setup prints (deploy/setup.py Progress): its opening state, a step, then, unless killed, its end."""
        with contextlib.redirect_stdout(io.StringIO()) as out:
            progress = Progress(f"{action}-0.9.1-1", action, "0.9.1")
            progress.write()
            progress.step("ledger", state="running")
            if state:
                progress.end(state, code, "m")
        return out.getvalue()

    def test_it_says_whose_it_is_and_whether_it_runs_or_how_it_ended(self):
        for kind in ("prepare", "check", "upgrade"):
            with self.subTest(kind):
                self.assertEqual(docker_api.setup_container(self.held(kind, "running")),
                                 docker_api.Setup("p1", kind, {"state": "running"}))
                found = docker_api.setup_container(self.held(kind, printed=self.printed(kind, "refused", "BUSY"), code=2))
                self.assertEqual([found.holds(action) for action in ("prepare", "check", None)],
                                 [kind == "prepare"] * 2 + [False], "days after it ended")
                self.assertEqual((found.id, found.kind, found.running, found.state["state"], found.state["code"],
                                  found.state["version"]), ("p1", kind, False, "refused", "BUSY", "0.9.1"))
        for path in (docker(self, {})[0], self.held("prepare", "created")):  # none, or one that never started
            self.assertIsNone(docker_api.setup_container(path))
        with self.assertRaises(RuntimeError):
            docker_api.setup_container(docker(self, {f"/containers/{docker_api.SETUP}/json": (500, "{}")})[0])

    def test_it_is_removed_by_id(self):
        docker_api.remove_setup(self.held("prepare"), "p1")
        self.assertEqual(self.seen, [("DELETE", "/containers/p1", "")])

    def test_the_fresh_install_job_reads_and_removes_it(self):
        """Its Python stands in a shell script (.github/scripts/fresh-setup.sh), which only that job runs."""
        script = (Path(entry.__file__).parents[1] / ".github/scripts/fresh-setup.sh").read_text()
        code = re.search(r"python -c '(import json, sys; from entry[^']+)'", script)[1]
        with mock.patch.object(docker_api, "SOCKET", self.held("prepare", printed=self.printed("prepare", "done"))), \
                contextlib.redirect_stdout(io.StringIO()):
            with mock.patch("sys.argv", ["-c", "prepare", "m"]):
                exec(code, {})
            self.assertEqual(self.seen[-1], ("DELETE", "/containers/p1", ""))
            with mock.patch("sys.argv", ["-c", "check", "m"]), self.assertRaises(AssertionError):
                exec(code, {})

    def test_a_setup_killed_partway_failed(self):
        """#6009: its log ends with the opening state, `running`, and a step."""
        for printed in ("", self.printed("prepare")):  # "": killed before its first line
            found = docker_api.setup_container(self.held("upgrade", printed=printed, code=137)).state
            self.assertEqual((found["state"], found["code"], found["version"]), ("failed", "SETUP_FAILED", "0.9.1"),
                             "UPGRADE_REFUSED names it")
            self.assertIn("137", found["message"])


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
        self.assertGreater(entry.parse("0.10.0"), entry.parse("0.9.9"))
        for bad in ("0.9", "v0.9.0", "0.9.0-rc1", ""):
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


class ListingTests(unittest.TestCase):
    def test_the_release_checked_tools_are_registration_replay_and_history(self):
        # The services serve them as tasks (mcp_service/tools.py LONG): the entry reads the release list before it
        # forwards the call that submits one. A name that is no served tool would leave registration unchecked.
        from cli.main import COMMANDS, build_parser
        from mcp_service import tools
        self.assertLessEqual(entry.RELEASE_CHECKED, set(tools.registry(COMMANDS, build_parser())))

    def test_the_names_the_entry_and_the_services_share_are_the_same_on_both_sides(self):
        # The entry imports no product package, so each side writes them; one renamed alone stops the hold silently.
        from mcp_service import server as served, skills, tasks
        self.assertEqual((entry.HOLD, entry.ENTRY_EXTENSION, entry.SKILLS),
                         (tasks.HOLD, served.ENTRY_EXTENSION, skills.EXTENSION))
        self.assertIn("task_status", tasks.TOOLS, "_idle asks it: unknown, idle services read as busy")

    def test_the_services_ask_for_an_entry_that_makes_every_call_they_count_on(self):
        since = {"name": "0.9.0", '"task_status"': "0.9.0", "HOLD": "0.9.1"}  # each call_tool and its first entry
        self.assertEqual(set(re.findall(r"client\.call_tool\(([^,]+),", Path(entry.__file__).read_text())), set(since),
                         "a new call of the entry's own: name the release that brings it, and raise MIN_ENTRY_VERSION")
        from mcp_service import server as served
        self.assertGreaterEqual(entry.parse(served.MIN_ENTRY_VERSION), max(map(entry.parse, since.values())))


if __name__ == "__main__":
    unittest.main()
