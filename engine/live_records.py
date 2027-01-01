"""Existing private record writes and frozen native strategy identity."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
from nautilus_trader.model import InstrumentId, StrategyId
from engine.config import atomic, instrument_id, read_regular_file
from engine.load import strategy_id
from engine.order_rules import unclosed

def write_json(path: Path, value: dict) -> None:
    atomic(path, (json.dumps(value, sort_keys=True, default=str) + "\n").encode(), mode=0o600)


def keep(output: Path, prefix: str, snapshot: dict) -> str:
    """Keep an account read in the run's directory as <prefix>-<observed_ns>.json; returns that name. Its
    monotonic_ns (engine.live_venue.moment) means nothing to another process and is not written."""
    name = f"{prefix}-{snapshot['observed_ns']}.json"
    write_json(output / name, {key: value for key, value in snapshot.items() if key != "monotonic_ns"})
    return name


NEVER_ARRIVED = "entry_never_arrived"  # entry_denied's detail of an entry proven not to be at Binance (engine.live_absent)


UNHEARD = ("OrderPendingCancel", "OrderCancelRejected")  # neither says that Binance has the order


def never_arrived(rows: list[dict]) -> set[str]:
    """The entries lost for good: one Binance answered after all is not."""
    lost: set[str] = set()
    for row in rows:
        if row.get("event") == "entry_denied" and row.get("detail") == NEVER_ARRIVED:
            lost.add(row["client_order_id"])
        elif row.get("event") == "order" and row["native"].get("type") not in UNHEARD:
            lost.discard(row["native"].get("client_order_id"))
    return lost


def journal(output: Path) -> list[dict]:
    """The run's events.jsonl (engine.live_session.Session.event), row by row. An unreadable file, or a line that is
    not a JSON object, raises: each caller decides what a damaged journal means for it."""
    rows = [json.loads(line) for line in read_regular_file(output / "events.jsonl").decode().splitlines() if line]
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("a journal line is not a JSON object")
    return rows


def unanswered(rows: list[dict]) -> bool:
    """Whether the journal's native events leave an order submitted and nothing heard of it since: a kill or an
    interruption came before Binance's answer (#6605). A hold that ended flat has asked for it long enough."""
    sent: set[str] = set()
    for row in rows:
        if row.get("event") == "venue_flat_while_held":
            sent.clear()
        found = row["native"] if row.get("event") == "order" else {}
        if found.get("type") == "OrderSubmitted":
            sent.add(found["client_order_id"])
        elif found.get("type") not in UNHEARD:
            sent -= {found.get("client_order_id")}
    return bool(sent - never_arrived(rows))


def strategy_ids(manifest: dict) -> dict[str, StrategyId]:
    """Each contract's instance has its own native identity, LIVE-<run>-<coin> (the user, 2026-11-13); fresh
    construction and observation-only recovery share it."""
    run = hashlib.sha256(manifest["run_id"].encode()).hexdigest()[:12]
    return {symbol: StrategyId(f"LIVE-{run}-{strategy_id(symbol).split('-', 1)[1]}") for symbol in manifest["symbols"]}


def contract(symbol: str) -> InstrumentId:
    return InstrumentId.from_str(instrument_id(symbol))


def owned(query, manifest: dict, **filters) -> list:
    """`query` (a native cache method taking strategy_id) over every instance of the run."""
    return [item for strategy in strategy_ids(manifest).values() for item in query(strategy_id=strategy, **filters)]


def pending_orders(cache, strategy_id=None, absent=frozenset()) -> list:
    """The unclosed orders, initialized local ones included (engine.order_rules.unclosed): Cache.orders would build
    each order the run ever sent, on 1 s timers for as long as the run lasts. Those in `absent` (Session.absent.orders) are left
    out until Binance answers them after all."""
    return [order for order in unclosed(cache, {} if strategy_id is None else {"strategy_id": strategy_id})
            if str(order.client_order_id) not in absent or order.venue_order_id is not None]
