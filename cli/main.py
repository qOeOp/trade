"""The product command line (`cli.main`): noun verb subcommands that print JSON; each command's
--help states its contract.

    uv run --frozen python -m cli.main <noun> <verb> [options] [-- runner arguments]

A ledger is named by `--ledger`: a profile file path, or a profile name in the ledger profile
directory (`TRADE_LEDGER_HOME`, default ~/.local/share/trade/ledgers); without it, the active
research ledger. A market directory is named by `--market` the same way; without it, the active
market profile in the profile directory. Runner arguments (window and instrument scope) follow `--`.

A result is one JSON object on stdout. A refusal is one JSON object on stderr with exit 1: code,
message, missing, expected, write_status (not_written, written or unknown; when unknown, rerun the
same command, a Paper start with the refusal's operation_id as --op-id, or read what landed as next_actions say) and
next_actions, the commands that supply what is missing. A Live refusal (engine/live_errors.py)
prints in the same shape, not_written with no next_actions: a `live` command refuses before it writes, and the
Live page's own effects, keyed by request ID, answer the page instead. A command that changes the
ledger commits it locally and returns without publishing: the ledger service under compose publishes what
origin lacks every 5 minutes, and `ledger publish` publishes at once. Each command's --help states its
arguments and their conditions, what it writes and what it returns; every refusal code and its repairs are in
the catalogue (shared/refusals.py; a live command's: engine/live_errors.py).
"""

from __future__ import annotations

import argparse
import os
import sys
import textwrap

from cli import (candidate_commands, ledger_commands, live_commands, market_commands, paper_commands,
                 replay_commands, research_commands)
from cli.common import RUNNER_EPILOG, Parser, _print
from engine.live_errors import LiveRefusal
from shared import pools
from shared.errors import Refusal
from shared.version import product_version


# Each group declares its nouns (with their help) and commands (cli.common.Command), in --help order.
GROUPS = (ledger_commands, candidate_commands, research_commands, replay_commands, market_commands, paper_commands,
          live_commands)
NOUNS = {noun: text for group in GROUPS for noun, text in group.NOUNS.items()}
COMMANDS = [command for group in GROUPS for command in group.COMMANDS]


# The same for every command: each code, its message and repairs come from the catalogue at run time.
REFUSES = ("a coded refusal on stderr, exit 1 (code, message, missing, next_actions); every code and its repairs: "
           "shared/refusals.py (a live command's: engine/live_errors.py)")


def _contract(writes: str, returns: str) -> str:
    """A command's contract in its --help: what it writes and returns, and how it refuses (REFUSES)."""
    return "\n".join(textwrap.fill(text, 100, initial_indent=f"{label:<9}", subsequent_indent=" " * 9)
                     for label, text in (("writes", writes), ("returns", returns), ("refuses", REFUSES)))


def build_parser() -> Parser:
    parser = Parser(prog="python -m cli.main", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"trade-research {product_version()}")
    nouns = parser.add_subparsers(dest="noun", required=True, parser_class=Parser)
    verbs = {noun: nouns.add_parser(noun, help=text, description=text).add_subparsers(
        dest="verb", required=True, parser_class=Parser) for noun, text in NOUNS.items()}
    for command in COMMANDS:
        notes = command.epilog  # a one-paragraph note is wrapped here; a formatted one keeps its lines
        notes = textwrap.fill(notes, 100) if notes and "\n" not in notes else notes
        epilog = "\n\n".join(part for part in (_contract(*command.contract), notes,
                                                RUNNER_EPILOG if command.runner else None) if part)
        verb = verbs[command.noun].add_parser(command.verb, help=command.help, description=command.help,
                                              epilog=epilog, formatter_class=argparse.RawDescriptionHelpFormatter)
        # the command's own parser words its usage errors (cli.common.Parser.usage_error)
        verb.set_defaults(run=command.run, takes_runner=command.runner, command_parser=verb)
        for add in command.options:
            add(verb)
    return parser


def _dispatch(args, runner_argv: list[str]) -> tuple[dict, int]:
    """(result, exit code) of one parsed command."""
    if runner_argv and not args.takes_runner:
        raise args.command_parser.usage_error(f"{args.noun} {args.verb} takes no runner arguments after --")
    args.runner_argv = runner_argv
    result = args.run(args)
    return result if isinstance(result, tuple) else (result, 0)


def main(argv: list[str] | None = None) -> int:
    """Parse `<noun> <verb> [options] [-- runner arguments]`, run it, print one JSON result."""
    try:
        return _answered(argv)
    finally:
        pools.ANSWER.close()  # what the command held until its answer was written


def _answered(argv: list[str] | None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    runner_argv: list[str] = []
    separated = "--" in argv
    if separated:
        split = argv.index("--")
        argv, runner_argv = argv[:split], argv[split + 1:]
    try:
        args, unrecognized = build_parser().parse_known_args(argv)
        if unrecognized:
            raise args.command_parser.usage_error(f"unrecognized arguments: {' '.join(unrecognized)}", unrecognized,
                                                  separated)
        result, code = _dispatch(args, runner_argv)
    except Refusal as exc:
        shown = exc.as_dict()
        if exc.code == "USAGE_ERROR" and exc.expected is None:  # the handler's own check; the parser's carries its own
            shown["expected"] = args.command_parser.usage_error(exc.message).expected
        _print(sys.stderr, shown)
        return 1
    except LiveRefusal as exc:
        _print(sys.stderr, Refusal(exc.code, exc.message).as_dict())
        return 1
    try:
        _print(sys.stdout, result)
    except BrokenPipeError:  # the reader stopped early (`| head`): the command itself ran
        _quiet_stdout()
    except Refusal as exc:  # rows listed from a file that changed since the command read it: the answer stops there
        _print(sys.stderr, exc.as_dict())
        return 1
    return code


def _quiet_stdout() -> None:
    """Point stdout at devnull, so the interpreter's exit flush does not raise again on a closed pipe."""
    os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def entry() -> int:
    """main() with stdout flushed inside it: a reader that closes the pipe early (`--help | head`, progress lines
    of a long import) ends the command with exit 1 and no traceback, as Python's signal docs recommend."""
    try:
        try:
            return main()
        finally:
            sys.stdout.flush()
    except BrokenPipeError:
        _quiet_stdout()
        return 1


if __name__ == "__main__":
    raise SystemExit(entry())
