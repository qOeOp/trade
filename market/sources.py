"""Binance public USD-M perpetual sources (`market.fetch_archive`, `market.monthly_archives`,
`market.rest_klines`, `market.rest_funding`, `market.rest_exchange_info`).

Only data.binance.vision archives (each checked against the `.CHECKSUM` published beside it) and
the public `fapi` market endpoints are read; no account, key or private endpoint. Values stay the
exchange's decimal strings here; `market.store` scales them exactly. Every market refusal is a
`shared.errors.Refusal` with its catalogued code.
"""

from __future__ import annotations

import atexit
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
import hashlib
import http.client
import json
import math
from pathlib import Path
import re
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ElementTree
import zipfile


from engine.config import SYMBOL
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


ARCHIVE = "https://data.binance.vision/"
LISTING = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
REST = "https://fapi.binance.com"
UM = "data/futures/um"
DAY = 86_400_000
KINDS = ("klines", "markPriceKlines", "fundingRate")
KIND_OF = {"LAST": "klines", "MARK": "markPriceKlines"}
MINUTE = 60_000
STEP_MS = {"1m": MINUTE, "3m": 3 * MINUTE, "5m": 5 * MINUTE, "15m": 15 * MINUTE, "30m": 30 * MINUTE,
           "1h": 60 * MINUTE, "2h": 120 * MINUTE, "4h": 240 * MINUTE, "6h": 360 * MINUTE, "8h": 480 * MINUTE,
           "12h": 720 * MINUTE, "1d": DAY}  # Binance's kline intervals of a UTC day's divisors
KLINE_COLUMNS = ("open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume",
                 "count", "taker_buy_volume", "taker_buy_quote_volume", "ignore")
COLUMNS = ("open_time", "open", "high", "low", "close", "volume", "close_time")
# Binance publishes a day's archive the next day: a missing day that closed fewer days ago than this may be late or
# briefly unreachable, so market.follow tries it every round.
SETTLE_DAYS = 3
MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])\Z")
_S3 = "{http://s3.amazonaws.com/doc/2006-03-01/}"


def check_symbol(symbol) -> str:
    if not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol):
        raise refuse("SOURCE_SHAPE", f"{symbol!r} is not an exchange contract code", missing=(str(symbol),))
    return symbol


# HTTP

class _NotPublished(Exception):
    pass


_LOCAL = threading.local()
ATTEMPTS = 8
DOWNLOAD_BYTES = 1 << 20


def _connection(host: str) -> http.client.HTTPSConnection:
    """One kept-alive connection per thread and host: an import opens thousands of requests, and a
    new socket for each exhausts the ephemeral ports (Errno 49)."""
    pool = getattr(_LOCAL, "connections", None)
    if pool is None:
        pool = _LOCAL.connections = {}
    if host not in pool:
        pool[host] = http.client.HTTPSConnection(host, timeout=60)
    return pool[host]


def _drop(host: str) -> None:
    connection = getattr(_LOCAL, "connections", {}).pop(host, None)
    if connection is not None:
        connection.close()


@atexit.register
def _close() -> None:
    """A process (the CLI's, an import's pool worker) closes its kept-alive connections as it exits."""
    for host in list(getattr(_LOCAL, "connections", {})):
        _drop(host)


