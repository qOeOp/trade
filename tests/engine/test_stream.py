"""The streamed replay equals BacktestNode on the same inputs: every event the strategy sees, every
order, fill, position, account row and exposure, with chunks of one event and session windows of six
hours over contracts with gaps, a non-ASCII name, funding stamped on a bar close and a settlement."""

import csv
import gzip
import hashlib
import json
import re
import tempfile
import unittest
from dataclasses import dataclass
from datetime import date
from unittest.mock import patch
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
from nautilus_trader.model import (
    InstrumentClose, InstrumentCloseType, InstrumentId, InstrumentStatus, MarketStatusAction, Price,
)
from nautilus_trader.persistence import ParquetDataCatalog

from engine import live_records, order_rules, paper_source, strategy as strategy_runtime
from engine import load, report, run, warmup
from engine.compare import report_fingerprint
from engine.audit_prices import fill_price_findings
from engine.report import write_fill_volumes
from engine.config import ACCOUNT_CONTRACT, METRICS_RHYTHMS, Refusal, execution_account, instrument_id, parse_window, read_universe, utc_text
from engine.fill import fill_model
from engine.load import load_strategy, read_market
from market import instrument, lifecycle, writers
from shared import errors
from tests.engine.helpers import paper_start
from tests.helpers import refused


UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
POSITION_ID = re.compile(r"'position_id': '[^']*'")
MIN, DAY = 60_000, 86_400_000
START = 1_767_225_600_000  # 2026-01-01T00:00:00Z, ms
DAYS = 2
END = START + DAYS * DAY
TERMS = {"price_increment": "0.01", "size_increment": "0.001", "max_quantity": None, "min_quantity": None,
         "min_notional": None, "max_price": None, "min_price": None, "terms_source": "inferred", "observed_at": 0}
PROBE = '''
from datetime import timedelta
from decimal import Decimal
from nautilus_trader.model import BarType, OrderSide, TimeInForce
from nautilus_trader.trading import Strategy


class Probe(Strategy):
    """From trade start: on each timer, closes its position or, flat and with nothing working, buys with a
    marketable limit; on each quarter bar, flat and with nothing working, rests a 15-minute GTD limit below the
    close; a reduce-only stop protects each new position."""

    WARMUP = {"15-MINUTE": 0}

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.trade_start, self.n, self.seen = instrument_id, kw["trade_start_ns"], 0, []
        self.close, self.marks_held = None, set()

    def on_start(self):
        self.minute = BarType.from_str(f"{self.iid}-1-MINUTE-LAST-EXTERNAL")
        self.quarter = BarType.from_str(f"{self.iid}-15-MINUTE-LAST-EXTERNAL")
        self.subscribe_bars(self.minute)
        self.subscribe_bars(self.quarter)
        self.subscribe_mark_prices(self.iid)
        self.subscribe_funding_rates(self.iid)
        self.subscribe_instrument_status(self.iid)
        self.subscribe_instrument_close(self.iid)
        self.clock.set_timer(f"T-{self.iid}", timedelta(minutes=37, microseconds=13), callback=self.on_timer)

    def on_mark_price(self, mark):
        self.seen.append(("mark", mark.ts_event, str(mark.value), self.clock.timestamp_ns()))

    def on_funding_rate(self, funding):
        self.seen.append(("funding", funding.ts_event, str(funding.rate), self.clock.timestamp_ns()))

    def on_instrument_status(self, status):
        self.seen.append(("status", status.ts_event, status.action.name))

    def on_instrument_close(self, close):
        self.seen.append(("close", close.ts_event, str(close.close_price)))

    def on_order_event(self, event):
        self.seen.append(("order", type(event).__name__, event.ts_event))

    def on_position_opened(self, event):
        instrument = self.cache.instrument(self.iid)
        self.submit_order(self.order_factory.stop_market(
            self.iid, OrderSide.SELL, event.quantity,
            instrument.make_price(event.avg_px_open * 0.99), reduce_only=True), position_id=event.position_id)

    def on_position_closed(self, event):
        self.cancel_all_orders(self.iid)

    def working(self):
        return any(not order.is_closed for order in self.cache.orders(instrument_id=self.iid,
                                                                       strategy_id=self.strategy_id))

    def enter(self, price, **kwargs):
        instrument = self.cache.instrument(self.iid)
        self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, instrument.make_qty(kwargs.pop("qty")),
                                                   instrument.make_price(price), **kwargs))

    def on_timer(self, event):
        now = self.clock.timestamp_ns()
        account = self.portfolio.account(self.iid.venue)
        self.seen.append(("timer", now, sum(event.ts_event >= now - 86_400_000_000_000 for event in account.events)))
        self.marks_held.add(len(self.cache.mark_prices(self.iid)))
        if now < self.trade_start or self.close is None:
            return
        held = self.cache.positions_open(instrument_id=self.iid, strategy_id=self.strategy_id)
        if held:
            self.cancel_all_orders(self.iid)
            self.close_position(held[0])
        elif not self.working():
            self.enter(self.close * Decimal("1.01"), qty=Decimal("1.5"))

    def on_bar(self, bar):
        self.seen.append(("bar", str(bar.bar_type), bar.ts_event, str(bar.close), self.clock.timestamp_ns()))
        self.close = bar.close.as_decimal()
        if bar.ts_event < self.trade_start:
            return
        if bar.bar_type == self.quarter:
            if not self.cache.positions_open(instrument_id=self.iid, strategy_id=self.strategy_id) \
                    and not self.working():
                self.enter(self.close * Decimal("0.999"), qty=Decimal("2"), time_in_force=TimeInForce.GTD,
                           expire_time=bar.ts_event + 1_000_000 + 900_000_000_000)
            return
        self.n += 1
        if self.n % 41 == 0:
            self.clock.set_time_alert_ns(f"A-{self.iid}-{self.n}", bar.ts_event + 90_000_000_007, self.on_timer)

    def replay_diagnostics(self):
        return {"bars": self.n}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


AFTER_SETTLEMENT = '''
from datetime import timedelta
from decimal import Decimal
from nautilus_trader.model import OrderSide
from nautilus_trader.trading import Strategy


class AfterSettle(Strategy):
    """Trades nothing until its contract settled, then a marketable buy limit in each timer callback."""

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.settled, self.trips = instrument_id, None, 0

    def on_start(self):
        self.subscribe_instrument_close(self.iid)
        self.clock.set_timer(f"T-{self.iid}", timedelta(minutes=37, microseconds=13), callback=self.on_t)

    def on_instrument_close(self, close):
        self.settled = close.close_price.as_decimal()

    def on_t(self, event):
        if self.settled is None or self.trips >= 5:
            return
        instrument = self.cache.instrument(self.iid)
        self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, instrument.make_qty(Decimal("10")),
                                                   instrument.make_price(self.settled * Decimal("1.01"))))
        self.trips += 1

    def replay_diagnostics(self):
        return {"trips": self.trips}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


HOLD = '''
from decimal import Decimal
from nautilus_trader.model import BarType, OrderSide
from nautilus_trader.trading import Strategy


class Hold(Strategy):
    """Buys once at trade start and holds."""

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.trade_start, self.done = instrument_id, kw["trade_start_ns"], False

    def on_start(self):
        self.subscribe_bars(BarType.from_str(f"{self.iid}-1-MINUTE-LAST-EXTERNAL"))

    def on_bar(self, bar):
        if not self.done and bar.ts_event >= self.trade_start:
            instrument = self.cache.instrument(self.iid)
            self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, instrument.make_qty(Decimal("3")),
                                                       instrument.make_price(bar.close.as_decimal() * Decimal("1.01"))))
            self.done = True

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''



PICKS = '''
from nautilus_trader.trading import Strategy


class Picks(Strategy):
    """Trades a contract or not by a hash of its ID's text, and ranks contracts by that text."""

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.text = str(instrument_id)
        self.picked = sum(self.text.encode()) % 3 == 0

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


RESTING = '''
from decimal import Decimal
from nautilus_trader.model import BarType, OrderSide
from nautilus_trader.trading import Strategy


class Resting(Strategy):
    """Eight resting buys at one bar, withdrawn four bars later: the first time by cancel_all_orders, the second
    one by one as the cache lists them. Then eight positions, closed at one bar by close_position, and a resting buy
    of the size of the last close the cache lists."""

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.trade_start, self.n = instrument_id, kw["trade_start_ns"], 0

    def on_start(self):
        self.subscribe_bars(BarType.from_str(f"{self.iid}-1-MINUTE-LAST-EXTERNAL"))

    def on_bar(self, bar):
        if bar.ts_event < self.trade_start:
            return
        self.n += 1
        if self.n in (1, 11):
            instrument = self.cache.instrument(self.iid)
            for step in range(1, 9):
                self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, instrument.make_qty(Decimal(step)),
                                                           instrument.make_price(Decimal("50.00") - step)))
        elif self.n == 5:
            self.cancel_all_orders(self.iid)
        elif self.n == 15:
            for order in self.cache.orders_open(instrument_id=self.iid):
                self.cancel_order(order.client_order_id)
        elif self.n == 21:
            instrument = self.cache.instrument(self.iid)
            for step in range(1, 9):
                self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, instrument.make_qty(Decimal(step)),
                                                           instrument.make_price(bar.close.as_decimal() + 1)))
        elif self.n == 25:
            for position in self.cache.positions_open(instrument_id=self.iid):
                self.close_position(position)
        elif self.n == 27:
            instrument = self.cache.instrument(self.iid)
            last = [order for order in self.cache.orders_closed(instrument_id=self.iid) if order.is_reduce_only][-1]
            self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, last.quantity,
                                                       instrument.make_price(Decimal("50.00"))))

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


TOLD = '''
from nautilus_trader.model import BarType
from nautilus_trader.trading import Strategy


