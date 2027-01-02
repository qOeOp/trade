"""A stand-in Binance for the market tests: archives with their .CHECKSUM, the S3 listing, exchangeInfo
and the public REST endpoints, served by replacing `market.sources._get` (no network)."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
import hashlib
import io
import json
import multiprocessing
import urllib.parse
from unittest.mock import patch
import zipfile

from market import sources


MINUTE = 60_000
DAY = 86_400_000


def day_ms(value: date) -> int:
    return int(datetime(value.year, value.month, value.day, tzinfo=UTC).timestamp() * 1000)


def zipped(name: str, text: str) -> bytes:
    sink = io.BytesIO()
    with zipfile.ZipFile(sink, "w") as archive:
        archive.writestr(name, text)
    return sink.getvalue()


def minutes(start_ms: int, end_ms: int, *, mark: bool = False, base: float = 100.0) -> list[tuple]:
    """Kline rows walking a cent a minute; every 7th LAST minute does not trade and repeats the minute before's price,
    as Binance's untraded minute does; MARK carries 8 decimals."""
    rows = []
    for at in range(start_ms, end_ms, MINUTE):
        i = at // MINUTE
        untraded = not mark and i % 7 == 0
        price = f"{base + ((i - untraded) % 997) / 100:.2f}" + ("345678" if mark else "")
        volume = "0" if mark or untraded else "1.5"
        rows.append((at, price, price, price, price, volume, at + MINUTE - 1, "0"))
    return rows


def flow(row: tuple) -> tuple[str, int, str, str]:
    """A kline's quote volume, trades, and the base and quote volume of its taker buys: a quarter of it."""
    volume, close = Decimal(row[5]), Decimal(row[4])
    return f"{volume * close}", int(volume > 0), f"{volume / 4}", f"{volume * close / 4}"


def kline_csv(rows: list[tuple]) -> str:
    head = "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume," \
           "taker_buy_quote_volume,ignore\n"
    return head + "".join(",".join(map(str, (*r[:7], *flow(r), 0))) + "\n" for r in rows)


def aggtrades_csv(rows: list[tuple]) -> str:
    """aggTrades rows (agg_trade_id, price, quantity, first_trade_id, last_trade_id, transact_time, is_buyer_maker)."""
    head = "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker\n"
    return head + "".join(f"{r[0]},{r[1]},{r[2]},{r[3]},{r[4]},{r[5]},{'true' if r[6] else 'false'}\n" for r in rows)


def trades_csv(rows: list[tuple]) -> str:
    """Raw trades rows (id, price, qty, time, is_buyer_maker), as Binance's daily trades archive spells them."""
    head = "id,price,qty,quote_qty,time,is_buyer_maker\n"
    return head + "".join(f"{r[0]},{r[1]},{r[2]},1,{r[3]},{'true' if r[4] else 'false'}\n" for r in rows)