def _get(url: str, path: Path | None = None, patient: bool = True, longest: float = math.inf) -> bytes:
    """GET with backoff on throttling, server errors and dropped connections. 404 is _NotPublished,
    400 from REST is SOURCE_UNKNOWN_SYMBOL, exhaustion is SOURCE_UNREACHABLE. With `path`, a 200 body
    goes to that file in bounded chunks instead of memory. Not `patient`: Binance's rate limits (403, 418,
    429) are SOURCE_UNREACHABLE at once, not waited out. With `longest`, so is a 403 (it may be for good:
    Binance refuses some regions) and any answer whose waits would pass that many seconds in all."""
    parts = urllib.parse.urlsplit(url)
    target = parts.path + (f"?{parts.query}" if parts.query else "")
    delay, waited = 1.0, 0.0
    for attempt in range(ATTEMPTS):
        try:
            connection = _connection(parts.netloc)
            connection.request("GET", target, headers={"User-Agent": "trade-market/2"})
            response = connection.getresponse()
            status, headers = response.status, response.headers
            if path is not None and status == 200:
                body = b""
                with path.open("wb") as stream:
                    while chunk := response.read(DOWNLOAD_BYTES):
                        stream.write(chunk)
                if response.length:  # a sized read of a body cut short ends without an error
                    raise http.client.IncompleteRead(b"", response.length)
            else:
                body = response.read()
            if response.will_close:
                _drop(parts.netloc)
        except (OSError, http.client.HTTPException) as exc:
            _drop(parts.netloc)
            if attempt == ATTEMPTS - 1:
                raise refuse("SOURCE_UNREACHABLE", f"{url}: {exc}", missing=(url,)) from exc
            time.sleep(delay)
            delay = min(delay * 2, 60)
            continue
        if status == 200:
            return body
        if status == 404:
            raise _NotPublished(url)
        if status == 400 and url.startswith(REST):
            raise _bad_request(url, body)
        # 403 (WAF), 418 and 429 are Binance's rate limits: wait them out.
        throttled = status in (403, 418, 429)
        retry_after = headers.get("Retry-After")
        wait = max(delay, float(retry_after) if retry_after and retry_after.isdigit()
                   else 60.0 * 2 ** attempt if throttled else delay)
        waited += wait
        if not (throttled or status in (500, 502, 503, 504)) or attempt == ATTEMPTS - 1 or (
                throttled and not patient) or waited > longest or status == 403 and longest < math.inf:
            raise refuse("SOURCE_UNREACHABLE", f"{url}: HTTP {status}", missing=(url,))
        time.sleep(wait)
        delay = min(delay * 2, 60)
    raise AssertionError("unreachable")


UNKNOWN_SYMBOL_CODES = (-1121, -4144)  # Binance's "Invalid symbol." and "Invalid pair."


def _bad_request(url: str, body: bytes) -> Refusal:
    """HTTP 400 from the public endpoints: SOURCE_UNKNOWN_SYMBOL only for Binance's errors that say the
    contract is unknown; any other rejection is a malformed request, SOURCE_SHAPE."""
    try:
        found = json.loads(body)
    except ValueError:
        found = None
    code = found.get("code") if isinstance(found, dict) else None
    detail = found.get("msg") if isinstance(found, dict) else body[:200].decode("utf-8", "replace")
    if code in UNKNOWN_SYMBOL_CODES:
        return refuse("SOURCE_UNKNOWN_SYMBOL", f"{url}: the public endpoint does not know the contract ({detail})",
                      missing=(url,))
    return refuse("SOURCE_SHAPE", f"{url}: HTTP 400 {code} {detail}", missing=(url,))


# Archives (market.fetch_archive, market.monthly_archives)

def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verified(target: Path, checksum: Path) -> bool:
    try:
        return _sha256(target) == checksum.read_text().split()[0].lower()
    except (OSError, IndexError):
        return False


def _cached(cache_root: Path, key: str) -> tuple[Path, Path]:
    """Where the cache keeps an archive and its .CHECKSUM."""
    target = Path(cache_root) / key
    return target, target.with_name(target.name + ".CHECKSUM")


def fetch_archive(cache_root: Path, key: str) -> Path:
    """market.fetch_archive: one monthly or daily archive, copied to disk in bounded chunks and checked
    against its published SHA-256 before it enters the cache."""
    target, checksum = _cached(cache_root, key)
    if _verified(target, checksum):
        return target
    partial = target.with_name(target.name + ".part")
    url = ARCHIVE + urllib.parse.quote(key)
    try:
        expected = _get(url + ".CHECKSUM")
        published = expected.split()[0].decode("ascii", errors="replace") if expected.split() else ""
        if not re.fullmatch(r"[0-9a-fA-F]{64}", published):
            raise refuse("CHECKSUM_MISMATCH", f"{key}: invalid .CHECKSUM", missing=(key,))
        target.parent.mkdir(parents=True, exist_ok=True)
        _get(url, partial)
        digest = _sha256(partial)
        if digest != published.lower():
            raise refuse("CHECKSUM_MISMATCH", f"{key}: SHA-256 {digest} differs from its .CHECKSUM {published}",
                         missing=(key,))
        checksum_partial = checksum.with_name(checksum.name + ".part")
        checksum_partial.write_bytes(expected)
        checksum_partial.replace(checksum)
        partial.replace(target)
    except _NotPublished as exc:
        raise refuse("ARCHIVE_NOT_PUBLISHED", f"{key} is not published", missing=(key,)) from exc
    finally:
        partial.unlink(missing_ok=True)
    return target


