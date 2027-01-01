"""The range `market follow` keeps (market.follow): from its options, or from a --scope-file, which the MCP
service's market_follow tool writes (mcp_service/market.py) and each round's status names (`scope`)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path

from market import importers
from shared.errors import Refusal
from shared.refusals import refuse

SCOPE_POLL = 30  # seconds between reads of a --scope-file between rounds


@dataclass(frozen=True)
class Scope:
    """The deployment's range. `bar_symbols` None is every eligible contract."""
    symbols: list[str]  # the contracts of metrics from metrics_from and aggTrades
    bars_from: date
    metrics_from: date | None  # None: no contract named, and of the pool only the newest month on
    trades_from: date
    bar_symbols: list[str] | None = None
    metrics_pool: bool = False  # also the metrics of every contract due (metrics.due): the newest month's, and every month's from metrics_from


def scope_of(bars_from: date, symbols: list[str], metrics_from: date | None, trades_from: date | None,
             bar_symbols: list[str] | None = None, metrics_pool: bool = False) -> Scope:
    """The range `market follow` keeps, as its options give it: USAGE_ERROR when --symbols lacks a first date,
    EMPTY_SYMBOLS for a malformed contract list."""
    if not symbols:  # nothing reads the first month of trades, and only the pool the first day of metrics
        metrics_from, trades_from = metrics_from if metrics_pool else None, bars_from
    elif metrics_from is None or trades_from is None:
        raise refuse("USAGE_ERROR", "--symbols needs --metrics-from and --trades-from",
                     missing=("--metrics-from", "--trades-from"))
    importers.scope_of(bar_symbols)
    if symbols:
        importers.scope_of(symbols)
    return Scope(symbols=list(symbols), bars_from=bars_from, metrics_from=metrics_from, trades_from=trades_from,
                 bar_symbols=bar_symbols, metrics_pool=metrics_pool)


def scope_record(scope: Scope) -> dict:
    """A scope as a --scope-file holds it, and as each round's status names it (`scope`)."""
    return {"bars_from": scope.bars_from.isoformat()[:7], "bar_symbols": scope.bar_symbols, "symbols": scope.symbols,
            "metrics_from": scope.metrics_from.isoformat() if scope.metrics_from else None,
            "trades_from": scope.trades_from.isoformat()[:7] if scope.symbols else None,
            "metrics_pool": scope.metrics_pool}


def read_scope(path: Path) -> Scope:
    """The scope a --scope-file holds (scope_record's shape; written by the MCP service's market_follow tool):
    USAGE_ERROR when it is unreadable or not that shape."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(found, dict) or set(found) != {"bars_from", "bar_symbols", "symbols", "metrics_from",
                                                         "trades_from", "metrics_pool"}:
            raise ValueError("not a scope record")
        month = lambda text: date.fromisoformat(text + "-01") if text is not None else None  # noqa: E731
        return scope_of(date.fromisoformat(found["bars_from"] + "-01"), found["symbols"] or [],
                        date.fromisoformat(found["metrics_from"]) if found["metrics_from"] else None,
                        month(found["trades_from"]), found["bar_symbols"], found["metrics_pool"] is True)
    except Refusal:
        raise
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise refuse("USAGE_ERROR", f"the scope file {path} is unreadable: {exc}") from None


def stamp(path: Path | None) -> tuple[int, int, int] | None:
    """What tells a rewritten scope file from the one last read: None while there is none. Not its inode, which Docker
    Desktop's bind mounts renumber for an unchanged file (market.files._stamp, #5337)."""
    try:
        found = path.stat() if path is not None else None
    except OSError:
        return None
    return None if found is None else (found.st_ctime_ns, found.st_mtime_ns, found.st_size)


class ScopeFile:
    """A --scope-file as `market follow` reads it: `scope` is the last good range it held, else the one given."""

    def __init__(self, path: Path | None, scope: Scope | None) -> None:
        if scope is not None:  # EMPTY_SYMBOLS at start, as scope_of refuses it
            scope_of(scope.bars_from, scope.symbols, scope.metrics_from, scope.trades_from, scope.bar_symbols)
        self.path, self.scope = path, scope
        self.refusal: dict | None = None
        self.seen: tuple[int, int, int] | None = None
        self.changed()

    def changed(self) -> bool:
        """Whether the file changed since it was last read and holds a new range, now `scope`; a malformed one keeps
        the last and is noted (scope_refusal), which check() calls unhealthy."""
        found = stamp(self.path)
        if self.path is None or found == self.seen:
            return False
        self.seen = found
        try:
            self.scope, self.refusal = read_scope(self.path), None
            return True
        except Refusal as exc:
            self.refusal = {"code": exc.code, "message": exc.message}
            return False

    def noted(self) -> dict:
        return {"scope_refusal": self.refusal} if self.refusal else {}
