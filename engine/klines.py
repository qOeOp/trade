"""Binance's public USD-M klines as native bars, and its funding-rate history as native settlements: the history Paper
and Live read at their start (engine.warmup_venue).

No credential: ``fapi/v1/klines``, ``fapi/v1/fundingRate`` and ``fapi/v1/fundingInfo`` are public, as the market's
archives are. A kline becomes a ``{id}-{period}-LAST-EXTERNAL`` bar stamped at its close time (its open plus the
period, less 1 ms), as the market export and a replay's history are (engine.warmup). A settlement becomes the update a
replay streams for it (engine.warmup.funding_update): the endpoint answers the monthly archives' times, jitter
included, and rates (probed on BTCUSDT 2025-10: all 93 equal), which the market stores.
"""
from __future__ import annotations

import functools
import gzip
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal

from nautilus_trader.model import Bar, Price, Quantity

from engine import binance_ban, rest_pace, warmup

REST_BASE = "https://fapi.binance.com"
LIMIT = 499  # klines per request: the most that weighs 2 (engine.rest_pace.kline_weight), a sixth of 1 500's 10 per row
FUNDING_LIMIT = 1000  # Binance's most settlements per request, for all contracts at once: 840 were stamped the same millisecond
# (2027-01-01 and 02, 00:00 UTC), and a page must hold two times to go on. One contract's are read rest_pace.FUNDING_ROWS at a time.
INTERVALS = {"1-MINUTE": "1m", "3-MINUTE": "3m", "5-MINUTE": "5m", "15-MINUTE": "15m", "30-MINUTE": "30m",
             "1-HOUR": "1h", "2-HOUR": "2h", "4-HOUR": "4h", "6-HOUR": "6h", "8-HOUR": "8h", "12-HOUR": "12h",
             "1-DAY": "1d"}
NS_PER_MS = 1_000_000
# A terms read that fails for a passing reason (a dropped connection, 429, a 5xx) is sent again, at most this many times
# in all, after 1 s, then 2 s; another 4xx (a ban among them) is not.
TERMS_READ_ATTEMPTS = 3


@functools.cache
def _opener(proxy_url: str | None) -> urllib.request.OpenerDirector:
    """One opener a proxy, shared by the reads' threads: building one loads the CA certificates into a new TLS context,
    which took a quarter of a pool warm-up's CPU on the release host (#4143)."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({"https": proxy_url, "http": proxy_url}
                                                                   if proxy_url else {}))


def get_json(url: str, proxy_url: str | None, timeout: float = 10, paced: bool = True, heard=None):
    """Nothing is sent before the end of a ban Binance gave the host (engine.binance_ban). `paced` False: the caller counted
    the read already (engine.rest_pace.reserve). `heard` gets the answer's headers."""
    if (banned := binance_ban.left(url)) > 0:
        raise urllib.error.URLError(f"not sent: {banned:.0f} s of a Binance ban are left")
    if paced:
        rest_pace.take(url)
    try:
        # Compressed: exchangeInfo, read every engine.delisting.POLL_SECONDS, is 55 kB instead of 1.2 MB.
        with _opener(proxy_url).open(urllib.request.Request(url, headers={"Accept-Encoding": "gzip"}),
                                     timeout=timeout) as response:
            body = response.read()
        if heard is not None:
            heard(response.headers)
        return json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)
    except urllib.error.HTTPError as exc:
        binance_ban.record(url, exc.code, exc.headers.get("Retry-After") if exc.headers is not None else None)
        raise
    except http.client.HTTPException as exc:  # a cut or garbled answer: to its callers the network, as a dropped connection
        raise urllib.error.URLError(f"{type(exc).__name__}: {exc}") from exc


