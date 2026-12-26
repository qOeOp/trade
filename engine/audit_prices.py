"""The research audit's price checks (engine.audit): each fill's commission at its receipt rate, its price against
the market the replay offered it and, in bars execution, a limit's fills at one timestamp against its bar's volume, each covering stop's trigger against the account it could lose, and the final equity
of a replay that ends with positions open (#5182).

They read the reports and the event history, never market data themselves: a fill's market is the runner's record of
the bar or quote in force (fill_volumes.csv), a stop's loss is measured from the fills of the positions it closes, and
an open position's value is the replay's own valuation of it (exposures.csv.gz).
"""
from __future__ import annotations

import csv
import gzip
from collections import defaultdict
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

import pandas as pd

from engine import protection
from engine.config import EXECUTION_BAR_MINUTES, MINUTE_NS

EXPOSURES = "exposures.csv.gz"  # engine.report.EXPOSURES, written by a replay's capital observer
FILL_VOLUMES = "fill_volumes.csv"  # engine.report.FILL_VOLUMES: each fill's bar volume and market prices
FINDINGS: dict[str, str] = {
    "COMMISSION_RATE_MISMATCH": "A fill's commission differs from its quantity x price x the export receipt's maker "
                                "or taker rate, or its liquidity side or contract has no rate.",
    "FILL_BEYOND_MARKET": "A replay's buy filled below the low, or its sell above the high, of the bar or quote in force "
                          "(fill_volumes.csv), a limit-priced order filled past the other side of it at a price "
                          "not its own limit (#5317), or the reports name no market for a fill.",
    "FILL_ABOVE_BAR_VOLUME": "In bars execution, a limit-priced order's fills at one timestamp exceed four quarters "
                             "of its bar's volume, each rounded up to the size step (#5209).",
    "STOP_BEYOND_ACCOUNT": "A working reduce-only stop would close its quantity only after a loss larger than the "
                           "account's balance, measured from its side's average open price.",
    "OPEN_EQUITY_MISMATCH": "A replay ends with positions open, and its last valuation does not hold exactly those, "
                            "an unrealized PnL differs from its notional and average open price, or the final equity "
                            "differs from the balance plus their unrealized PnL.",
}


def _money(value: str) -> Decimal:
    return Decimal(value.split()[0])


def commission_findings(fills: list[dict], coverage: dict) -> list[str]:
    """Each fill's commission recomputed from its quantity, price and liquidity side at the maker or taker rate
    its contract's export receipt assumes (engine.fee_model charges exactly those, multiplier 1), to within half
    a unit of the reported amount's last place: the source runs in the runner's process, and a venue charging
    other fees still writes reports that agree with each other."""
    rates: dict[str, dict] = {}
    for receipt in (coverage.get("export_receipts") or {}).values():
        assumed = receipt.get("assumed") if isinstance(receipt, dict) else None
        if not isinstance(assumed, dict):
            continue
        for piece in receipt.get("pieces") or []:
            rates[str(piece.get("instrument_id"))] = {"MAKER": assumed.get("maker_fee"),
                                                      "TAKER": assumed.get("taker_fee")}
    findings = []
    for fill in fills:
        rate = (rates.get(fill["instrument_id"]) or {}).get(fill.get("liquidity_side"))
        if rate is None:
            findings.append(f"COMMISSION_RATE_MISMATCH: fill {fill['event_id']} ({fill['instrument_id']}, "
                            f"{fill.get('liquidity_side')}) has no receipt rate")
            continue
        amount = fill["commission"].split()[0]
        places = len(amount.partition(".")[2])
        expected = Decimal(fill["last_qty"]) * Decimal(fill["last_px"]) * Decimal(str(rate))
        if abs(_money(fill["commission"]) - expected) > Decimal(5).scaleb(-places - 1):
            findings.append(f"COMMISSION_RATE_MISMATCH: fill {fill['event_id']} commission {amount} differs from "
                            f"{expected} ({fill['liquidity_side']} {rate})")
    return findings


def _alike(*prices: str | Decimal) -> list[str]:
    """The prices with the same number of decimals, so that 0.0511100 beside 0.0511 reads as the higher one it is."""
    places = max(len(f"{Decimal(price).normalize():f}".partition(".")[2]) for price in prices)
    return [f"{Decimal(price):.{places}f}" for price in prices]