def two_sided_trades(start_ms: int, end_ms: int, first_id: int, base: float = 2000.0, step: float = -0.02) -> list[tuple]:
    """Two trades a minute: a sell hitting the bid at a price walking `step` a minute, then a buy lifting the
    ask one cent above it; aggTrade ids contiguous from `first_id`."""
    rows = []
    identity = first_id
    for at in range(start_ms, end_ms, MINUTE):
        price = round(base + step * ((at - start_ms) // MINUTE), 2)
        rows.append((identity, f"{price:.2f}", "0.5", identity, identity, at + 100, True))
        rows.append((identity + 1, f"{price + 0.01:.2f}", "0.5", identity + 1, identity + 1, at + 200, False))
        identity += 2
    return rows


def native(rows: list[tuple], step: int = DAY) -> list[tuple]:
    """The exchange's own klines of `step` of LAST minute rows (the derivation rule applied independently)."""
    by_bucket: dict[int, list[tuple]] = {}
    for row in rows:
        by_bucket.setdefault(row[0] - row[0] % step, []).append(row)
    found = []
    for start, bucket in sorted(by_bucket.items()):
        traded = [row for row in bucket if float(row[5]) > 0] or bucket
        found.append((start, traded[0][1], max((row[2] for row in traded), key=float), min((row[3] for row in traded), key=float), bucket[-1][4],
                      f"{sum(float(row[5]) for row in bucket):.1f}", start + step - 1, "0"))
    return found


class Exchange:
    """Archives by key, exchangeInfo symbols, and REST minute rows by (price type, symbol)."""

    def __init__(self, server_time: int):
        self.archives: dict[str, bytes] = {}
        self.unchecked: set[str] = set()  # archives Binance lists without their .CHECKSUM
        self.info: list[dict] = []
        self.rest: dict[tuple[str, str], list[tuple]] = {}
        self.funding: dict[str, list[tuple[int, str]]] = {}
        self.server_time = server_time
        self.requests: list[str] = []

    def contract(self, symbol: str, *, status="TRADING", contract_type="PERPETUAL", underlying="COIN", base=None,
                 tick="0.01", step="0.001", onboard=None):
        self.info.append({"symbol": symbol, "status": status, "contractType": contract_type, "quoteAsset": "USDT",
                          **({} if onboard is None else {"onboardDate": onboard}),
                          "baseAsset": base or symbol.removesuffix("USDT"), "underlyingType": underlying,
                          "underlyingSubType": ["Test"],
                          "filters": [{"filterType": "PRICE_FILTER", "tickSize": tick, "minPrice": "0.01",
                                       "maxPrice": "1000000"},
                                      {"filterType": "LOT_SIZE", "stepSize": step, "minQty": step, "maxQty": "1000"},
                                      {"filterType": "MARKET_LOT_SIZE", "stepSize": step, "minQty": step,
                                       "maxQty": "120"},
                                      {"filterType": "MIN_NOTIONAL", "notional": "5"}]})

    def put(self, key: str, data: bytes) -> None:
        self.archives[key] = data

    def klines(self, frequency: str, price_type: str, symbol: str, period: str, rows: list[tuple],
               interval: str = "1m") -> None:
        kind = sources.KIND_OF[price_type]
        stem = f"{symbol}-{interval}-{period}"
        self.put(f"{sources.UM}/{frequency}/{kind}/{symbol}/{interval}/{stem}.zip", zipped(stem + ".csv", kline_csv(rows)))
        if interval == "1m" and price_type == "LAST":  # Binance publishes the day's klines of the same trades
            self.klines(frequency, price_type, symbol, period, native(rows), "1d")

    def aggtrades(self, symbol: str, day: str, rows: list[tuple]) -> None:
        self.put(sources.aggtrades_key(symbol, day), zipped(f"{symbol}-aggTrades-{day}.csv", aggtrades_csv(rows)))

    def funding_month(self, symbol: str, month: str, rows: list[tuple[int, str]]) -> None:
        stem = f"{symbol}-fundingRate-{month}"
        text = "calc_time,funding_interval_hours,last_funding_rate\n" + "".join(f"{at},8,{rate}\n" for at, rate in rows)
        self.put(f"{sources.UM}/monthly/fundingRate/{symbol}/{stem}.zip", zipped(stem + ".csv", text))

    def get(self, url: str, path=None, **_) -> bytes:
        body = self.answer(url)
        if path is None:
            return body
        path.write_bytes(body)
        return b""

    def answer(self, url: str) -> bytes:
        self.requests.append(url)
        if url.startswith(sources.ARCHIVE):
            key = urllib.parse.unquote(url[len(sources.ARCHIVE):])
            if key.endswith(".CHECKSUM"):
                body = self.archives.get(key.removesuffix(".CHECKSUM"))
                if body is None or key.removesuffix(".CHECKSUM") in self.unchecked:
                    raise sources._NotPublished(url)
                return f"{hashlib.sha256(body).hexdigest()}  {key.rsplit('/', 1)[1]}\n".encode()
            if key not in self.archives:
                raise sources._NotPublished(url)
            return self.archives[key]
        if url.startswith(sources.LISTING):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            prefix = query.get("prefix", [""])[0]
            listed = {*self.archives, *(key + ".CHECKSUM" for key in self.archives if key not in self.unchecked)}
            keys = "".join(f"<Contents><Key>{key}</Key></Contents>" for key in sorted(listed) if key.startswith(prefix))
            return (f'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">{keys}'
                    "<IsTruncated>false</IsTruncated></ListBucketResult>").encode()
        parts = urllib.parse.urlsplit(url)
        query = {key: values[0] for key, values in urllib.parse.parse_qs(parts.query).items()}
        if parts.path == "/fapi/v1/exchangeInfo":
            self.server_time += 3_600_000  # each observation is a later one, as the exchange's clock runs on
            return json.dumps({"serverTime": self.server_time, "symbols": self.info}).encode()
        symbol = query.get("symbol")
        low, high = int(query["startTime"]), int(query["endTime"])
        if parts.path == "/fapi/v1/fundingRate" and symbol is None:
            rows = sorted(
                (at, sym, rate) for sym, items in self.funding.items()
                for at, rate in items if low <= at <= high
            )
            return json.dumps([{"symbol": sym, "fundingTime": at, "fundingRate": rate}
                               for at, sym, rate in rows[:int(query["limit"])]]).encode()
        if parts.path == "/fapi/v1/fundingRate":  # of a contract gone from exchangeInfo too, [] of one never known (2026-12-28)
            return json.dumps([{"symbol": symbol, "fundingTime": at, "fundingRate": rate}
                               for at, rate in self.funding.get(symbol, []) if low <= at <= high][:int(query["limit"])]).encode()
        if symbol not in {item["symbol"] for item in self.info}:
            raise sources._bad_request(url, b'{"code":-1121,"msg":"Invalid symbol."}')
        price_type = "LAST" if parts.path == "/fapi/v1/klines" else "MARK"
        minute_rows = self.rest.get((price_type, symbol), [])
        if query["interval"] != "1m":  # a longer interval of the same minutes
            minute_rows = native(minute_rows, sources.STEP_MS[query["interval"]])
        rows = [[*row[:7], *flow(row), "0"] for row in minute_rows]
        return json.dumps([row for row in rows if low <= row[0] <= high][:1500]).encode()


@contextmanager
def serving(exchange: Exchange):
    with patch.object(sources, "_get", exchange.get), \
            patch.object(sources, "REST_INTERVAL", 0.0), patch.object(sources, "FUNDING_INTERVAL", 0.0), \
            patch.object(sources, "FUNDING_PAGE_INTERVAL", 0.0):
        yield exchange


def serve_in_worker(exchange: Exchange, initializer, initargs: tuple) -> None:
    """A pool worker's initializer: the import's own, then the worker serves `exchange` (its copy taken when the pool
    starts)."""
    initializer(*initargs)
    sources._get = exchange.get


def worker_pool(max_workers: int, initializer, initargs: tuple) -> ProcessPoolExecutor:
    """A stand-in for the import's process pool: spawned workers serve the exchange this process serves."""
    return ProcessPoolExecutor(max_workers, mp_context=multiprocessing.get_context("spawn"),
                               initializer=serve_in_worker, initargs=(sources._get.__self__, initializer, initargs))