class Told(Strategy):
    """Notes each change of the ends of its membership, on its bars and its contract's status."""

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.membership, self.seen = instrument_id, kw["universe_membership"], []

    def on_start(self):
        self.subscribe_bars(BarType.from_str(f"{self.iid}-1-MINUTE-LAST-EXTERNAL"))
        self.subscribe_instrument_status(self.iid)
        self.look()

    def look(self):
        ends = [high for _, high in self.membership]
        if not self.seen or self.seen[-1][1] != ends:
            self.seen.append([self.clock.timestamp_ns(), ends])

    def on_bar(self, bar):
        self.look()

    def on_instrument_status(self, status):
        self.look()

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


@dataclass
class NoConfig:
    """The streaming node loads an actor from a config path; the warm-up actor takes none."""


def series(seed, minutes):
    rng = np.random.default_rng(seed)
    close = 10_000 + np.cumsum(rng.integers(-30, 31, len(minutes)))
    open_ = np.concatenate([[close[0]], close[:-1]])
    bars = {"ts_open": START + minutes * MIN, "open": open_, "close": close,
            "high": np.maximum(open_, close) + rng.integers(0, 20, len(minutes)),
            "low": np.minimum(open_, close) - rng.integers(0, 20, len(minutes))}
    bars = {name: (values.astype(np.int64) * 10**6 if name != "ts_open" else values) for name, values in bars.items()}
    bars["volume"] = np.full(len(minutes), 10**8, dtype=np.int64)
    return bars


