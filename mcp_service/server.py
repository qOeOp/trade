"""The MCP server: the tools of `tools.registry` over Streamable HTTP (`python -m mcp_service`).

It serves only on the service's dedicated internal network, behind the entry container (§5.1), and has no
authentication of its own: that network is its boundary. It still checks every request's Host header against
--allowed-host (and refuses a browser's Origin), so a page that resolves its name to this address reaches nothing.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import anyio
import mcp_types as types
import uvicorn
from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecuritySettings

from cli.common import refusal_json
from cli.main import COMMANDS, build_parser
from mcp_service import tools
from shared.refusals import refuse
from shared.version import product_version

PORT = 13340
CALLS = 4  # tool calls that run at once; more wait their turn, so a busy Agent cannot start any number of commands
INSTRUCTIONS = ("Research tools of trade-research: each tool is one product command, with its options as "
                "arguments and its JSON result or refusal (code, message, expected, next_actions) as the answer. "
                "A file a tool reads or a new path it makes is named by its path in the workspace (a relative path is "
                "taken from the workspace); a large result is written to the workspace and the answer names its file.")


def build(workspace: Path, service: dict[str, str] | None = None) -> Server:
    registry = tools.registry(COMMANDS, build_parser())
    calls = anyio.CapacityLimiter(CALLS)

    async def list_tools(context, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[
            types.Tool(name=tool.name, description=tool.description, input_schema=tool.schema,
                       annotations=types.ToolAnnotations(read_only_hint=not tool.writes, destructive_hint=False,
                                                         open_world_hint=False))
            for tool in registry.values()])

    async def call_tool(context, params: types.CallToolRequestParams) -> types.CallToolResult:
        tool = registry.get(params.name)
        if tool is None:
            answer: Any = refusal_json(refuse("USAGE_ERROR", f"no tool {params.name}", expected=", ".join(registry)))
            error = True
        else:
            answer, error = await anyio.to_thread.run_sync(tools.call, tool, dict(params.arguments or {}), workspace, service,
                                                           limiter=calls)
        return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(answer, ensure_ascii=False))],
                                    structured_content=answer if isinstance(answer, dict) else {"result": answer},
                                    is_error=error)

    return Server("trade-research", version=product_version(), instructions=INSTRUCTIONS,
                  on_list_tools=list_tools, on_call_tool=call_tool)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mcp_service", description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=PORT, help=f"port to listen on (default: {PORT})")
    parser.add_argument("--workspace", type=Path, required=True, help="the directory the Agent shares: the files tools read, the paths they make "
                        "(each command's TMPDIR), large results")
    parser.add_argument("--ledger", metavar="PROFILE",
                        help="the research ledger profile (name or file) every command that takes --ledger uses; "
                             "unset, the active one")
    parser.add_argument("--market", metavar="PROFILE",
                        help="the market profile every command that takes --market uses; unset, the active one")
    parser.add_argument("--allowed-host", action="append", default=[], metavar="NAME",
                        help="a Host header name the service answers (any port), e.g. its compose service name; "
                             "loopback names are always allowed")
    args = parser.parse_args(argv)
    if not args.workspace.is_dir():
        parser.error(f"--workspace {args.workspace} is not a directory")
    service = {option: value for option, value in (("--ledger", args.ledger), ("--market", args.market)) if value}
    uvicorn.run(app(args.workspace.absolute(), args.host, args.allowed_host, service), host=args.host, port=args.port,
                log_level="warning")
    return 0


def app(workspace: Path, host: str, allowed_hosts: list[str], service: dict[str, str] | None = None) -> Any:
    """The HTTP application at /mcp: answers only a Host of loopback or `allowed_hosts` (any port), and no Origin."""
    allowed = ["127.0.0.1", "localhost", "[::1]", *allowed_hosts]
    return build(workspace, service).streamable_http_app(
        host=host, json_response=True, stateless_http=True,
        transport_security=TransportSecuritySettings(allowed_hosts=[*allowed, *(f"{name}:*" for name in allowed)],
                                                     allowed_origins=[]))
