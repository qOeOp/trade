"""A contract whose tick, step or minimum notional Binance changed since this start loaded it (#6931; live/README.md)."""
from __future__ import annotations

from engine.contract_terms import loaded_terms, still_sendable, terms_changed, venue_terms
from engine.live_connection import deny_staged
from engine.live_records import contract as contract_id
from engine.order_rules import native_cache


def loaded(session, symbols: list[str]) -> dict[str, dict]:
    """The terms this start trades each contract on: of the instrument Nautilus loaded, which engine.live_node has it never load again, or the
    market's for one it loaded none of."""
    cache, market = native_cache(session.any_source()), session.manifest["market"]["terms"]
    found = {symbol: cache.instrument(contract_id(symbol)) for symbol in symbols}
    return {symbol: market[symbol] if item is None else loaded_terms(item) for symbol, item in found.items()}


def terms(session, snapshot: dict, symbols: list[str]) -> dict[str, dict]:
    """The terms of `symbols` loaded, for engine.live_venue.require_admission. One whose tick became finer, or its minimum notional
    smaller (still_sendable), takes no more entries in this start, and the run goes on (the owner, 2027-01-01; #6931): each waits
    for its own read, as a later change can be another. After any other change require_admission ends the run."""
    held, state = loaded(session, symbols), session.connection
    for symbol in symbols:
        try:
            found = venue_terms(snapshot["symbols"][symbol]["instrument"])
            changes = terms_changed(held[symbol], found, "loaded")
            sendable = still_sendable(held[symbol], found)
        except (KeyError, TypeError, ValueError, ArithmeticError):
            continue  # an incomplete read says nothing about the contract
        if sendable and (changes or symbol in state.changed):
            change = "; ".join(changes)
            if symbol not in state.changed:
                state.changed[symbol] = change
                session.event("entries_closed", reason="contract_status", strict=False, symbol=symbol, status="TERMS_CHANGED",
                              detail=change)
            deny_staged(session, "entry_terms_changed", symbol, change or state.changed[symbol])
    return held
