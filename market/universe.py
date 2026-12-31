"""The common tradable range (`market.classify_contract`, `market.monthly_universe`,
`market.membership_path`, `market.selection`).

A versioned rule, fixed before the data: at the start of each UTC month the members are every
eligible contract that traded on the day before and whose unbroken run of trading days up to it is
at least `LISTED_DAYS` long. Not ranked, no top N; a contract delisted later stays in the months it
qualified for. Eligible: USDT perpetuals of coins, excluding index contracts, other contract types,
non-coin underlyings (equities, commodities and other TRADIFI) and stablecoin base assets.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json

from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


RULE = "usdt-perp-listed30d-v2"
LISTED_DAYS = 30  # uncalibrated example value, fixed with the rule
BEGUN_DAYS = 3  # how long into a month a start computes its members while the import waits for archives (market.follow.LAG_DAYS)
STABLECOINS = frozenset({"USDC", "FDUSD", "TUSD", "USDP", "DAI", "BUSD"})
# Index contracts by name, for when exchangeInfo no longer lists them (every one has archives).
INDEX_ALIASES = frozenset({"ALLUSDT", "BLUEBIRDUSDT", "BTCDOMUSDT", "DEFIUSDT", "DOTECOUSDT", "FOOTBALLUSDT"})


def classify_contract(symbol: str, exchange_info_item: dict | None) -> dict:
    """market.classify_contract: {symbol, eligible, reason}; reason not_usdt_perpetual, index,
    contract_type:<value>, underlying:<value> or stablecoin, None when eligible."""

    def out(reason: str | None) -> dict:
        return {"symbol": symbol, "eligible": reason is None, "reason": reason}
    if not isinstance(symbol, str) or not symbol.endswith("USDT") or "_" in symbol:
        return out("not_usdt_perpetual")
    item = exchange_info_item
    if item is None:
        if symbol in INDEX_ALIASES:
            return out("index")
        return out("stablecoin" if symbol.removesuffix("USDT") in STABLECOINS else None)
    if (not isinstance(item, dict) or item.get("symbol") != symbol
            or not all(isinstance(item.get(key), str) for key in ("contract_type", "underlying_type", "base_asset"))):
        raise refuse("EXCHANGE_INFO_MALFORMED",
                     f"the exchange metadata of {symbol} lacks its contract type, underlying type or base asset, or "
                     "names another contract", missing=(symbol,))
    if item["underlying_type"] == "INDEX":
        return out("index")
    if item["contract_type"] != "PERPETUAL":
        return out(f"contract_type:{item['contract_type']}")
    if item["underlying_type"] != "COIN":
        return out(f"underlying:{item['underlying_type']}")
    if item["base_asset"] in STABLECOINS:
        return out("stablecoin")
    return out(None)


def item_of(symbol: str, row: dict) -> dict:
    """The classification input of a stored terms row; a row without one (an `inferred` row a market of an earlier
    version stored) is CHECK_FAILED."""
    if row["classification"] is None:
        raise refuse("CHECK_FAILED", f"instrument row of {symbol} breaks classification is not null (an inferred row "
                     "the market no longer stores)", missing=("instrument", symbol))
    found = json.loads(row["classification"])
    quote = found.get("quote_asset") or ""
    return {"symbol": symbol, "contract_type": found.get("contract_type"), "underlying_type": found.get("underlying_type"),
            "base_asset": symbol[:-len(quote)] if quote and symbol.endswith(quote) else symbol}


def coin_rows(symbol: str, rows: list[dict]) -> list[dict]:
    """Of a symbol's stored terms rows, those that can be of the contract the market holds bars of: they name the
    underlying type COIN. Only coins' bars are imported, so a row of another type is of another contract of the
    symbol."""
    return [row for row in rows if item_of(symbol, row)["underlying_type"] == "COIN"]


def precedes(item: dict | None, month: date) -> bool:
    """The whole month lies before the listing of `item`'s contract, an equity or other non-coin: what bears the symbol
    then, if anything, is an earlier contract, with neither the item's terms nor its status. Only a stated type says
    so: a delisting coin has none, a premarket one is the coin it becomes, and an index keeps its name."""
    return (item is not None and item["onboard_date"] is not None and _states_type(item)
            and item["underlying_type"] not in ("COIN", "PREMARKET", "INDEX")
            and clock.day_ms(clock.next_month(month)) <= item["onboard_date"])


def contract_in_month(symbol: str, seen: list[dict], item: dict | None, month: date) -> dict:
    """The classification (classify_contract's) of the contract that bears `symbol` in `month`; `seen` are its stored
    terms rows, the earliest observed first, and `item` its exchangeInfo contract.

    A symbol never seen is classified by `item`, a seen one by its earliest row: a later row of the same contract is
    recorded and never reclassifies it. The months before a non-coin listed (`precedes`) are an earlier contract's, of
    which nothing is recorded: classified by name, as any contract exchangeInfo no longer lists. A contract listed after that row is another one, classified by `item` from its onboard month;
    without its onboard time (exchangeInfo dropped it), by the rows that name another underlying type, from the month
    of the row. A month two contracts share is imported only when both are eligible. A delisting contract (its type not
    stated, or delivering) keeps the class its stored rows give it, and a premarket one is never reclassified: it keeps
    its symbol when it graduates."""
    start, end = clock.day_ms(month), clock.day_ms(clock.next_month(month))
    earliest = item_of(symbol, seen[0]) if seen else item
    first = classify_contract(symbol, earliest)
    onboard = item["onboard_date"] if item is not None else None
    if not seen or onboard is not None and onboard <= seen[0]["observed_at"]:
        return classify_contract(symbol, None) if precedes(item, month) else first
    underlying = item_of(symbol, seen[0])["underlying_type"]
    # (time, underlying type, classification) of each contract, as stored
    contracts = [(seen[0]["observed_at"], underlying, first)]
    newest = {underlying: first}  # each underlying type's classification by its newest row that states a type
    for row in seen[1:]:
        stated = item_of(symbol, row)
        if not _states_type(stated):
            continue
        kind, found = stated["underlying_type"], classify_contract(symbol, stated)
        newest[kind] = found
        if kind != contracts[-1][1] != "PREMARKET":
            contracts.append((row["observed_at"], kind, found))
    if item is not None and onboard is not None:
        kind = item["underlying_type"]
        listed = newest[kind] if kind in newest and not _states_type(item) else classify_contract(symbol, item)
        if contracts[-1][1] == "PREMARKET":
            kind, listed = contracts[-1][1:]
        if len(contracts) > 1 and contracts[-1][1] == kind:
            contracts.pop()  # the listed contract itself: its onboard time is known
        contracts.append((onboard, kind, listed))
    bears = first
    for at, _, found in contracts[1:]:
        if at < end and (at <= start or bears["eligible"]):
            bears = found
    return bears


def _states_type(item: dict) -> bool:
    return item["contract_type"] not in ("", "PERPETUAL_DELIVERING")


def _first_day(value) -> bool:
    return isinstance(value, date) and not isinstance(value, datetime) and value.day == 1


def monthly_universe(classifications: list[dict], trading_days: dict[str, set[date]], month: date) -> list[str]:
    """market.monthly_universe: the sorted member symbols of the month start `month`. A member traded on
    the day before the month and its unbroken run of trading days up to it is at least LISTED_DAYS long."""
    if not _first_day(month):
        raise refuse("MONTH_NOT_FIRST_DAY", f"{month!r} is not a month start", missing=("month",))
    members, eve = [], month - timedelta(days=1)
    for symbol in sorted({item["symbol"] for item in classifications if item["eligible"]}):
        days = trading_days.get(symbol) or set()
        if eve not in days:
            continue
        start = eve
        while start - timedelta(days=1) in days:
            start -= timedelta(days=1)
        if (month - start).days >= LISTED_DAYS:
            members.append(symbol)
    return members


def merge_months(rows: list[tuple[date, str]]) -> dict[str, list[list[int]]]:
    """Each member month as [month start, next month start) in UTC nanoseconds; touching intervals merge."""
    paths: dict[str, list[list[int]]] = {}
    for month, symbol in sorted(rows, key=lambda row: (row[1], row[0])):
        start, end = clock.day_ns(month), clock.day_ns(clock.next_month(month))
        intervals = paths.setdefault(symbol, [])
        if intervals and intervals[-1][1] == start:
            intervals[-1][1] = end
        else:
            intervals.append([start, end])
    return paths


def rule_of(market, market_day: str | None) -> str:
    """The universe rule of the newest month's rows at the market day (every market day, None included); RULE with no rows."""
    from market import files, schema
    for entry in reversed(files.entries(market, "universe_month", None, None, files.visible("universe_month", market_day, None))):
        for batch in files.file_batches(files.file_bytes(market, entry), schema.UNIVERSE_MONTH):
            if batch.num_rows:
                return batch.column("universe_rule")[0].as_py()
    return RULE


def membership_path(market, market_day: str, window_end: int, now_ns: int | None = None,
                    symbols: list[str] | None = None) -> dict:
    """market.membership_path: {universe_rule, membership: {symbol: [[start_ns, end_ns], ...]}} at an exact
    market day; with `now_ns`, that of a start on `symbols` (None: the pool), with the month just begun (begun)."""
    from market import files
    try:
        resolved = files.resolve_day(market, market_day)
    except Refusal as exc:
        raise refuse("MARKET_DAY_UNRESOLVED", f"market day {market_day!r} does not resolve ({exc.code})",
                     missing=(str(market_day),)) from exc
    if resolved != market_day:
        raise refuse("MARKET_DAY_UNRESOLVED", f"{market_day!r} is not an exact market day",
                     missing=(str(market_day),))
    rows = months_of(market, market_day)
    if rows and now_ns is not None and clock.day_ns(clock.next_month(rows[-1][0])) <= now_ns:
        rows += begun(market, market_day, now_ns, window_end, symbols)
    if not rows:
        raise refuse("UNIVERSE_EMPTY_AT_DAY", f"market day {market_day} has no universe month", missing=(market_day,))
    last = max(month for month, _ in rows)
    if clock.day_ns(clock.next_month(last)) < window_end:
        raise refuse("UNIVERSE_NOT_COVERING_WINDOW",
                     f"the universe at {market_day} ends with {last:%Y-%m}, before the window end",
                     missing=(clock.next_month(last).strftime("%Y-%m"),))
    return {"universe_rule": rule_of(market, market_day), "membership": merge_months(rows)}


def terms_history(market) -> dict[str, list[dict]]:
    """Each contract's stored terms rows, the earliest observed first."""
    from market import files
    found: dict[str, list[dict]] = {}
    for batch in files.scan(market, None, "instrument"):
        for row in batch.to_pylist():
            found.setdefault(row["symbol"], []).append(row)
    return {symbol: sorted(rows, key=lambda row: row["observed_at"]) for symbol, rows in found.items()}


def trading_days(market, symbols: list[str] | None, low: date, high: date) -> dict[str, set[date]]:
    """Each contract's UTC days in [low, high) with at least one traded one-minute LAST bar; with `symbols` None, of
    every contract that has one."""
    import pyarrow as pa
    import pyarrow.compute as pc
    from market import files, sources
    found: dict[str, set[date]] = {symbol: set() for symbol in symbols or ()}
    if symbols is not None and not symbols:
        return found
    for batch in files.scan(market, None, "bar", symbols, clock.day_ms(low), clock.day_ms(high)):
        traded = batch.filter(pc.and_(pc.equal(batch.column("price_type"), "LAST"),
                                      pc.greater(batch.column("volume"), 0)))
        days = pa.table({"symbol": traded.column("symbol"),
                         "day": pc.divide(traded.column("ts_open"), sources.DAY)}).group_by(["symbol", "day"]).aggregate([])
        for symbol, day in zip(days.column("symbol").to_pylist(), days.column("day").to_pylist(), strict=True):
            found.setdefault(symbol, set()).add(date(1970, 1, 1) + timedelta(days=int(day)))
    return found


def stored_members(market, month: date) -> set[str]:
    """The members the market holds of `month`."""
    import pyarrow.compute as pc
    from market import files
    found: set[str] = set()
    for batch in files.scan(market, None, "universe_month", None, clock.day_ms(month),
                            clock.day_ms(clock.next_month(month))):
        found.update(batch.filter(pc.equal(batch.column("universe_rule"), RULE)).column("symbol").to_pylist())
    return found


_BEGUN: dict[tuple, list[str]] = {}  # (market root, month, files.files_digest, contracts asked for) -> the members (begun)


def begun_members(market, month: date, symbols: list[str] | None = None) -> list[str]:
    """The members of `month`, which has begun (of `symbols` only, when given), before the market holds its last look-back days: those of the stored bars,
    and Binance's daily klines for the days after them. Its import gives the same (store._computed): a day has a traded minute
    where its kline has volume, and every contract with the whole look-back is stored once its first day is (one `market follow` was told to drop after the bars' end is not known here and still counts).
    UNIVERSE_NOT_COVERING_WINDOW before, and while a contract that traded to the bars' end is not the one Binance lists
    by its symbol now (it lists none, or one listed since): the klines would not be its own."""
    from market import files, sources
    low, stored = month - timedelta(days=LISTED_DAYS), files.last_day(market, "bar")
    if stored is None or stored < low:
        raise refuse("UNIVERSE_NOT_COVERING_WINDOW", f"the market's bars end on {stored}, before the {LISTED_DAYS} "
                     f"days {month:%Y-%m} looks back on", missing=(f"{month:%Y-%m}",))
    items = {item["symbol"]: item for item in sources.rest_exchange_info(patient=False)[1]}
    seen, days = terms_history(market), trading_days(market, symbols, low, month)
    classes = [contract_in_month(symbol, seen.get(symbol, []), items.get(symbol), month) for symbol in sorted(days)]
    held = {low + timedelta(days=at) for at in range((min(stored + timedelta(days=1), month) - low).days)}
    left = clock.day_ms(stored + timedelta(days=1)), clock.day_ms(month)
    whole = [item["symbol"] for item in classes if item["eligible"] and days[item["symbol"]] >= held] if left[0] < left[1] else []
    if other := [symbol for symbol in whole if symbol not in items or (items[symbol]["onboard_date"] or 0) >= clock.day_ms(low + timedelta(days=1))]:
        raise refuse("UNIVERSE_NOT_COVERING_WINDOW", f"{month:%Y-%m} waits for its import: Binance no longer lists the contract "
                     f"the market holds of {', '.join(other)}", missing=(f"{month:%Y-%m}", *other))
    for symbol in whole:
        days[symbol] |= sources.traded_days(symbol, *left)
    return monthly_universe(classes, days, month)


def begun(market, market_day: str, now_ns: int, until_ns: int, symbols: list[str] | None = None) -> list[tuple[date, str]]:
    """(month, symbol) rows of the month holding `now_ns` that `market_day` does not show yet: Binance publishes the archives
    its import waits for (market.follow._bars_ready) hours after the month begins (#6701). By the import's own rule and
    classification (begun_members), so they are the members it records; those it recorded once it has, which the market day shows only when the eve's metrics,
    premium and index series are in too (files.day_end). None ([]) unless `market_day` is the
    newest, that month alone may be missing, `until_ns` lies in it and it began at most BEGUN_DAYS ago: a market further
    behind is refused as before."""
    from market import files
    month = clock.ms_day(now_ns // 10**6).replace(day=1)
    held = files.entries(market, "universe_month")
    newest = clock.ms_day(held[-1].start_ms) if held else None
    if newest is None or month not in (newest, clock.next_month(newest)) or market_day != files.latest_market_day(market) \
            or until_ns > clock.day_ns(clock.next_month(month)) or now_ns >= clock.day_ns(month + timedelta(days=BEGUN_DAYS)):
        return []
    if newest == month:
        return [(month, symbol) for symbol in sorted(stored_members(market, month))]
    key = str(market.root), month, files.files_digest(market), tuple(symbols) if symbols is not None else None
    if key not in _BEGUN:
        _BEGUN[key] = begun_members(market, month, symbols)
    return [(month, symbol) for symbol in _BEGUN[key]]


def selection(market: dict, at: str | None, symbols: list[str] | None, now_ns: int,
              until_ns: int | None = None) -> tuple[str, dict, list[str]]:
    """The market day `at` (None: the latest), its membership object for the chosen contracts and the contracts: the
    given ones, or (symbols None, Paper's pool) every member held from `now_ns` to `until_ns` (default `now_ns`: a
    Paper start's latest input start, paper.runs). The universe must cover `until_ns`, a month just begun included (begun). A Paper or Live run's universe
    file; Live always names its contracts."""
    from market import files
    until_ns = now_ns if until_ns is None else until_ns
    opened = files.open_market(market, "reader")
    market_day = files.resolve_day(opened, at)
    found = membership_path(opened, market_day, until_ns, now_ns, symbols)
    members = found["membership"]
    if symbols is None:  # membership changes only at month starts: both ends stand for every instant between
        symbols = sorted(symbol for symbol, intervals in members.items()
                         if all(any(low <= instant < high for low, high in intervals) for instant in (now_ns, until_ns)))
        if not symbols:
            raise refuse("UNIVERSE_EMPTY", f"market day {market_day} has no member for the current month",
                         missing=("symbols",))
    if not symbols or len(set(symbols)) != len(symbols):
        raise refuse("EMPTY_SYMBOLS", "the contract list is empty or repeats a contract", missing=("symbols",))
    return market_day, {"universe_rule": found["universe_rule"],
                        "membership": {symbol: members.get(symbol, []) for symbol in symbols}}, list(symbols)


def outside(membership: dict, symbols: list[str], *instants: int) -> list[str]:
    """The contracts of `symbols` the universe `membership` ({symbol: [[start_ns, end_ns], ...]}) does not hold at
    every one of `instants`: a Paper runner refuses each at its input start (engine.paper PAPER_NOT_IN_UNIVERSE), and
    neither Paper nor Live offers them (paper.preparation.defaults, live.control.candidate). The universe changes only at
    month starts, so two instants at most a month apart stand for every one between."""
    return [symbol for symbol in symbols
            if not all(any(low <= at < high for low, high in membership.get(symbol, [])) for at in instants)]


def offered(market: dict, last: dict, now_ns: int) -> tuple[list[str], list[str]]:
    """(the contracts Paper and Live offer for a candidate whose last research replay is `last`
    (ledger.paper.last_research_symbols), that replay's the current month's universe does not hold). A replay of the pool
    offers the pool as it is now: its own contracts were the pool of its window, without any listed since (#6509). One on named contracts offers those the universe still holds."""
    if last["pool"]:
        return selection(market, None, None, now_ns)[2], []
    absent = outside(selection(market, None, last["symbols"], now_ns)[1]["membership"], last["symbols"], now_ns)
    return [symbol for symbol in last["symbols"] if symbol not in absent], absent


def months_of(market, market_day: str | None) -> list[tuple[date, str]]:
    """(month, symbol) rows at the market day, in (month, symbol) order."""
    from market import files
    return [(month, symbol) for batch in files.read_table(market, market_day, "universe_month")
            for month, symbol in zip(*(batch.column(name).to_pylist() for name in ("month", "symbol")), strict=True)]


def month_file(symbols: list[str], month: str, now_ns: int) -> bytes | None:
    """The file of `month` (YYYY-MM) for a running Paper or Live run of `symbols` (engine.membership): {"market_day", its
    eve; "members"}, the run's contracts in that month's universe by the rule (monthly_universe), from Binance's public
    daily klines. The host needs no market directory for it, and has it before the month begins. A run's contracts were
    eligible at its start and are not classified again. None while the eve is not over and one of them has yet to trade
    on it: the caller asks again."""
    from market import sources
    begins = date.fromisoformat(f"{month}-01")
    low, high = clock.day_ms(begins - timedelta(days=LISTED_DAYS)), clock.day_ms(begins)
    days: dict[str, set[date]] = {}
    for symbol in symbols:
        days[symbol] = sources.traded_days(symbol, low, high)
    eve = begins - timedelta(days=1)

    def members() -> list[str]:
        return monthly_universe([{"symbol": symbol, "eligible": True} for symbol in symbols], days, begins)
    found = members()
    if now_ns < clock.day_ns(begins):
        for traded in days.values():
            traded.add(eve)
        if members() != found:
            return None
    return json.dumps({"market_day": eve.isoformat(), "members": found}, sort_keys=True).encode()
