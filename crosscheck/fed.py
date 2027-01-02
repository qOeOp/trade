"""The rows a run's source received as custom data (open interest and the long/short ratios, engine.metrics; the closes of
Binance's index klines, engine.index_read) against those a replay of it streams, in crosscheck.comparison's terms.

A run records each row it handed its source under the kind's name, and `<name>_unsubscribed` when the source stopped following
a contract (engine.realtime.MarketRows)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_DOWN

from engine import index_klines
from engine.config import METRICS_RHYTHMS, MetricsRhythm, symbol_of, utc_text
from engine.kline_events import LATE_NS
from crosscheck.equity import LISTED, MILLISECOND_NS, amount, text
from crosscheck.rows import Clock

METRICS_VALUES = ("sum_open_interest", "count_toptrader_long_short_ratio", "sum_toptrader_long_short_ratio",
                  "count_long_short_ratio")
VALUES = {"metrics": METRICS_VALUES, **dict.fromkeys(index_klines.SERIES, ("close",))}  # each kind's, in the causes' order
ENDED = "_unsubscribed"
RECORDS = {name + end: name for name in VALUES for end in ("", ENDED)}  # the run's lines to their kind
KINDS = ("missing", "late", "differing")
KEYS = {kind: ("kind", "instrument_id", "ts_event", "wall_ns", *values) for kind, values in VALUES.items()}  # what compare reads


@dataclass(frozen=True)
class Archived:
    """The rows of one kind a replay streams, by contract as asked for (a pool's are never held whole): `rows(symbol)` gives
    [[ts_event, *its VALUES as text or None, ties], ...], each of which reaches the source `visible_ns` after its ts_event."""
    visible_ns: int = 0
    rows: Callable[[str], list[list] | None] = lambda symbol: None


def metrics(opened, market_day: str, symbol: str, low: int, end: int,
            rhythm: MetricsRhythm = METRICS_RHYTHMS["5-MINUTE"]) -> list[list]:
    """The metrics rows of `rhythm` a replay streams of `symbol` from ts_event `low` that reach it before `end`
    (market.export.metrics_rows, the ratios as shown_ratio gives them), as Archived holds them; `ties` holds {field: text} for
    a position ratio stored exactly at the midpoint of the 4th decimal, rounded half-down, the other value REST may show
    (compare)."""
    from market import export, schema, writers
    rows = export.metrics_rows(opened, market_day, symbol, low // MILLISECOND_NS, None, end // MILLISECOND_NS)
    found = []
    for row in rows:
        stamp = row[0] * MILLISECOND_NS
        if not rhythm.takes(stamp) or stamp + rhythm.visible_ns >= end:
            continue
        stored = dict(zip(schema.METRICS_VALUES, row[1:], strict=True))
        ties: dict[str, str | None] = {}
        for name in METRICS_VALUES[1:]:
            if name not in writers.ACCOUNT_RATIOS and stored[name] is not None:
                down = stored[name].quantize(writers.RATIO_PLACES, ROUND_HALF_DOWN)
                if down != writers.shown_ratio(name, stored[name]):  # half-up and half-down part only at the midpoint
                    ties[name] = text(down)
        found.append([stamp, text(stored[METRICS_VALUES[0]]),
                      *(text(writers.shown_ratio(name, stored[name])) for name in METRICS_VALUES[1:]), ties])
    return found


def index_closes(opened, market_day: str, table: str, symbol: str, low: int, end: int) -> list[list]:
    """The closes of `table` a replay streams of `symbol` from ts_event `low`, the close, that reach it before `end`."""
    from market import export
    opens, closes = export.index_rows(opened, market_day, table, symbol, (low - index_klines.STEP_NS) // MILLISECOND_NS,
                                      end // MILLISECOND_NS)
    return [[at * MILLISECOND_NS + index_klines.STEP_NS, text(Decimal(close).scaleb(-index_klines.SCALE)), {}]
            for at, close in zip(opens.tolist(), closes.tolist(), strict=True)]


def _stored(opened, market_day: str, kind: str, firsts: Mapping[str, int], end: int, rhythm: MetricsRhythm | None) -> Archived:
    """Archived rows of `kind` read from the market contract by contract, each from its instant in `firsts`."""
    if rhythm is not None:
        return Archived(rhythm.visible_ns, lambda symbol: metrics(opened, market_day, symbol, firsts[symbol], end, rhythm))
    return Archived(index_klines.VISIBLE_NS, lambda symbol: index_closes(opened, market_day, kind, symbol, firsts[symbol], end))


def archived(run: Mapping, opened, market_day: str, end: int, rhythm) -> dict[str, Archived]:
    """What a replay streams of each kind the run's source received, per contract from the first row it received. `rhythm`
    gives the metrics' the source declares; it is asked only when the run received some."""
    found = {}
    for kind in VALUES:
        firsts: dict[str, int] = {}
        for row in run.get(kind) or []:
            if row.get("kind") == kind:
                symbol = symbol_of(row["instrument_id"])
                firsts[symbol] = min(row["ts_event"], firsts.get(symbol, end))
        if not firsts:
            continue
        found[kind] = _stored(opened, market_day, kind, firsts, end, rhythm() if kind == "metrics" else None)
    return found


def _followed(arrivals: Iterable[int], unsubscribed: list[int], end: int) -> list[tuple[int, int]]:
    """The spans [from, to) in which a source followed a contract: from each row it received after the previous
    unsubscribe (the first of all included) to the next unsubscribe, or `end`."""
    spans: list[tuple[int, int]] = []
    for at in sorted(arrivals):
        if not spans or at >= spans[-1][1]:
            spans.append((at, min([cut for cut in unsubscribed if cut > at] + [end])))
    return spans


def compare(kind: str, run_rows: Iterable[Mapping], archive: Archived, end: int, clock: Clock | None = None) -> dict[str, dict]:
    """Per contract whose source received rows of `kind` (Live's evidence pack, Paper's journal), those it received against
    those a replay streams, each by the instant it reached the source (ts_event + `visible_ns`), while it followed
    them: from the first it received to its unsubscribe (`<kind>_unsubscribed`, at its wall_ns), and again from the
    first it received after one, up to `end`: {archive, live, missing, late, live_only, differing: {instant: {field:
    [live, archive]}}} ("live" is the run's side, Paper's too). A row due before the unsubscribe and not received
    counts as missing, also one due at a bar close the source unsubscribed on. A row is late by the run's clock less its
    lead (`clock`), as a bar is (comparison.bars, #7056).

    Values are equal as numbers, with one tolerance: a position ratio the archive holds exactly at the midpoint of
    REST's 4th decimal (`ties`: {field: the half-down rounding}, metrics) also agrees at that midpoint's
    other rounding, 0.0001 below the replay's half-up. The archive's 6 places do not say which way REST rounded the
    true value; on 650 such rows of 64,000 (8 contracts, 29 days to 2026-11-14) REST rounded 350 up and 300 down,
    and no rule from the archive's columns reproduced it. No other difference is accepted
    (docs/plans/binance-metrics-rest-parity.zh.md)."""
    live: dict[str, dict[int, Mapping]] = {}
    unsubscribed: dict[str, list[int]] = {}
    for line in run_rows:
        if line.get("kind") == kind + ENDED:
            unsubscribed.setdefault(symbol_of(line["instrument_id"]), []).append(line["wall_ns"])
        elif line["ts_event"] + archive.visible_ns < end:
            live.setdefault(symbol_of(line["instrument_id"]), {})[line["ts_event"] + archive.visible_ns] = line
    result = {}
    for symbol, mine in live.items():
        spans = _followed(mine, unsubscribed.get(symbol, []), end)
        stored = {row[0] + archive.visible_ns: (dict(zip(VALUES[kind], row[1:-1], strict=True)), row[-1])
                  for row in archive.rows(symbol) or ()
                  if any(low <= row[0] + archive.visible_ns < high for low, high in spans)}
        differing = {}
        for at, (row, ties) in stored.items():
            if at in mine:
                fields = {name: [mine[at].get(name), row[name]] for name in VALUES[kind]
                          if amount(mine[at].get(name)) != amount(row[name])
                          and (name not in ties or amount(mine[at].get(name)) != amount(ties[name]))}
                if fields:
                    differing[at] = fields
        late = sorted(at for at, line in mine.items()
                      if isinstance(line.get("wall_ns"), int) and line["wall_ns"] - at > LATE_NS + (clock.lead(at) if clock else 0))
        result[symbol] = {"archive": len(stored), "live": len(mine), "late": late,
                          "missing": sorted(set(stored) - set(mine)), "live_only": sorted(set(mine) - set(stored)),
                          "differing": differing}
    return result


def listed(kind: str, item: Mapping | None) -> dict | None:
    """A contract's comparison of one kind as comparison.json lists it: complete counts, the first LISTED of each."""
    return None if item is None else {
        "archive": item["archive"], "live": item["live"],
        **{f"{name}_{kind}": len(item[name]) for name in (*KINDS, "live_only")},
        **{name: [utc_text(at) for at in item[name][:LISTED]] for name in ("missing", "late", "live_only")},
        "differing": [{"at": utc_text(at), "fields": fields} for at, fields in list(item["differing"].items())[:LISTED]]}