def published(cache_root: Path, key: str) -> Path | None:
    """fetch_archive, None for an archive Binance has not published."""
    try:
        return fetch_archive(cache_root, key)
    except Refusal as exc:
        if exc.code != "ARCHIVE_NOT_PUBLISHED":
            raise
        return None


def forget(cache_root: Path, key: str) -> None:
    """Drop an archive and its .CHECKSUM from the cache."""
    for path in _cached(cache_root, key):
        path.unlink(missing_ok=True)


def republished(cache_root: Path, key: str) -> bool | None:
    """None when the cache never held `key`; else whether Binance has published another checksum for it since (the
    stale copy is then dropped). An archive no longer published has not changed."""
    _, checksum = _cached(cache_root, key)
    if not checksum.is_file():
        return None
    try:
        remote = _get(ARCHIVE + urllib.parse.quote(key) + ".CHECKSUM").split()
    except _NotPublished:
        return False
    if remote and remote[0].decode("ascii", errors="replace").lower() != checksum.read_text().split()[0].lower():
        forget(cache_root, key)
        return True
    return False


def refresh(cache_root: Path, symbol: str, month: str, held: dict[str, date | None]) -> bool:
    """Drop the cached archives of the contract's `month` (YYYY-MM), its days' included, that Binance has published another
    checksum of since (`republished`); whether there was one. `held`: {interval: the first day the market does not hold}
    of the klines asked for (1m: the marks and the funding too). A held day's own archive stays: it shows where
    a stored row came from (store._as_daily), and another one would contradict it."""
    root, changed = Path(cache_root) / UM, False
    for interval, first in held.items():
        found = [path for kind in ("klines", "markPriceKlines") for frequency in ("monthly", "daily") for path in sorted(
            (root / frequency / kind / check_symbol(symbol) / interval).glob(f"*-{month}*.zip.CHECKSUM"))
            if frequency == "monthly" or first is None or path.name.removesuffix(".zip.CHECKSUM")[-10:] >= first.isoformat()]
        if interval == "1m":
            found += sorted((root / "monthly" / "fundingRate" / check_symbol(symbol)).glob(f"*-{month}.zip.CHECKSUM"))
        for checksum in found:
            key = checksum.relative_to(cache_root).as_posix().removesuffix(".CHECKSUM")
            changed = bool(republished(cache_root, key)) or changed
    return changed


def fetch_all(cache_root: Path, keys: list[str]) -> list[Path]:
    if not keys:
        return []
    with ThreadPoolExecutor(max(1, min(4, len(keys)))) as pool:
        return list(pool.map(lambda key: fetch_archive(cache_root, key), keys))


def _listed(prefix: str, node: ElementTree.Element | None) -> str:
    """The text of one listing entry (a Key or a CommonPrefixes Prefix); an entry without text is no key."""
    if node is None or not node.text:
        raise refuse("SOURCE_SHAPE", f"the archive listing {prefix} holds an entry without a key",
                     missing=(prefix,))
    return node.text