def fill_price_findings(fills: list[dict], run_dir: Path, settlements: set[tuple[str, int]],
                        orders: list[dict]) -> list[str]:
    """engine.audit_prices.fill_price_findings: no replay fill is better than the market the replay offered it, a buy
    at or above `price_low` and a sell at or below `price_high` of its fill_volumes.csv row (engine.write_fill_volumes:
    the last execution bar's low and high, or the last quote's bid and ask). A worse price is the fill model's (a
    resting limit fills at its own price when a bar gaps through it, a market remainder a tick past the bar) and
    passes, but a limit-priced order (of `orders`, the orders report) filled worse than the market at
    another price met a level the market no longer offered: rc7's book still holds an earlier minute's when an order
    reaches a contract before that contract's bar of the minute (#5317). The engine's own settlement fills (an EXPIRATION- order at a priced termination of its contract,
    `settlements`: (instrument, ts) of each InstrumentClose, engine.lifecycle_findings) take the settlement price
    and are not held to the market. One finding per fill."""
    path = run_dir / FILL_VOLUMES
    if not path.is_file():
        return [f"FILL_BEYOND_MARKET: there is no {FILL_VOLUMES}"] if fills else []
    with path.open(newline="", encoding="utf-8") as stream:
        markets = {row["event_id"]: row for row in csv.DictReader(stream)}
    findings, limits = [], {row["client_order_id"]: row["price"] for row in orders if "LIMIT" in row["type"] and row.get("price")}
    for fill in fills:
        if fill["client_order_id"].startswith("EXPIRATION-") and \
                (fill["instrument_id"], pd.Timestamp(fill["ts_event"]).value) in settlements:
            continue
        market = markets.get(fill["event_id"]) or {}
        low, high, price = market.get("price_low"), market.get("price_high"), Decimal(fill["last_px"])
        if not low or not high:
            findings.append(f"FILL_BEYOND_MARKET: fill {fill['event_id']} ({fill['instrument_id']}) has no market "
                            f"price in {FILL_VOLUMES}")
        elif (price < Decimal(low)) if fill["order_side"] == "BUY" else (price > Decimal(high)):
            shown, low, high = _alike(price, low, high)
            findings.append(f"FILL_BEYOND_MARKET: fill {fill['event_id']} ({fill['instrument_id']}, {fill['order_side']} "
                            f"{fill['order_type']}) at {shown} at {fill['ts_event']}, the market offered {low} to {high}")
        elif (limit := limits.get(fill["client_order_id"])) and Decimal(limit) != price and (
                (price > Decimal(high)) if fill["order_side"] == "BUY" else (price < Decimal(low))):
            limit, shown, low, high = _alike(limit, price, low, high)
            findings.append(f"FILL_BEYOND_MARKET: fill {fill['event_id']} ({fill['instrument_id']}, {fill['order_side']} "
                            f"{fill['order_type']} at {limit}) at {shown} at {fill['ts_event']}, past the market's "
                            f"{low} to {high} and not at its limit")
    return findings


def volume_findings(orders: list[dict], fills: list[dict], run_dir: Path) -> list[str]:
    """engine.audit_prices.volume_findings: in bars execution each of a bar's four prices offers a resting order a
    quarter of the bar's volume, rounded to the size step, and with consumed liquidity on (ACCOUNT_CONTRACT, #5209) a
    taken level is not offered again at that stamp, so a limit-priced order's fills at one timestamp stay within four
    rounded-up quarters of its bar's fill_volumes.csv volume. Market-priced orders are not held to it: their remainder
    fills a tick worse. One finding per order and timestamp. Only a fill at its bar's stamp, where the engine offered
    the bar's four prices, is checked: one between stamps (an order sent from a timer or another feed) met the close
    the bar left in the book, and a fill without a bar volume is not checked."""
    path = run_dir / FILL_VOLUMES
    if not path.is_file():
        return []
    close = EXECUTION_BAR_MINUTES * MINUTE_NS - 1_000_000  # a bar's stamp after its open (engine.write_fill_volumes)
    with path.open(newline="", encoding="utf-8") as stream:
        bars = {row["event_id"]: row.get("bar_volume") or "" for row in csv.DictReader(stream)
                if row.get("bar_ts_open_ns") and row.get("ts_event_ns")
                and int(row["ts_event_ns"]) == int(row["bar_ts_open_ns"]) + close}
    kinds = {row["client_order_id"]: row["type"] for row in orders}
    filled: defaultdict[tuple[str, str, str], Decimal] = defaultdict(Decimal)
    for row in fills:
        if "LIMIT" in kinds.get(row["client_order_id"], "") and bars.get(row["event_id"]):
            filled[row["client_order_id"], row["ts_event"], bars[row["event_id"]]] += Decimal(row["last_qty"])
    findings = []
    for (identity, stamp, volume), quantity in filled.items():
        exponent = quantity.as_tuple().exponent  # the fills' size step, as Nautilus writes them
        if not isinstance(exponent, int):
            raise ValueError(f"order {identity} has a non-finite fill quantity at {stamp}")
        step = Decimal(1).scaleb(exponent)
        if quantity > (Decimal(volume) / 4 / step).to_integral_value(ROUND_CEILING) * step * 4:
            findings.append(f"FILL_ABOVE_BAR_VOLUME: order {identity} filled {quantity} at {stamp}, bar volume {volume}")
    return findings


