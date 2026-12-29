"""market_follow: the range market-import keeps, set by the Agent (distribution plan §4.5, decision 12.8).

market-import (`market follow --scope-file`) stays the only writer of the market directory. This tool takes
`market follow`'s own range options, refused as that command refuses them, writes the range to the scope file the
service shares with market-import (read-only there), and runs as a task that watches market-import's status file
until its first round on that range has finished: the task's result is that round's status, an error when the round
was refused or a kind stopped. A cancel or a stop ends only the watch; market-import keeps the range. A later call replaces the range and ends
the earlier call's watch.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from market import scope as ranges
from mcp_service import tools
from shared.errors import Refusal
from shared.files import atomic_write
from shared.refusals import refuse

NAME = "market_follow"
OPTIONS = ("--bar-symbols", "--bars-from", "--symbols", "--metrics-from", "--metrics-pool", "--trades-from")
POLL_SECONDS = 5
PROGRESS_FIELDS = ("through", "next_month", "missing_from", "missing_days", "left")  # market.follow._states
NOTE = ("Imports market data the market does not hold yet, such as other contracts or earlier months: sets the "
        "range the market-import service keeps imported, from now on (it replaces the last one), and runs "
        "as a task: the call answers {task_id, state} at once, task_status shows it waiting for market-import's "
        "next round, task_result that round's status once it has finished (an error when the round was refused or "
        "a kind stopped). The first import of a long range takes hours; task_cancel ends only the wait.")


STATE = "market_import_state"
STATE_TOOL = ("Reads market-import's progress and imports nothing (market_follow widens the range). `scope`: the "
              "range market_follow last wrote (null before any); `status`: market-import's latest round as it wrote it (at, running_since, scope (the range that round imported, also one set in the "
              "deployment's .env), kinds {kind: {scope: {state, ...}}}, next_round, round_refusal, waiting_for, "
              "scope_refusal; null before its first round): whether a range is caught up, lagging or stopped, read "
              "before widening the range.", {"type": "object", "properties": {}, "additionalProperties": False},
              tools.READS)  # (description, input schema, what it does)


def tool(parser: argparse.ArgumentParser) -> tools.Tool:
    """The tool, its schema from `market follow`'s range options in the product `parser` (cli.main.build_parser)."""
    verb = tools._verb_parser(parser, "market", "follow")
    actions = tuple(action for action in verb._actions if set(OPTIONS).intersection(action.option_strings))
    return tools.Tool(NAME, "market", "follow", NOTE, tools._schema(actions, frozenset({"bars_from"})),
                      actions, frozenset(), writes=True, long=True)


class Market:
    """market-import's two files as this service mounts them: `scope` (written here) and `status` (read)."""

    def __init__(self, scope: Path, status: Path, parser: argparse.ArgumentParser) -> None:
        self.scope, self.status = scope, status
        self.watching: dict[str, str] = {}  # the range record (JSON) of the latest call -> its task (server.py)
        self.verb = tools._verb_parser(parser, "market", "follow")

    def range_of(self, tool: tools.Tool, arguments: dict[str, Any]) -> ranges.Scope:
        """The range of one call, refused as `market follow` refuses its options (USAGE_ERROR, MONTH_INVALID,
        EMPTY_SYMBOLS) and when a first day or month names no contract's data; raises jsonschema.ValidationError outside the schema."""
        args = self.verb.parse_args(tools.argv(tool, arguments)[2:])
        # scope_of drops them, so the call would succeed and import neither (#6605).
        idle = [option for option, idle in (("--metrics-from", args.metrics_from and not args.metrics_pool),
                                            ("--trades-from", args.trades_from)) if idle and not args.symbols]
        if idle:
            raise refuse("USAGE_ERROR", f"{' and '.join(idle)} without --symbols would import nothing",
                         missing=("--symbols",), expected="the contracts whose metrics and aggTrades to keep in "
                         "--symbols, or a call without " + " and ".join(idle)
                         + ("; or --metrics-pool, for the pool's metrics" if "--metrics-from" in idle else ""))
        return ranges.scope_of(args.bars_from, args.symbols, args.metrics_from, args.trades_from, args.bar_symbols,
                               args.metrics_pool)

    def work(self, scope: ranges.Scope, stopped: Callable[[], bool]) -> Callable[[], tuple[Any, bool]]:
        """Write `scope`, then the watch: (the first finished round on it, whether it failed)."""
        record = ranges.scope_record(scope)
        written = datetime.now(UTC)
        self.scope.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self.scope, (json.dumps(record, separators=(",", ":")) + "\n").encode())

        def watch() -> tuple[Any, bool]:
            while not stopped():
                if not self._holds(scope):
                    return refuse("TASK_CANCELLED", "a later market_follow call replaced this range").as_dict(), True
                found = self._round(record, written)
                if found is not None:
                    failed = bool(found.get("round_refusal") or found.get("scope_refusal")) or any(
                        entry.get("state") == "stopped" for entries in found.get("kinds", {}).values()
                        for entry in entries.values())
                    return found, failed
                time.sleep(POLL_SECONDS)
            return refuse("TASK_CANCELLED", "stopped waiting for market-import's round; it keeps the new range "
                          "(market_state shows what it holds)").as_dict(), True
        return watch

    def state(self) -> dict:
        """STATE_TOOL's answer: the scope file's record and the status file, each None while missing."""
        found = {}
        for key, path in (("scope", self.scope), ("status", self.status)):
            try:
                found[key] = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                found[key] = None
            except (OSError, ValueError) as exc:  # a write in progress is atomic; this is a damaged file
                raise refuse("MARKET_IMPORT_UNREADABLE", f"market-import's {key} file is not JSON: {exc}",
                             missing=(str(path),)) from exc
        return found

    def progress(self) -> list[str]:
        """A watch's progress, from market-import's status file: whether a round runs, then each kind's contracts with
        their state and how far they hold (through, next_month, missing_from, left)."""
        try:
            status = json.loads(self.status.read_text(encoding="utf-8"))
            lines = [f"market-import round running since {status['running_since']}" if "running_since" in status
                     else f"market-import's last round at {status.get('at')}"
                     + (f", next at {status['next_round']}" if status.get("next_round") else "")]
            if status.get("waiting_for"):
                lines.append(f"market-import waits for its {status['waiting_for']}")
            for kind, entries in status.get("kinds", {}).items():
                for key, entry in entries.items():
                    held = ", ".join(f"{name} {entry[name]}" for name in PROGRESS_FIELDS if entry.get(name))
                    lines.append(f"{kind} {key}: {entry.get('state')}" + (f" ({held})" if held else ""))
            return lines
        except FileNotFoundError:
            return ["market-import has written no status yet"]
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            return [f"market-import's status file is unreadable: {exc}"]

    def _holds(self, scope: ranges.Scope) -> bool:
        try:
            return ranges.read_scope(self.scope) == scope
        except Refusal:
            return False

    def _round(self, record: dict, written: datetime) -> dict | None:
        try:
            status = json.loads(self.status.read_text(encoding="utf-8"))
            if (isinstance(status, dict) and status.get("scope") == record and "running_since" not in status
                    and datetime.fromisoformat(status["at"]) >= written):
                return status
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None
