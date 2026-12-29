"""The MCP server: the tools of `tools.registry` over Streamable HTTP (`python -m mcp_service`).

It serves only on the service's dedicated internal network, behind the entry container (§5.1), and has no
authentication of its own: that network is its boundary. It still checks every request's Host header against
--allowed-host (and refuses a browser's Origin), so a page that resolves its name to this address reaches nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
import jsonschema
import mcp_types as types
import uvicorn
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from mcp.server.transport_security import TransportSecuritySettings

from cli.main import COMMANDS, build_parser
from ledger import server as ledger_server
from market import scope as ranges
from mcp_service import ledgers, market as market_import, skills as served_skills, sweep, tasks as long_tasks, tools, \
    viewers, wording
from shared import locks
from shared.errors import Refusal
from shared.refusals import refuse
from shared.version import product_version

PORT = 13340
CALLS = 4  # tool calls that run at once; more wait their turn, so a busy Agent cannot start any number of commands
# The entry's own extension (§5.6, §15.2): the oldest entry version that speaks to this service. It moves only when what
# the entry and the service say to each other changes; an older entry forwards as before and asks for a plugin update.
ENTRY_EXTENSION = "io.github.qoeop/entry"
MIN_ENTRY_VERSION = "0.9.1"  # the first entry that calls task_hold (#5898)
INVALID_PARAMS = -32602
STARTUP_FAILURE = 3  # the exit status of a service that could not listen, as uvicorn.run's


def build(workspace: Path, service: dict[str, str] | None = None, tasks: long_tasks.Tasks | None = None,
          skills: served_skills.Skills | None = None, market: market_import.Market | None = None) -> Server:
    product = build_parser()
    registry = tools.registry(COMMANDS, product)
    follower = market_import.tool(product)
    calls = anyio.CapacityLimiter(CALLS)
    tasks = tasks or long_tasks.Tasks(workspace, service)
    skills = skills or served_skills.Skills(served_skills.load())
    # The service's own tools, beside the command tools: their listing, and below what answers each.
    own = {**long_tasks.TOOLS, **ledgers.TOOLS, **viewers.TOOLS, "skill_read": served_skills.TOOL,
           follower.name: (follower.description, follower.schema, tools.ADDS),
           market_import.STATE: market_import.STATE_TOOL}
    names = [*registry, *own]
    words = wording.Wording({**registry, follower.name: follower}, names, COMMANDS)
    tasks.words = words

    async def list_tools(context, params) -> types.ListToolsResult:
        listed = {**{tool.name: (tool.description, tool.schema, tools.ADDS if tool.writes else tools.READS)
                     for tool in registry.values()}, **own}
        about = {name: words.about(registry.get(name)) for name in listed}
        return types.ListToolsResult(tools=[
            types.Tool(name=name, description=about[name].text(description),
                       input_schema=about[name].schema(schema), annotations=types.ToolAnnotations(
                           read_only_hint=does == tools.READS, destructive_hint=does == tools.REMOVES,
                           open_world_hint=False))
            for name, (description, schema, does) in listed.items()])

    def imports() -> market_import.Market:
        if market is None:
            raise refuse("MARKET_IMPORT_UNSET", "this service is not given market-import's scope and status files")
        return market

    def follow_market(arguments: dict[str, Any]) -> tuple[Any, bool]:
        kept = imports()
        scope = kept.range_of(follower, arguments)
        # A call of the range a running watch waits for joins that watch, so repeated calls take no more tasks.
        same = kept.watching.get(json.dumps(ranges.scope_record(scope)))
        if same is not None and (found := tasks.status(same)[0]).get("state") == "running":
            return found, False
        answer, error = tasks.submit(follower, arguments, work=lambda stopped: kept.work(scope, stopped),
                                     progress=kept.progress)
        if not error:  # a later range ends every earlier watch
            kept.watching = {json.dumps(ranges.scope_record(scope)): answer["task_id"]}
        return answer, error

    answers: dict[str, Callable[[dict[str, Any]], tuple[Any, bool]]] = {
        "task_status": lambda given: tasks.status(given.get("task_id"), given.get("wait_seconds", 0)),
        "task_result": lambda given: tasks.result(given["task_id"], given.get("wait_seconds", 0)),
        "task_cancel": lambda given: tasks.cancel(given["task_id"]),
        "ledger_temp": lambda given: ledgers.make(),
        "ledger_temp_stop": lambda given: (ledgers.stop(given["ledger"]), False),
        "source_read": lambda given: (viewers.read(given), False),
        "source_search": lambda given: (viewers.search(given), False),
        "run_files": lambda given: (viewers.files(given), False),
        "skill_read": lambda given: (skills.tool(given), False),
        follower.name: follow_market,
        market_import.STATE: lambda given: (imports().state(), False)}

    def answer_own(name: str, arguments: dict[str, Any]) -> tuple[Any, bool]:
        _, schema, does = own[name]
        try:
            jsonschema.validate(arguments, schema)
            # jsonschema takes 10.0 as an integer, a slice does not (tools.argv does the same for a command).
            return answers[name]({key: int(value) if isinstance(value, float) else value
                                  for key, value in arguments.items()})
        except jsonschema.ValidationError as unfit:
            return tools.invalid(name, schema, unfit)
        except Refusal as refusal:
            return refusal.as_dict(), True
        except (OSError, subprocess.CalledProcessError) as failed:  # a file gone or unreadable, git failing
            return refuse("TOOL_FAILED", f"{name}: {failed}", write_status="not_written" if does == tools.READS
                          else "unknown").as_dict(), True

    def hold() -> tuple[Any, bool]:
        try:
            return {"held": locks.hold()}, False
        except Refusal as refusal:  # a lock directory on a mount an flock does not hold on
            return refusal.as_dict(), True

    async def call_tool(context, params: types.CallToolRequestParams) -> types.CallToolResult:
        tool, arguments = registry.get(params.name), dict(params.arguments or {})
        if params.name == long_tasks.HOLD:  # listed to no client: an older entry would offer it (#5898)
            answer, error = hold()
        elif params.name in ("skill_read", follower.name, market_import.STATE):  # at once, one after another
            answer, error = answer_own(params.name, arguments)
        elif params.name in own:  # in a thread; a wait for a task blocks, and takes no command's slot
            answer, error = await anyio.to_thread.run_sync(
                answer_own, params.name, arguments, limiter=None if params.name in long_tasks.TOOLS else calls)
        elif tool is None:
            answer = refuse("USAGE_ERROR", f"no tool {params.name}", expected=", ".join(names)).as_dict()
            error = True
        elif tool.long:
            answer, error = tasks.submit(tool, arguments)
        else:
            answer, error = await anyio.to_thread.run_sync(tools.call, tool, arguments, workspace, service, None,
                                                           words, limiter=calls)
        if params.name == "skill_read" and not error and "text" in answer:
            # A skill's file is its text as written, not JSON a client shows escaped on one line (#5930).
            return types.CallToolResult(content=[types.TextContent(type="text", text=answer["text"])], is_error=False)
        if params.name == "task_result":  # it answers for the task's tool
            tool = tasks.tool(arguments.get("task_id"))
        answer = words.about(tool).answer(answer, error)
        return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(answer, ensure_ascii=False))],
                                    structured_content=answer if isinstance(answer, dict) else {"result": answer},
                                    is_error=error)

    def known(answer):
        try:
            return answer()
        except served_skills.Unknown as unknown:
            raise MCPError(INVALID_PARAMS, str(unknown)) from None

    async def list_resources(context, params) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[])  # a skill's files are listed by skills/list, read here

    async def read_resource(context, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        return types.ReadResourceResult.model_validate(
            {"resultType": "complete", "contents": [known(lambda: skills.read(str(params.uri)))],
             "ttlMs": served_skills.TTL_MS, "cacheScope": served_skills.CACHE_SCOPE})

    async def list_skills(context, params) -> dict[str, Any]:
        return skills.list()  # every skill in one page: 6 skills, far under the extension's 100

    async def get_skill(context, params: SkillParams) -> dict[str, Any]:
        return known(lambda: skills.get(params.uri))

    # No instructions: an Agent gets the entry's (entry/server.py), and each tool's description says what it needs.
    server = Server("trade-research", version=product_version(),
                    on_list_tools=list_tools, on_call_tool=call_tool, on_list_resources=list_resources,
                    on_read_resource=read_resource)
    server.add_request_handler("skills/list", types.PaginatedRequestParams, list_skills)
    server.add_request_handler("skills/get", SkillParams, get_skill)
    server.extensions = {served_skills.EXTENSION: {}, ENTRY_EXTENSION: {"minEntryVersion": MIN_ENTRY_VERSION}}
    return server


class SkillParams(types.RequestParams):
    uri: str


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mcp_service", description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=PORT, help=f"port to listen on (default: {PORT})")
    parser.add_argument("--workspace", type=Path, required=True, help="the directory the Agent shares: the files tools read, the paths they make, "
                        "large results")
    parser.add_argument("--ledger", metavar="PROFILE",
                        help="the research ledger profile (name or file) every command that takes --ledger uses; "
                             "unset, the active one")
    parser.add_argument("--market", metavar="PROFILE",
                        help="the market profile every command that takes --market uses; unset, the active one")
    parser.add_argument("--allowed-host", action="append", default=[], metavar="NAME",
                        help="a Host header name the service answers (any port), e.g. its compose service name; "
                             "loopback names are always allowed")
    parser.add_argument("--market-scope", type=Path, metavar="FILE",
                        help="the scope file market-import reads (its --scope-file), which market_follow writes")
    parser.add_argument("--market-status", type=Path, metavar="FILE",
                        help="market-import's status file (its --status), which market_follow's task reads")
    parser.add_argument("--sweep-temporary", action="store_true",
                        help="the temporary directory (TMPDIR) is this service's alone: at start, remove what an "
                             "earlier run left there (sweep.py)")
    args = parser.parse_args(argv)
    if (args.market_scope is None) != (args.market_status is None):
        parser.error("--market-scope and --market-status go together")
    if not args.workspace.is_dir():
        parser.error(f"--workspace {args.workspace} is not a directory")
    service = {option: value for option, value in (("--ledger", args.ledger), ("--market", args.market)) if value}
    os.environ[ledger_server.OWNER] = str(os.getpid())  # a temporary ledger's Dolt service ends with this one
    # Python falls back to /tmp when TMPDIR is unset or unusable, and what lies there is not this service's.
    if args.sweep_temporary and Path(os.environ.get("TMPDIR") or "/").resolve() != Path(tempfile.gettempdir()).resolve():
        print(f"nothing swept: the temporary directory is {tempfile.gettempdir()}, not TMPDIR", file=sys.stderr)
        args.sweep_temporary = False
    if args.sweep_temporary:  # before any call or task runs
        started = time.time()
        for place in filter(os.path.isdir, (tempfile.gettempdir(), os.environ.get("TRADE_EXPORTS", ""))):
            try:
                print(f"swept {place}: {sweep.sweep(Path(place))}", file=sys.stderr)
            except OSError as failed:  # a leftover it cannot read is no reason not to serve
                print(f"sweep of {place} stopped: {failed}", file=sys.stderr)
        try:
            print(f"removed {sweep.containers_once_up(Path(tempfile.gettempdir()))} containers of an earlier run",
                  file=sys.stderr)
        except OSError as failed:
            print(f"removing containers of an earlier run stopped: {failed}", file=sys.stderr)
        except subprocess.SubprocessError as failed:  # an engine not reachable yet is no reason either
            print(f"removing containers of an earlier run waits for docker-api: {failed}", file=sys.stderr)
            threading.Thread(target=sweep.containers_later, args=(Path(tempfile.gettempdir()), started), name="later",
                             daemon=True).start()
        root = Path(tempfile.gettempdir())
        if replays := sweep.unsealed(root):  # listed before a task makes one of its own
            threading.Thread(target=sweep.seal, args=(root, replays, args.ledger), name="seal", daemon=True).start()
    tasks = long_tasks.Tasks(args.workspace.absolute(), service)
    market = None if args.market_scope is None else market_import.Market(args.market_scope, args.market_status,
                                                                         build_parser())
    stop = threading.Thread(target=tasks.stop, name="stop")

    class Serving(uvicorn.Server):
        def handle_exit(self, sig: int, frame: Any) -> None:
            """A stop (SIGTERM, SIGINT) begins the tasks' stop at once, beside uvicorn's own, which waits for the
            open requests first; and the signal is not raised again once uvicorn has served, as uvicorn's handler
            has it: SIGTERM's default action would end the process before the tasks' stop is waited for (#6191)."""
            if stop.ident is None:
                stop.start()
            self.force_exit = self.force_exit or (self.should_exit and sig == signal.SIGINT)
            self.should_exit = True

    serving = Serving(uvicorn.Config(app(args.workspace.absolute(), args.host, args.allowed_host, service, tasks, market),
                                     host=args.host, port=args.port, log_level="warning"))
    # Also before uvicorn takes the signal and after it gives it back: a SIGTERM as the service starts ends it once
    # it has started, and a second one during the tasks' grace does not end the wait for them.
    signal.signal(signal.SIGTERM, serving.handle_exit)
    try:  # the running commands end as their own interrupt ends them, within the tasks' grace
        serving.run()
    finally:
        if stop.ident is None:  # it never served, or failed
            stop.start()
        stop.join()
    return 0 if serving.started else STARTUP_FAILURE


def app(workspace: Path, host: str, allowed_hosts: list[str], service: dict[str, str] | None = None,
        tasks: long_tasks.Tasks | None = None, market: market_import.Market | None = None) -> Any:
    """The HTTP application at /mcp: answers only a Host of loopback or `allowed_hosts` (any port), and no Origin."""
    allowed = ["127.0.0.1", "localhost", "[::1]", *allowed_hosts]
    return build(workspace, service, tasks, market=market).streamable_http_app(
        host=host, json_response=True, stateless_http=True,
        transport_security=TransportSecuritySettings(allowed_hosts=[*allowed, *(f"{name}:*" for name in allowed)],
                                                     allowed_origins=[]))
