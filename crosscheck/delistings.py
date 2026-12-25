"""The contracts Binance delisted while a Paper run traded them, as its journal says (engine.settlement): for the
comparison's replay and audit, and what the sealed run says of them. `read` is a crosscheck.run_journal.Reading."""
from __future__ import annotations

import sys
from typing import Any

from engine.config import symbol_of, utc_text


def of(read: Any) -> dict[str, list]:
    """Each contract Binance delisted while the run traded it: {symbol: [when (ns), the price the run settled it at or
    None]}."""
    return {symbol_of(iid): [at, read.settlements.get(iid, {}).get("price")] for iid, at in sorted(read.delisted.items())}


def said(read: Any) -> list[str]:
    """What a sealed run says of each delisted contract it settled or still holds a position in."""
    found = []
    named = sorted(read.settlements.keys() | read.delisted.keys())
    left = read.positions.held_at({iid: [sys.maxsize] for iid in named})
    for iid in named:
        line = read.settlements.get(iid) or {"reason": "the run ended before it had a price"}
        if line.get("price") is None and not left[(iid, sys.maxsize)]:
            continue
        symbol, at = symbol_of(iid), line.get("termination_ns") or read.delisted.get(iid)
        when = f" at {utc_text(at)}" if at else ""
        if line.get("price") is None:
            found.append(f"{symbol} was delisted{when} and not settled: {line.get('reason')}. Its position stays open at its last mark")
        else:
            other = f"; Nautilus filled it at {', '.join(line['filled_at'])} instead" if line.get("filled_at") else ""
            found.append(f"{symbol} was delisted{when} and settled at {line['price']}, a price inferred from Binance's trades "
                         f"after the delisting and its index before it: Binance publishes none{other}")
    return found