def stop_findings(events: list[dict], accounts: list[dict], positions: list[dict]) -> list[str]:
    """engine.audit_prices.stop_findings: after each timestamp's events, every working reduce-only stop (as
    engine.uncovered_intervals counts one: ACCEPTED, with an unfilled quantity) of a contract whose orders or fills
    changed then, on the closing side of a strategy's open positions there, is held to the account: its unfilled
    quantity (at most the side's) x the distance from the side's average open price to its trigger against the side x
    the contract's multiplier must not exceed the account's balance then (the latest account.csv total at or before
    that time). A stop past that bound protects nothing the account still has. One finding per stop; a stop with no
    trigger price yet (a trailing stop before the engine sets one) is not checked. A position's side is its opening
    order's (the positions report's opening_order_id), and at each timestamp the fills that open or add apply before
    those that reduce: the history orders one nanosecond's orders by their IDs, not as the engine filled them."""
    multipliers = {row["instrument_id"]: Decimal(row["multiplier"]) for row in positions}
    sides_of_order = {event["client_order_id"]: event["order_side"] for event in events
                      if event["type"] == "OrderInitialized"}
    opening = {row["position_id"]: sides_of_order.get(row["opening_order_id"]) for row in positions}

    def reduces(event: dict) -> bool:
        return event["type"] == "OrderFilled" and opening.get(event.get("position_id")) not in (None, event["order_side"])
    balances = sorted((pd.Timestamp(row["ts_event"]).value, Decimal(row["total"])) for row in accounts)
    held: defaultdict[str, Decimal] = defaultdict(Decimal)  # position ID -> open quantity
    cost: defaultdict[str, Decimal] = defaultdict(Decimal)  # position ID -> open quantity x its open prices
    side_of: dict[str, tuple[str, str, str]] = {}
    sides: defaultdict[tuple[str, str, str], list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    orders: dict[str, dict] = {}
    resting: defaultdict[tuple[str, str], set[str]] = defaultdict(set)  # (strategy, contract) -> working stops
    timeline: defaultdict[int, list[dict]] = defaultdict(list)
    for event in events:
        timeline[int(event["ts_event"])].append(event)
    found: dict[str, str] = {}
    at_balance = 0
    for timestamp in sorted(timeline):
        touched: set[tuple[str, str]] = set()
        for event in sorted(timeline[timestamp], key=reduces):
            kind, identity = event["type"], event["client_order_id"]
            if kind == "OrderInitialized":
                orders[identity] = {"scope": (event["strategy_id"], event["instrument_id"]),
                                    "side": event["order_side"], "type": event["order_type"],
                                    "reduce_only": event.get("reduce_only") is True, "status": "INITIALIZED",
                                    "quantity": Decimal(event["quantity"]), "filled": Decimal(0),
                                    "trigger": event.get("trigger_price")}
            order = orders.get(identity)
            if order is None:
                continue  # engine.uncovered_intervals refuses the history
            touched.add(order["scope"])
            if kind == "OrderAccepted":
                order["status"] = "ACCEPTED"
            elif kind == "OrderUpdated":
                order["quantity"] = Decimal(event["quantity"]) if event.get("quantity") is not None else order["quantity"]
                order["trigger"] = event.get("trigger_price") or order["trigger"]
                order["status"] = "ACCEPTED" if order["status"] in ("ACCEPTED", "PENDING_UPDATE") else order["status"]
            elif kind == "OrderPendingUpdate" and order["status"] == "ACCEPTED":
                order["status"] = "PENDING_UPDATE"
            elif kind == "OrderModifyRejected" and order["status"] == "PENDING_UPDATE":
                order["status"] = "ACCEPTED"
            elif kind in ("OrderTriggered", "OrderCanceled", "OrderExpired", "OrderDenied", "OrderRejected"):
                order["status"] = "ENDED"
            elif kind == "OrderFilled":
                position, quantity, price = event["position_id"], Decimal(event["last_qty"]), Decimal(event["last_px"])
                order["filled"] += quantity
                if held[position] == 0:
                    opened = opening.get(position) or event["order_side"]
                    side_of[position] = (*order["scope"], "LONG" if opened == "BUY" else "SHORT")
                    cost[position] = Decimal(0)
                totals = sides[side_of[position]]
                if (side_of[position][2] == "LONG") == (event["order_side"] == "BUY"):
                    change = quantity, quantity * price
                elif held[position] > 0:
                    change = -min(quantity, held[position]), -cost[position] * min(quantity, held[position]) / held[position]
                else:
                    change = Decimal(0), Decimal(0)  # engine.uncovered_intervals refuses a reduction below zero
                held[position] += change[0]
                cost[position] += change[1]
                totals[0] += change[0]
                totals[1] = totals[1] + change[1] if totals[0] else Decimal(0)
            working = (order["reduce_only"] and order["type"] in protection.STOP_TYPES and order["status"] == "ACCEPTED"
                       and order["quantity"] > order["filled"])
            (resting[order["scope"]].add if working else resting[order["scope"]].discard)(identity)
        while at_balance < len(balances) and balances[at_balance][0] <= timestamp:
            at_balance += 1
        if not at_balance:
            continue
        balance = balances[at_balance - 1][1]
        for scope in touched:
            for identity in sorted(resting[scope] - found.keys()):
                order = orders[identity]
                side = (*scope, "LONG" if order["side"] == "SELL" else "SHORT")
                quantity, total = sides[side] if side in sides else (Decimal(0), Decimal(0))
                if order["trigger"] is None or quantity <= 0:
                    continue
                average, trigger = total / quantity, Decimal(order["trigger"])
                closed = min(order["quantity"] - order["filled"], quantity)
                loss = closed * (average - trigger if side[2] == "LONG" else trigger - average) \
                    * multipliers.get(side[1], Decimal(1))
                if loss > balance:
                    found[identity] = (f"STOP_BEYOND_ACCOUNT: stop {identity} ({side[0]}, {side[1]}, {side[2]}) "
                                       f"triggers at {trigger}, {closed} from an average open of {average:.10g}: a "
                                       f"loss of {loss:.2f} USDT against a balance of {balance} at "
                                       f"{pd.Timestamp(timestamp, tz='UTC').isoformat()}")
    return list(found.values())


def open_equity_findings(run_dir: Path, positions: list[dict], final_balance: Decimal, summary: dict) -> list[str]:
    """engine.audit_prices.open_equity_findings: a replay that ends with positions open values them in its last
    exposures.csv.gz rows, before the window's end; those rows hold exactly the open positions, each one's unrealized
    PnL is its notional less its quantity x multiplier x average open price (the reverse for a short) to within a
    cent per position, and the final equity is the account balance plus their unrealized PnL to the 1e-8 the flat
    check allows."""
    held = {row["position_id"]: row for row in positions if not row["ts_closed"]}
    if not held:
        return []
    path = run_dir / EXPOSURES
    if not path.is_file():
        return [f"OPEN_EQUITY_MISMATCH: {len(held)} positions are open at the end and there is no {EXPOSURES}"]
    end = pd.Timestamp(summary["period_end_utc"]).value
    last: int | None = None
    rows: list[dict] = []
    with gzip.open(path, "rt", newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            stamp = int(row["ts_event_ns"])
            if stamp >= end:
                break
            if stamp != last:
                last, rows = stamp, []
            rows.append(row)
    if {row["position_id"] for row in rows} != set(held):
        return [f"OPEN_EQUITY_MISMATCH: the last valuation ({last}) holds {sorted(row['position_id'] for row in rows)}, "
                f"the open positions are {sorted(held)}"]
    findings, unrealized = [], Decimal(0)
    for row in rows:
        position = held[row["position_id"]]
        cost = Decimal(position["quantity"]) * Decimal(position["multiplier"]) * Decimal(position["avg_px_open"])
        expected = _money(row["notional_value"]) - cost
        expected = expected if position["side"] == "LONG" else -expected
        unrealized += _money(row["unrealized_pnl"])
        if abs(_money(row["unrealized_pnl"]) - expected) > Decimal("0.01"):
            findings.append(f"OPEN_EQUITY_MISMATCH: position {row['position_id']} unrealized "
                            f"{row['unrealized_pnl']} differs from {expected:.8f} (its notional and average open)")
    if abs(final_balance + unrealized - Decimal(summary["final_equity_usdt"])) > Decimal("0.00000001"):
        findings.append(f"OPEN_EQUITY_MISMATCH: final equity {summary['final_equity_usdt']} differs from the balance "
                        f"{final_balance} plus the open positions' unrealized {unrealized}")
    return findings