def quarters(bars, minutes=15):
    """Binance's klines of `minutes` of the same minutes, as the export writes them beside the minutes."""
    first = np.unique(bars["ts_open"] // (minutes * MIN), return_index=True)[1]
    last = np.r_[first[1:], len(bars["ts_open"])] - 1
    return {"ts_open": bars["ts_open"][first] // (minutes * MIN) * (minutes * MIN), "open": bars["open"][first],
            "close": bars["close"][last], "high": np.maximum.reduceat(bars["high"], first),
            "low": np.minimum.reduceat(bars["low"], first), "volume": np.add.reduceat(bars["volume"], first)}


def contract(root, symbol, minutes, funding, episode=None, seed=0, observed_at=0, quotes=False, margins=None,
             trades=False, metrics=False):
    """One contract's export as market.export_episode lays it out, Binance's 15-minute klines of its minutes included:
    an episode is piece 1 in episode-1/. With
    `quotes`, two best bid/ask states a minute (at the minute's low, then at its high); `margins` writes the
    instrument with those (initial, maintenance) rates, as the runner applies the quote environment's; with
    `trades`, three aggregate trades a minute at 1.00, far below every quote: two in the millisecond of the first
    quote, one ten seconds later; with `metrics`, every five-minute row the window shows, the account ratio
    empty except in every seventh."""
    index = 1 if episode is not None else None
    path = root / symbol
    catalog_path = path / "episode-1" if index else path
    catalog_path.mkdir(parents=True)
    store = ParquetDataCatalog(str(catalog_path))
    native = lifecycle.native_symbol(symbol, index)
    made = instrument.build_instrument(symbol, TERMS, 2, native, on_grid=True)[0]
    store.write_instruments([run.with_margins(made, margins) if margins else made])
    iid = InstrumentId.from_str(native)
    bars = series(seed, minutes)
    counts = {"last": writers.write_bars(store, f"{iid}-1-MINUTE-LAST-EXTERNAL", bars, MIN, 2, 3),
              "mark": writers.write_marks(store, iid, bars, MIN, 8),
              "funding": writers.write_funding(catalog_path, str(iid),
                                              [(at, Decimal("0.0001")) for at in sorted(funding)])}
    if len(minutes):  # not counted: the replay streams a kline only for a period its source declares
        writers.write_bars(store, f"{iid}-15-MINUTE-LAST-EXTERNAL", quarters(bars), 15 * MIN, 2, 3)
    if quotes:
        tick = 10**6  # 0.01 at scale 8
        rows = []
        for at, low, high in zip(bars["ts_open"].tolist(), bars["low"].tolist(), bars["high"].tolist(), strict=True):
            rows += [(at + 20_000, low, low + tick), (at + 40_000, high - tick, high)]
        counts["quote"] = writers.write_quotes(store, iid, [rows], 2, "1000", 3)
    if trades:
        rows = [(at + offset, 3 * index + number, 10**8, 10**5, number % 2)
                for index, at in enumerate(bars["ts_open"].tolist())
                for number, offset in enumerate((20_000, 20_000, 30_000))]
        counts["trade"] = writers.write_trades(store, iid, [rows], 2, 3)
    if metrics:
        stamps = range(START, END - writers.METRICS_VISIBLE_MS, 5 * MIN)
        counts["metrics"] = writers.write_metrics(catalog_path, str(iid), [
            (at, Decimal("1234.5") + number, Decimal("1.25"), Decimal("0.875"), None if number % 7 else Decimal("2"))
            for number, at in enumerate(stamps)], [date(2026, 1, 1)])
    if episode is not None:
        counts.update(lifecycle.write_lifecycle_events(store, episode, START * 10**6, END * 10**6))
    piece = {"index": index, "instrument_id": str(iid), "catalog_dir": "episode-1" if index else "", "counts": counts,
             "last_bar_ns": int((bars["ts_open"][-1] + MIN - 1) * 10**6) if len(minutes) else None, "episode": episode}
    receipt = {"format": "market-coverage-v1", "symbol": symbol, "market_day": "c" * 32, "timeframe": "1m",
               "start_ns": START * 10**6, "end_ns": END * 10**6,
               "historical_terms": "CURRENT_SNAPSHOT_APPROXIMATION", "terms_observed_at": observed_at,
               "coverage": {"member_months": [], "listing_delisting": {"data_bounds_proxy": {"last": {
                   "first_open_ms": int(bars["ts_open"][0]), "last_open_ms": int(bars["ts_open"][-1])} if len(minutes) else None}}},
               "assumed": dict(instrument.ASSUMED), "pieces": [piece]}
    (path / "export.json").write_text(json.dumps(receipt))


def market(root: Path, quotes: bool = False, margins=None, trades: bool = False, metrics: bool = False,
           settles: str = "101.23") -> list[str]:
    every = np.arange(DAYS * 1440)
    eight = [START + hour * 3_600_000 for hour in range(0, DAYS * 24, 8)]
    contract(root, "AAAUSDT", every, eight + [START + DAY + 6 * 3_600_000 - 1], seed=1, quotes=quotes,
             margins=margins, trades=trades, metrics=metrics)  # funding on a bar close
    keep = np.random.default_rng(7).random(len(every)) > 0.1
    keep[(every >= 600) & (every < 1500)] = False  # a gap longer than a session window
    contract(root, "币安USDT", every[keep], eight, seed=2, quotes=quotes, margins=margins, trades=trades,
             metrics=metrics)
    iid = InstrumentId.from_str(lifecycle.native_symbol("CCCUSDT", 1))
    pre, settled = (START + DAY + 10 * MIN - 1) * 10**6, (START + DAY + 12 * 3_600_000) * 10**6
    events = [InstrumentStatus(iid, MarketStatusAction.PRE_CLOSE, pre, pre).to_dict(),
              InstrumentStatus(iid, MarketStatusAction.CLOSE, settled, settled).to_dict(),
              InstrumentClose(iid, Price.from_str(settles), InstrumentCloseType.CONTRACT_EXPIRED, settled,
                              settled).to_dict()]
    episode = {"symbol": "CCCUSDT", "instrument_id": str(iid), "start_ns": (START + 3 * MIN) * 10**6,
               "events": events, "sources": ["notice"]}
    minutes = every[(every >= 3) & (every < 1440 + 720)]
    contract(root, "CCCUSDT", minutes, [at for at in eight if at < START + DAY + 12 * 3_600_000], episode, seed=3,
             quotes=quotes, margins=margins)
    return ["AAAUSDT", "币安USDT", "CCCUSDT"]


def normal(frame) -> list[str]:
    """Report rows without the identifiers the two runs number differently."""
    if frame is None or len(frame) == 0:
        return []
    rows = frame.reset_index().drop(columns=["venue_order_id", "trade_id", "position_id", "id", "client_order_id",
                                             "account_id", "linked_order_ids", "parent_order_id", "init_id",
                                             "last_trade_id", "opening_order_id", "closing_order_id", "index", "venue_order_ids",
                                             "events", "trade_ids", "event_id", "causation_id"], errors="ignore")
    # A HEDGING position ID numbers the venue's matching engine, which the two runs create in different orders.
    return sorted(POSITION_ID.sub("'position_id': 'P'", UUID.sub("UUID", json.dumps(
        {key: str(value) for key, value in row.items()}, sort_keys=True))) for row in rows.to_dict("records"))


def account_rows(report, output: Path) -> list[str]:
    """An account report as engine.report.write_reports writes it (account.csv), read back for `normal`: the streamed
    replay writes its own while it runs (engine.run.AccountReport)."""
    report.to_csv(output / "account.csv", index=True, index_label="ts_event")
    return normal(pd.read_csv(output / "account.csv", index_col=0))


def node_replay(rows, window, loaded, universe, output, chunk, account=ACCOUNT_CONTRACT):
    from nautilus_trader.backtest import (
        BacktestDataConfig, BacktestEngineConfig, BacktestNode, BacktestRunConfig, BacktestVenueConfig,
    )
    from nautilus_trader.common import ImportableActorConfig, LoggerConfig, LogLevel
    from nautilus_trader.config import ImportableStrategyConfig
    from nautilus_trader.data import DataEngineConfig
    from nautilus_trader.persistence import DataCatalogConfig
    from nautilus_trader.model import (
        AccountType, BookType, Currency, NautilusDataType, OmsType, StandardMarginModel, TraderId,
    )
    from nautilus_trader.risk import RiskEngineConfig
    data = []
    quote_mode = account["execution"] == "quotes"
    for row in rows:
        iid, path = row["instrument_id"], str(row["catalog_path"])
        data += [BacktestDataConfig(data_type=NautilusDataType.MarkPriceUpdate, catalog_path=path, instrument_id=iid)]
        if quote_mode and row["counts"].get("quote"):
            data.append(BacktestDataConfig(data_type=NautilusDataType.QuoteTick, catalog_path=path, instrument_id=iid))
        data += [BacktestDataConfig(data_type=NautilusDataType.FundingRateUpdate, catalog_path=path, instrument_id=iid),
                 BacktestDataConfig(data_type=NautilusDataType.Bar, catalog_path=path, instrument_id=iid,
                                    bar_types=[f"{iid}-1-MINUTE-LAST-EXTERNAL", *(
                                        f"{iid}-{period}-LAST-EXTERNAL" for period, _ in loaded.warmup
                                        if period != "1-MINUTE")])]
        for key, kind in (("instrument_status", "InstrumentStatus"), ("instrument_close", "InstrumentClose")):
            if row["counts"].get(key):
                data.append(BacktestDataConfig(data_type=getattr(NautilusDataType, kind), catalog_path=path,
                                               instrument_id=iid))
    config = BacktestRunConfig(
        venues=[BacktestVenueConfig(
            name=account["venue"], oms_type=getattr(OmsType, account["oms_type"]),
            account_type=getattr(AccountType, account["account_type"]), book_type=getattr(BookType, account["book_type"]),
            base_currency=Currency.from_str(account["base_currency"]),
            starting_balances=[f"{account['starting_balance_usdt']} {account['base_currency']}"],
            # The Catalog instruments keep the export's rates (0.1 for bars); at the leverage x that rate they lock
            # what the replay's rates of 1 lock at the leverage (engine.paper does the same).
            default_leverage=Decimal(account["default_leverage"]) * (1 if quote_mode else Decimal("0.1")),
            support_gtd_orders=account["support_gtd_orders"],
            support_contingent_orders=account["support_contingent_orders"], reject_stop_orders=account["reject_stop_orders"],
            bar_execution=account["bar_execution"],
            margin_model=StandardMarginModel() if account["margin_model"] == "StandardMarginModel" else None,
            liquidation_enabled=account["liquidation_enabled"],
            bar_adaptive_high_low_ordering=account["bar_adaptive_high_low_ordering"], fill_model=fill_model(account),
            liquidity_consumption=account["liquidity_consumption"], queue_position=account["queue_position"],
            fee_model=run.fee_model(rows))],
        data=data,
        engine=BacktestEngineConfig(
            trader_id=TraderId(account["trader_id"]), logging=LoggerConfig(stdout_level=LogLevel.OFF, print_config=False),
            catalogs=[DataCatalogConfig(path=str(path)) for path in [*(row["catalog_path"] for row in rows), output]]
            if loaded.warmup else [],
            data_engine=DataEngineConfig(time_bars_timestamp_on_close=account["time_bars_timestamp_on_close"],
                                         time_bars_skip_first_non_full_bar=account["time_bars_skip_first_non_full_bar"],
                                         validate_data_sequence=account["validate_data_sequence"]),
            risk_engine=RiskEngineConfig(max_order_submit_rate=account["max_order_submit_rate"])),
        chunk_size=chunk, dispose_on_completion=False)
    node = BacktestNode([config])
    node.build()
    for registry in (strategy_runtime.STRATEGIES, strategy_runtime.DECLARED, run.OBSERVERS, run.history.STATES,
                     run.history.ACTORS, order_rules.WARMING):
        registry.clear()
    planned, _ = run.plan_instances(rows, window, loaded, warmup.history_stamps(rows, window, loaded))
    if any(period != "1-MINUTE" for period, _ in loaded.warmup):
        node.add_actor_from_config(config.id, ImportableActorConfig(
            actor_path="engine.history:WarmupActor", config_path="tests.engine.test_stream:NoConfig", config={}))
    for row, trade_start in planned:
        node.add_strategy_from_config(config.id, ImportableStrategyConfig(
            strategy_path=f"engine.run:{run._runner_class(loaded).__name__}", config_path="engine.run:StrategyInputs",
            config={"instrument_id": str(row["instrument_id"]), "trade_start_ns": trade_start,
                    "strategy_id": row["strategy_id"],
                    "universe_membership": [list(item) for item in load.episode_membership(universe[row["symbol"]],
                                                                                           row["episode"])]}))
    node.add_actor_from_config(config.id, ImportableActorConfig(
        actor_path="engine.run:CapitalObserver", config_path="engine.run:CapitalObserverConfig",
        config={"instrument_ids": tuple(str(row["instrument_id"]) for row in rows),
                "exposure_path": str(output / "exposures.csv.gz"),
                "lifecycle_ids": tuple(str(row["instrument_id"]) for row in rows if row["episode"] is not None)}))
    result = node.run()[0]
    observer = run.OBSERVERS[0]
    observer.finish(node.get_engine_cache(config.id))
    return {"iterations": result.iterations, "orders": normal(node.generate_orders_report(config.id)),
            "fills": normal(node.generate_fills_report(config.id)),
            "positions": normal(node.generate_positions_report(config.id)),
            "account": account_rows(node.generate_account_report(config.id, venue=run.Venue("BINANCE")), output),
            "seen": {key: value.seen for key, value in strategy_runtime.STRATEGIES.items()},
            "observer": (observer.timestamps, list(observer.findings), observer.lifecycle)}


# Within 3 times equity a short reaches maintenance only on a large move: at 2.9 times equity, a 0.20 maintenance
# rate is reached about 12% above entry ((1/2.9 - 0.20) / 1.20), inside seed 1's rise.
MARGINS = ("0.30", "0.20")
LEVERED = '''
from decimal import Decimal
from nautilus_trader.model import BarType, OrderSide
from nautilus_trader.trading import Strategy


class Levered(Strategy):
    """Quote environment: one short of NOTIONAL USDT by a marketable limit on AAAUSDT at its trading start, then
    nothing; the venue's native liquidation closes it when the quotes carry the price far enough (seed 1 rises
    15%)."""

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.trade_start, self.sent, self.seen = instrument_id, kw["trade_start_ns"], False, []

    def on_start(self):
        self.subscribe_bars(BarType.from_str(f"{self.iid}-1-MINUTE-LAST-EXTERNAL"))

    def on_bar(self, bar):
        if bar.ts_event < self.trade_start or self.sent or not str(self.iid).startswith("AAAUSDT"):
            return  # one levered short on one contract; the others only watch
        self.sent = True
        instrument, price = self.cache.instrument(self.iid), bar.close.as_decimal() * Decimal("0.99")
        self.submit_order(self.order_factory.limit(self.iid, OrderSide.SELL,
                                                   instrument.make_qty(Decimal("NOTIONAL") / price),
                                                   instrument.make_price(price)))

    def on_order_event(self, event):
        self.seen.append((type(event).__name__, event.ts_event))  # UUID order IDs differ between runs

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


WATCHER = '''
from decimal import Decimal
from nautilus_trader.model import BarType, DataType, OrderSide, Price
from nautilus_trader.trading import Strategy


class Watcher(Strategy):
    """Quote environment with trade ticks: every trade it is handed with the quote then in the native cache; on
    AAAUSDT's first trade of the trading window a resting buy limit at 2.00, which every later trade (at 1.00)
    trades through, and on the second contract's a marketable buy limit."""

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.trade_start, self.sent, self.seen = instrument_id, kw["trade_start_ns"], False, []

    SUBSCRIBE = "served"  # "served": trades of the contracts exported with them; "every"; "native"

    def on_start(self):
        self.subscribe_bars(BarType.from_str(f"{self.iid}-1-MINUTE-LAST-EXTERNAL"))
        if self.SUBSCRIBE == "native":
            self.subscribe_trades(self.iid)
        elif self.SUBSCRIBE == "every" or not str(self.iid).startswith("CCCUSDT"):
            self.subscribe_data(DataType("TradeTick", metadata={"instrument_id": str(self.iid)}))

    def on_data(self, data):
        trade, quote = data.data, self.cache.quote(self.iid)
        self.seen.append(("trade", trade.ts_event, str(trade.trade_id), str(trade.price), str(trade.size),
                          str(trade.aggressor_side), quote.ts_event, str(quote.ask_price)))
        if trade.ts_event < self.trade_start or self.sent or str(self.iid).startswith("CCCUSDT"):
            return
        self.sent = True
        instrument = self.cache.instrument(self.iid)
        quantity = instrument.make_qty(Decimal("0.010"))
        price = Price.from_str("2.00") if str(self.iid).startswith("AAAUSDT") else \
            instrument.make_price(quote.ask_price.as_decimal() * Decimal("1.01"))
        self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, quantity, price))

    def replay_diagnostics(self):
        return {"trades": len(self.seen)}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


