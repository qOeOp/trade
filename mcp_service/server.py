"""The MCP server: the tools of `tools.registry` over Streamable HTTP (`python -m mcp_service`).

It serves only on the service's dedicated internal network, behind the entry container (§5.1), and has no
authentication of its own: that network is its boundary. It still checks every request's Host header against
--allowed-host (and refuses a browser's Origin), so a page that resolves its name to this address reaches nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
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
INSTRUCTIONS = ("Research tools of trade-research: each tool is one product command, with its options as "
                "arguments and its JSON result or refusal (code, message, expected, next_actions) as the answer. "
                "A file a tool reads or a new path it makes is named by its path in the workspace (a relative path is "
                "taken from the workspace); a large result is written to the workspace and the answer names its file. "
                "A tool that runs Docker (a replay, a history test, registration, source review) runs as a task: its "
                "call answers a task_id at once, task_status shows its progress and task_result its result, either "
                "waiting up to wait_seconds for its end. "
                "The research skills are served too: as MCP skills, and by skill_read. "
                "market_follow sets the range the market-import service keeps imported; market_import_state reads "
                "it and its last round. ledger_temp makes a temporary ledger, which a tool's `ledger` argument names in place of the research ledger. source_read and source_search read "
                "the replayed source and Nautilus's stubs; run_files a failed replay's kept files.")
# The entry's own extension (§5.6, §15.2): the oldest entry version that speaks to this service. It moves only when what
# the entry and the service say to each other changes; an older entry forwards as before and asks for a plugin update.
ENTRY_EXTENSION = "io.github.qoeop/entry"
MIN_ENTRY_VERSION = "0.9.0"
INVALID_PARAMS = -32602


def build(workspace: Path, service: dict[str, str] | None = None, tasks: long_tasks.Tasks | None = None,
          skills: served_skills.Skills | None = None, market: market_import.Market | None = None) -> Server:
    product = build_parser()
    registry = tools.registry(COMMANDS, product)
    follower = market_import.tool(product)
    calls = anyio.CapacityLimiter(CALLS)
    tasks = tasks or long_tasks.Tasks(workspace, service)
    skills = skills or served_skills.Skills(served_skills.load())
    names = [*registry, *long_tasks.TOOLS, *ledgers.TOOLS, *viewers.TOOLS, "skill_read", follower.name,
             market_import.STATE]
    words = wording.Wording(registry, names, COMMANDS)
    tasks.notes = words.text

    def annotations(writes: bool) -> types.ToolAnnotations:
        return types.ToolAnnotations(read_only_hint=not writes, destructive_hint=False, open_world_hint=False)

    async def list_tools(context, params) -> types.ListToolsResult:
        listed = await listed_tools(context, params)
        return types.ListToolsResult(tools=[tool.model_copy(update={
            "description": words.text(tool.description or "", registry.get(tool.name)),
            "input_schema": words.schema(tool.input_schema, registry.get(tool.name))})
                                            for tool in listed.tools])

    async def listed_tools(context, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[
            *(types.Tool(name=tool.name, description=tool.description, input_schema=tool.schema,
                         annotations=annotations(tool.writes)) for tool in registry.values()),
            *(types.Tool(name=name, description=description, input_schema=schema, annotations=annotations(writes))
              for name, (description, schema, writes) in long_tasks.TOOLS.items()),
            *(types.Tool(name=name, description=description, input_schema=schema, annotations=annotations(True))
              for name, (description, schema) in ledgers.TOOLS.items()),
            *(types.Tool(name=name, description=description, input_schema=schema, annotations=annotations(False))
              for name, (description, schema) in viewers.TOOLS.items()),
            types.Tool(name="skill_read", description=served_skills.TOOL[0], input_schema=served_skills.TOOL[1],
                       annotations=annotations(False)),
            types.Tool(name=follower.name, description=follower.description, input_schema=follower.schema,
                       annotations=annotations(True)),
            types.Tool(name=market_import.STATE, description=market_import.STATE_TOOL[0],
                       input_schema=market_import.STATE_TOOL[1], annotations=annotations(False))])

    def follow_market(arguments: dict[str, Any]) -> tuple[Any, bool]:
        if market is None:
            return refuse("MARKET_IMPORT_UNSET", "this service is not given market-import's scope and status "
                          "files").as_dict(), True
        try:
            scope = market.range_of(follower, arguments)
        except jsonschema.ValidationError as invalid:
            return refuse("USAGE_ERROR", f"{follower.name}: {invalid.message}",
                          expected=", ".join(follower.schema["properties"])).as_dict(), True
        except Refusal as refusal:
            return refusal.as_dict(), True
        # A call of the range a running watch waits for joins that watch, so repeated calls take no more tasks.
        same = market.watching.get(json.dumps(ranges.scope_record(scope)))
        if same is not None and (found := tasks.status(same)[0]).get("state") == "running":
            return found, False
        answer, error = tasks.submit(follower, arguments, work=lambda stopped: market.work(scope, stopped),
                                     progress=market.progress)
        if not error:  # a later range ends every earlier watch
            market.watching = {json.dumps(ranges.scope_record(scope)): answer["task_id"]}
        return answer, error

    def follow(name: str, arguments: dict[str, Any]) -> tuple[Any, bool]:
        try:
            jsonschema.validate(arguments, long_tasks.TOOLS[name][1])
        except jsonschema.ValidationError as invalid:
            return refuse("USAGE_ERROR", f"{name}: {invalid.message}", expected="task_id").as_dict(), True
        if name == "task_status":
            return tasks.status(arguments.get("task_id"), arguments.get("wait_seconds", 0))
        if name == "task_result":
            return tasks.result(arguments["task_id"], arguments.get("wait_seconds", 0))
        return tasks.cancel(arguments["task_id"])

    def hold() -> tuple[Any, bool]:
        try:
            return {"held": locks.hold()}, False
        except Refusal as refusal:  # a lock directory on a mount an flock does not hold on
            return refusal.as_dict(), True

    def temporary(name: str, arguments: dict[str, Any]) -> tuple[Any, bool]:
        try:
            jsonschema.validate(arguments, ledgers.TOOLS[name][1])
            return ledgers.make() if name == "ledger_temp" else (ledgers.stop(arguments["ledger"]), False)
        except jsonschema.ValidationError as invalid:
            return refuse("USAGE_ERROR", f"{name}: {invalid.message}", expected="ledger").as_dict(), True
        except Refusal as refusal:
            return refusal.as_dict(), True

    def view(name: str, arguments: dict[str, Any]) -> tuple[Any, bool]:
        try:
            jsonschema.validate(arguments, viewers.TOOLS[name][1])
            return {"source_read": viewers.read, "source_search": viewers.search,
                    "run_files": viewers.files}[name](arguments), False
        except jsonschema.ValidationError as invalid:
            return refuse("USAGE_ERROR", f"{name}: {invalid.message}",
                          expected="the tool's input schema").as_dict(), True
        except Refusal as refusal:
            return refusal.as_dict(), True
        except (OSError, subprocess.CalledProcessError) as failed:  # a file gone or unreadable, git failing
            return refuse("TOOL_FAILED", f"{name}: {failed}").as_dict(), True

    def skill_read(arguments: dict[str, Any]) -> tuple[Any, bool]:
        try:
            jsonschema.validate(arguments, served_skills.TOOL[1])
            return skills.tool(arguments), False
        except jsonschema.ValidationError as invalid:
            return refuse("USAGE_ERROR", f"skill_read: {invalid.message}", expected="skill, path").as_dict(), True
        except served_skills.Unknown as unknown:
            return refuse("USAGE_ERROR", str(unknown), expected=", ".join(skills.skills)).as_dict(), True

    def import_state(arguments: dict[str, Any]) -> tuple[Any, bool]:
        if market is None:
            return refuse("MARKET_IMPORT_UNSET", "this service is not given market-import's scope and status "
                          "files").as_dict(), True
        try:
            jsonschema.validate(arguments, market_import.STATE_TOOL[1])
            return market.state(), False
        except jsonschema.ValidationError as exc:
            return refuse("USAGE_ERROR", exc.message).as_dict(), True
        except Refusal as exc:
            return exc.as_dict(), True

    async def call_tool(context, params: types.CallToolRequestParams) -> types.CallToolResult:
        tool, arguments = registry.get(params.name), dict(params.arguments or {})
        if params.name == "skill_read":
            answer, error = skill_read(arguments)
        elif params.name == long_tasks.HOLD:  # listed to no client: an older entry would offer it (#5898)
            answer, error = hold()
        elif params.name in long_tasks.TOOLS:  # in a thread, as a wait for a task blocks (not a command's slot)
            answer, error = await anyio.to_thread.run_sync(follow, params.name, arguments)
        elif params.name == follower.name:
            answer, error = follow_market(arguments)
        elif params.name == market_import.STATE:
            answer, error = import_state(arguments)
        elif params.name in ledgers.TOOLS:
            answer, error = await anyio.to_thread.run_sync(temporary, params.name, arguments, limiter=calls)
        elif params.name in viewers.TOOLS:
            answer, error = await anyio.to_thread.run_sync(view, params.name, arguments, limiter=calls)
        elif tool is None:
            answer = refuse("USAGE_ERROR", f"no tool {params.name}", expected=", ".join(names)).as_dict()
            error = True
        elif tool.long:
            answer, error = tasks.submit(tool, arguments)
        else:
            answer, error = await anyio.to_thread.run_sync(tools.call, tool, arguments, workspace, service, None,
                                                           words.text, limiter=calls)
        if params.name == "skill_read" and not error and "text" in answer:
            # A skill's file is its text as written, not JSON a client shows escaped on one line (#5930).
            return types.CallToolResult(content=[types.TextContent(type="text", text=answer["text"])], is_error=False)
        if params.name != "skill_read":  # a skill's text is served as written
            answer = words.answer(answer, error, tool)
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

    server = Server("trade-research", version=product_version(), instructions=INSTRUCTIONS,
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
    if args.sweep_temporary:  # before any call or task runs
        try:
            print(f"swept {tempfile.gettempdir()}: {sweep.sweep(Path(tempfile.gettempdir()))}", file=sys.stderr)
        except OSError as failed:  # a leftover it cannot read is no reason not to serve
            print(f"sweep of {tempfile.gettempdir()} stopped: {failed}", file=sys.stderr)
        try:
            print(f"removed {sweep.containers(Path(tempfile.gettempdir()))} containers of an earlier run",
                  file=sys.stderr)
        except (OSError, subprocess.SubprocessError) as failed:  # an engine not reachable yet is no reason either
            print(f"removing containers of an earlier run stopped: {failed}", file=sys.stderr)
    tasks = long_tasks.Tasks(args.workspace.absolute(), service)
    market = None if args.market_scope is None else market_import.Market(args.market_scope, args.market_status,
                                                                         build_parser())
    try:  # uvicorn returns on SIGTERM or SIGINT; the running commands then end as their own interrupt ends them
        uvicorn.run(app(args.workspace.absolute(), args.host, args.allowed_host, service, tasks, market),
                    host=args.host, port=args.port, log_level="warning")
    finally:
        tasks.stop()
    return 0


def app(workspace: Path, host: str, allowed_hosts: list[str], service: dict[str, str] | None = None,
        tasks: long_tasks.Tasks | None = None, market: market_import.Market | None = None) -> Any:
    """The HTTP application at /mcp: answers only a Host of loopback or `allowed_hosts` (any port), and no Origin."""
    allowed = ["127.0.0.1", "localhost", "[::1]", *allowed_hosts]
    return build(workspace, service, tasks, market=market).streamable_http_app(
        host=host, json_response=True, stateless_http=True,
        transport_security=TransportSecuritySettings(allowed_hosts=[*allowed, *(f"{name}:*" for name in allowed)],
                                                     allowed_origins=[]))
