"""Contract terms (`market.terms`, `market.build_instrument`).

A replay uses one terms snapshot per contract: the latest observed at the pinned market day, or the earliest
in a directory rebuilt since (`visible`, CURRENT_SNAPSHOT_APPROXIMATION). The market stores exchangeInfo's terms
only; a coin it no longer lists trades on increments computed from its stored minutes (`inferred`). Fees and margins are not exchange facts and are not stored: the
exporter writes the assumed margins into the engine instrument and records the whole assumption in the
receipt, from which the replay takes the venue's maker and taker rates.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import json

import pyarrow as pa
import pyarrow.compute as pc

from market import files, schema, series, universe
from shared.refusals import refuse


TERMS = ("price_increment", "size_increment", "min_quantity", "max_quantity", "max_market_quantity", "min_notional",
         "min_price", "max_price")
SNAPSHOT = ("symbol", "observed_at", "terms_source", *TERMS)
QUOTE = "USDT"
# Account terms Binance does not publish per contract (uncalibrated example values).
ASSUMED = {"maker_fee": "0.0002", "taker_fee": "0.0005", "margin_init": "0.1", "margin_maint": "0.1"}
APPROXIMATION = "CURRENT_SNAPSHOT_APPROXIMATION"


def history(market: files.Market, symbol: str) -> list[dict]:
    """The terms rows of the coin the market holds bars of under `symbol`, the earliest observed first. A coin
    exchangeInfo no longer lists has one row computed at use (`inferred`)."""
    rows = [row for batch in files.read_table(market, None, "instrument", [symbol]) for row in batch.to_pylist()]
    return universe.coin_rows(symbol, rows) or inferred(market, symbol)


def listings(market: files.Market, symbols: list[str]) -> dict[str, int]:
    """The earliest listing time (exchangeInfo's onboardDate, ms) recorded of each contract of `symbols`, at any time:
    a listing is no less a fact for a market day before it was read. None for a contract with no recorded one."""
    found: dict[str, int] = {}
    for batch in files.read_table(market, None, "instrument", symbols):
        for row in batch.to_pylist():
            stated = json.loads(row["classification"] or "{}")
            if stated.get("underlying_type") in ("COIN", "PREMARKET") and "onboard_date" in stated:
                found[row["symbol"]] = min(stated["onboard_date"], found.get(row["symbol"], stated["onboard_date"]))
    return found


def inferred(market: files.Market, symbol: str) -> list[dict]:
    """The increments a coin exchangeInfo no longer lists traded at in its first stored month: the most decimals any
    of its LAST prices and volumes needs (a later tick change would widen them), observed at its first minute. Nothing
    without stored bars."""
    for entry in files.entries(market, "bar", [symbol]):
        found = [batch.filter(pc.equal(batch.column("price_type"), "LAST"))
                 for batch in files.file_batches(files.file_source(market, entry), schema.BAR, [symbol])]
        last = pa.Table.from_batches(found, schema.BAR.schema)
        if last.num_rows:
            price = max(_decimals(last[name], series.PRICE_SCALE) for name in ("open", "high", "low", "close"))
            return [{"symbol": symbol, "observed_at": int(pc.min(last["ts_open"]).as_py()), "terms_source": "inferred",
                     "price_increment": format(Decimal(1).scaleb(-price), "f"),
                     "size_increment": format(Decimal(1).scaleb(-_decimals(last["volume"], series.VOLUME_SCALE)), "f"),
                     **{name: None for name in TERMS[2:]}, "classification": None}]
    return []


def _decimals(column, scale: int) -> int:
    """The most decimals any value of an integer column at `scale` needs."""
    values = column.to_numpy()
    values = values[values != 0]
    return next((scale - zeros for zeros in range(scale, 0, -1) if not (values % 10**zeros).any()), scale) \
        if len(values) else 0


def visible(market: files.Market, market_day: str, symbol: str, barred: bool | None = None) -> dict | None:
    """The terms row a replay of the market day trades on: the latest observed by the market day. A directory rebuilt later
    observed its terms after that market day, so a contract with bars at the market day takes its earliest row; a contract
    without bars there, not yet listed, has none. `barred`: whether it has bars there, read from them when not given."""
    rows, stop = history(market, symbol), files.visible("instrument", market_day, None)
    found = [row for row in rows if row["observed_at"] < stop]
    if found:
        return max(found, key=lambda row: row["observed_at"])
    if barred is None:
        barred = any(batch.num_rows for batch in files.scan(market, market_day, "bar", [symbol]))
    if not barred:
        return None
    return min(rows, key=lambda row: row["observed_at"], default=None)


def terms(market: files.Market, market_day: str, symbol: str, barred: bool | None = None) -> dict:
    """market.terms: the terms row of `symbol` at the exact market day (`visible`)."""
    found = visible(market, market_day, symbol, barred)
    if found is None:
        raise refuse("UNKNOWN_SYMBOL", f"{symbol} is no instrument at market day {market_day}", missing=(symbol,))
    return {key: found[key] for key in SNAPSHOT}


def decimals(increment: str) -> int:
    """The decimals an increment is written with, trailing zeros included."""
    return len(increment.split(".")[1]) if "." in increment else 0


def tick_decimals(increment: str) -> int:
    """The decimals of an increment's value: Binance writes a tick at the contract's display precision
    ('0.0001000'), whose trailing zeros neither narrow nor widen it."""
    return decimals(format(Decimal(increment).normalize(), "f"))


def _positive(value) -> bool:
    try:
        return isinstance(value, str) and Decimal(value).is_finite() and Decimal(value) > 0
    except InvalidOperation:
        return False


def build_instrument(symbol: str, terms: dict, price_precision: int, native_id: str, *, on_grid: bool):
    """market.build_instrument: (engine CryptoPerpetual, terms record) from a terms snapshot, the price
    precision the exported data needs, the native instrument ID and whether every exported price is a whole
    multiple of the terms' price increment."""
    from nautilus_trader.model import CryptoPerpetual, Currency, InstrumentId, Money, Price, Quantity, Symbol
    if not _positive(terms.get("price_increment")) or not _positive(terms.get("size_increment")):
        raise refuse("TERMS_INVALID", f"{symbol}: the increments are not positive decimal strings", missing=(symbol,))
    if terms.get("max_market_quantity") is not None and not _positive(terms["max_market_quantity"]):
        raise refuse("TERMS_INVALID", f"{symbol}: max_market_quantity is not a positive decimal string",
                     missing=(symbol,))
    for low, high in (("min_quantity", "max_quantity"), ("min_quantity", "max_market_quantity"),
                      ("min_price", "max_price")):
        if terms.get(low) is not None and terms.get(high) is not None and Decimal(terms[low]) > Decimal(terms[high]):
            raise refuse("TERMS_INVALID", f"{symbol}: {low} {terms[low]} exceeds {high} {terms[high]}",
                         missing=(symbol,))
    exchange = tick_decimals(terms["price_increment"])
    if price_precision < exchange:
        raise refuse("PRECISION_NARROWED",
                     f"{symbol}: price precision {price_precision} is narrower than the tick's {exchange}",
                     missing=(symbol,))
    if not symbol.endswith(QUOTE):
        raise refuse("UNSUPPORTED_QUOTE", f"{symbol} does not settle in {QUOTE}", missing=(symbol,))
    usdt = Currency.from_str(QUOTE)
    base_currency = Currency.from_str(symbol.removesuffix(QUOTE))
    # On the terms' grid the instrument trades on their tick, written at the price precision (a tick of 0.1 over
    # history needing two decimals is 0.10). Nautilus skips any fill off the instrument's grid, so prices off it take
    # the finest step their precision allows: a current tick of 0.10 over history on the 0.01 grid steps 0.01.
    quantum = Decimal(1).scaleb(-price_precision)
    increment = format(Decimal(terms["price_increment"]).quantize(quantum) if on_grid else quantum, "f")
    size = terms["size_increment"]

    def optional(key, kind):
        return kind(terms[key]) if terms.get(key) is not None else None
    instrument = CryptoPerpetual(
        instrument_id=InstrumentId.from_str(native_id), raw_symbol=Symbol(symbol),
        base_currency=base_currency, quote_currency=usdt, settlement_currency=usdt, is_inverse=False,
        price_precision=price_precision, size_precision=decimals(size),
        price_increment=Price.from_str(increment), size_increment=Quantity.from_str(size), ts_event=0, ts_init=0,
        multiplier=Quantity.from_str("1"), lot_size=Quantity.from_str(size),
        max_quantity=optional("max_quantity", Quantity.from_str), min_quantity=optional("min_quantity", Quantity.from_str),
        min_notional=(Money.from_decimal(Decimal(terms["min_notional"]), usdt) if terms.get("min_notional") is not None
                      else None),
        max_price=optional("max_price", Price.from_str), min_price=optional("min_price", Price.from_str),
        margin_init=Decimal(ASSUMED["margin_init"]), margin_maint=Decimal(ASSUMED["margin_maint"]),
        # Nautilus has one max_quantity for every order type; the market orders' cap rides along for the replay's
        # order rules (engine.order_rules.MARKET_CAPS)
        info=({"max_market_quantity": terms["max_market_quantity"]} if terms.get("max_market_quantity") is not None
              else None))
    record = {"terms_source": terms["terms_source"], "terms_observed_at": terms["observed_at"],
              "price_precision": price_precision,
              "price_precision_widened": Decimal(increment) != Decimal(terms["price_increment"]),
              "assumed": dict(ASSUMED), "historical_terms": APPROXIMATION}
    return instrument, record
