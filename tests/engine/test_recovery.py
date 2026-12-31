"""The recovery check (engine.recovery, #5268): a replay recovered as Paper recovers it at each cut makes the same
orders as the uninterrupted one only if on_save carries the state the source's instances share."""

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from engine import history, recovery, run, strategy as strategy_runtime
from engine.config import ACCOUNT_CONTRACT, Refusal, parse_window, utc_text
from engine.load import load_strategy, read_market
from tests.engine.test_stream import DAY, DAYS, END, START, contract

NS = 10**6
SRC = '''
from decimal import Decimal
from nautilus_trader.model import BarType, OrderSide
from nautilus_trader.trading import Strategy

class Ranked(Strategy):
    WARMUP = {"1-MINUTE": 0, "15-MINUTE": 2}
    PAPER_RECOVERY = 1
    RANK = {}

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.pending, self.last = instrument_id, None, None

    def on_historical_bars(self, bars):
        if "15-MINUTE" in str(bars[0].bar_type):
            self.last = float(bars[-1].close)

    def on_start(self):
        self.subscribe_bars(BarType.from_str(f"{self.iid}-1-MINUTE-LAST-EXTERNAL"))
        self.subscribe_bars(BarType.from_str(f"{self.iid}-15-MINUTE-LAST-EXTERNAL"))

    def on_bar(self, bar):
        if "15-MINUTE" in str(bar.bar_type):
            close = float(bar.close)
            if self.last:
                Ranked.RANK.setdefault(str(bar.ts_event), {})[str(self.iid)] = close / self.last
            self.last, self.pending = close, str(bar.ts_event)
            return
        if self.pending is None:
            return
        ranks = Ranked.RANK.get(self.pending, {})
        self.pending = None
        if len(ranks) < 3:
            return
        if max(ranks, key=ranks.get) == str(self.iid):
            instrument = self.cache.instrument(self.iid)
            self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, instrument.make_qty(Decimal("0.001")),
                                                       bar.close))

    def on_save(self):
        state = {"state": f"{self.pending}|{self.last}".encode()}
        SAVE_SHARED
        return state

    def on_load(self, saved):
        pending, last = saved["state"].decode().split("|")
        self.pending = None if pending == "None" else pending
        self.last = None if last == "None" else float(last)
        LOAD_SHARED

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''
# Each instance ranks the contracts on a 15-minute close in a class attribute and buys on the next minute if it
# ranks first; "bad" leaves the ranking out of on_save, "good" saves it and sets it back whole.
VARIANTS = {"bad": ("pass", "pass"),
            "good": ('state["rank"] = ";".join(f"{ts},{iid},{value!r}" for ts, found in Ranked.RANK.items() for iid, value in found.items()).encode()',
          'Ranked.RANK.clear()\n        for item in filter(None, saved["rank"].decode().split(";")):\n            ts, iid, value = item.split(",")\n            Ranked.RANK.setdefault(ts, {})[iid] = float(value)')}



# Each instance decides on its own 15-minute closes only and saves all it keeps: nothing shared between instances.
OWN = '''
from decimal import Decimal
from nautilus_trader.model import BarType, OrderSide
from nautilus_trader.trading import Strategy

class Own(Strategy):
    WARMUP = {"1-MINUTE": 0, "15-MINUTE": 2}
    PAPER_RECOVERY = 1
    ALL = []

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.last, self.last_load = instrument_id, None, False

    def on_historical_bars(self, bars):
        if "15-MINUTE" in str(bars[0].bar_type):
            self.last = float(bars[-1].close)

    def on_start(self):
        for period in ("1-MINUTE", "15-MINUTE"):
            self.subscribe_bars(BarType.from_str(f"{self.iid}-{period}-LAST-EXTERNAL"))
        STARTED

    def on_bar(self, bar):
        ON_BAR
        if "15-MINUTE" not in str(bar.bar_type):
            return
        close = float(bar.close)
        if self.last and close > self.last:
            instrument = self.cache.instrument(self.iid)
            self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, instrument.make_qty(Decimal("0.001")),
                                                       bar.close))
        self.last = close

    def on_save(self):
        return {"last": repr(self.last).encode()}

    def on_load(self, saved):
        self.last_load = True
        text = saved["last"].decode()
        self.last = None if text == "None" else float(text)

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