def rows(instrument_id, period: str, first_open_ns: int, last_open_ns: int, proxy_url: str | None, get=get_json,
         base: str | None = None) -> list[list]:
    """Binance's `period` kline rows of `instrument_id` that open in [first_open_ns, last_open_ns], ascending, as it
    answers them, LIMIT a page. `base`: the REST origin (REST_BASE, production, when None; a Live run's environment:
    engine.live_venue.VENUES)."""
    symbol = str(instrument_id).split("-PERP.")[0]
    step = warmup.period_ns(period)
    found: list[list] = []
    start = first_open_ns
    while start <= last_open_ns:
        limit = min(LIMIT, (last_open_ns - start) // step + 1)
        query = {"symbol": symbol, "interval": INTERVALS[period], "startTime": start // NS_PER_MS,
                 "endTime": last_open_ns // NS_PER_MS, "limit": limit}
        page = get(f"{base or REST_BASE}/fapi/v1/klines?{urllib.parse.urlencode(query)}", proxy_url)
        found.extend(row for row in page if start <= int(row[0]) * NS_PER_MS <= last_open_ns)
        if len(page) < limit:
            break
        start = int(page[-1][0]) * NS_PER_MS + step
    return found


def to_bars(instrument_id, period: str, found: list[list], last_close_ns: int, precisions: tuple[int, int]) -> list[Bar]:
    """Kline rows (rows) as bars stamped at their close, with the contract's price and size precisions; a row that
    closes after `last_close_ns` is left out."""
    kind = warmup.bar_type(instrument_id, period)
    price, size = precisions
    result: list[Bar] = []
    for row in found:
        stamp = int(row[6]) * NS_PER_MS
        if stamp > last_close_ns:
            continue
        o, h, low, c = (Price.from_str(f"{Decimal(value):.{price}f}") for value in row[1:5])
        result.append(Bar(kind, o, h, low, c, Quantity.from_str(f"{Decimal(row[5]):.{size}f}"), stamp, stamp))
    return result


def last_open(period: str, last_close_ns: int) -> int:
    """The open of the last `period` kline that closes at or before `last_close_ns`."""
    return last_close_ns + warmup.MILLISECOND_NS - warmup.period_ns(period)


def bars(instrument_id, period: str, first_open_ns: int, last_close_ns: int, precisions: tuple[int, int],
         proxy_url: str | None, get=get_json, base: str | None = None) -> list[Bar]:
    """The `period` klines of `instrument_id` that open at or after `first_open_ns` and close at or before
    `last_close_ns`, ascending, as bars with the contract's price and size precisions (rows, to_bars)."""
    return to_bars(instrument_id, period, rows(instrument_id, period, first_open_ns, last_open(period, last_close_ns),
                                               proxy_url, get, base), last_close_ns, precisions)


def settlements(instrument_id, at_ns: int, count: int, proxy_url: str | None, get=get_json,
                base: str | None = None) -> list:
    """The last `count` funding settlements of `instrument_id` at or before `at_ns`, ascending, as native updates;
    fewer when Binance holds fewer. With only an end time, the endpoint answers the latest settlements up to it."""
    symbol = str(instrument_id).split("-PERP.")[0]
    found: list = []
    end_ms = at_ns // NS_PER_MS
    while len(found) < count:
        asked = min(rest_pace.FUNDING_ROWS, count - len(found))
        query = {"symbol": symbol, "endTime": end_ms, "limit": asked}
        rows = get(f"{base or REST_BASE}/fapi/v1/fundingRate?{urllib.parse.urlencode(query)}", proxy_url)
        page = sorted((int(row["fundingTime"]), str(row["fundingRate"])) for row in rows
                      if int(row["fundingTime"]) <= end_ms)
        found[:0] = [warmup.funding_update(instrument_id, at * NS_PER_MS, rate) for at, rate in page[-asked:]]
        if len(page) < asked:
            break
        end_ms = page[0][0] - 1
    return found


def all_settlements(start_ms: int, end_ms: int, proxy_url: str | None, get=get_json,
                    base: str | None = None, symbol: str | None = None) -> dict[str, dict[int, str]]:
    """Every contract's settlements, or `symbol`'s alone, stamped in [start_ms, end_ms]: {symbol: {fundingTime ms: rate}}. Without a symbol
    the endpoint answers all contracts' in time order, at most FUNDING_LIMIT rows a page (2026-12-03 probe: 75 hours of
    822 contracts in 18 pages, the same rows a per-symbol read gives); the next page starts at the last time read."""
    found: dict[str, dict[int, str]] = {}
    limit = rest_pace.FUNDING_ROWS if symbol else FUNDING_LIMIT
    while True:
        query = {**({"symbol": symbol} if symbol else {}), "startTime": start_ms, "endTime": end_ms, "limit": limit}
        rows = get(f"{base or REST_BASE}/fapi/v1/fundingRate?{urllib.parse.urlencode(query)}", proxy_url)
        for row in rows:
            found.setdefault(str(row["symbol"]), {})[int(row["fundingTime"])] = str(row["fundingRate"])
        if len(rows) < limit:
            return found
        last = int(rows[-1]["fundingTime"])
        if last == start_ms:
            raise ValueError(f"Binance's funding-rate page at {start_ms} holds one time only; it cannot be paged")
        start_ms = last


def funding_intervals(proxy_url: str | None, get=get_json, base: str | None = None) -> dict[str, int]:
    """Every listed contract's funding interval now, in nanoseconds (``fapi/v1/fundingInfo``). Binance changes it
    between 1, 4 and 8 hours and settles at its multiples from the epoch (2026-11-15 probe: every trading perpetual's
    next funding time, and every settlement in the last 500 of ten contracts, changes included). The endpoint listed
    every trading perpetual in that probe; one it leaves out has Binance's default, 8 hours (the caller's)."""
    return {row["symbol"]: int(row["fundingIntervalHours"]) * 3600 * 1_000_000_000
            for row in get(f"{base or REST_BASE}/fapi/v1/fundingInfo", proxy_url)}


def symbol(instrument_id) -> str:
    return str(instrument_id).split("-PERP.")[0]


def contracts(proxy_url: str | None, base: str | None = None) -> list[dict]:
    """Binance's public fapi/v1/exchangeInfo contract rows now, which Paper reads for its waiting entries, as Live
    reads its contract for each entry (engine.paper_terms.entries), and both for a delisting (engine.delisting.Poll). `base`: as for rows."""
    for attempt in range(1, TERMS_READ_ATTEMPTS + 1):
        try:
            answer = get_json(f"{base or REST_BASE}/fapi/v1/exchangeInfo", proxy_url)
            break
        except OSError as exc:
            status = getattr(exc, "code", None)  # an HTTP status (urllib.error.HTTPError), else a connection failure
            if attempt == TERMS_READ_ATTEMPTS or isinstance(status, int) and 400 <= status < 500 and status != 429:
                raise
            time.sleep(attempt)
    return answer["symbols"]


def contract(rows: list[dict], instrument_id) -> dict:
    """The row of `instrument_id` among Binance's contract rows (contracts)."""
    found = [row for row in rows if row["symbol"] == symbol(instrument_id)]
    if len(found) != 1:
        raise ValueError(f"Binance has no unique USD-M instrument {symbol(instrument_id)}")
    return found[0]
