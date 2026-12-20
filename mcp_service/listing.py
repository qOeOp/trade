"""The research tools as JSON (`python -m mcp_service.listing`): what the entry image lists before the services run.

The entry image is small and holds no product code, so its tool list is this file, made from the same registry
(`tools.registry`) when the images are built (distribution plan §4.2, §5.2): no second list written by hand.
"""

from __future__ import annotations

import json
import sys

from cli.main import COMMANDS, build_parser
from mcp_service import market, skills, tasks, tools


def listing() -> list[dict]:
    description, schema, writes = skills.TOOL
    return [*({"name": tool.name, "description": tool.description, "input_schema": tool.schema, "writes": tool.writes}
              for tool in tools.registry(COMMANDS, build_parser()).values()),
            *({"name": name, "description": description, "input_schema": schema, "writes": writes}
              for name, (description, schema, writes) in tasks.TOOLS.items()),
            {"name": "skill_read", "description": description, "input_schema": schema, "writes": writes},
            *({"name": tool.name, "description": tool.description, "input_schema": tool.schema, "writes": True}
              for tool in [market.tool(build_parser())])]


def main() -> int:
    json.dump(listing(), sys.stdout, ensure_ascii=False, sort_keys=True, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