# Records each warm-up step after the cut: what Paper's recovery does in turn for every instance (engine.history.begin).
ORDER = '''
from nautilus_trader.model import BarType
from nautilus_trader.trading import Strategy

class Order(Strategy):
    WARMUP = {"1-MINUTE": 0, "15-MINUTE": 2}
    WARMUP_FUNDING
    PAPER_RECOVERY = 1
    EVENTS, ENDS = [], {}

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid = str(instrument_id)[:3]
        Order.ENDS[self.iid] = [high for _, high in kw["universe_membership"]]

    def on_historical_bars(self, bars):
        Order.EVENTS.append(("hist", self.iid, len(bars)))

    def on_historical_funding_rates(self, updates):
        Order.EVENTS.append(("funding", self.iid, len(updates)))

    def on_start(self):
        Order.EVENTS.append(("start", self.iid))
        self.subscribe_bars(BarType.from_str(f"{self.iid}USDT.BINANCE-15-MINUTE-LAST-EXTERNAL"))

    def on_bar(self, bar):
        pass

    def on_save(self):
        return {}

    def on_load(self, saved):
        Order.EVENTS.append(("load", self.iid))

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


class RecoveryCheckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.symbols = ["AAAUSDT", "BBBUSDT", "CCCUSDT", "DDDUSDT"]
        for seed, symbol in enumerate(self.symbols):
            contract(self.root / "market", symbol, np.arange(DAYS * 1440), [], seed=seed + 1)
        self.rows = read_market(self.root / "market", self.symbols, "c" * 32, START * NS, END * NS)

    def tearDown(self):
        self.temp.cleanup()

    def check(self, name: str, trade_start_ms: int = START + 3 * 3_600_000, started: str = "pass", on_bar: str = "pass",
              replaced: tuple[str, str] = ("", ""), undeclared: bool = False) -> None:
        """engine.recovery.check on the uninterrupted replay of the `name` variant (or OWN, for "own": with `started` in
        its on_start, `on_bar` first in its on_bar, its text `replaced`, and PAPER_RECOVERY = 0 if `undeclared`)."""
        path = self.root / f"{name}.py"
        if name == "own":
            path.write_text(OWN.replace("STARTED", started).replace("ON_BAR", on_bar).replace(*replaced)
                            .replace("PAPER_RECOVERY = 1", f"PAPER_RECOVERY = {int(not undeclared)}"))
        else:
            save, load = VARIANTS[name]
            path.write_text(SRC.replace("SAVE_SHARED", save).replace("LOAD_SHARED", load))
        entry = "Own" if name == "own" else "Ranked"
        loaded = load_strategy(path, entry, hashlib.sha256(path.read_bytes()).hexdigest())
        window = parse_window(utc_text(START * NS), utc_text(trade_start_ms * NS), utc_text(END * NS))
        pool = {symbol: ((0, 10**20),) for symbol in self.symbols}
        out = Path(tempfile.mkdtemp(dir=self.root))
        finished, _, _ = run.replay(self.rows, window, loaded, pool, out, cuts=recovery.cuts(True))
        self.assertTrue(finished.cache.orders() or replaced[1] == '("1-MINUTE",)')  # one that never decides
        try:
            recovery.check(SimpleNamespace(strategy_file=path, tracks=()), self.rows, window, loaded, pool,
                           ACCOUNT_CONTRACT, finished, run.replay, run._runner_class)
        finally:  # the refusal's receipt reaches the run's output, which paper start reads
            self.assertEqual(strategy_runtime.FAILURE_PATH, out / "runtime_failures.jsonl")

    def test_shared_state_left_out_of_on_save_is_refused_and_saved_whole_passes(self):
        with self.assertRaises(Refusal) as caught:
            self.check("bad")
        self.assertEqual(caught.exception.code, "RECOVERY_DIVERGES")
        self.check("good")
        with self.assertRaises(Refusal) as caught:  # no day ends after the start: nothing to recover, no verdict
            self.check("good", START + 25 * 3_600_000)
        self.assertEqual(caught.exception.code, "RECOVERY_UNCHECKED")

    def test_a_minute_the_market_lacks_is_not_the_sources_fault(self):
        """#6605: with a minute missing in the last hour before the cut, a source that declares that hour cannot be warmed
        there; it was refused RECOVERY_DIVERGES, whose remedy is a new candidate."""
        minutes = np.delete(np.arange(DAYS * 1440), 1440 - 30)
        contract(self.root / "gap", self.symbols[0], minutes, [], seed=1)
        self.rows[0] = read_market(self.root / "gap", self.symbols[:1], "c" * 32, START * NS, END * NS)[0]
        self.addCleanup(lambda: run.OBSERVERS[0].abandon())  # refused inside the replay, whose process would end here
        with self.assertRaises(Refusal) as caught:
            self.check("own", replaced=('"1-MINUTE": 0', '"1-MINUTE": 60'))
        self.assertEqual(caught.exception.code, "RECOVERY_UNCHECKED")
        self.assertIn("holds 59 of the 60 1-MINUTE klines of AAAUSDT", str(caught.exception))

    def test_a_source_paper_can_never_resume_is_refused_with_what_to_change(self):
        """#6589: the checkpoint refuses these sources for as long as they run (engine.paper_session.Session.cut), though
        their recovered replay orders the same."""
        own = 'subscribe_bars(BarType.from_str(f"{self.iid}-15-MINUTE-LAST-EXTERNAL"))'
        periods = '("1-MINUTE", "15-MINUTE")'
        other = 'self.subscribe_bars(BarType.from_str("AAAUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"))'
        for name, given, said in (
                ("a timer at the start", {"started": 'self.clock.set_time_alert_ns("a", self.clock.timestamp_ns() + 1, id)'},
                 "set_time_alert_ns"),
                ("a timer set and cancelled before the cut", {"on_bar": f"""if bar.ts_event < {(START + 4 * 3_600_000) * NS}:
            self.clock.set_timer_ns("b", 10**12, callback=id)
            self.clock.cancel_timer("b")"""}, "set_timer_ns"),
                ("a declared period not subscribed", {"replaced": (periods, '("1-MINUTE",)')},
                 "AAAUSDT-PERP.BINANCE-15-MINUTE-LAST-EXTERNAL"),
                ("no minutes", {"replaced": (periods, '("15-MINUTE",)')},
                 "AAAUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"),
                ("another contract's minutes", {"started": other}, "subscribes to AAAUSDT-PERP.BINANCE-1-MINUTE"),
                ("a contract outside the run", {"started": other.replace("AAA", "ZZZ").replace("1-MIN", "15-MIN")},
                 "subscribes to ZZZUSDT-PERP.BINANCE-15-MINUTE"),
                ("minutes the first start left out", {"replaced": (periods, f"{periods} if self.last_load else (\"15-MINUTE\",)")},
                 "leaves out AAAUSDT-PERP.BINANCE-1-MINUTE"),
                ("an unsubscribe", {"started": f"self.un{own}; self.{own}"}, "unsubscribe_bars AAAUSDT-PERP.BINANCE-15-MINUTE"),
                ("more arguments", {"started": f"self.{own[:-1]}, None)"}, "with more arguments"),
                ("a later subscription", {"on_bar": f"self.{own}"}, "subscribe_bars AAAUSDT-PERP.BINANCE-15-MINUTE")):
            with self.subTest(name):
                with self.assertRaises(Refusal) as caught:
                    self.check("own", **given)
                self.assertEqual(caught.exception.code, "RECOVERY_UNSUPPORTED", str(caught.exception))
                self.assertIn(said, str(caught.exception))
                self.assertIn("on_bar" if "timer" in name else "on_start", str(caught.exception))
        # Paper holds such a run after an interruption instead of resuming it, so nothing here stops its start.
        self.check("own", started=f"self.{own[:-1]}, None); self.clock.set_time_alert_ns('a', 2**62, id)", undeclared=True)

    def test_what_paper_can_resume_is_not_refused(self):
        """Another contract's declared klines, by the ID of an export's piece too, and instances the last one to start
        subscribes for all."""
        self.check("own", started='self.subscribe_bars(BarType.from_str("AAAUSDT-PERP.BINANCE-15-MINUTE-LAST-EXTERNAL"))')
        self.check("own", replaced=('("1-MINUTE", "15-MINUTE")', '("15-MINUTE",)'), started="""self.ALL.append(self)
        if len(self.ALL) == 4:
            for one in self.ALL:
                one.subscribe_bars(BarType.from_str(f"{one.iid}-1-MINUTE-LAST-EXTERNAL"))
            self.ALL.clear()""")
        contract(self.root / "pieces", "AAAUSDT", np.arange(DAYS * 1440), [], seed=1,
                 episode={"symbol": "AAAUSDT", "start_ns": 0, "events": []})
        self.rows[0] = read_market(self.root / "pieces", ["AAAUSDT"], "c" * 32, START * NS, END * NS)[0]
        self.check("own", started=f'self.subscribe_bars(BarType.from_str("{self.rows[0]["instrument_id"]}-15-MINUTE-LAST-EXTERNAL"))')

    def test_an_instance_listed_at_the_cut_does_not_hold_the_recovered_instances_start(self):
        """#5323: the recovered instances start together (engine.history.begin) without one that warms at the cut's
        T on its own, as it does in the uninterrupted replay."""
        self.rows[3] = {**self.rows[3], "episode": {"start_ns": (START + DAY) * NS, "events": []}}
        self.check("own")

    def test_shared_state_saved_whole_passes_with_an_instance_listed_after_the_cut(self):
        """#5331: an instance that has not started by the cut is built on the fresh module as well, as a new process
        builds every instance, so the state the instances share is read from one class."""
        self.rows[3] = {**self.rows[3], "episode": {"start_ns": (START + DAY + 7 * 60_000) * NS, "events": []}}
        self.check("good")
        with self.assertRaises(Refusal) as caught:
            self.check("bad")
        self.assertEqual(caught.exception.code, "RECOVERY_DIVERGES")

    def recover_order(self, warmup: str, rows: list[dict]):
        """The ORDER source's class, with its warm-up events after the one cut of a recovered replay of `rows`."""
        path = self.root / "order.py"
        path.write_text(ORDER.replace("WARMUP_FUNDING", warmup))
        loaded = load_strategy(path, "Order", hashlib.sha256(path.read_bytes()).hexdigest())
        symbols = self.symbols[:3]

        def fresh() -> type:
            sys.modules.pop(f"_strategy_{loaded.content_hash}", None)
            return run._runner_class(load_strategy(path, "Order", loaded.content_hash), fresh=True)

        fresh()
        cuts = recovery.Recovery(fresh, {str(row["instrument_id"]): str(row["catalog_path"]) for row in rows},
                                 loaded.funding)
        window = parse_window(utc_text(START * NS), utc_text((START + 3 * 3_600_000) * NS), utc_text(END * NS))
        out = Path(tempfile.mkdtemp(dir=self.root))
        again, _, _ = run.replay(rows, window, loaded, {symbol: ((0, 10**20),) for symbol in symbols}, out,
                                 ACCOUNT_CONTRACT, cuts=cuts)
        again.engine.dispose()
        self.assertEqual(cuts.count, 1)
        return sys.modules[f"_strategy_{loaded.content_hash}"].Order

    def test_every_recovered_instance_gets_its_history_before_any_loads_and_all_load_before_any_starts(self):
        """#5359, #5361: as Paper recovers a pool (engine.history.begin), each instance's declared history arrives,
        then every on_load, then every on_start."""
        self.assertEqual(self.recover_order("", self.rows[:3]).EVENTS,
                         [*(("hist", name, 2) for name in ("AAA", "BBB", "CCC")),
                          *(("load", name) for name in ("AAA", "BBB", "CCC")),
                          *(("start", name) for name in ("AAA", "BBB", "CCC"))])

    def test_a_recovered_instance_gets_its_declared_funding_history_once(self):
        """#5515: with a declared bar history the funding history is handed over once, as in the replay
        (engine.history, step 5), not again after the last history's bars."""
        for seed, symbol in enumerate(self.symbols[:3]):
            contract(self.root / "funded", symbol, np.arange(DAYS * 1440), [0, 8 * 60, 16 * 60, 24 * 60],
                     seed=seed + 1)
        rows = read_market(self.root / "funded", self.symbols[:3], "c" * 32, START * NS, END * NS)
        events = self.recover_order('WARMUP["FUNDING"] = 1', rows).EVENTS
        self.assertEqual([event for event in events if event[0] == "funding"],
                         [("funding", name, 1) for name in ("AAA", "BBB", "CCC")])

    def test_a_recovered_source_is_built_on_the_membership_known_at_the_cut(self):
        """#6590: a month that began since the start is known to the process that recovers. Days stand for months."""
        day = DAY * NS
        with mock.patch("engine.load.month_end_ns", lambda at: at // day * day + day):
            self.assertEqual(set(map(tuple, self.recover_order("", self.rows[:3]).ENDS.values())),
                             {(START * NS + 2 * day,)})

    def test_a_cut_with_no_started_instance_recovers_nothing(self):
        """#5360: a cut before which no instance has started (a gap in the market) counts no recovery, so the check
        refuses RECOVERY_UNCHECKED rather than passing."""
        cuts = recovery.Recovery(lambda: lambda inputs: None, {}, 0)
        with mock.patch.dict(strategy_runtime.STRATEGIES, clear=True), mock.patch.dict(history.STATES, clear=True):
            cuts(END * NS)
        self.assertEqual(cuts.count, 0)


if __name__ == "__main__":
    unittest.main()
