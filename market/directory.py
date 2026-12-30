"""The market directory as a whole: a new one and its profile, the checks a bar import must leave standing, and what a
cutover into this version archives of the one a deployment holds (deploy/generation.py). Its files: market.files."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from market import files, schema, sources
from shared import clock, paths, profiles
from shared.refusals import refuse


def data_tests(market: files.Market, rule: str) -> list[str]:
    """The three member and terms checks a bar import must leave standing, the newest members recorded under the
    universe rule `rule`; the names of those it fails."""
    months = pa.Table.from_batches(list(files.read_table(market, None, "universe_month")), schema.TABLES["universe_month"].schema)
    if not months.num_rows:
        return []
    failed = []
    latest = pc.max(months.column("month")).as_py()
    newest = months.filter(pc.equal(months.column("month"), pa.scalar(latest, pa.date32())))
    members = sorted(set(newest.column("symbol").to_pylist()))
    eve = clock.day_ms(latest) - sources.DAY
    traded = set()
    for batch in files.read_table(market, None, "bar", members, eve, eve + sources.DAY):
        minute = pa.array(batch.column("ts_open").to_numpy(zero_copy_only=False) % 60_000 == 0)
        last = batch.filter(pc.and_(pc.and_(pc.equal(batch.column("price_type"), "LAST"),
                                            pc.greater(batch.column("volume"), 0)), minute))
        traded.update(last.column("symbol").to_pylist())
    # Counted by rows: a member listed under two rules is two rows and one traded symbol, and fails.
    rows = newest.column("symbol").to_pylist()
    if len(rows) != len({symbol for symbol in rows if symbol in traded}):
        failed.append("universe_members_traded_on_the_eve")
    # A member's terms are stored, or computed from its stored minutes (market.instrument.inferred): it has LAST bars
    # on the eve of a month it is a member of.
    untermed = set(months.column("symbol").to_pylist())
    for batch in files.read_table(market, None, "instrument", sorted(untermed)):
        untermed -= set(batch.column("symbol").to_pylist())
    for month in sorted({month for month, symbol in zip(months.column("month").to_pylist(),
                                                         months.column("symbol").to_pylist(), strict=True)
                         if symbol in untermed}):
        at = clock.day_ms(month) - sources.DAY
        for batch in files.read_table(market, None, "bar", sorted(untermed), at, at + sources.DAY):
            untermed -= set(batch.filter(pc.equal(batch.column("price_type"), "LAST")).column("symbol").to_pylist())
    if untermed:
        failed.append("universe_members_have_terms")
    if set(newest.column("universe_rule").to_pylist()) != {rule}:
        failed.append("universe_rule_is_recorded")
    return failed


# The version line whose cutover builds every deployment's market directory anew, whatever its universe rule: raised to
# a new line whose import stores months a market already holds differently (#5095: v0.7 stitches 1-minute klines from
# both archives with REST settling them, #5091 and #5096). A deployment that skips this line keeps its market.
REBUILT_LINE = "v0.7"


def stale(root: Path, rule: str, line: str) -> bool:
    """Whether a cutover into version line `line`, whose universe rule is `rule`, builds the market directory `root`
    anew: its members were recorded under another rule, or `line` is REBUILT_LINE and it holds members or bars (a
    market of one bar month records no members yet, #5125)."""
    recorded = {found for path in sorted((root / "universe_month").glob("*.parquet"))
                for found in pq.read_table(path, columns=["universe_rule"]).column("universe_rule").to_pylist()}
    return bool(recorded - {rule}) or (line == REBUILT_LINE and (bool(recorded) or any((root / "bar").glob("*.parquet"))))


def retired(root: Path) -> list[Path]:
    """What the market directory `root` holds that this version neither reads nor writes, which a cutover that keeps the
    directory archives (deploy/generation.py): a table an earlier version stored, or stored as a directory a month where
    this one keeps a file, then whole: two tables' month directories have the same names."""
    kept = {*schema.TABLES, "instrument.parquet", "lock"}
    return [child for child in sorted(root.iterdir()) if not child.name.startswith(".")
            and (child.name not in kept or restored(child))]


def restored(folder: Path) -> bool:
    """Whether `folder` is a table this version still stores, as an earlier one did: archived, market import builds it anew."""
    return (folder.name in schema.TABLES and schema.TABLES[folder.name].layout == "pool" and folder.is_dir()
            and any(files.MONTH.fullmatch(item.name) and item.is_dir() for item in folder.iterdir()))


# A new market


def init_market(name: str, root: Path, kind: str) -> dict:
    """An empty market directory (its lock alone: the first import writes the first file) and its profile
    {name, holds: market, kind, root} in the profile directory."""
    if not isinstance(name, str) or not profiles.NAME.fullmatch(name) or kind not in profiles.KINDS:
        raise refuse("INVALID_NAME", "the profile name or kind is malformed", missing=(str(name), str(kind)))
    root = Path(root).expanduser().absolute()
    path = profiles.new_file(name)
    markets = [value for value in profiles.entries().values() if value.get("holds") == "market"]
    active = [value for value in markets if value.get("kind") == "active" and value.get("root")]
    if kind == "active" and active:
        raise refuse("MARKET_EXISTS", "an active market directory already exists; there is only one",
                     missing=(active[0]["root"],))
    if kind == "active" and (paths.inside(root, paths.REPOSITORY) or paths.is_temporary(root)):
        raise refuse("ISOLATION_BREACH",
                     "the active market directory lies outside the source checkout and temporary roots",
                     missing=(str(root),))
    if kind != "active" and any(paths.inside(root, Path(value["root"])) for value in active):
        raise refuse("ISOLATION_BREACH", f"{root} is the active market's directory; use another",
                     missing=(str(root),))
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise refuse("MARKET_EXISTS", f"{root} is not an empty directory", missing=(str(root),))
    try:
        root.mkdir(parents=True, exist_ok=True)
    except (FileExistsError, NotADirectoryError):
        raise refuse("MARKET_EXISTS", f"{root} or a parent is a file or a broken link", missing=(str(root),)) from None
    (root / "lock").touch()
    files.sync_dir(root)
    profile = {"name": name, "holds": "market", "kind": kind, "root": str(root)}
    profiles.private_write(path, profile)
    return {**profile, "profile": str(path)}
