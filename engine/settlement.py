"""Paper's settlement of a contract Binance delisted while the run trades it, at the price and time the comparison's
replay settles it at (#6390).

Binance's public feed ends a perpetual with a status other than TRADING from its deliveryDate T on and never gives the
settlement price, so a position stayed open at its last mark. Binance settles at the mean of the price index of the last
INDEX_MINUTES minutes, second by second, and then prints the settlement as public trades at that one price, which its
klines leave out. The owner's decision (2026-12-25, docs/plans/paper-delisting-settlement-20261225.zh.md): that price is
taken, marked as inferred, when the index's minutes agree with it, for Paper and the replay it is compared with only;
without one the position stays open, the journal says why and the run goes on. A research replay keeps to published prices.

Nautilus settles a replay from an InstrumentClose. No such event reaches a Paper node: rc7 refuses a Python data client
beside the Redis cache a recovery needs, and its external message bus carries none. So the run cancels the contract's
orders, hands the Sandbox one of Binance's own settlement trades over that bus (publish, a stream of the run's own Redis)
and closes each position with a reduce-only order (close), which Nautilus fills at that trade's price, with its fee and
PnL. No source reads trades in Paper (TRADES_NOT_SERVED). No checkpoint is cut in between (busy), so a pause
waits for the end (STOP_CANCEL_SECONDS at most) and a run killed there is not resumed (engine.paper_checkpoint.dirty): none closes twice.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, field
import functools
from http.client import HTTPException
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
import time
from typing import Any
import urllib.parse

from nautilus_trader.common import MessageBusConfig
from nautilus_trader.core import UUID4
from nautilus_trader.infrastructure import RedisMessageBusConfig, RedisMessageBusFactory
from nautilus_trader.model import ClientId, ClientOrderId, InstrumentId, LimitOrder, OrderSide, Price, TimeInForce
from nautilus_trader.trading import Strategy

from engine import delisting, klines, redis_child, rest_pace, strategy as strategy_runtime, warmup_venue
from engine.load import priced_at

CLIENT = ClientId("SETTLEMENT")  # the external data client a settlement's trade comes from
STREAM = "paper-settlement"  # the Redis stream the node reads it from
TAG = "EXPIRATION_BINANCE_CLOSE"  # the engine's own closing order's, which the comparison pairs it with
ORDER = "EXPIRATION-PAPER-"  # + the position's ID: the closing order's, as the engine's own is EXPIRATION-BINANCE-
# The bus writes every message to Redis streams too, but the types named here: all of Nautilus's own, its Binance
# adapter's and, given to `bus`, the runner's.
UNSENT = ("InstrumentAny", "OrderBookDeltas", "OrderBookDepth", "QuoteTick", "TradeTick", "Bar", "MarkPriceUpdate",
          "IndexPriceUpdate", "FundingRateUpdate", "OptionGreeks", "AccountState", "OrderEventAny", "PositionEvent",
          "PortfolioSnapshot", "SubscribeCommand", "UnsubscribeCommand", "TradingCommand", "GenerateExecutionMassStatus",
          "OrderStatusReport", "FillReport", "PositionStatusReport", "ExecutionMassStatus", "BinanceBar",
          "BinanceFuturesMarkPriceUpdate", "BinanceFuturesLiquidation", "BinanceFuturesTicker",
          "BinanceFuturesOpenInterest", "BinanceFuturesOpenInterestHist")
MS_NS = 10**6
INDEX_MINUTES = 30
TRADES = 1000  # the latest trades read: Binance's most, all of them the settlement's own (32 delistings, 2026-12)
FEWEST_TRADES = 20  # at one price in a row; the shortest settlement of those 32 had 140, stray trades before one at most 5
QUIET_MS = 60_000  # since the last trade: a settlement's trades came less than 1 s apart, strays up to 13 s before it
RETRY_NS = 120 * 10**9  # between two reads of a price not there yet: 21 request weight each
GIVE_UP_MS = 3_600_000  # after T, or since the first of the reads that fail: the latest of those 32 settlements ended
# 12 minutes after it
APPLY_NS = 30 * 10**9  # for the cancels, the trade and the fills, each
CONFIRM_SECONDS, CONFIRM_MS = 10, 600_000  # the contract rows' read once a scheduled T has come, and how long


def infer(at_ms: int, trades: list[dict], index: list[list], now_ms: int) -> dict | str:
    """The settlement price of a contract delisted at `at_ms` from its latest public trades (aggTrades) and its price
    index's one-minute klines of the INDEX_MINUTES before it: {price, trades, first_trade_ms, last_trade_ms, index_low,
    index_high, print: the largest of those trades}, or why there is none. The last trades, all at or after `at_ms` and at
    one price, are the settlement's once they ended, and hold when the price lies between the means of the minutes' lows
    and of their highs, which bound the mean of the index's seconds."""
    after = sorted((trade for trade in trades if int(trade["T"]) >= at_ms), key=lambda trade: int(trade["a"]))
    if not after:
        return "Binance has no trade of it at or after the delisting"
    price = Decimal(after[-1]["p"])
    count = next((n for n, trade in enumerate(reversed(after)) if Decimal(trade["p"]) != price), len(after))
    if count < FEWEST_TRADES:
        return f"its trades after the delisting end in {count} at one price, fewer than {FEWEST_TRADES}"
    last = int(after[-1]["T"])
    if now_ms - last < QUIET_MS:
        return "its trades after the delisting have not ended"
    minutes = [at_ms - (INDEX_MINUTES - n) * 60_000 for n in range(INDEX_MINUTES)]
    if [int(row[0]) for row in index] != minutes:
        return f"Binance gives {len(index)} of the {INDEX_MINUTES} index minutes before the delisting"
    largest = max(after[-count:], key=lambda trade: Decimal(trade["q"]))
    high, low = (sum(Decimal(row[column]) for row in index) / INDEX_MINUTES for column in (2, 3))
    if not 0 < low <= price <= high:
        return f"its trades after the delisting end at {price}, outside the {INDEX_MINUTES}-minute index mean ({low:f} to {high:f})"
    return {"price": format(price.normalize(), "f"), "trades": count, "first_trade_ms": int(after[-count]["T"]),
            "last_trade_ms": last, "index_low": format(low, "f"), "index_high": format(high, "f"),
            "print": {"id": str(largest["a"]), "price": largest["p"], "size": largest["q"], "seller": bool(largest["m"])}}


