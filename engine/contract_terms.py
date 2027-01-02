"""A Binance USD-M contract's terms as Paper and Live check them against the market's at the run's market day
(TERMS_CHANGED, engine.paper_terms and engine.live_venue; a Live entry against those its start loaded, engine.live_terms), and whether it takes an entry at all. A replay checks none
of it, so it stays outside the replay image's import closure (engine.config.RUNTIME_SOURCE_PATHS). Standard library
only: Live's control imports it too.
"""
from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

# The contract terms Paper and Live compare (TERMS_CHANGED).
TERMS_COMPARED = ("price_increment", "size_increment", "min_notional")


def terms_changed(market: dict, exchange: dict, named: str = "market") -> list[str]:
    """The compared terms (TERMS_COMPARED) whose exchange value differs from the market's, or from others `named` so, as
    "name: market <value>, exchange <value>"; values compare as decimals, a missing one equals only a missing one."""
    def value(text):
        return None if text is None else Decimal(str(text))
    return [f"{name}: {named} {market.get(name)}, exchange {exchange.get(name)}" for name in TERMS_COMPARED
            if value(market.get(name)) != value(exchange.get(name))]


def venue_terms(row: dict) -> dict:
    """The compared terms (TERMS_COMPARED) of a Binance fapi/v1/exchangeInfo symbol row, which Paper
    and Live read for each entry."""
    filters = {item["filterType"]: item for item in row["filters"]}
    return {"price_increment": filters["PRICE_FILTER"]["tickSize"], "size_increment": filters["LOT_SIZE"]["stepSize"],
            "min_notional": (filters.get("MIN_NOTIONAL") or {}).get("notional")}


def loaded_terms(instrument) -> dict:
    """The compared terms (TERMS_COMPARED) of an instrument Nautilus loaded."""
    return {"price_increment": instrument.price_increment, "size_increment": instrument.size_increment,
            "min_notional": f"{instrument.min_notional.as_decimal().normalize():f}" if instrument.min_notional else None}


def still_sendable(loaded: dict, exchange: dict) -> bool:
    """Whether a run on the loaded terms can go on with its orders and positions after the exchange changed them: the tick is a
    multiple of the exchange's, so every price stays valid; the step is the same, as an order at Binance fills in the new one and
    Nautilus books the loaded one; the minimum notional did not grow, as a close in Hedge mode carries no reduce-only flag.
    Terms that lack one are not."""
    if any(terms.get(name) is None for terms in (loaded, exchange) for name in TERMS_COMPARED):
        return False
    was, now = ({name: Decimal(str(terms[name])) for name in TERMS_COMPARED} for terms in (loaded, exchange))
    return was["price_increment"] % now["price_increment"] == 0 and was["size_increment"] == now["size_increment"] \
        and now["min_notional"] <= was["min_notional"]


VENUE_CONTRACT = {"status": "TRADING", "contractType": "PERPETUAL", "marginAsset": "USDT"}


def venue_inactive(row: dict) -> str | None:
    """Why the contract of a Binance fapi/v1/exchangeInfo symbol row takes no entry in Paper or Live, or None: it is
    not an active USDT-margined perpetual (VENUE_CONTRACT). A row without one of those fields raises KeyError."""
    found = {name: row[name] for name in VENUE_CONTRACT}
    if found == VENUE_CONTRACT:
        return None
    fields = ", ".join(f"{name} {value}" for name, value in found.items())
    return f"not an active USDT-margined perpetual ({fields})"


def ended(row: Mapping, now_ns: int) -> bool:
    """Whether Binance has delisted the contract of a fapi/v1/exchangeInfo symbol row for good: SETTLING, at or past its
    deliveryDate. Any other status than TRADING, or a SETTLING row without a past date, may be a pause."""
    when = row.get("deliveryDate")
    return row.get("status") == "SETTLING" and type(when) is int and 1 <= when <= now_ns // 1_000_000


def not_trading(rows: list[dict], symbols: list[str]) -> dict[str, str]:
    """The contracts of `symbols` whose Binance fapi/v1/exchangeInfo row says another status than TRADING, with it:
    Nautilus's loader gives no instrument for one. A contract without a row or a status is not among them: nothing says
    that it stopped trading."""
    found = {row.get("symbol"): row.get("status") for row in rows}
    return {symbol: status for symbol in symbols
            if isinstance(status := found.get(symbol), str) and status != "TRADING"}