METRICS_WATCHER = '''
from decimal import Decimal
from nautilus_trader.model import BarType, DataType, OrderSide
from nautilus_trader.trading import Strategy


class MetricsWatcher(Strategy):
    """Bar environment with metrics: every bar and metrics row it is handed, and on AAAUSDT's first row of the
    trading window a marketable buy limit."""
    SUBSCRIBE = "served"  # "served": metrics of the contracts exported with them; "every"

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.trade_start, self.sent, self.seen = instrument_id, kw["trade_start_ns"], False, []

    def on_start(self):
        self.subscribe_bars(BarType.from_str(f"{self.iid}-1-MINUTE-LAST-EXTERNAL"))
        if self.SUBSCRIBE == "every" or not str(self.iid).startswith("CCCUSDT"):
            self.subscribe_data(DataType("Metrics", metadata={"instrument_id": str(self.iid)}))

    def on_bar(self, bar):
        self.seen.append(("bar", bar.ts_init, str(bar.close)))

    def on_data(self, data):
        row = data.data
        self.seen.append(("metrics", row.ts_init, row.ts_event, row.instrument_id, row.sum_open_interest,
                          row.count_toptrader_long_short_ratio, row.sum_toptrader_long_short_ratio,
                          row.count_long_short_ratio))
        if row.ts_init >= self.trade_start and not self.sent and str(self.iid).startswith("AAAUSDT"):
            self.sent = True
            instrument, close = self.cache.instrument(self.iid), self.seen_close()
            self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, instrument.make_qty(Decimal("0.010")),
                                                       instrument.make_price(close * Decimal("1.01"))))

    def seen_close(self):
        return Decimal(next(event[2] for event in reversed(self.seen) if event[0] == "bar"))

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


class StreamTests(unittest.TestCase):
    def test_a_contracts_minute_comes_before_its_klines_closing_with_it_the_shorter_first(self):
        """docs/plans/venue-klines-20261208.zh.md, 5: Paper and Live hold their klines to this order (engine.boundary);
        an undeclared period's klines and those before the window (warm-up histories) are not streamed."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            every = np.arange(DAYS * 1440)
            contract(root / "market", "AAAUSDT", every, [START + 8 * 3_600_000], seed=1)
            rows = read_market(root / "market", ["AAAUSDT"], "c" * 32, START * 10**6, END * 10**6)
            iid = rows[0]["instrument_id"]
            hours = quarters(series(1, np.arange(-1440, DAYS * 1440)), 60)  # from a day before the window
            writers.write_bars(ParquetDataCatalog(str(rows[0]["catalog_path"])), f"{iid}-1-HOUR-LAST-EXTERNAL", hours,
                              60 * MIN, 2, 3)
            self.assertEqual(run.warmup.klines_held(rows, ("1-HOUR",), START * 10**6, END * 10**6), DAYS * 24)
            found: dict[int, list[str]] = {}
            for periods in (("1-HOUR", "15-MINUTE"), ()):
                found = {}
                for event in run.market_events(rows, START * 10**6, END * 10**6, periods=periods):
                    name = type(event).__name__
                    found.setdefault(event.ts_init, []).append(
                        str(event.bar_type).split("-")[-4] + str(event.bar_type).split("-")[-3][0]
                        if name == "Bar" else name)
                eight = (START + 8 * 3_600_000) * 10**6
                if periods:
                    self.assertEqual(found[eight - 10**6], ["MarkPriceUpdate", "1M", "15M", "1H"])
                    self.assertEqual(found[eight + 15 * MIN * 10**6 - 10**6], ["MarkPriceUpdate", "1M", "15M"])
                    self.assertEqual(found[eight], ["FundingRateUpdate"])  # after the bars closing at its hour
                    self.assertEqual([sum(names.count(name) for names in found.values()) for name in ("15M", "1H")],
                                     [DAYS * 96, DAYS * 24])
                else:
                    self.assertEqual(found[eight - 10**6], ["MarkPriceUpdate", "1M"])

    def test_runner_keeps_trusted_start_when_source_mutates_its_own_start(self):
        from engine.audit import audit
        from engine.report import write_native_reports
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            contract(root / "market", "币安人生USDT", np.arange(DAYS * 1440), [], seed=1)
            rows = read_market(root / "market", ["币安人生USDT"], "c" * 32, START * 10**6, END * 10**6)
            source = root / "early.py"
            # A source may change its own clock guard and self-report success; neither controls the audit.
            source.write_text(PROBE.replace('kw["trade_start_ns"]', '0')
                              .replace('if bar.ts_event < self.trade_start:', 'if True:'))
            loaded = load_strategy(source, "Probe", hashlib.sha256(source.read_bytes()).hexdigest())
            window = parse_window(utc_text(START * 10**6), utc_text((START + 60 * MIN) * 10**6), utc_text(END * 10**6))
            output = root / "reports"
            output.mkdir()
            finished, strategies, limitations = run.replay(rows, window, loaded, {"币安人生USDT": ((0, 10**20),)}, output)
            try:
                summary, _ = write_native_reports(output, finished, strategies, rows,
                                                  {"market_day": "c" * 32}, window, ACCOUNT_CONTRACT,
                                                  limitations, report.mark_timestamps(rows))
                self.assertEqual(summary["trade_start_by_strategy"], {"R1-XE5B881E5AE89E4BABAE7949F": window.trade_start_ns})
                self.assertEqual(strategies["币安人生"].trade_start, 0)
                with (output / "fills.csv").open(newline="") as stream:
                    fills = list(csv.DictReader(stream))
                with (output / "fill_volumes.csv").open(newline="") as stream:
                    volumes = list(csv.DictReader(stream))
                bars = {bar.ts_event + 1_000_000 - 60 * 10**9: bar.volume.as_decimal() for bar in
                        ParquetDataCatalog(str(rows[0]["catalog_path"])).query(
                            run.NautilusDataType.Bar, identifiers=[f"{rows[0]['instrument_id']}-1-MINUTE-LAST-EXTERNAL"])}
                self.assertTrue(fills)
                self.assertEqual(sorted(row["event_id"] for row in volumes), sorted(row["event_id"] for row in fills))
                for row in volumes:  # the last bar stamped at or before the fill (bars execution)
                    opened = int(row["bar_ts_open_ns"])
                    self.assertEqual(opened, max(at for at in bars if at + 60 * 10**9 - 1_000_000 <= int(row["ts_event_ns"])))
                    self.assertEqual(Decimal(row["bar_volume"]), bars[opened])
                self.assertTrue(summary["integrity_passed"], summary["integrity_findings"])
                (root / "input-coverage.json").write_text(json.dumps({
                    "format": "execution-input-coverage-v1", "input_identity": {"market_day": "c" * 32},
                    "effective_config": {"start": window.start, "trade_start": window.trade_start, "end": window.end},
                    "membership": {"market_day": "c" * 32, "membership": {"币安人生USDT": [[window.start_ns, window.end_ns]]}},
                    "export_receipts": {"币安人生USDT": rows[0]["receipt"]}}))
                # The source's own start reaches nothing: the runner calls its on_start at the trusted start.
                self.assertTrue(all(int(row["ts_event_ns"]) >= window.trade_start_ns for row in volumes))
                result = audit(output)
                self.assertFalse(any(item.startswith("ORDER_BEFORE_TRADE_START:") for item in result["findings"]),
                                 result["findings"])
            finally:
                finished.engine.dispose()

    def test_a_source_that_shuts_the_system_down_is_refused_with_its_reason(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            contract(root / "market", "AAAUSDT", np.arange(DAYS * 1440), [], seed=1)
            rows = read_market(root / "market", ["AAAUSDT"], "c" * 32, START * 10**6, END * 10**6)
            source = root / "quits.py"
            source.write_text(HOLD.replace("self.done = True", "self.done = True\n            "
                                                               "self.shutdown_system('target reached')"))
            loaded = load_strategy(source, "Hold", hashlib.sha256(source.read_bytes()).hexdigest())
            window = parse_window(utc_text(START * 10**6), utc_text((START + 60 * MIN) * 10**6), utc_text(END * 10**6))
            caught = refused(run.replay, rows, window, loaded, {"AAAUSDT": ((0, 10**20),)}, root, error=Refusal)
            self.assertEqual(caught.code, "SOURCE_SHUTDOWN")
            self.assertIn("target reached", str(caught))

    def test_two_replays_of_one_run_have_one_fingerprint_when_a_source_cancels_or_closes_several_orders(self):
        """The native cache lists and cancels orders by client order ID, so random IDs gave each replay other account
        rows between the cancels, and `replay reproduce` refused the run (#6418). A row of another order differs."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            contract(root / "market", "AAAUSDT", np.arange(DAYS * 1440), [], seed=1)
            rows = read_market(root / "market", ["AAAUSDT"], "c" * 32, START * 10**6, END * 10**6)
            window = parse_window(utc_text(START * 10**6), utc_text((START + 60 * MIN) * 10**6), utc_text(END * 10**6))
            found = []
            for name, text in (("first", RESTING), ("again", RESTING), ("other", RESTING.replace('"50.00"', '"50.01"'))):
                source, output = root / f"{name}.py", root / name
                source.write_text(text)
                output.mkdir()
                loaded = load_strategy(source, "Resting", hashlib.sha256(source.read_bytes()).hexdigest())
                finished, strategies, limitations = run.replay(rows, window, loaded, {"AAAUSDT": ((0, 10**20),)}, output)
                try:
                    report.write_native_reports(output, finished, strategies, rows, {"market_day": "c" * 32}, window,
                                                ACCOUNT_CONTRACT, limitations, report.mark_timestamps(rows))
                finally:
                    finished.engine.dispose()
                found.append(report_fingerprint(output))
        self.assertEqual((found[0]["orders"]["rows"], found[0]["fills"]["rows"]), (4 * 8 + 1, 2 * 8))
        self.assertEqual(found[1], found[0])
        self.assertNotEqual(found[2]["account"], found[0]["account"])

    def test_the_streamed_replay_equals_backtest_node(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            symbols = market(root / "market")
            source = root / "probe.py"
            source.write_text(PROBE)
            loaded = load_strategy(source, "Probe", hashlib.sha256(source.read_bytes()).hexdigest())
            window = parse_window(utc_text(START * 10**6), utc_text((START + 3 * 3_600_000) * 10**6),
                                  utc_text(END * 10**6))
            rows = read_market(root / "market", symbols, "c" * 32, START * 10**6, END * 10**6)
            universe = read_universe(None, symbols)
            chunk, session, held = ACCOUNT_CONTRACT["chunk_size"], run.SESSION_WINDOW_NS, run.SESSION_EVENTS
            ACCOUNT_CONTRACT["chunk_size"], run.SESSION_WINDOW_NS, run.SESSION_EVENTS = 1, 6 * 3_600_000_000_000, 1
            self.addCleanup(ACCOUNT_CONTRACT.__setitem__, "chunk_size", chunk)
            self.addCleanup(setattr, run, "SESSION_WINDOW_NS", session)
            self.addCleanup(setattr, run, "SESSION_EVENTS", held)
            (root / "node").mkdir()
            (root / "stream").mkdir()
            node = node_replay(rows, window, loaded, universe, root / "node", 1)
            finished, _, _ = run.replay(rows, window, loaded, universe, root / "stream")
            # Account events older than a day left the cache as it streamed (engine.report.AccountReport); the timers
            # in `seen` read back the same last day as BacktestNode's, which keeps them all.
            self.assertLess(len(finished.portfolio.account(run.Venue("BINANCE")).events), len(node["account"]) - 1)
            # Like Paper's and Live's cache, the replay's keeps a contract's newest mark only (#5269).
            self.assertEqual({held for probe in strategy_runtime.STRATEGIES.values() for held in probe.marks_held}, {1})
            streamed = {"iterations": finished.result.iterations, "orders": normal(finished.orders()),
                        "fills": normal(finished.fills()), "positions": normal(finished.positions()),
                        "account": account_rows(finished.account(run.Venue("BINANCE")), root / "stream"),
                        "seen": {key: value.seen for key, value in strategy_runtime.STRATEGIES.items()},
                        "observer": (finished.observer.timestamps, list(finished.observer.findings),
                                     finished.observer.lifecycle)}
            exposures = [gzip.decompress((root / side / "exposures.csv.gz").read_bytes()).decode().splitlines()
                         for side in ("node", "stream")]
            klines = run.warmup.klines_held(rows, ("15-MINUTE",), window.start_ns, window.end_ns)  # beside the minutes
        expected = sum(sum(row["counts"].values()) for row in rows) + klines
        levels = sum(row["counts"]["last"] for row in rows)  # engine.fill.minute_levels: one before each minute
        self.assertEqual((node["iterations"], streamed["iterations"]), (expected, expected + levels))
        self.assertTrue(node["fills"] and any(item[0] == "close" for item in node["seen"]["CCCUSDT-E1-PERP.BINANCE"]))
        for key in ("orders", "fills", "positions", "account", "seen", "observer"):
            with self.subTest(key=key):
                self.assertEqual(streamed[key], node[key])
        # Rows of one timestamp follow the position IDs, which the two runs number differently.
        strip = [sorted(line.split(",", 2)[0] + "," + line.split(",", 2)[2] for line in table) for table in exposures]
        self.assertEqual(strip[1], strip[0])


    def test_quote_execution_is_liquidated_natively_and_equals_backtest_node(self):
        """The quote environment (--execution quotes with its margin rates): quotes drive the book and the
        liquidation, bars only feed signals; the streamed replay and BacktestNode agree, the liquidation shows as a
        LIQUIDATION fill and iterations count the quotes. The same inputs without quotes exported are refused, and
        a source that declares the environment itself is refused."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            symbols = market(root / "market", quotes=True, margins=MARGINS)
            source = root / "levered.py"
            source.write_text(LEVERED.replace("NOTIONAL", "290000"))  # 2.9 times the 100,000 USDT
            loaded = load_strategy(source, "Levered", hashlib.sha256(source.read_bytes()).hexdigest())
            window = parse_window(utc_text(START * 10**6), utc_text((START + 3 * 3_600_000) * 10**6),
                                  utc_text(END * 10**6))
            rows = read_market(root / "market", symbols, "c" * 32, START * 10**6, END * 10**6)
            universe = read_universe(None, symbols)
            (root / "node").mkdir()
            (root / "stream").mkdir()
            account = execution_account("quotes", MARGINS)
            node = node_replay(rows, window, loaded, universe, root / "node", 1_000, account)
            finished, strategies, _ = run.replay(rows, window, loaded, universe, root / "stream", account)
            try:
                streamed = {"iterations": finished.result.iterations, "orders": normal(finished.orders()),
                            "fills": normal(finished.fills()), "positions": normal(finished.positions()),
                            "account": account_rows(finished.account(run.Venue("BINANCE")), root / "stream"),
                            "seen": {key: value.seen for key, value in strategy_runtime.STRATEGIES.items()}}
                fills = finished.fills().reset_index()
                liquidations = [row for row in fills.to_dict("records") if str(row["client_order_id"]).startswith("LIQUIDATION")]
                # Every fill, the liquidation's included, lies within the bid and ask the runner records for it (#5182).
                write_fill_volumes(finished.cache.orders(), rows, root / "stream" / "fill_volumes.csv", "quotes")
                beyond = fill_price_findings([{name: str(value) for name, value in row.items()}
                                              for row in fills.to_dict("records")], root / "stream", set(), [])
            finally:
                finished.engine.dispose()
            self.assertEqual(beyond, [])
            expected = sum(sum(row["counts"].values()) for row in rows)
            self.assertEqual((node["iterations"], streamed["iterations"]), (expected, expected))
            self.assertTrue(liquidations, "the levered short was not liquidated on these inputs")
            for key in ("orders", "fills", "positions", "account", "seen"):
                with self.subTest(key=key):
                    self.assertEqual(streamed[key], node[key])
            # The same environment on an export without quotes is refused before anything runs.
            bare = market(root / "bare")
            rows = read_market(root / "bare", bare, "c" * 32, START * 10**6, END * 10**6)
            self.assertEqual(refused(run.replay, rows, window, loaded, universe, root / "stream", account,
                                     error=Refusal).code, "QUOTES_MISSING")
            # A source that declares the environment is refused: the environment is the runner's, not the source's.
            source.write_text(LEVERED.replace("NOTIONAL", "290000").replace("15%).\"\"\"\n",
                                                                           "15%).\"\"\"\n    QUOTE_EXECUTION = True\n"))
            self.assertEqual(refused(load_strategy, source, "Levered", hashlib.sha256(source.read_bytes()).hexdigest(),
                                     error=Refusal).code, "ENVIRONMENT_DECLARED")

    def test_trade_ticks_follow_their_millisecond_quotes_and_never_match(self):
        """Exported trades reach the strategy in (time, aggregate ID) order, after the quotes of their millisecond
        (the native cache already holds that quote), and count in the consumed events; a contract exported without
        trades streams none. A trade never fills an order (every trade at 1.00 trades through the resting limit at
        2.00, which stays open) and never moves the book: the marketable limit fills at the ask of the quote in
        force."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            symbols = market(root / "market", quotes=True, margins=("0.05", "0.025"), trades=True)
            source = root / "watcher.py"
            source.write_text(WATCHER)
            loaded = load_strategy(source, "Watcher", hashlib.sha256(source.read_bytes()).hexdigest())
            # The source sees what streams from its trading start, here the window's start.
            window = parse_window(utc_text(START * 10**6), utc_text(START * 10**6), utc_text(END * 10**6))
            rows = read_market(root / "market", symbols, "c" * 32, START * 10**6, END * 10**6)
            self.assertEqual([("trade" in row["counts"]) for row in rows], [True, True, False])
            finished, strategies, _ = run.replay(rows, window, loaded, read_universe(None, symbols), root,
                                                 execution_account("quotes", ("0.05", "0.025")))
            try:
                iterations = finished.result.iterations
                fills = finished.fills().reset_index().to_dict("records")
                statuses = sorted(str(order.status) for order in finished.engine.cache.orders())
                write_fill_volumes(finished.cache.orders(), rows, root / "fill_volumes.csv", "quotes")
            finally:
                finished.engine.dispose()
            seen = {row["coin"]: strategies[row["coin"]].seen for row in rows}
            with (root / "fill_volumes.csv").open(newline="") as stream:
                met = [(row["instrument_id"], row["price_high"]) for row in csv.DictReader(stream)]
        self.assertEqual(iterations, sum(sum(row["counts"].values())
                                         for row in rows))
        second = 10**9
        for row in rows:
            trades = seen[row["coin"]]
            self.assertEqual(len(trades), row["counts"].get("trade", 0))
            self.assertEqual([int(event[2]) for event in trades], sorted(int(event[2]) for event in trades))
            if trades:
                self.assertEqual(trades[0][3:6], ("1.00", "0.001", "BUY"))
                self.assertEqual(trades[1][3:6], ("1.00", "0.001", "SELL"))
            # Quotes at :20 and :40 of each minute, trades at :20, :20 and :30: the quote of the trade's own
            # millisecond is already in the cache, so the last quote is 0, 0 and 10 seconds old.
            self.assertEqual({(event[1] - event[6]) // second for event in trades[0::3] + trades[1::3]} or {0}, {0})
            self.assertEqual({(event[1] - event[6]) // second for event in trades[2::3]} or {10}, {10})
        first = next(event for event in seen["币安"] if event[1] >= window.trade_start_ns)
        self.assertEqual(statuses, ["ACCEPTED", "FILLED"])
        self.assertEqual([str(fill["last_px"]) for fill in fills], [first[7]])
        self.assertEqual([(iid, Decimal(price)) for iid, price in met], [("币安USDT-PERP.BINANCE", Decimal(first[7]))])

    def test_a_trade_subscription_the_run_does_not_serve_refuses_after_its_first_chunk(self):
        """A source subscribing to the trades of a contract exported without them, or to native trades (never
        streamed), would see none: the run stops after the chunk it subscribed in and refuses."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            symbols = market(root / "market", quotes=True, margins=("0.05", "0.025"), trades=True)
            window = parse_window(utc_text(START * 10**6), utc_text((START + 3 * 3_600_000) * 10**6),
                                  utc_text(END * 10**6))
            rows = read_market(root / "market", symbols, "c" * 32, START * 10**6, END * 10**6)
            for mode, named in (("every", "TradeTick for CCCUSDT-E1-PERP.BINANCE, which this run"),
                                ("native", "subscribe_trades")):
                source = root / f"watcher_{mode}.py"
                source.write_text(WATCHER.replace('SUBSCRIBE = "served"', f'SUBSCRIBE = "{mode}"'))
                loaded = load_strategy(source, "Watcher", hashlib.sha256(source.read_bytes()).hexdigest())
                consumed = []
                original = run.stream
                with self.subTest(mode=mode), patch.object(
                        run, "stream", lambda *a: consumed.append(original(*a)) or consumed[-1]):
                    caught = refused(run.replay, rows, window, loaded, read_universe(None, symbols), root,
                                     {**execution_account("quotes", ("0.05", "0.025")), "chunk_size": 1000},
                                     error=Refusal)
                self.assertEqual(caught.code, "TRADES_NOT_SERVED")
                self.assertIn(named, str(caught))
                total = sum(sum(row["counts"].values()) for row in rows)
                self.assertEqual(len(consumed), 1)
                self.assertTrue(1000 <= consumed[0] < total)

    def test_metrics_arrive_on_minute_boundaries_as_exact_custom_data_and_fill_at_the_bar_ending_there(self):
        """Exported metrics reach the strategy in time order as engine.Metrics, 10 minutes after create_time, with exact decimals and empty ratios as None, and count in the consumed
        events; a contract exported without them streams none. A market buy a row prompts in the bar environment
        fills at the close of the bar that ends where the row arrives. With --metrics, an active contract whose
        export holds none is refused."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            symbols = market(root / "market", metrics=True)
            source = root / "metrics_watcher.py"
            source.write_text(METRICS_WATCHER)
            loaded = load_strategy(source, "MetricsWatcher", hashlib.sha256(source.read_bytes()).hexdigest())
            # The source sees what streams from its trading start, here the window's start.
            window = parse_window(utc_text(START * 10**6), utc_text(START * 10**6), utc_text(END * 10**6))
            rows = read_market(root / "market", symbols, "c" * 32, START * 10**6, END * 10**6)
            self.assertEqual([("metrics" in row["counts"]) for row in rows], [True, True, False])
            finished, strategies, _ = run.replay(rows, window, loaded, read_universe(None, symbols), root)
            try:
                iterations = finished.result.iterations
                fills = finished.fills().reset_index().to_dict("records")
            finally:
                finished.engine.dispose()
            seen = {row["coin"]: strategies[row["coin"]].seen for row in rows}
            caught = refused(run.replay, rows, window, loaded, read_universe(None, symbols), root, tracks=("metrics",),
                             error=Refusal)
            self.assertEqual(caught.code, "METRICS_MISSING")
            self.assertIn("CCCUSDT 2026-01", str(caught))
            # A day without rows of an imported month (here an exported file without any) is a limitation, not a refusal.
            contract_c = next(row for row in rows if row["symbol"] == "CCCUSDT")
            writers.write_metrics(contract_c["catalog_path"], str(contract_c["instrument_id"]), [], [date(2026, 1, 1)])
            self.assertEqual(list(run.metrics_events(contract_c, METRICS_RHYTHMS["5-MINUTE"], END * 10**6)), [])
            _, limitations, _, _ = run.plan(rows, window, loaded, read_universe(None, symbols), False, ("metrics",))
            self.assertEqual([text for text in limitations if "usable open interest" in text],
                             ["The market holds no usable open interest or long/short ratios of these contracts on this many UTC days, "
                              "and the source got none: CCCUSDT 2 (2026-01-01 to 2026-01-02)"])
            self.assertEqual(load.months_missing(contract_c, "Metrics", START * 10**6, (START + 40 * DAY) * 10**6), ["2026-02"])
        self.assertEqual(iterations, sum(sum(row["counts"].values()) + row["counts"]["last"] for row in rows))
        for row in rows:
            found = [event for event in seen[row["coin"]] if event[0] == "metrics"]
            self.assertEqual(len(found), row["counts"].get("metrics", 0))
            if not found:
                continue
            self.assertEqual(found[0][1:3], ((START + 10 * MIN) * 10**6, START * 10**6))
            self.assertTrue(all(event[1] % (MIN * 10**6) == 0 and event[1] - event[2] == 10 * MIN * 10**6
                                for event in found))
            self.assertEqual([event[1] for event in found], sorted(event[1] for event in found))
            self.assertEqual(found[0][3], row["instrument_id"])
            self.assertEqual(found[1][4:], (Decimal("1235.5"), Decimal("1.2502"), Decimal("0.875"), None))  # as REST shows
            self.assertEqual(found[7][7], Decimal("2.0003"))  # 6667 / 3333
        first = next(event for event in seen["AAA"] if event[0] == "metrics" and event[1] >= window.trade_start_ns)
        close = next(event[2] for event in seen["AAA"] if event[0] == "bar" and event[1] == first[1] - 10**6)
        self.assertEqual([str(fill["last_px"]) for fill in fills], [close])

    def test_an_hourly_source_gets_the_row_of_minute_35_at_minute_55_and_the_count_check_holds(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            symbols, seen = market(root / "market", metrics=True), {}
            window = parse_window(utc_text(START * 10**6), utc_text(START * 10**6), utc_text(END * 10**6))
            rows = read_market(root / "market", symbols, "c" * 32, START * 10**6, END * 10**6)
            for rhythm in ("5-MINUTE", "1-HOUR"):
                source = root / f"watcher{rhythm[0]}.py"
                source.write_text(METRICS_WATCHER.replace('    SUBSCRIBE = "served"', f'    METRICS = "{rhythm}"\n    SUBSCRIBE = "served"'))
                loaded = load_strategy(source, "MetricsWatcher", hashlib.sha256(source.read_bytes()).hexdigest())
                with patch.dict(METRICS_RHYTHMS, {"1-HOUR": METRICS_RHYTHMS["1-HOUR"]._replace(contracts=1)}):
                    finished, strategies, limitations = run.replay(rows, window, loaded, read_universe(None, symbols), root)
                finished.engine.dispose()
                seen[rhythm] = [event for event in strategies["AAA"].seen if event[0] == "metrics"]
                self.assertEqual(sum("followed the open interest" in text for text in limitations), int(rhythm == "1-HOUR"))
            source.write_text(METRICS_WATCHER.replace("    SUBSCRIBE = \"served\"", '    METRICS = "2-HOUR"\n    SUBSCRIBE = "served"'))
            self.assertEqual(refused(load_strategy, source, "MetricsWatcher", hashlib.sha256(source.read_bytes()).hexdigest(),
                                     error=Refusal).code, "METRICS_INVALID")
        minute = MIN * 10**6
        expected = [(event[0], event[2] + 20 * minute, *event[2:]) for event in seen["5-MINUTE"]
                    if event[2] % (60 * minute) == 35 * minute and event[2] + 20 * minute < END * 10**6]
        self.assertGreater(len(expected), 1)
        self.assertEqual(seen["1-HOUR"], expected)

    def test_a_metrics_subscription_the_run_does_not_serve_refuses_after_its_first_chunk(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            symbols = market(root / "market", metrics=True)
            source = root / "metrics_every.py"
            source.write_text(METRICS_WATCHER.replace('SUBSCRIBE = "served"', 'SUBSCRIBE = "every"'))
            loaded = load_strategy(source, "MetricsWatcher", hashlib.sha256(source.read_bytes()).hexdigest())
            window = parse_window(utc_text(START * 10**6), utc_text((START + 3 * 3_600_000) * 10**6),
                                  utc_text(END * 10**6))
            rows = read_market(root / "market", symbols, "c" * 32, START * 10**6, END * 10**6)
            caught = refused(run.replay, rows, window, loaded, read_universe(None, symbols), root,
                             {**ACCOUNT_CONTRACT, "chunk_size": 1000}, error=Refusal)
        self.assertEqual(caught.code, "METRICS_NOT_SERVED")
        self.assertIn("subscribe_data Metrics for CCCUSDT-E1-PERP.BINANCE", str(caught))

    def test_exported_trades_are_checked_per_month_and_a_file_never_spans_two(self):
        """Trades are checked per UTC month of [trade start, end) like quotes: January and March held, February
        missing. Each written file lies inside one UTC month, so its statistics name the months it holds."""
        with tempfile.TemporaryDirectory() as temp:
            catalog_path = Path(temp)
            store = ParquetDataCatalog(str(catalog_path))
            native = lifecycle.native_symbol("AAAUSDT", None)
            store.write_instruments([instrument.build_instrument("AAAUSDT", TERMS, 2, native, on_grid=True)[0]])
            iid = InstrumentId.from_str(native)
            february, march = START + 31 * DAY, START + (31 + 28) * DAY
            rows = [(february - 1, 1, 10**10, 10**5, 1), (march, 2, 10**10, 10**5, 0), (march, 3, 10**10, 10**5, 0)]
            self.assertEqual(writers.write_trades(store, iid, [rows[:1], rows[1:]], 2, 3), 3)
            files = sorted((catalog_path / "data" / "trades").rglob("*.parquet"))
            self.assertEqual([load.file_bounds(str(path)) for path in files],
                             [((february - 1) * 10**6, (february - 1) * 10**6), (march * 10**6, march * 10**6)])
            row = {"catalog_path": str(catalog_path), "instrument_id": native}
            self.assertEqual(load.months_missing(row, "TradeTick", START * 10**6, (march + DAY) * 10**6), ["2026-02"])
            self.assertEqual(load.months_missing(row, "TradeTick", START * 10**6, february * 10**6), [])
            self.assertEqual(refused(writers.write_trades, store, iid, [[(march + 1, 4, 10**10 + 1, 10**5, 0)]], 2, 3,
                                     error=errors.Refusal).code, "TRADE_INEXACT")
            later, earlier = (march + 2, 5, 10**10, 10**5, 0), (march + 1, 6, 10**10, 10**5, 0)
            for batches in ([[later, earlier]], [[later], [earlier]]):  # a damaged file, inside or across batches
                self.assertEqual(refused(writers.write_trades, store, iid, batches, 2, 3, error=errors.Refusal).code,
                                 "SERIES_UNSORTED")

    def test_metrics_months_follow_create_time_not_the_delivery_past_month_end(self):
        """January's last rows (23:50, 23:55) are delivered on 1 February; they never make February held. A
        window starting in January's last minutes needs January's rows it still delivers, and a window ending in
        March's first ten minutes delivers no March row, so neither needs a month it cannot see."""
        self.assertEqual(load.FILED["Metrics"], (0, writers.METRICS_VISIBLE_MS * 10**6))
        with tempfile.TemporaryDirectory() as temp:
            catalog_path = Path(temp)
            native = lifecycle.native_symbol("AAAUSDT", None)
            february, march = START + 31 * DAY, START + (31 + 28) * DAY
            value = (Decimal("1"), Decimal("1"), Decimal("1"), Decimal("1"))
            january = [(stamp, *value) for stamp in range(START, february, 5 * MIN)]
            writers.write_metrics(catalog_path, native, january, [date(2026, 1, 1)])
            row = {"catalog_path": str(catalog_path), "instrument_id": native}
            self.assertEqual(load.months_missing(row, "Metrics", START * 10**6, march * 10**6), ["2026-02"])
            self.assertEqual(load.months_missing(row, "Metrics", (february - 4 * MIN) * 10**6, march * 10**6),
                             ["2026-02"])
            writers.write_metrics(catalog_path, native, [(stamp, *value) for stamp in range(february, march, 5 * MIN)], [date(2026, 2, 1)])
            self.assertEqual(load.months_missing(row, "Metrics", (february - 4 * MIN) * 10**6, march * 10**6), [])
            self.assertEqual(load.months_missing(row, "Metrics", START * 10**6, (march + 5 * MIN) * 10**6), [])
            self.assertEqual(load.months_missing(row, "Metrics", START * 10**6, (march + 11 * MIN) * 10**6),
                             ["2026-03"])

    def test_a_long_metrics_file_is_held_a_month_at_a_time(self):
        """The replay reads every contract's file side by side, each holding the row group it is in: one group a file
        kept the whole window's rows of the pool in memory."""
        import pyarrow.parquet as parquet
        with tempfile.TemporaryDirectory() as temp:
            native = lifecycle.native_symbol("AAAUSDT", None)
            stamps = list(range(START, START + 70 * DAY, 5 * MIN))
            writers.write_metrics(Path(temp), native, [(at, Decimal(number), Decimal("1"), None, Decimal("1"))
                                                       for number, at in enumerate(stamps)], [date(2026, 1, 1)])
            row = {"catalog_path": temp, "instrument_id": InstrumentId.from_str(native)}
            footer = parquet.ParquetFile(load.catalog_files(row, "Metrics")[0]).metadata
            self.assertEqual([footer.row_group(index).num_rows for index in range(footer.num_row_groups)], [8640, 8640, 2880])
            found = [event.data for event in run.metrics_events(row, METRICS_RHYTHMS["5-MINUTE"], (START + 71 * DAY) * 10**6)]
            self.assertEqual([(item.sum_open_interest, item.ts_init) for item in found],
                             [(number, (at + writers.METRICS_VISIBLE_MS) * 10**6) for number, at in enumerate(stamps)])

    def test_each_exported_piece_is_its_numbered_episode_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            symbols = market(root / "market")
            rows = read_market(root / "market", symbols, "c" * 32, START * 10**6, END * 10**6)
            self.assertEqual([(row["coin"], row["strategy_id"], str(row["instrument_id"])) for row in rows][1:],
                             [("币安", "R1-XE5B881E5AE89", "币安USDT-PERP.BINANCE"),
                              ("CCC_E1", "R1-CCC_E1", "CCCUSDT-E1-PERP.BINANCE")])
            path = root / "market" / "CCCUSDT" / "export.json"
            receipt = json.loads(path.read_text())
            receipt["pieces"][0]["catalog_dir"] = "episode-2"
            path.write_text(json.dumps(receipt))
            self.assertEqual(refused(read_market, root / "market", symbols, "c" * 32, START * 10**6, END * 10**6,
                                     error=Refusal).code, "EPISODE_MAPPING_MISMATCH")

    def test_a_source_deciding_by_id_text_decides_the_same_in_replay_and_paper(self):
        """#6409: a hash picked 币安人生USDT in a replay and not in Paper, whose ID then had another text."""
        symbols = ["AAAUSDT", "币安人生USDT", "牛来USDT", "ZZZUSDT"]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for symbol in symbols:
                contract(root / "market", symbol, np.arange(DAYS * 1440), [], seed=1)
            source = root / "picks.py"
            source.write_text(PICKS)
            loaded = load_strategy(source, "Picks", hashlib.sha256(PICKS.encode()).hexdigest())
            rows = read_market(root / "market", symbols, "c" * 32, START * 10**6, END * 10**6)
            window = parse_window(utc_text(START * 10**6), utc_text(START * 10**6), utc_text(END * 10**6))
            finished, strategies, _ = run.replay(rows, window, loaded, read_universe(None, symbols), root)
            try:
                replayed = {row["symbol"]: strategies[row["coin"]].picked for row in rows}
                order = sorted(symbols, key=lambda symbol: strategies[load.coin(symbol)].text)
            finally:
                finished.engine.dispose()
            paper_start(self)
            paper = {symbol: run.configure_strategy(loaded, paper_source.PaperInputs(
                instrument_id(symbol), START * 10**6, load.strategy_id(symbol),
                paper_source.Membership(symbol, [(0, 10**19)], 10**19, None), START * 10**6, None, None,
                lambda ids: [(None, [])] * len(ids)), paper_source.paper_class) for symbol in symbols}
        self.assertEqual({symbol: strategy.picked for symbol, strategy in paper.items()}, replayed)
        self.assertEqual(sorted(symbols, key=lambda symbol: paper[symbol].text), order)
        self.assertEqual([str(live_records.contract(symbol)) for symbol in symbols], [paper[symbol].text for symbol in symbols])

    def test_trading_after_a_settlement_is_rejected_by_the_market_and_refused_by_the_audit(self):
        from engine.audit import audit
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            symbols = market(root / "market")
            source = root / "after.py"
            source.write_text(AFTER_SETTLEMENT)
            work = root / "run"
            argv = ["--market-root", str(root / "market"), "--market-day", "c" * 32, "--symbols", "AAAUSDT", "CCCUSDT",
                    "--start", utc_text(START * 10**6), "--end", utc_text(END * 10**6), "--output", str(work / "reports"),
                    "--strategy-file", str(source), "--strategy-class", "AfterSettle",
                    "--strategy-sha256", hashlib.sha256(source.read_bytes()).hexdigest()]
            with self.assertRaises(Exception) as caught:
                with __import__("contextlib").redirect_stdout(__import__("io").StringIO()):
                    run.main(argv)
            self.assertEqual(caught.exception.code, "INTEGRITY_FINDINGS")
            receipts = {symbol: json.loads((root / "market" / symbol / "export.json").read_text()) for symbol in symbols}
            (work / "input-coverage.json").write_text(json.dumps({
                "format": "execution-input-coverage-v1", "export_receipts": {key: receipts[key] for key in ("AAAUSDT", "CCCUSDT")},
                "input_identity": {"lifecycle_bundle": "lifecycle-test", "market_day": "c" * 32},
                "membership": {"market_day": "c" * 32, "membership": {
                    symbol: [[START * 10**6, END * 10**6]] for symbol in ("AAAUSDT", "CCCUSDT")}},
                "effective_config": {"start": utc_text(START * 10**6), "trade_start": utc_text(START * 10**6),
                                     "end": utc_text(END * 10**6)}}))
            result = audit(work / "reports")
            summary = json.loads((work / "reports" / "summary.json").read_text())
        late = [item for item in result["findings"] if item.startswith("LATE_ORDER_EVENT")]
        self.assertEqual(len(late), 5, result["findings"])  # five entries, one finding per order
        self.assertTrue(all("created at" in item for item in late))
        self.assertTrue(summary["integrity_findings"][0].startswith("ORDERS_DENIED_OR_REJECTED"))
        self.assertIn("(rejected Market CCCUSDT-E1-PERP.BINANCE is CLOSED, cannot accept order … x", summary["integrity_findings"][0])

    def test_a_source_learns_of_a_contracts_end_when_it_is_known_and_of_its_months_as_they_come(self):
        """#6590: as in Paper and Live. A window's end inside a month is no end of the membership either."""
        with tempfile.TemporaryDirectory() as raw:
            work = Path(raw)
            symbols = market(work / "market")
            window = parse_window(utc_text(START * 10**6), utc_text(START * 10**6), utc_text(END * 10**6))
            source = work / "told.py"
            source.write_text(TOLD)
            universe = {symbol: ((START * 10**6, END * 10**6),) for symbol in symbols}
            _, by_coin, _ = run.replay(
                read_market(work / "market", symbols, "c" * 32, window.start_ns, window.end_ns), window,
                load_strategy(source, "Told", hashlib.sha256(TOLD.encode()).hexdigest()), universe, work)
        february = (START + 31 * DAY) * 10**6
        notice = (START + DAY + 10 * MIN - 1) * 10**6
        self.assertEqual(by_coin["AAA"].seen, [[START * 10**6, [february]]])
        first, *later = by_coin["CCC_E1"].seen
        self.assertEqual((first[1], later), ([february], [[notice, [notice]]]))
        march, april = february + 28 * DAY * 10**6, february + 59 * DAY * 10**6
        given = load.KnownMembership([[START * 10**6, march], [march + 1, april]], START * 10**6 + 5, march - 2_000_009)
        for at, known in ((0, [february]), (february - 1_000_001, [february]), (february - 1_000_000, [march]), (march - 2_000_010, [march]),
                          (march - 2_000_009, [march - 2_000_009]), (april, [march - 2_000_009])):
            given.now = lambda at=at: at
            self.assertEqual([high for _, high in given], known, at)
        halted = {"start_ns": START * 10**6 + 1, "sources": [], "events": []}
        self.assertEqual(load.source_membership([(START * 10**6, march)], halted, START * 10**6 + 1, march),
                         ([[february, march]], None), "after a halt of no notice, from the next month on")

    def test_a_settlement_between_two_ticks_closes_the_position_at_exactly_its_price(self):
        """As a Paper run's inferred price may lie (#6390): on the contract's own terms Nautilus leaves it open."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            market(root / "market", settles="101.2345")
            source = root / "hold.py"
            source.write_text(HOLD)
            with __import__("contextlib").redirect_stdout(__import__("io").StringIO()):
                run.main(["--market-root", str(root / "market"), "--market-day", "c" * 32, "--symbols", "AAAUSDT",
                          "CCCUSDT", "--start", utc_text(START * 10**6), "--end", utc_text(END * 10**6),
                          "--output", str(root / "reports"), "--strategy-file", str(source), "--strategy-class", "Hold",
                          "--strategy-sha256", hashlib.sha256(source.read_bytes()).hexdigest()])
            with (root / "reports" / "positions.csv").open() as file:
                closed = {row["instrument_id"]: row["avg_px_close"] for row in csv.DictReader(file)}
        self.assertEqual(Decimal(closed["CCCUSDT-E1-PERP.BINANCE"] or 0), Decimal("101.2345"))

    def holes(self, gap_minutes: int) -> tuple[dict, BaseException | None]:
        """A held contract whose data lacks `gap_minutes` minutes in the middle of a day, beside one without."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            every = np.arange(DAYS * 1440)
            contract(root / "market", "AAAUSDT", every, [], seed=1)
            contract(root / "market", "BBBUSDT", every[(every < 600) | (every >= 600 + gap_minutes)], [], seed=2,
                     observed_at=END + DAY)  # terms observed after the window, as a backfilled market has them
            source = root / "hold.py"
            source.write_text(HOLD)
            argv = ["--market-root", str(root / "market"), "--market-day", "c" * 32, "--symbols", "AAAUSDT", "BBBUSDT",
                    "--start", utc_text(START * 10**6), "--end", utc_text(END * 10**6),
                    "--output", str(root / "reports"), "--strategy-file", str(source), "--strategy-class", "Hold",
                    "--strategy-sha256", hashlib.sha256(source.read_bytes()).hexdigest()]
            failure = None
            try:
                with __import__("contextlib").redirect_stdout(__import__("io").StringIO()):
                    run.main(argv)
            except Exception as exc:
                failure = exc
            if not (root / "reports" / "summary.json").exists():
                raise failure
            return json.loads((root / "reports" / "summary.json").read_text()), failure

    def test_a_mark_hole_up_to_an_hour_is_carried_and_a_longer_one_is_one_valuation_gap(self):
        summary, failure = self.holes(30)
        self.assertIsNone(failure)
        approximated = [item for item in summary["limitations"] if item.startswith("CURRENT_SNAPSHOT_APPROXIMATION")]
        self.assertEqual(approximated, [f"CURRENT_SNAPSHOT_APPROXIMATION: BBBUSDT trades on terms observed at "
                                        f"{utc_text((END + DAY) * 10**6)} (observed_at {END + DAY}), after the window "
                                        f"end {utc_text(END * 10**6)}"])  # AAAUSDT's terms predate the window
        hole_start = (START + 600 * MIN - 1) * 10**6  # the last MARK before the hole closes there
        self.assertEqual(summary["mark_carry"], [{"instrument_id": "BBBUSDT-PERP.BINANCE", "mark_ns": hole_start,
                                                  "from_ns": hole_start + 60 * 10**9,
                                                  "to_ns": hole_start + 30 * 60 * 10**9, "labels": 30}])
        self.assertTrue(any("latest MARK, at most 60 minutes old (1 intervals" in item for item in summary["limitations"]))
        summary, failure = self.holes(90)
        self.assertEqual(failure.code, "INTEGRITY_FINDINGS")
        gaps = [item for item in summary["integrity_findings"] if item.startswith("CAPITAL_VALUATION_GAP")]
        self.assertEqual(len(gaps), 1, gaps)  # one finding for the interval past the carry limit
        self.assertIn("at 30 labels from", gaps[0])
        self.assertEqual(summary["mark_carry"][0]["labels"], 60)