def read(symbol: str, pair: str, at_ms: int, proxy_url: str | None) -> dict | str | None:
    """`infer` on Binance's public answers now; None when this process's read budget (engine.rest_pace) has no room for
    them, which one of the few shared reader threads must not wait for."""
    base = f"{klines.REST_BASE}/fapi/v1"
    trades = f"{base}/aggTrades?{urllib.parse.urlencode({'symbol': symbol, 'limit': TRADES})}"
    index = f"{base}/indexPriceKlines?" + urllib.parse.urlencode({
        "pair": pair, "interval": "1m", "startTime": at_ms - INDEX_MINUTES * 60_000, "endTime": at_ms - 1,
        "limit": INDEX_MINUTES})
    found = []
    for url in (index, trades):  # the lighter first: without budget for one, neither is of use
        if not rest_pace.reserve(url):
            return None
        found.append(klines.get_json(url, proxy_url, paced=False))
    try:
        return infer(at_ms, found[1], found[0], time.time_ns() // MS_NS)
    except (KeyError, IndexError, TypeError, ValueError, InvalidOperation) as exc:
        raise ValueError(f"Binance's answer is not as documented: {type(exc).__name__}: {exc}") from exc


def settled(output: Path) -> frozenset[str]:
    """The contracts a resumed run's journal, kept to its checkpoint, says were settled: its positions went with it."""
    found = set()
    with (output / "events.jsonl").open("rb") as stream:
        for line in stream:
            if b'"settlement"' in line:
                row = json.loads(line)
                if row.get("kind") == "settlement" and row.get("price") is not None:
                    found.add(row["instrument_id"])
    return frozenset(found)


def bus(builder, port: int, custom: Iterable[str]) -> None:
    """Have the node read STREAM of the run's Redis at `port`; `custom`: the custom data types it does not write there."""
    builder.with_msgbus_config(MessageBusConfig(external_streams=[STREAM], types_filter=[*UNSENT, *custom], autotrim_maxlen=1))
    builder.with_external_msgbus_factory(RedisMessageBusFactory(RedisMessageBusConfig(**redis_child.connection(port))))


def publish(port: int, instrument, trade: dict, now: int) -> None:
    """Put on STREAM the contract with the settlement price's decimals as its tick (load.priced_at), without which the
    Sandbox fills nothing between its ticks, then one of Binance's trades of it (infer's `print`) as a native TradeTick
    stamped `now`: the Sandbox leaves its book at the last bar for a trade older than that bar, and fills there. The same
    trade goes before them, stamped 1 ns earlier: the Sandbox drops a contract it has no matching engine for yet, as in a
    run resumed with a position and no order, and a trade makes one. Nautilus's cache takes neither."""
    iid = str(instrument.id)
    symbol, venue = iid.rsplit(".", 1)
    payload = {"type": "TradeTick", "instrument_id": iid, "price": trade["price"], "size": trade["size"],
               "aggressor_side": "SELL" if trade["seller"] else "BUY", "trade_id": trade["id"],
               "ts_event": now, "ts_init": now}
    trades = f"data.trades.{venue}.{symbol}"
    _send(port, trades, "TradeTick", {**payload, "ts_event": now - 1, "ts_init": now - 1})
    hand(port, instrument)
    _send(port, trades, "TradeTick", payload)


def hand(port: int, instrument) -> None:
    """Put the contract on STREAM: the Sandbox matches its orders on these terms from then on, and Nautilus's cache keeps its own."""
    terms = instrument.to_dict()
    symbol, venue = str(instrument.id).rsplit(".", 1)
    _send(port, f"data.instrument.{venue}.{symbol}", "InstrumentAny", {terms.pop("type"): terms})


def _send(port: int, topic: str, kind: str, message: dict) -> None:
    with suppress(OSError):  # a slow answer of the Redis child, which may have taken it: a settlement's that never comes ends at APPLY_NS, a finer tick is sent again
        redis_child.command(port, "XADD", STREAM, "MAXLEN", "100", "*", "topic", topic, "type", kind, "encoding", "json",
                            "payload", json.dumps(message))


def close(source: Strategy, position, cache, price: Decimal, now: int) -> str:
    """Close `position` with an order of its own strategy at `price`, past the source's gates; its ID. It fills at once,
    at the trade's price, or not at all (IOC). Not a market order: Nautilus's risk engine prices one from its cache, which
    holds neither the bus's trade nor, after a resume, any bar of the contract, and denies it (MARKET_PRICE_UNAVAILABLE)."""
    name, attempt = ClientOrderId(f"{ORDER}{position.id}"), 1
    while cache.order(name) is not None:  # one that did not close it, before a resume
        attempt += 1
        name = ClientOrderId(f"{ORDER}{position.id}-{attempt}")
    Strategy.submit_order(source, LimitOrder(
        position.trader_id, position.strategy_id, position.instrument_id, name,
        OrderSide.SELL if position.is_long else OrderSide.BUY, position.quantity,
        Price.from_str(f"{price:.{cache.instrument(position.instrument_id).price_precision}f}"), TimeInForce.IOC,
        post_only=False, reduce_only=True, quote_quantity=False, init_id=UUID4(), ts_init=now, tags=[TAG]), position.id)
    return str(name)


def _open(cache, iid: str) -> list:
    """The contract's open positions, then its orders that have not ended."""
    name = InstrumentId.from_str(iid)
    return [*cache.positions_open(instrument_id=name), *cache.orders_open(instrument_id=name),
            *cache.orders_inflight(instrument_id=name)]


class Settlements:
    """The delistings of a run's contracts, on the node's thread: `observe` each read of Binance's contract rows, `tick`
    every second. A contract is settled once; one left open, with its reason journalled, is tried again by a resumed
    process only."""

    def __init__(self, instrument_ids: Iterable[str], done: frozenset[str], journal: Callable[..., None],
                 read: Callable[[str, str, int], dict | str | None], publish: Callable[[Any, dict, int], None],
                 now: Callable[[], int] = time.time_ns):
        self.waiting = set(instrument_ids) - done  # those neither settled nor given up
        self.journal, self.read, self.publish, self.now = journal, read, publish, now
        self.scheduled: dict[str, int] = {}  # contracts still trading with a delisting time (ms)
        self.at: dict[str, tuple[int, str]] = {}  # delisted contracts: the time (ms) and the pair of its index
        self.reading: dict[str, Any] = {}
        self.next: dict[str, int] = {}  # when each price may be read again
        self.unlisted: dict[str, int] = {}  # without a contract row since then (ns); 0 once that is journalled
        self.listed = 0  # when the contract rows were last read (ns)
        self.failing: dict[str, int] = {}  # when the first of a price's reads since the last answer failed (ns)
        self.closing: dict[str, Closing] = {}

    @property
    def busy(self) -> bool:
        """Whether a contract is being closed: no checkpoint may hold it half done, nor a pause leave it so."""
        return bool(self.closing)

    def every(self) -> int:
        """The seconds between two reads of the contract rows: few once a scheduled time has come, until the read that
        shows the contract delisted."""
        now = self.now() // MS_NS
        return CONFIRM_SECONDS if any(0 <= now - when < CONFIRM_MS for when in self.scheduled.values()) else \
            delisting.POLL_SECONDS

    def observe(self, rows: list) -> dict[str, int]:
        """The contracts these rows show delisted for the first time, each with when (ns)."""
        row_of, now = delisting.rows_by_instrument(rows), self.now()
        self.listed = now
        self.scheduled = {iid: when for iid in self.waiting - self.at.keys()
                          if (when := delisting.scheduled_ms(row_of(iid))) is not None}
        found = {}
        for iid in sorted(self.waiting - self.at.keys()):
            row = row_of(iid)
            if row is None:
                self.unlisted.setdefault(iid, now)
            else:
                self.unlisted.pop(iid, None)
            when = delisting.delisted_ms(row, now)
            if when is None:
                continue
            self.at[iid], self.next[iid] = (when, row["pair"]), when * MS_NS + QUIET_MS * MS_NS
            found[iid] = when * MS_NS
        return found

    def tick(self, actor, cancel: Callable[[str], None]) -> None:
        """`actor`: the runner's, whose cache is read; `cancel` a contract's open orders."""
        now = self.now()
        for iid, since in self.unlisted.items():  # one answer alone gives no contract up: the next may name it
            if since and self.listed - since >= GIVE_UP_MS * MS_NS and _open(actor.cache, iid):
                self.unlisted[iid] = 0
                self._say_unsettled(iid, None, "Binance's contract list does not name it, so nothing says when it was delisted")
        for iid, (when, pair) in list(self.at.items()):
            if iid not in self.closing and not _open(actor.cache, iid):
                self._finish(iid)  # nothing to settle
            elif iid in self.closing:
                self._close(iid, when, actor, cancel, now)
            elif iid in self.reading:
                if self.reading[iid].done():
                    self._answered(iid, when, self.reading.pop(iid), now)
            elif now >= self.next[iid]:
                self.reading[iid] = warmup_venue.POOL.submit(functools.partial(self.read, klines.symbol(iid), pair, when))

    def _answered(self, iid: str, when: int, future, now: int) -> None:
        self.next[iid] = now + RETRY_NS
        try:
            found = future.result()
            failed = None if found is not None else "this run's request budget had no room for it"
        except (OSError, ValueError, HTTPException) as exc:  # which says nothing of the price: the next read asks again
            found, failed = None, f"{type(exc).__name__}: {exc}"
        if failed is not None:
            print(f"The settlement price of {iid} was not read ({failed}).", flush=True)
            if now - self.failing.setdefault(iid, now) >= GIVE_UP_MS * MS_NS:
                self._unsettled(iid, when, f"its price could not be read for an hour ({failed})")
            return
        self.failing.pop(iid, None)
        if isinstance(found, dict):
            self.closing[iid] = Closing(found, now)
        elif now >= (when + GIVE_UP_MS) * MS_NS:
            self._unsettled(iid, when, found)

    def heard(self, iid: str, ts_event: int, cache) -> None:
        """The node read the trade stamped with its hand-over (publish), and the Sandbox, which hears trades before an
        actor, has it: close each position at once, before another bar moves the book."""
        item, now = self.closing.get(iid), self.now()
        if item is not None and item.sent and item.since == ts_event and not item.orders:
            item.orders = [close(strategy_runtime.STRATEGIES[iid], position, cache, Decimal(item.sent), now)
                           for position in cache.positions_open(instrument_id=InstrumentId.from_str(iid))]
            item.since = now

    def _close(self, iid: str, when: int, actor, cancel, now: int) -> None:
        """One step a tick: the orders canceled, the trade handed over (`heard` then closes), the end journalled."""
        name, item, cache = InstrumentId.from_str(iid), self.closing[iid], actor.cache
        positions = cache.positions_open(instrument_id=name)
        resting = len(_open(cache, iid)) > len(positions)
        if not positions and not resting:
            fills = [str(event.last_px) for order in item.orders for event in cache.order(ClientOrderId(order)).events()
                     if type(event).__name__ == "OrderFilled"]
            return self._settled(iid, when, item, fills, now)
        if now - item.since >= APPLY_NS:
            ended = [f"{order}: {cache.order(ClientOrderId(order)).status.name}" for order in item.orders
                     if cache.order(ClientOrderId(order)) is not None]
            return self._unsettled(iid, when, f"Nautilus did not close it at {item.found['price']}, the price of Binance's trades "
                                   f"after the delisting ({'; '.join(ended) or ('its orders did not end' if resting else 'the trade did not arrive')})")
        if item.orders:
            return None
        if resting:
            return cancel(iid)
        if not item.sent:
            need = sum(position.quantity.as_decimal() for position in positions)
            if Decimal(item.found["print"]["size"]) < need:
                return self._unsettled(iid, when, f"no trade of Binance's after the delisting is as large as the {need} held")
            instrument = cache.instrument(name)
            made, price = priced_at(instrument, Decimal(item.found["price"]))
            if made.price_precision > instrument.price_precision:  # Nautilus's cache keeps the contract's own decimals
                return self._unsettled(iid, when, f"{price} has more decimals than Nautilus takes of it")
            item.sent = price
            item.since = now  # before the trade: `heard` knows it by this, also one whose write was answered late
            self.publish(made, {**item.found["print"], "price": price, "size":
                                f"{Decimal(item.found['print']['size']):.{instrument.size_precision}f}"}, now)
        return None

    def _settled(self, iid: str, when: int, item: Closing, fills: list[str], now: int) -> None:
        line = {key: value for key, value in item.found.items() if key != "print"}
        if other := sorted({price for price in fills if Decimal(price) != Decimal(item.found["price"])}):
            line["filled_at"] = other  # not the price that was checked
        self.journal("settlement", instrument_id=iid, termination_ns=when * MS_NS, settled_ns=now, inferred=True,
                     orders=item.orders, **line)
        self._finish(iid)

    def _unsettled(self, iid: str, when: int, reason: str) -> None:
        self._say_unsettled(iid, when, reason)
        self._finish(iid)

    def _say_unsettled(self, iid: str, when: int | None, reason: str) -> None:
        self.journal("settlement", instrument_id=iid, price=None, reason=reason,
                     termination_ns=None if when is None else when * MS_NS)

    def _finish(self, iid: str) -> None:
        self.waiting.discard(iid)
        self.at.pop(iid, None)
        self.reading.pop(iid, None)
        self.closing.pop(iid, None)


@dataclass
class Closing:
    """A contract being closed at a price found: infer's answer, and how far it is."""
    found: dict
    since: int  # when its last step was taken
    sent: str = ""  # the price of the trade handed over, once it is
    orders: list[str] = field(default_factory=list)