def _listing(prefix: str, *, delimiter: str | None) -> tuple[list[str], list[str]]:
    keys: list[str] = []
    prefixes: list[str] = []
    marker = ""
    while True:
        query = {"prefix": prefix, "marker": marker}
        if delimiter:
            query["delimiter"] = delimiter
        try:
            root = ElementTree.fromstring(_get(f"{LISTING}?{urllib.parse.urlencode(query)}"))
        except _NotPublished as exc:
            raise refuse("SOURCE_UNREACHABLE", f"the archive listing {prefix} is not reachable",
                         missing=(prefix,)) from exc
        page_keys = [_listed(prefix, node) for node in root.iter(f"{_S3}Key")]
        page_prefixes = [_listed(prefix, node.find(f"{_S3}Prefix")) for node in root.iter(f"{_S3}CommonPrefixes")]
        keys += page_keys
        prefixes += page_prefixes
        if root.findtext(f"{_S3}IsTruncated") != "true":
            return keys, prefixes
        # A truncated page continues after its marker, else after its own last entry; one with neither cannot continue.
        marker = root.findtext(f"{_S3}NextMarker") or (page_keys or page_prefixes or [""])[-1]
        if not marker:
            raise refuse("SOURCE_SHAPE",
                         f"the archive listing {prefix} is truncated with no entry to continue from", missing=(prefix,))


def archive_symbols() -> list[str]:
    """Every contract code with monthly USD-M kline archives, delisted ones included."""
    _, prefixes = _listing(f"{UM}/monthly/klines/", delimiter="/")
    return sorted(prefix.rstrip("/").rsplit("/", 1)[1] for prefix in prefixes)


def _stem(frequency: str, kind: str, symbol: str, interval: str | None) -> str:
    folder = f"{UM}/{frequency}/{kind}/{symbol}/" + (f"{interval}/" if interval else "")
    return folder + (f"{symbol}-{interval}-" if interval else f"{symbol}-{kind}-")


def period(key: str) -> str:
    """'YYYY-MM' or 'YYYY-MM-DD' of an archive key."""
    stem = key.rsplit("/", 1)[1].removesuffix(".zip")
    parts = stem.split("-")
    daily = len(parts) >= 3 and len(parts[-1]) == 2 and len(parts[-2]) == 2 and len(parts[-3]) == 4
    return "-".join(parts[-3:]) if daily else "-".join(parts[-2:])


def _check_series(kind: str, symbol: str, interval: str | None) -> None:
    if kind not in KINDS or (kind == "fundingRate") != (interval is None) or (
            interval is not None and interval not in STEP_MS):
        raise refuse("SOURCE_SHAPE", f"archive kind {kind!r} with interval {interval!r} is no published series",
                     missing=(str(kind),))
    check_symbol(symbol)


def _published_zips(listed: list[str]) -> list[str]:
    """The zips of a listing published with their .CHECKSUM: Binance sometimes lists a zip whose checksum answers 404,
    which a fetch by name counts as unpublished too."""
    held = set(listed)
    return [key for key in listed if key.endswith(".zip") and key + ".CHECKSUM" in held]


def kline_key(frequency: str, kind: str, symbol: str, interval: str, period: str) -> str:
    """The archive key of a kline-shaped series' month (`frequency` monthly, YYYY-MM) or UTC day (daily, YYYY-MM-DD)."""
    return f"{_stem(frequency, kind, check_symbol(symbol), interval)}{period}.zip"


def monthly_archives(cache_root: Path, kind: str, symbol: str, interval: str | None,
                     months: list[str]) -> dict[str, Path]:
    """market.monthly_archives: {month: verified path} for the published monthly archives among `months`.

    A few months (an append) are fetched by their known names, an unpublished one answering 404;
    many months are found with one listing of the series instead of one request each.
    """
    _check_series(kind, symbol, interval)
    if not isinstance(months, list) or any(not isinstance(month, str) or not MONTH.fullmatch(month) for month in months):
        raise refuse("SOURCE_SHAPE", f"months {months!r} are not YYYY-MM", missing=("months",))
    stem = _stem("monthly", kind, symbol, interval)
    if len(months) > 3:
        listed, _ = _listing(stem, delimiter=None)
        out = {period(key) for key in _published_zips(listed)}
        wanted = [month for month in months if month in out]
        return dict(zip(wanted, fetch_all(cache_root, [f"{stem}{month}.zip" for month in wanted]), strict=True))
    found = {month: published(cache_root, f"{stem}{month}.zip") for month in months}
    return {month: path for month, path in found.items() if path is not None}


