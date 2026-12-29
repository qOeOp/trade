"""Runner arguments (`registration.runner_inputs`, `registration.container_runner_args`): what registration and replay
do with the runner arguments they are given; and the busiest day of the export a runner reads (`busiest_day`).
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping
from pathlib import Path

from engine import config
from market.tracks import TICKS, TRACKS
from runtime.container import UNSIZED_TICKS
from shared import clock
from shared.refusals import refuse


# Runner arguments inside the container. The replay entry writes the strategy, execution binding,
# output and market options itself and mounts the inputs at fixed container paths, so registration and
# every replay probe the same effective configuration (no host path enters it).
RESERVED_RUNNER_OPTIONS = ("--strategy-file", "--strategy-class", "--strategy-sha256", "--execution-binding",
                           "--output", "--describe", "--market-root", "--market-day")
# Read by the entry, not passed to the runner as given: `--universe pool` selects the universe (the entry
# then passes the runner `--universe` with the membership file it wrote), `--symbols` the contracts.
ENTRY_OPTIONS = ("--universe", "--symbols", "--lifecycle-bundle")
# Read by the entry and never passed on: `--trade-ticks` exports the stored aggregate trades as TradeTicks, which
# the runner streams for every contract whose receipt counts them. `--metrics` is read by the entry (it exports
# the stored metrics) and passed on: the runner then requires them, and an image without it refuses the option.
ENTRY_FLAGS = ("--trade-ticks",)
MARKET_ROOT, MEMBERSHIP = "/inputs/market", "/inputs/membership.json"


def require_unreserved(runner_argv: list[str]) -> None:
    """RUNNER_OPTION_RESERVED when the runner arguments name an option the replay entry writes itself."""
    reserved = sorted({option for value in runner_argv if (option := value.split("=", 1)[0]) in RESERVED_RUNNER_OPTIONS})
    if reserved:
        raise refuse("RUNNER_OPTION_RESERVED", "the replay entry writes " + ", ".join(reserved) + " itself",
                     missing=tuple(reserved))


def container_runner_args(runner_argv: list[str], inputs: Mapping) -> tuple[list[str], list[tuple[Path, str, bool]]]:
    """(runner arguments with the inputs at their container paths, the read-only input mounts)."""
    require_unreserved(runner_argv)
    argv, skipping = [], False
    for value in runner_argv:
        option = value.split("=", 1)[0]
        if value in ENTRY_FLAGS:
            skipping = False
            continue
        if option in ENTRY_OPTIONS:
            skipping = "=" not in value
            continue
        if skipping and not value.startswith("--"):
            continue
        skipping = False
        argv.append(value)
    symbols = list(inputs.get("symbols") or (inputs.get("identity") or {}).get("symbols") or ())
    argv += ["--market-root", MARKET_ROOT, "--market-day", inputs["identity"]["market_day"],
             "--universe", MEMBERSHIP]
    if symbols:
        argv += ["--symbols", *symbols]
    return argv, [(Path(inputs["root"]), MARKET_ROOT, True), (Path(inputs["membership_file"]), MEMBERSHIP, True)]


# engine.parse_window and the runner's selection flags

class _RunnerParser(argparse.ArgumentParser):
    def error(self, message):
        raise refuse("USAGE_ERROR", f"runner arguments: {message}",
                     expected="--start T --end T [--trade-start T], --symbols S... or --universe pool, and the other "
                              "runner arguments the command's --help lists")


def runner_inputs(runner_argv: list[str]) -> dict:
    """Window (UTC ns), selection, lifecycle bundle and tracks (market.tracks) from existing runner flags. Like the runner's own
    parser, no option is read from an abbreviation, and the contracts are chosen explicitly. Refuses an option the replay
    entry writes itself and a window out of order before anything is exported (#4961)."""
    require_unreserved(runner_argv)
    parser = _RunnerParser(add_help=False, allow_abbrev=False)
    scope = parser.add_mutually_exclusive_group(required=True)  # as `paper start` declares them
    scope.add_argument("--symbols", nargs="+")
    scope.add_argument("--universe", choices=("pool",))
    parser.add_argument("--lifecycle-bundle")
    parser.add_argument("--trade-ticks", action="store_true")
    # The rest is the runner's, parsed with its own options (no abbreviations, no help): refused here before registration fixes it.
    for action in config.build_parser()._actions:
        if action.dest != "help" and action.option_strings[0] not in parser._option_string_actions:
            action.required = action.required and action.dest not in ("market_root", "market_day")  # the entry writes these
            parser._add_action(action)
    known = parser.parse_args(runner_argv)
    if known.trade_ticks and known.execution != "quotes":
        # In the bar environment a market order fills at once at the previous bar's close, so an order a trade
        # prompts mid-minute would fill at a price up to 59 seconds older than the trade.
        raise refuse("TRADE_TICKS_NEED_QUOTES", "--trade-ticks needs --execution quotes", missing=("--execution",))
    try:
        start, trade_start, end = (clock.moment_ns(clock.utc(text)) if text else None
                                   for text in (known.start, known.trade_start, known.end))
    except ValueError as exc:
        raise refuse("WINDOW_INVALID", f"runner arguments: {exc}", expected="UTC as YYYY-MM-DDTHH:MM:SSZ") from exc
    window = {"start": start, "trade_start": start if trade_start is None else trade_start, "end": end}
    if start is not None and end is not None and not start <= (trade_start or start) < end:
        raise refuse("WINDOW_INVALID", "runner arguments: the window needs --start <= --trade-start < --end",
                     missing=("--start", "--trade-start", "--end"), expected="--start <= --trade-start < --end")
    # The runner's own reading of the values (leverage, balance, margins, window grid), with stand-in inputs: refused by
    # the image it would read as an unusable image (#6605).
    inputs = {"root": MARKET_ROOT, "membership_file": MEMBERSHIP, "identity": {"market_day": "2000-01-01"},
              "symbols": sorted(set(known.symbols or ("ANY",)))}
    try:
        config.parse_configuration(["--describe", *container_runner_args(runner_argv, inputs)[0]])
    except config.Refusal as exc:
        raise refuse("WINDOW_INVALID" if exc.code.startswith("WINDOW") else "USAGE_ERROR",
                     f"runner arguments: {exc}") from exc
    selection: dict[str, list[str] | bool] = {"symbols": list(known.symbols)} if known.symbols else {"universe": True}
    streamed = {"quote": known.execution == "quotes", "trade": known.trade_ticks, **dict.fromkeys(known.tracks or (), True)}
    return {"window": window, "selection": selection, "lifecycle_bundle": known.lifecycle_bundle,
            "tracks": tuple(name for name in TRACKS if streamed.get(name))}


DAY_NS = 86_400 * 10**9


def busiest_day(inputs: Mapping, tracks: tuple[str, ...]) -> int:
    """The most quotes and trade ticks the exported `inputs` (market_inputs) hold in one UTC day, every contract's
    together: what the native stage holds whole (engine.run.market_events). 0 when `tracks` has neither, UNSIZED_TICKS
    when the export holds none of them. A file inside one day counts by its footer, one across days by its stamps."""
    if TICKS.isdisjoint(tracks):
        return 0
    import numpy as np
    import pyarrow as arrow
    import pyarrow.parquet as parquet
    days: dict[int, int] = {}
    for symbol in inputs["symbols"]:
        for path in (path for name in TICKS for path in (Path(inputs["root"]) / symbol).rglob(f"data/{name}s/*/*.parquet")):
            with parquet.ParquetFile(path) as file:
                at, groups = file.schema_arrow.get_field_index("ts_init"), range(file.metadata.num_row_groups)
                stamps = [file.metadata.row_group(group).column(at).statistics for group in groups]
                ends = {value // DAY_NS for found in stamps for value in (found.min_raw, found.max_raw)}
                if len(ends) == 1:
                    counted = [(ends.pop(), file.metadata.num_rows)]
                else:
                    read = file.read(columns=["ts_init"]).column(0).cast(arrow.int64()).to_numpy()
                    counted = list(zip(*np.unique(read // DAY_NS, return_counts=True), strict=True))
            for day, rows in counted:
                days[int(day)] = days.get(int(day), 0) + int(rows)
    return max(days.values(), default=UNSIZED_TICKS)
