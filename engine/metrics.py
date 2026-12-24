"""Paper and Live: open interest and long/short ratios read from Binance's public REST, as the engine.strategy.Metrics
row a replay streams from its export (market.export, the rule binance-metrics-visible-v3) at the same stamps
(docs/plans/binance-metrics-rest-parity.zh.md), one Kind of engine.feed. Outside the replay image: a replay never imports it.

A row describes ts_event, REST's timestamp (the archive's create_time), and reaches the strategy at ts_init,
10 minutes later; a source that declares METRICS = "1-HOUR" gets the row of minute 35 alone, 20 minutes later
(engine.config.METRICS_RHYTHMS, docs/plans/metrics-pool-20261224.zh.md). The export gives the values REST shows, so REST's row of a timestamp is the replay's: open interest
equal, the ratios equal but where the archive's 6 or 8 decimals sit at a tie of REST's 4 (probe 2026-11-15, four
contracts over 27 days: 141 of 31,104 position ratios off by 0.0001, 2 of each account ratio).

No credential: ``futures/data/*`` is public. REST publishes a row 23 to 183 s after its timestamp (probes 2026-10-31
and 2026-11-14), within the 10 minutes the rule allows; Paper and Live read it from PUBLISHED_NS on. A ratio still missing at
ts_init is None, as the archive leaves an empty one.

REST allows an IP 1 000 requests in 5 minutes and a row costs 4; a source following more contracts than its rhythm leaves
requests for is refused as it subscribes (METRICS_OVER_LIMIT, engine.strategy.Subscriptions).
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
import functools
import urllib.parse

from nautilus_trader.model import CustomData, InstrumentId

from engine import feed, klines, rest_pace
from engine.config import METRICS_RHYTHMS, MINUTE_NS
from engine.strategy import Metrics, metrics_data_type

# A row's first read, this long after its timestamp: REST has published it by then (above), and a row it has not yet is
# read again engine.feed.RETRY_NS later. Reading at ts_init instead handed it over a read and a tick late (1 to 2 s,
# 2026-11-15 Paper trial).
PUBLISHED_NS = 4 * MINUTE_NS
EXACT = Decimal("1e-16")  # the export's decimal128(38, 16): a value reads back with 16 places in either mode
# The Metrics field each public endpoint gives, and the endpoint's field holding it.
ENDPOINTS = {"sum_open_interest": ("openInterestHist", "sumOpenInterest"),
             "count_toptrader_long_short_ratio": ("topLongShortAccountRatio", "longShortRatio"),
             "sum_toptrader_long_short_ratio": ("topLongShortPositionRatio", "longShortRatio"),
             "count_long_short_ratio": ("globalLongShortAccountRatio", "longShortRatio")}


def read(instrument_id, ts_event: int, wanted, get: Callable) -> dict:
    """The fields of `wanted` (ENDPOINTS keys) that REST holds for its row stamped ts_event, as exact decimals. An
    endpoint's failure loses its own field only, a second ends the read (each may take the request's whole timeout); it is
    raised where the row's open interest is still wanted."""
    symbol = str(instrument_id).split("-PERP.")[0]
    stamp = ts_event // klines.NS_PER_MS
    found, failure = {}, None
    for name in wanted:
        endpoint, field = ENDPOINTS[name]
        query = {"symbol": symbol, "period": "5m", "startTime": stamp, "endTime": stamp, "limit": 1}
        try:
            rows = get(f"{klines.REST_BASE}/futures/data/{endpoint}?{urllib.parse.urlencode(query)}")
            row = next((row for row in rows if int(row["timestamp"]) == stamp), None)
            if row is not None and row.get(field) not in (None, ""):
                found[name] = Decimal(str(row[field])).quantize(EXACT)
        except Exception as exc:
            if failure:
                break
            failure = exc
    if failure and "sum_open_interest" in wanted and "sum_open_interest" not in found:
        raise failure
    return found


class OpenInterest(feed.Kind):
    """The rows of the rhythm a source declares (METRICS)."""

    name, type_name, words = "metrics", "Metrics", "metrics"
    fields, needed = tuple(ENDPOINTS), "sum_open_interest"
    published_ns, page = PUBLISHED_NS, 500
    limit = "Binance's 1 000 futures/data requests in 5 minutes"

    def __init__(self, rhythm: str, proxy_url: str | None, get: Callable = klines.get_json):
        super().__init__(METRICS_RHYTHMS[rhythm])
        self.get = functools.partial(get, proxy_url=proxy_url)

    def read(self, instrument_id, ts_event, wanted):
        return read(instrument_id, ts_event, wanted, self.get)

    def read_many(self, instrument_id, first, last):
        found: dict[int, dict] = {}
        for name, (endpoint, field) in ENDPOINTS.items():
            query = {"symbol": instrument_id.split("-PERP.")[0], "period": "5m", "startTime": first // klines.NS_PER_MS,
                     "endTime": last // klines.NS_PER_MS, "limit": self.page}
            for row in self.get(f"{klines.REST_BASE}/futures/data/{endpoint}?{urllib.parse.urlencode(query)}"):
                if row.get(field) not in (None, ""):
                    found.setdefault(int(row["timestamp"]) * klines.NS_PER_MS, {})[name] = Decimal(str(row[field])).quantize(EXACT)
        return found

    def reserve(self, wanted, rows=1, **waiting):
        return rest_pace.reserve(klines.REST_BASE, len(wanted), **waiting)

    def preread_ns(self, contracts):
        """A window of the limit for each 1 000 requests past the first."""
        return (contracts * len(ENDPOINTS) - 1) // rest_pace.FUTURES_DATA_PER_5_MINUTES * 5 * MINUTE_NS + MINUTE_NS

    def custom(self, instrument_id, ts_event, found):
        ratios = (found.get(name) for name in self.fields[1:])
        return CustomData(metrics_data_type(instrument_id), Metrics(
            InstrumentId.from_str(instrument_id), found["sum_open_interest"], *ratios, ts_event, ts_event + self.rhythm.visible_ns))
