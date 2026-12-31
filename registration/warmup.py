"""What a source's declared WARMUP says of its inputs before it runs: the klines imported on demand it reads
(`declared_klines`); the closing segments a registration's grid candidates' declared WARMUP leaves untraded or short (#5437),
which `registration add` reports before any run, from dates alone (ledger.lines.warmup_reach), refusing nothing; and the klines a
source declares that the market has yet to import, which no replay is recorded without (`require_klines`)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, timedelta

from ledger import lines
from registration import seams
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


def declared_klines(identity: Mapping, sources: Iterable[tuple[bytes, str]]) -> frozenset[str]:
    """The intervals beyond market.klines.PREPARED whose klines the `sources` (source, entry class) declare in their WARMUP,
    as the image `identity` names reads it: what registration.inputs.market_inputs takes as `klines`."""
    from market import klines
    declared = {period for source, entry_class in sources
                for period in seams.current.declared_warmup(dict(identity), source, entry_class)}
    return frozenset(interval for interval, period in klines.PERIODS.items()
                     if period in declared and interval not in klines.PREPARED)


def closing_warmup(line: Mapping, identity: dict, market, parsed: Mapping,
                   sources: Mapping[str, tuple[bytes, str]]) -> list[dict]:
    """Per grid candidate (`sources`: ref -> (source, entry class)), the segments of the line's closing history test
    its declared WARMUP, read on the registration's image, leaves untraded or short (ledger.lines.warmup_reach on the
    market's days at the line's market day, the runner window's warm-up and its inputs' coverage start), as
    [{candidate, segments}], those with none left out; {candidate, unread (a refusal's code)} when it cannot be read.
    A warning before the candidates are run (#5437): it refuses nothing."""
    try:
        source = seams.current.market(market)
        day = source.resolve_day(str(line["market_day"]))
        first_day, latest = source.days(day)
        covered = lines.inputs_covered(parsed,
                                       seams.coverage(source, day), listed=True)
    except Refusal as exc:
        return [{"candidate": ref, "unread": exc.code} for ref in sources]
    window = parsed["window"]
    warmup = timedelta(microseconds=((window["trade_start"] or 0) - (window["start"] or 0)) // 1000)
    found = []
    for ref, (code, entry_class) in sources.items():
        try:
            declared = seams.current.declared_warmup(identity, code, entry_class)
        except Refusal as exc:
            found.append({"candidate": ref, "unread": exc.code})
            continue
        segments = lines.warmup_reach(date.fromisoformat(line["dev_start"]), date.fromisoformat(line["dev_end"]),
                                      first_day, latest + timedelta(days=1), covered, warmup, declared)
        if segments:
            found.append({"candidate": ref, "segments": segments})
    return found


def require_klines(identity: Mapping, source: bytes, entry_class: str, inputs: Mapping, window: Mapping) -> None:
    """KLINE_INTERVAL_NOT_HELD while the market has not imported a month of klines the source declares, from its history at the
    trading start on. The runner refuses only an interval the export holds nowhere, and would trade without those months'."""
    from engine import warmup
    if not (unimported := inputs.get("klines_unimported")):
        return
    for period, count in seams.current.declared_warmup(dict(identity), source, entry_class).items():
        months = unimported.get(warmup.INTERVALS.get(period), [])
        if not months:
            continue
        first = warmup.history_range(window["trade_start"], period, count)[0] // 1_000_000
        if missing := [month.isoformat()[:7] for month in months if clock.day_ms(clock.next_month(month)) > first]:
            interval = warmup.INTERVALS[period]
            raise refuse("KLINE_INTERVAL_NOT_HELD", f"the market has not imported the {interval} klines of {', '.join(missing)}, which the "
                         "source declares; market follow imports them when it keeps the interval (its status names klines caught_up), else "
                         f"`market import-klines --month YYYY-MM --intervals {interval}`", missing=tuple(missing))
