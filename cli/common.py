"""What every command group shares: the JSON output and refusal forms, argument readers, the parser, the
command declaration and the common options."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
import itertools
import json
import math
from pathlib import Path
from typing import Any

from ledger import db
from ledger.native_reports import Listed
from shared import clock, paths
from shared.errors import Refusal
from shared.refusals import refuse


# Output

# stdout is unbuffered in the service image: each write is one system call, and one of 2 GiB or more is cut short
# without an error (an answer of 3 GiB ended at byte 2,147,479,552 with exit 0, #6277).
PRINTED_PIECE, WRITTEN_AT_ONCE = 2**16, 2**24  # characters
ENCODER = json.JSONEncoder(ensure_ascii=False, indent=2, sort_keys=False, allow_nan=False)


def _jsonable(value):
    if isinstance(value, Listed):
        raise TypeError("Listed rows are printed as a value of the answer's mappings, never inside a list")
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"bytes": len(value)}
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None  # JSON (RFC 8259) has no NaN or infinity
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _lists(value) -> bool:
    return isinstance(value, Listed) or isinstance(value, Mapping) and any(_lists(item) for item in value.values())


def _text(value, pad: str) -> str:
    """`value` as indented JSON, its lines after the first behind `pad` (a string's own line ends are escaped)."""
    return ENCODER.encode(_jsonable(value)).replace("\n", "\n" + pad)


def _pieces(value, pad: str = "", rows: bool = False) -> Iterator[str]:
    """The text one encoding of the whole of `value` gives, in pieces: each Listed row encoded as it is read, and
    beside Listed rows (`rows`) each item of a list as well, so neither the rows nor the text of a long table are
    held."""
    if isinstance(value, Listed) or rows and isinstance(value, (list, tuple)):
        start = "[\n"
        for row in value:
            yield f"{start}{pad}  {_text(row, pad + '  ')}"
            start = ",\n"
        yield "[]" if start == "[\n" else f"\n{pad}]"
    elif _lists(value):
        start = "{\n"
        for key, item in {str(key): item for key, item in value.items()}.items():  # as _jsonable: one key a text
            yield f"{start}{pad}  {ENCODER.encode(key)}: "
            yield from _pieces(item, pad + "  ", True)
            start = ",\n"
        yield f"\n{pad}}}"
    else:
        yield _text(value, pad)


def _print(stream, value) -> None:
    """`value` as indented JSON, written as it is encoded (_pieces) in writes of at most WRITTEN_AT_ONCE."""
    held, size = list[str](), 0
    for piece in itertools.chain(_pieces(value), ("\n", None)):
        if piece is not None:
            held.append(piece)
            size += len(piece)
        if size >= PRINTED_PIECE or piece is None:
            text = "".join(held)
            for start in range(0, len(text), WRITTEN_AT_ONCE):
                stream.write(text[start:start + WRITTEN_AT_ONCE])
            held, size = [], 0
    stream.flush()


# Small argument helpers

def _regular_file(path: str, code: str = "SOURCE_UNREADABLE") -> bytes:
    found = Path(path)
    try:
        if found.is_symlink() or not found.is_file():
            raise OSError("not a regular file")
        return found.read_bytes()
    except OSError as exc:
        raise refuse(code, f"{path} is not a readable regular file", missing=(str(path),)) from exc


def _json_file(path: str, code: str) -> dict:
    data = _regular_file(path, code)
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise refuse(code, f"{path} is not UTF-8 JSON: {exc}", missing=(str(path),)) from exc
    if not isinstance(value, dict):
        raise refuse(code, f"{path} is not a JSON object", missing=(str(path),))
    return value


def _utc_time(text: str) -> datetime:
    try:
        return clock.utc(text)
    except ValueError as exc:
        raise refuse("WINDOW_INVALID", str(exc), expected="UTC as YYYY-MM-DDTHH:MM:SSZ") from exc


def _new_temporary(path: str) -> Path:
    return paths.temporary_path(path, require_new=True)


def research_profile(args) -> db.LedgerProfile:
    """The research ledger --ledger names (default: the active one)."""
    return db.profile(args.ledger, holds="research")


# Parser, command declarations and common options

class Parser(argparse.ArgumentParser):
    """A usage error is USAGE_ERROR whose `expected` is the command's usage line and options (its --help without
    the description and contract), so the rerun needs no --help first."""

    def error(self, message):
        raise self.usage_error(message)

    def usage_error(self, message: str, unrecognized: Sequence[str] = (), separated: bool = True) -> Refusal:
        """`unrecognized`: the arguments the command does not declare; `separated`: the command line had --."""
        declared = self._option_string_actions
        options = {argument.split("=")[0] for argument in unrecognized if argument.startswith("-")}
        bound = "--registration" in declared and "--line" not in declared and "--line" in options
        fields = self.get_default("body_fields")
        named = [option for option in sorted(options) if fields and option[2:].replace("-", "_") in fields()]
        notes = []
        if self.get_default("takes_runner") and not separated and options - {*named, *(["--line"] if bound else [])}:
            notes.append("runner arguments go after --")
        if bound:
            notes.append("this command takes the research line from the registration (--registration), not --line")
        if named:
            notes.append(f"{', '.join(option[2:].replace('-', '_') for option in named)}: goes in the --body JSON, "
                         "not on the command line")
        formatter = self._get_formatter()
        formatter.add_usage(self.usage, self._actions, self._mutually_exclusive_groups)
        for group in self._action_groups:
            formatter.start_section(group.title)
            formatter.add_arguments(group._group_actions)
            formatter.end_section()
        expected = formatter.format_help().strip()
        if self.get_default("takes_runner"):
            expected += "\n\nthen, after the options: " + RUNNER_USAGE
        return refuse("USAGE_ERROR", "; ".join((message, *notes)), expected=expected)


Option = Callable[[Any], object]  # a parser or a mutually exclusive group


@dataclass(frozen=True)
class Command:
    """One command, declared once: its noun and verb, help line, --help contract (what it writes and what it
    returns; how it refuses is the same for every command, cli.main.REFUSES), options, handler (args -> result,
    or (result, exit code)) and notes for its --help (prerequisites not about one option, behavior); a `runner`
    command takes runner arguments after `--` (args.runner_argv)."""
    noun: str
    verb: str
    help: str
    contract: tuple[str, str]
    options: tuple[Option, ...]
    run: Callable[[argparse.Namespace], dict | tuple[dict, int]]
    epilog: str | None = None
    runner: bool = False


def command(run: Callable[[argparse.Namespace], dict | tuple[dict, int]], noun: str, verb: str, help: str,
            contract: tuple[str, str], *options: Option, epilog: str | None = None,
            runner: bool = False) -> Command:
    """One row of a group's COMMANDS table (the --help order): `run` handles `noun verb`."""
    return Command(noun, verb, help, contract, options, run, epilog, runner)


def option(*flags: str, **settings) -> Option:
    """An option of a command: `add_argument`'s arguments."""
    return lambda parser: parser.add_argument(*flags, **settings)


def one_of(*options: Option, required: bool = False) -> Option:
    """Mutually exclusive options."""
    def add(parser):
        group = parser.add_mutually_exclusive_group(required=required)
        for item in options:
            item(group)
    return add


LEDGER = option("--ledger", help="ledger profile file or name (default: the active ledger)")
PAPER = option("--ledger", help="Paper database profile file or name (default: the one Paper database profile)")
MARKET = option("--market", help="market profile file or name (default: the active market profile in the profile "
                                 "directory)")
# db.read_as_of refuses a malformed ref INVALID_REF, one it cannot find UNKNOWN_REF (#4179): said once, here.
AT = option("--at", help="ledger commit or branch (default: the head); refused INVALID_REF when malformed, "
                         "UNKNOWN_REF when not found")
OUTPUT = option("--output", required=True, help="new directory under the temporary root")


def market_day(required: bool = False, default: str = "head") -> Option:
    return option("--market-day", required=required,
                  help="market day, YYYY-MM-DD, or head for the newest day" + ("" if required else f" (default: {default})"))


MARKET_DAY = market_day()


def _count(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"must be a whole number of at least 1, got {text!r}")
    return int(text)


CANDIDATE_HELP = "candidate as ID@N (strategy ID and revision)"
CANDIDATE = option("--candidate", required=True, help=CANDIDATE_HELP)
RUNTIME_HELP = "runtime image tag or digest; a tag resolves to its digest"
RUNTIME_DEFAULT_HELP = RUNTIME_HELP + " (default: the main tag)"
EXECUTION_DEFAULT_HELP = RUNTIME_HELP + " (default: the exec-main tag, the execution image Paper and Live run)"
RUNNER_REQUIRED = "-- --start T [--trade-start T] --end T (--symbols SYMBOL ... | --universe pool)"
RUNNER_USAGE = RUNNER_REQUIRED + " [the other runner arguments --help lists]"
RUNNER_EPILOG = """runner arguments after -- (engine/README.md):
  --symbols SYMBOL ... | --universe pool   Binance symbols such as BTCUSDT, or every universe member among the
                                           contracts this deployment's market holds (not every listed contract)
  --start T --trade-start T --end T        UTC ISO-8601 with Z on the minute grid, start <= trade-start < end;
                                           --trade-start defaults to --start
  --lifecycle-bundle lifecycle-<day>       optional lifecycle bundle of the market day
  --execution bars|quotes                  the execution environment (default bars); quotes drives matching and
                                           the native liquidation with the exported best bid/ask; it needs
                                           --initial-margin and --maintenance-margin
  --initial-margin R --maintenance-margin R   decimal rates, 0 < maintenance <= initial < 1
  --starting-balance USDT                  the account's starting balance (default 100000); runs with different
                                           balances are not comparable
  --leverage N                             the account's leverage, an integer from 1 to 125 (default 3); part of
                                           the effective configuration
  --trade-ticks                            quotes only: export every stored aggregate trade as custom data for the
                                           strategy's subscribe_data(DataType("TradeTick", metadata={"instrument_id":
                                           ...})); native subscribe_trades is TRADES_NOT_SERVED (signal input; trades
                                           never match); a trading month without trades is TRADES_MISSING
  --metrics                                export the stored open interest and long/short ratios as custom
                                           data (engine.metrics_data_type, through subscribe_data), each row
                                           10 minutes after its create_time; a trading month not imported is
                                           METRICS_MISSING (days without rows in an imported one, or in one a contract
                                           did not trade in or that ends before its first stored minute, are a
                                           limitation), and an
                                           image older than the option refuses it
  --kline-flow                             export the trade count, quote volume and taker buys of the klines longer than a
                                           minute as custom data, each right after its kline
                                           (subscribe_data(DataType("BinanceBar", metadata={"bar_type": ...})) after
                                           subscribe_bars; on_historical_data for the warm-up's); a period not imported to
                                           the end of a month read is KLINE_FLOW_MISSING, a single kline without them a
                                           limitation of the result
  --premium-index                          export the close of each of Binance's 5-minute premium index klines as custom data
                                           (subscribe_data(DataType("PremiumIndex", metadata={"instrument_id": ...}))), each
                                           5 minutes after that close; a trading month not imported is PREMIUM_INDEX_MISSING
                                           (days without rows in an imported one are a limitation)
  --index-price                            likewise the closes of Binance's 5-minute index price klines
                                           (DataType("IndexPrice", ...)); a trading month not imported is INDEX_PRICE_MISSING"""