def daily_archives(cache_root: Path, kind: str, symbol: str, days: list[str], interval: str = "1m") -> dict[str, Path]:
    """{day: verified path} of the published daily kline archives of `interval` among `days` (YYYY-MM-DD), found by
    one listing per month."""
    _check_series(kind, symbol, interval)
    stem = _stem("daily", kind, symbol, interval)
    wanted = set(days)
    keys = []
    for month in sorted({day[:7] for day in wanted}):
        listed, _ = _listing(stem + month, delimiter=None)
        keys += [key for key in _published_zips(listed) if period(key) in wanted]
    keys = sorted(set(keys))
    return dict(zip([period(key) for key in keys], fetch_all(cache_root, keys), strict=True))


def csv_bytes(path: Path) -> bytes:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != 1:
            raise refuse("SOURCE_SHAPE", f"{path}: expected one CSV, found {names}", missing=(str(path),))
        return archive.read(names[0])


def funding_rows(path: Path) -> list[tuple[int, str]]:
    """(funding_time, rate) of a monthly fundingRate archive (calc_time, interval hours, rate)."""
    rows = []
    for line in csv_bytes(path).decode().splitlines():
        if not line or line.startswith("calc_time"):
            continue
        cells = line.split(",")
        if len(cells) != 3 or not cells[0].isdigit():
            raise refuse("SOURCE_SHAPE", f"{path}: {line!r} is no funding row", missing=(str(path),))
        rows.append((int(cells[0]), cells[2]))
    return rows


# Public REST (market.rest_klines, market.rest_funding, market.rest_exchange_info)

_THROTTLE = threading.Lock()
answered: Callable[[], None] = lambda: None  # called after each answer: `paper compare`'s progress (paper.compare)
_NEXT_REST: dict[str, float] = {}  # by Binance limit: time.monotonic() from which its next request may start
# Seconds a request holds back the next one on the same Binance limit, whichever path asks, in one process (an import
# divides the pace among its workers). Each limit is the IP's, shared with the open Paper and Live runs, each of which may
# take half of the first three (engine.rest_pace): beside one at its full pace,
REST_INTERVAL = 0.1  # per request weight: 600 of the 2400 a minute, which leaves other readers as much
FUNDING_INTERVAL = 1.25  # 240 of fundingRate's 500 requests in 5 minutes that ask for 200 rows or fewer
FUNDING_PAGE_INTERVAL = 6.0  # 50 of its 100 that ask for more (engine.rest_pace.FUNDING_ROWS, #7029)
METRICS_INTERVAL = 0.6  # 500 of futures/data's 1000 requests in 5 minutes
# Rows a request asks for at most: 499 klines weigh 2, 1500 weigh 10 (engine.rest_pace.kline_weight).
PAGE = {"/fapi/v1/klines": 499, "/fapi/v1/markPriceKlines": 499, "/fapi/v1/fundingRate": 1000}
FUNDING_ROWS = 200  # of one contract; all contracts' need the full page, 840 rows of one millisecond (rest_funding_all)


def _rest(path: str, params: dict, patient: bool = True):
    from engine.rest_pace import kline_weight  # not in the replay image, where analysis scripts import this module
    limit, interval = (("fundingRate", FUNDING_INTERVAL) if path == "/fapi/v1/fundingRate" and params["limit"] <= FUNDING_ROWS else
                       ("fundingRate pages", FUNDING_PAGE_INTERVAL) if path == "/fapi/v1/fundingRate" else
                       ("futures/data", METRICS_INTERVAL) if path.startswith("/futures/data/") else
                       ("weight", REST_INTERVAL * kline_weight(params["limit"])))
    with _THROTTLE:
        wait = _NEXT_REST.get(limit, 0.0) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _NEXT_REST[limit] = time.monotonic() + interval
    try:
        body = _get(f"{REST}{path}?{urllib.parse.urlencode(params)}", patient=patient)
        answered()
        return json.loads(body)
    except _NotPublished as exc:
        raise refuse("SOURCE_UNREACHABLE", f"{path} answered 404", missing=(path,)) from exc
    except ValueError as exc:
        raise refuse("SOURCE_SHAPE", f"{path} did not answer JSON", missing=(path,)) from exc


