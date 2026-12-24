"""Paper and Live: the closes of Binance's 5-minute index klines (engine.index_klines.SERIES) read from its public REST, each a Kind
of engine.feed, and the `kinds` a run reads. Outside the replay image.

REST's kline of a period is the archive's, but only once it settled: read within the first 20 s after its close it can still
change (docs/plans/premium-index-20261224.zh.md), so it is read from PUBLISHED_NS on. A kline Binance took no sample of, or whose
close is no number, is none, as the import leaves it out (market.index_klines.sound). A request weighs as one of klines and at
most rest_pace.STARTS start a second: every contract's kline closes at the same moment."""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal, InvalidOperation
import functools
import urllib.parse

from engine import feed, index_klines, klines, rest_pace
from engine.config import MINUTE_NS, MetricsRhythm
from engine.metrics import OpenInterest

PUBLISHED_NS = MINUTE_NS
EXACT = Decimal(1).scaleb(-index_klines.SCALE)


class IndexCloses(feed.Kind):
    fields, needed = ("close",), "close"
    past_start_ns = 1
    published_ns, page = PUBLISHED_NS, 499  # at most 41 hours, at weight 2
    limit = "the request weight this process keeps to"

    def __init__(self, series: index_klines.Series, proxy_url: str | None, get: Callable = klines.get_json):
        super().__init__(MetricsRhythm(index_klines.STEP_NS, 0, index_klines.VISIBLE_NS))
        self.series, self.name, self.type_name, self.words = series, series.name, series.type_name, series.words
        self.get = functools.partial(get, proxy_url=proxy_url, paced=False)  # paced by `reserve`

    def url(self, instrument_id: str, first: int, last: int) -> str:
        """The request of the klines closing at `first` to `last`."""
        query = {self.series.parameter: instrument_id.split("-PERP.")[0], "interval": index_klines.INTERVAL,
                 "startTime": (first - index_klines.STEP_NS) // klines.NS_PER_MS, "endTime": last // klines.NS_PER_MS - 1,
                 "limit": (last - first) // index_klines.STEP_NS + 1}
        return f"{klines.REST_BASE}/fapi/v1/{self.series.path}?{urllib.parse.urlencode(query)}"

    def read(self, instrument_id, ts_event, wanted):
        return self.read_many(instrument_id, ts_event, ts_event).get(ts_event, {})

    def read_many(self, instrument_id, first, last):
        return {int(row[0]) * klines.NS_PER_MS + index_klines.STEP_NS: {"close": exact(row[4], self.series.signed) if int(row[8]) else None}
                for row in self.get(self.url(instrument_id, first, last))}

    def reserve(self, wanted, rows=1, **waiting):
        return rest_pace.reserve(self.url("", index_klines.STEP_NS, rows * index_klines.STEP_NS), **waiting)

    def preread_ns(self, contracts):
        return contracts * 2 * MINUTE_NS // rest_pace.WEIGHT_PER_MINUTE + MINUTE_NS

    def custom(self, instrument_id, ts_event, found):
        return None if found["close"] is None else index_klines.custom(self.series, instrument_id, found["close"], ts_event)


def exact(text: str, signed: bool) -> Decimal | None:
    """A close at SCALE decimals; None for no number, one with more or, unless `signed`, one not above 0."""
    try:
        value = Decimal(text)
        return value.quantize(EXACT) if value == value.quantize(EXACT) and (signed or value > 0) else None
    except InvalidOperation:
        return None


def kinds(rhythm: str, proxy_url: str | None) -> dict[str, feed.Kind]:
    """{custom data type: Kind} of what a Paper or Live run serves from REST, in the order a replay streams rows due at once
    (engine.run.STREAM_TYPES); `rhythm` is the open interest's the source declares."""
    return {kind.type_name: kind for kind in (OpenInterest(rhythm, proxy_url), *(
        IndexCloses(series, proxy_url) for series in index_klines.SERIES.values()))}