def rest_klines(price_type: str, symbol: str, interval: str, start_ms: int, end_ms: int,
                now_ms: int | None = None, patient: bool = True) -> list[tuple]:
    """market.rest_klines: closed klines with open_time in [start_ms, end_ms) from the public endpoint,
    (open_time, open, high, low, close, volume, close_time, quote_volume, count, taker_buy_volume,
    taker_buy_quote_volume) with decimal strings (KLINE_COLUMNS' order)."""
    if price_type not in KIND_OF or interval not in STEP_MS or not isinstance(start_ms, int) \
            or not isinstance(end_ms, int) or start_ms >= end_ms or _off_grid(start_ms, interval) \
            or _off_grid(end_ms, interval):
        raise refuse("SOURCE_SHAPE",
                     f"rest_klines({price_type!r}, {interval!r}, {start_ms}, {end_ms}) is no closed-kline request",
                     missing=("interval",))
    check_symbol(symbol)
    path = "/fapi/v1/klines" if price_type == "LAST" else "/fapi/v1/markPriceKlines"
    now = int(time.time() * 1000) if now_ms is None else now_ms
    rows, cursor = [], start_ms
    while cursor < end_ms:
        page = _rest(path, {"symbol": symbol, "interval": interval, "startTime": cursor, "endTime": end_ms - 1,
                            "limit": min(PAGE[path], (end_ms - cursor) // STEP_MS[interval])}, patient)
        if not isinstance(page, list):
            raise refuse("SOURCE_SHAPE", f"{path} for {symbol} did not answer a list", missing=(symbol,))
        if not page:
            break
        for item in page:
            if not isinstance(item, list) or len(item) < 11 or _off_grid(int(item[0]), interval):
                raise refuse("SOURCE_SHAPE", f"{path} for {symbol}: {item!r} is no kline row", missing=(symbol,))
            if int(item[0]) < end_ms and int(item[6]) < now:
                rows.append((int(item[0]), *(str(value) for value in item[1:6]), int(item[6]), *(str(value) for value in item[7:11])))
        following = int(page[-1][0]) + STEP_MS[interval]  # the next kline's open: none is left past end_ms
        if following <= cursor:
            break
        cursor = following
    return rows


def traded_days(symbol: str, start_ms: int, end_ms: int) -> set[date]:
    """The UTC days in [start_ms, end_ms) on which `symbol` traded, by Binance's public daily klines: the last one counts
    while it is open; none of a contract Binance no longer knows."""
    try:
        rows = rest_klines("LAST", symbol, "1d", start_ms, end_ms, now_ms=end_ms + 1, patient=False)
    except Refusal as exc:
        if exc.code != "SOURCE_UNKNOWN_SYMBOL":
            raise
        return set()
    return {clock.ms_day(row[0]) for row in rows if Decimal(row[5]) > 0}


def _off_grid(ms: int, interval: str) -> bool:
    return ms % STEP_MS[interval] != 0


def rest_index_klines(kind: str, parameter: str, symbol: str, interval: str, start_ms: int, end_ms: int,
                      patient: bool = True) -> list[tuple[str, str, str]]:
    """(open_time, close, count) as texts of the klines opening in [start_ms, end_ms), the open one among them, of a series market.index_klines registers, `parameter` what
    its endpoint calls the contract; none of a contract Binance no longer knows. Each request asks for at most 499 rows (weight 2), a UTC day's in one; an answer shorter than asked for is the last."""
    path, step, rows, cursor = f"/fapi/v1/{kind}", STEP_MS[interval], [], start_ms
    while cursor < end_ms:
        left = -(-(end_ms - cursor) // step)
        limit = min(PAGE["/fapi/v1/klines"], left)
        try:
            page = _rest(path, {parameter: check_symbol(symbol), "interval": interval, "startTime": cursor, "endTime": end_ms - 1,
                                "limit": limit}, patient)
        except Refusal as exc:
            if exc.code != "SOURCE_UNKNOWN_SYMBOL":
                raise
            return []
        if not isinstance(page, list) or any(not isinstance(item, list) or len(item) < 9 for item in page):
            raise refuse("SOURCE_SHAPE", f"{path} for {symbol} did not answer klines", missing=(symbol,))
        rows += [(str(item[0]), str(item[4]), str(item[8])) for item in page]
        if limit == left or len(page) < limit:
            break
        if not isinstance(page[-1][0], int) or page[-1][0] < cursor:
            raise refuse("SOURCE_SHAPE", f"{path} for {symbol}: a page of {limit} ends at {page[-1][0]!r}", missing=(symbol,))
        cursor = page[-1][0] + step
    return rows


def rest_funding(symbol: str, start_ms: int, end_ms: int, patient: bool = True) -> list[tuple[int, str]]:
    """market.rest_funding: (funding_time_ms, rate) settled in [start_ms, end_ms), in settlement order."""
    if not isinstance(start_ms, int) or not isinstance(end_ms, int) or start_ms >= end_ms:
        raise refuse("SOURCE_SHAPE", f"funding interval [{start_ms}, {end_ms}) is empty", missing=("interval",))
    check_symbol(symbol)
    rows, cursor = [], start_ms
    while cursor < end_ms:
        page = _rest("/fapi/v1/fundingRate", {"symbol": symbol, "startTime": cursor, "endTime": end_ms - 1,
                                              "limit": FUNDING_ROWS}, patient)
        if not isinstance(page, list):
            raise refuse("SOURCE_SHAPE", f"fundingRate for {symbol} did not answer a list", missing=(symbol,))
        if not page:
            break
        for item in page:
            if not isinstance(item, dict) or "fundingTime" not in item or "fundingRate" not in item:
                raise refuse("SOURCE_SHAPE", f"fundingRate for {symbol}: {item!r} lacks its time or rate",
                             missing=(symbol,))
            if start_ms <= int(item["fundingTime"]) < end_ms:
                rows.append((int(item["fundingTime"]), str(item["fundingRate"])))
        if len(page) < FUNDING_ROWS:
            break
        following = int(page[-1]["fundingTime"]) + 1
        if following <= cursor:
            break
        cursor = following
    return rows


def rest_funding_all(start_ms: int, end_ms: int, patient: bool = True) -> dict[str, list[tuple[int, str]]]:
    """Every contract's (funding_time_ms, rate) settled in [start_ms, end_ms), in settlement order: without a symbol
    `/fapi/v1/fundingRate` answers all contracts in time order (engine.klines.all_settlements)."""
    if not isinstance(start_ms, int) or not isinstance(end_ms, int) or start_ms >= end_ms:
        raise refuse("SOURCE_SHAPE", f"funding interval [{start_ms}, {end_ms}) is empty", missing=("interval",))
    found: dict[str, dict[int, str]] = {}
    cursor = start_ms
    while cursor < end_ms:
        page = _rest("/fapi/v1/fundingRate", {"startTime": cursor, "endTime": end_ms - 1,
                                              "limit": PAGE["/fapi/v1/fundingRate"]}, patient)
        if not isinstance(page, list):
            raise refuse("SOURCE_SHAPE", "fundingRate did not answer a list", missing=("fundingRate",))
        if not page:
            break
        for item in page:
            if not isinstance(item, dict) or "symbol" not in item or "fundingTime" not in item or "fundingRate" not in item:
                raise refuse("SOURCE_SHAPE", f"fundingRate: {item!r} lacks its symbol, time or rate",
                             missing=("fundingRate",))
            at = int(item["fundingTime"])
            if start_ms <= at < end_ms:
                found.setdefault(str(item["symbol"]), {})[at] = str(item["fundingRate"])
        if len(page) < PAGE["/fapi/v1/fundingRate"]:
            break
        last = int(page[-1]["fundingTime"])
        if last <= cursor:
            raise refuse("SOURCE_SHAPE", f"fundingRate page at {cursor} holds one time only",
                         missing=("fundingRate",))
        cursor = last
    return {symbol: sorted(rows.items()) for symbol, rows in found.items()}


def rest_exchange_info(patient: bool = True) -> tuple[int, list[dict]]:
    """market.rest_exchange_info: (server time ms, the listed contracts' terms) from public exchangeInfo,
    every value the exchange's string."""
    try:
        info = json.loads(_get(f"{REST}/fapi/v1/exchangeInfo", patient=patient))
    except (_NotPublished, ValueError) as exc:
        raise refuse("SOURCE_UNREACHABLE", "exchangeInfo did not answer JSON", missing=("exchangeInfo",)) from exc
    if not isinstance(info, dict) or not isinstance(info.get("serverTime"), int) or not isinstance(
            info.get("symbols"), list):
        raise refuse("SOURCE_SHAPE", "exchangeInfo lacks its server time or contracts", missing=("serverTime",))
    return info["serverTime"], [contract_terms(item) for item in info["symbols"]]


def contract_terms(item: dict) -> dict:
    """One exchangeInfo contract's status, type, assets, terms (its filters verbatim; `max_quantity` is LOT_SIZE's, the
    limit orders' cap, and `max_market_quantity` MARKET_LOT_SIZE's, the market orders' cap) and onboard time (ms; a
    relisted contract's is its latest listing)."""
    try:
        filters = {entry["filterType"]: entry for entry in item["filters"]}
        price, lot = filters["PRICE_FILTER"], filters["LOT_SIZE"]
        found = {"symbol": item["symbol"], "status": item["status"], "contract_type": item.get("contractType"),
                 "quote_asset": item.get("quoteAsset"), "base_asset": item.get("baseAsset"),
                 "underlying_type": item.get("underlyingType"),
                 "underlying_sub_types": list(item.get("underlyingSubType") or ()),
                 "price_increment": price["tickSize"], "size_increment": lot["stepSize"],
                 "min_quantity": lot.get("minQty"), "max_quantity": lot.get("maxQty"),
                 "max_market_quantity": (filters.get("MARKET_LOT_SIZE") or {}).get("maxQty"),
                 "min_notional": (filters.get("MIN_NOTIONAL") or {}).get("notional"),
                 "min_price": price.get("minPrice"), "max_price": price.get("maxPrice"),
                 "onboard_date": item.get("onboardDate")}
    except (KeyError, TypeError) as exc:
        raise refuse("SOURCE_SHAPE",
                     f"exchangeInfo contract {item.get('symbol') if isinstance(item, dict) else item!r} lacks a "
                     f"required field ({exc})", missing=(str(exc),)) from exc
    if not all(isinstance(found[key], str) and found[key] for key in ("symbol", "status", "price_increment",
                                                                      "size_increment")):
        raise refuse("SOURCE_SHAPE", f"exchangeInfo contract {found['symbol']!r} lacks its status or increments",
                     missing=(str(found["symbol"]),))
    if found["onboard_date"] is not None and not isinstance(found["onboard_date"], int):
        raise refuse("SOURCE_SHAPE", f"exchangeInfo contract {found['symbol']!r} has a malformed onboardDate",
                     missing=(str(found["symbol"]),))
    return found


# aggTrades daily archives (the complete aggTrades import's source)

def aggtrades_key(symbol: str, day: str) -> str:
    """The archive key of one UTC day's aggTrades of `symbol`."""
    return f"{UM}/daily/aggTrades/{check_symbol(symbol)}/{symbol}-aggTrades-{day}.zip"


def trades_key(symbol: str, day: str) -> str:
    """The archive key of one UTC day's raw trades of `symbol`, which fill a break in its aggTrades (market.gapfill)."""
    return f"{UM}/daily/trades/{check_symbol(symbol)}/{symbol}-trades-{day}.zip"


def metrics_key(symbol: str, day: str) -> str:
    """The archive key of one UTC day's metrics (open interest and long/short ratios) of `symbol`."""
    return f"{UM}/daily/metrics/{check_symbol(symbol)}/{symbol}-metrics-{day}.zip"
