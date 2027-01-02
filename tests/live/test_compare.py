"""If this fails, a Live run is compared with a replay that is not its own (another source, image, contract, leverage,
starting wallet or window than the minutes its source received from the warm-up's T), its evidence pack is misread
(bars, warm-up digests, native order events, the start observation, each minute's result), its fee rates are not
named as the cause of a fee difference, a pack without the facts a comparison needs is compared anyway, a restarted
run's trading start is replayed with another start's T, wallet, evidence, orders or inherited result, or the weekly
measures miscount fills, slippage, fees, equity or held entries."""

from __future__ import annotations

import csv
from datetime import datetime
from decimal import Decimal
import gzip
import hashlib
import json
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from engine.config import METRICS_RHYTHMS
from engine.live_errors import LiveRefusal
from shared.errors import Refusal
from live import compare
from crosscheck import causes, comparison as shared, equity, fed, rerun
from replay import room
from tests.helpers import refused
from tests.live import durable


MINUTE = shared.MINUTE_NS
START = 1_794_355_200 * 10**9  # 2026-11-11T00:00:00Z, the warm-up's T
BTC = "BTCUSDT-PERP.BINANCE"
SOURCE = b"class S:\n    WARMUP = {'1-MINUTE': 3}\n"
TERMS = {"price_increment": "0.10", "size_increment": "0.001", "min_notional": "100"}


def close_of(i: int) -> int:
    return START + (i + 1) * MINUTE - 10**6


def bar_row(i: int, close: str = "100.0") -> dict:
    return {"kind": "bar", "wall_ns": close_of(i) + 3 * 10**8, "instrument_id": BTC, "ts_event": close_of(i),
            "ts_init": close_of(i), "open": "100.0", "high": "101.0", "low": "99.0", "close": close, "volume": "5.000"}


def warmup_row(minutes: tuple[int, ...], wall_ns: int) -> dict:
    """The digest of the one-minute history the source received (engine.realtime.MarketRows.warmup)."""
    return {"kind": "warmup", "wall_ns": wall_ns, "instrument_id": BTC, "period": "1-MINUTE",
            **rerun.digest((close_of(i), "100.0", "101.0", "99.0", "100.0", "5.000") for i in minutes)}


def order(name: str, tag: str, side: str, at: int, qty: str = "0.002", price: str | None = "100.0",
          trigger: str | None = None, kind: str = "LIMIT") -> dict:
    return {"type": "OrderInitialized", "client_order_id": name, "instrument_id": BTC, "order_side": side,
            "order_type": kind, "quantity": qty, "price": price, "trigger_price": trigger, "tags": [tag],
            "reduce_only": tag != "ENTRY", "ts_init": at, "ts_event": at}


def fill(name: str, at: int, px: str, side: str, position: str, commission: str, qty: str = "0.002") -> dict:
    return {"type": "OrderFilled", "client_order_id": name, "instrument_id": BTC, "order_side": side, "last_px": px,
            "last_qty": qty, "commission": f"{commission} USDT", "position_id": position, "ts_event": at}


def trade(prefix: str, position: str, entry_commission: str, at: int = 3) -> list[dict]:
    """A limit entry at the close of minute `at`, its stop, and a target that fills five minutes later."""
    return [order(f"{prefix}-E", "ENTRY", "BUY", close_of(at)),
            fill(f"{prefix}-E", close_of(at), "100.0", "BUY", position, entry_commission),
            order(f"{prefix}-S", "STOP_LOSS", "SELL", close_of(at), price=None, trigger="95.0", kind="STOP_MARKET"),
            order(f"{prefix}-T", "TAKE_PROFIT", "SELL", close_of(at), price="101.0"),
            fill(f"{prefix}-T", close_of(at + 5), "101.0", "SELL", position, entry_commission)]


class Pack:
    """A Live run's private directory as prepare, the runner and its evidence pack leave it."""

    def __init__(self, root: Path, *, minutes: int = 12, maker: str = "0.0002", source: bytes = SOURCE,
                 reports: bool = True, warmed: bool = True, environment: str = "live"):
        self.root, self.run_id = root, "trial-1"
        directory = root / "runs" / self.run_id
        (directory / "inputs").mkdir(parents=True)
        evidence = directory / "out" / "evidence"
        evidence.mkdir(parents=True)
        manifest = {"run_id": self.run_id, "candidate": {"strategy_id": "s", "revision": 1},
                    "source": {"source_sha256": hashlib.sha256(SOURCE).hexdigest(), "entry_class": "S"},
                    "runtime": {"image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "e" * 64},
                    "symbols": ["BTCUSDT"], "config": {"environment": environment, "leverage": "5"},
                    "market": {"market_day": "2026-11-10", "terms": {"BTCUSDT": TERMS}}}
        (directory / "inputs" / "manifest.json").write_text(json.dumps(manifest))
        (directory / "inputs" / "strategy.py").write_bytes(source)
        account = {"observed_ns": START - 10**9, "account": {"assets": [{"asset": "USDT", "walletBalance": "57.50000000"}]},
                   "symbols": {"BTCUSDT": {"commission": {"makerCommissionRate": maker, "takerCommissionRate": "0.0005"}}}}
        (directory / "out" / "connected-account-1.json").write_text(json.dumps(account))
        commission = str(round(0.2 * float(maker), 8))  # 0.002 BTC at 100: 0.2 USDT notional
        self.orders = trade("L", "P-1", commission)
        events = [{"event": "started", "observation": "connected-account-1.json", "observed_ns": START - 10**9},
                  *([{"event": "warmup", "at_ns": START}]
                    if warmed else []),
                  {"event": "position", "observed_ns": close_of(3) + 10**8,
                   "native": {"type": "PositionOpened", "instrument_id": BTC, "position_id": "P-1", "side": "LONG",
                              "quantity": "0.002", "signed_qty": 0.002}},
                  {"event": "position", "observed_ns": close_of(8) + 10**8,
                   "native": {"type": "PositionClosed", "instrument_id": BTC, "position_id": "P-1", "side": "FLAT",
                              "quantity": "0", "signed_qty": 0.0}},
                  *({"event": "order", "native": event} for event in self.orders),
                  *({"event": "minute_result", "minute_ns": START + i * MINUTE, "result": "0"} for i in range(minutes))]
        (directory / "out" / "events.jsonl").write_text("".join(json.dumps(row) + "\n" for row in events) + '{"torn')
        market = [warmup_row((-3, -2, -1), START + 10**9), *(bar_row(i) for i in range(minutes))]
        (evidence / "market.jsonl").write_text("".join(json.dumps(row) + "\n" for row in market))
        if reports:
            for name, written in (("reports-5", self.orders[:2]), ("reports-9", self.orders)):
                (evidence / name).mkdir()
                with gzip.open(evidence / name / "order_events.jsonl.gz", "wt") as stream:
                    stream.writelines(json.dumps(event) + "\n" for event in written)
        self.minutes = minutes


RESTART = START + 20 * MINUTE  # the second trading start's T


def restart(pack: Pack) -> None:
    """The run stopped after its first trading start, restarted holding an inherited position (no warm-up), and
    restarted again on a flat account to trade from RESTART; the native cache kept its result of 0.5 USDT."""
    directory = pack.root / "runs" / pack.run_id
    out = directory / "out"
    account = json.loads((out / "connected-account-1.json").read_text())
    account["account"]["assets"][0]["walletBalance"] = "58.00000000"
    (out / "connected-account-3.json").write_text(json.dumps(account))
    lines = (out / "events.jsonl").read_text().split("\n")[:-1]  # drop the torn line
    second, third = START + 15 * MINUTE, RESTART - MINUTE
    orders = trade("M", "P-2", "0.00004", at=23)
    rows = [{"event": "connecting", "observed_ns": second},
            {"event": "held", "observation": "connected-account-1.json", "observed_ns": second + 1},
            {"event": "minute_result", "minute_ns": START + 16 * MINUTE, "result": "0.4"},
            {"event": "resuming", "held": False, "observed_ns": third - 1},
            {"event": "connecting", "observed_ns": third},
            {"event": "started", "observation": "connected-account-3.json", "observed_ns": third + 1},
            {"event": "minute_result", "minute_ns": third, "result": "0.5"},
            {"event": "warmup", "at_ns": RESTART},
            *({"event": "order", "native": event} for event in orders),
            *({"event": "minute_result", "minute_ns": RESTART + i * MINUTE, "result": "0.5"} for i in range(12))]
    (out / "events.jsonl").write_text("\n".join([json.dumps({"event": "connecting", "observed_ns": START - 2 * 10**9}),
                                                *lines]) + "\n" + "".join(json.dumps(row) + "\n" for row in rows))
    market = [warmup_row((17, 18, 19), RESTART + 10**8), *(bar_row(i) for i in range(20, 32))]
    with (out / "evidence" / "market.jsonl").open("a") as stream:
        stream.writelines(json.dumps(row) + "\n" for row in market)
    reports = out / "evidence" / f"reports-{RESTART + 13 * MINUTE}"  # the third process stopped
    reports.mkdir()
    with gzip.open(reports / "order_events.jsonl.gz", "wt") as stream:
        stream.writelines(json.dumps(event) + "\n" for event in [*pack.orders, *orders])


def view(qty: str, fill: tuple[str, str, str] | None) -> dict:
    return {"qty": qty, "fill": None if fill is None else dict(zip(("qty", "px", "commission"), fill, strict=True))}


def row(role: str, side: str, run: dict | None, replay: dict | None, bps: float | None = None) -> dict:
    return {"role": role, "side": side, "run": run, "replay": replay, "stage": None, "class": "same",
            **({"price_bps": bps} if bps is not None else {})}


def archived(first: int, minutes: int) -> list[list]:
    return [[(close_of(i) + 10**6 - MINUTE) // 10**6, (close_of(i)) // 10**6, "100.0", "101.0", "99.0", "100.0", "5.000"]
            for i in range(first, first + minutes)]


class Compare(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.holds: int | None = None  # when the market's minutes stop; None: it holds all asked for

    def compared(self, pack: Pack, replay_events: list[dict] | None = None, until: int | None = None) -> tuple[dict, dict]:
        """(the arguments the replay ran with, comparison.json)."""
        given: dict = {}

        def replayed(market, market_day, source, entry_class, image_ref, symbols, start, end, leverage, balance,
                     output, name, timeout, received, memory=None, terms_day=None, held=None, settlements=None, notices=None,
                     flags=None):
            given.update(source=source, entry_class=entry_class, image_ref=image_ref, symbols=symbols, start=start,
                         end=end, leverage=leverage, balance=balance, history=rerun.history_start(start, received),
                         memory=memory, terms_day=terms_day)
            reports = Path(output) / "reports"
            reports.mkdir(parents=True)
            with (reports / "account.csv").open("w", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["ts_event", "total"])
                writer.writerow(["2026-11-11 00:00:00+00:00", balance])
            # The replay's fees at the market's assumed maker rate, 0.0002 of 0.2 USDT.
            events = trade("R", "R-1", "0.00004") if replay_events is None else replay_events
            return {"status": "passed", "problems": [], "path": str(output)}, events, reports

        def stored(market, day, symbol, price_type, interval, start, end, limit, funding=True):
            first = (int(datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp()) * 10**9 - START) // MINUTE
            last = (int(datetime.fromisoformat(end.replace("Z", "+00:00")).timestamp()) * 10**9 - START) // MINUTE
            rows = [row for row in archived(first, last - first) if self.holds is None or row[1] * 10**6 < self.holds]
            return {"market_day": "2026-11-11", "bars": {"rows": rows}}

        with mock.patch.object(rerun, "replay", side_effect=replayed), \
                mock.patch("market.read.stored_bars", side_effect=stored), \
                mock.patch("market.files.open_market"), \
                mock.patch("market.instrument.terms", return_value=TERMS), \
                mock.patch.object(compare.run_journal, "published_settlements", return_value={}) as published:
            found = compare.compare(self.root, pack.run_id, {}, None, self.root / "out", until=until)
        self.found = found
        self.assertEqual(published.call_args.args[1], given["end"] - 10**6, "the replay books none at its end (#6945)")
        return given, json.loads(Path(found["path"]).read_text())

    def test_the_replay_is_the_runs_own_from_its_warm_up_to_its_last_minute(self):
        pack = Pack(self.root)
        given, result = self.compared(pack)
        self.assertEqual(given, {"source": SOURCE, "entry_class": "S", "image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "e" * 64,
                                 "symbols": ["BTCUSDT"], "start": START, "end": close_of(pack.minutes - 1) + 10**6,
                                 "leverage": "5", "balance": "57.5",
                                 # its three warm-up minutes before T, which the replay builds its history from
                                 "history": START - 3 * MINUTE,
                                 # a research replay's stage limit for one contract and its two fills, not 16 GiB (#4929)
                                 "memory": room.reservation(1, 2),
                                 # on the terms of the run's manifest, which it traded on, not the market day's newest
                                 "terms_day": "2026-11-10"})
        self.assertEqual((result["kind"], result["starting_balance_usdt"]), ("live", "57.5"))

    @staticmethod
    def declares(rhythm: str):
        """The source's METRICS as its image would read it."""
        from registration import seams
        return seams.use(resolve_runtime=lambda reference: {}, declared_metrics=lambda identity, source, entry_class: rhythm)

    def test_the_metrics_live_received_are_compared_with_the_archives(self):
        pack = Pack(self.root)
        row = {"kind": "metrics", "instrument_id": BTC, "ts_event": START - 5 * MINUTE, "wall_ns": START + 5 * MINUTE + 10**9,
               "sum_open_interest": "97897.5650000000000000", "count_toptrader_long_short_ratio": "3.6904000000000000",
               "sum_toptrader_long_short_ratio": "1.8442000000000000", "count_long_short_ratio": None}
        with (self.root / "runs" / pack.run_id / "out" / "evidence" / "market.jsonl").open("a") as stream:
            stream.write(json.dumps(row) + "\n")
        stored = [[START - 5 * MINUTE, "97897.565", "3.6904", "1.8441", None, {}],
                  [START, "97900", "3.6", "1.8", "3.1", {}]]
        with mock.patch.object(fed, "metrics", return_value=stored) as archive, self.declares("5-MINUTE"):
            _, result = self.compared(pack)
        self.assertEqual(archive.call_args.args[2:], ("BTCUSDT", START - 5 * MINUTE, close_of(pack.minutes - 1) + 10**6, METRICS_RHYTHMS["5-MINUTE"]))
        metrics = result["inputs"]["BTCUSDT"]["metrics"]
        self.assertEqual((metrics["live"], metrics["missing"], metrics["differing"]),
                         (1, ["2026-11-11T00:10:00Z"], [{"at": "2026-11-11T00:05:00Z", "fields": {
                             "sum_toptrader_long_short_ratio": ["1.8442000000000000", "1.8441"]}}]))

    def test_no_metrics_row_is_expected_after_the_source_unsubscribed(self):
        pack = Pack(self.root)
        received = {"kind": "metrics", "instrument_id": BTC, "ts_event": START, "wall_ns": START + 10 * MINUTE + 10**9,
                    "sum_open_interest": "97900", "count_toptrader_long_short_ratio": "3.6",
                    "sum_toptrader_long_short_ratio": "1.8", "count_long_short_ratio": "3.1"}
        unsubscribed = {"kind": "metrics_unsubscribed", "instrument_id": BTC, "wall_ns": START + 11 * MINUTE}
        with (self.root / "runs" / pack.run_id / "out" / "evidence" / "market.jsonl").open("a") as stream:
            stream.write(json.dumps(received) + "\n" + json.dumps(unsubscribed) + "\n")
        stored = [[START, "97900", "3.6", "1.8", "3.1", {}], [START + 5 * MINUTE, "97900", "3.6", "1.8", "3.1", {}]]
        with mock.patch.object(fed, "metrics", return_value=stored), self.declares("5-MINUTE"):
            _, result = self.compared(pack)
        metrics = result["inputs"]["BTCUSDT"]["metrics"]
        self.assertEqual((metrics["archive"], metrics["live"], metrics["missing"]), (1, 1, []))

    def test_a_comparison_cut_short_replays_and_reads_only_what_came_before_the_cut(self):
        pack = Pack(self.root)
        cut = START + 6 * MINUTE
        given, result = self.compared(pack, until=cut)
        self.assertEqual((given["start"], given["end"]), (START, cut))  # the last bar before the cut closes at it
        self.assertEqual([minute for minute, _ in result["equity"]["run"]], [START + i * MINUTE for i in range(6)])
        self.assertEqual(result["inputs"]["BTCUSDT"]["bars"]["live"], 6)
        [group] = result["groups"]
        target = next(row for row in group["orders"] if row["role"] == "target")
        self.assertIsNone(target["run"]["fill"])  # its fill came after the cut
        self.assertEqual((self.found["window"], self.found["unexplained"]),
                         ({"start": "2026-11-11T00:00:00Z", "end": "2026-11-11T00:06:00Z"}, []))

    def test_an_order_event_after_the_windows_last_bar_is_not_compared(self):
        """#5514: a fill after the last bar the run received (a cut inside a minute, a segment's order that filled after
        its process) is one its replay cannot have."""
        pack = Pack(self.root)
        reports = self.root / "runs" / pack.run_id / "out" / "evidence" / "reports-9" / "order_events.jsonl.gz"
        late = fill("L-E", START + 12 * MINUTE + 20 * 10**9, "100.0", "BUY", "P-1", "0.00004")
        with gzip.open(reports, "wt") as stream:
            stream.writelines(json.dumps(event) + "\n" for event in [*pack.orders, late])
        for until in (None, START + 12 * MINUTE + 40 * 10**9):
            with self.subTest(until=until):
                shutil.rmtree(self.root / "out", ignore_errors=True)
                given, result = self.compared(pack, until=until)
                self.assertEqual(given["end"], START + 12 * MINUTE)
                self.assertEqual((result["summary"]["same"], result["summary"]["differs"]), (1, 0))

    def test_a_fill_at_another_price_hides_no_later_decision(self):
        """#6908: what follows a difference is a consequence, and a Live fill is seldom at the replay's price."""
        def changed(events, kind, suffix, **given):
            return [{**event, **given} if event["type"] == kind and event["client_order_id"].endswith(suffix) else event for event in events]

        def sized(events, qty):
            return [{**event, **{key: qty for key in ("quantity", "last_qty") if key in event}} for event in events]
        mine, more = trade("L", "P-1", "0.00004"), trade("M", "P-2", "0.00004", at=20)
        same = trade("S", "R-2", "0.00004", at=20)
        priced = changed(trade("R", "R-1", "0.00004"), "OrderFilled", "-E", last_px="99.9")
        cancelled = [{"event": "entry_cancel_requested", "client_order_id": "M-E", "reason": "disconnected", "observed_ns": close_of(20) + 9}]
        late = changed(mine, "OrderFilled", "-T", ts_event=close_of(18))
        for name, run, replay, journal, told in (
                ("the fill alone", mine, priced, [], 0),
                ("a later fill at another price too", [*mine, *more], [*priced, *changed(same, "OrderFilled", "-E", last_px="99.9")], [], 0),
                ("a trade the run alone made", [*mine, *more], priced, [], 1),
                ("a trade its gate withdrew", [*mine, more[0]], [*priced, *same], cancelled, 0),
                ("another size by a step, as the other equity gives", [*mine, *sized(more, "0.003")], [*priced, *same], [], 0),
                ("ten times the size", [*mine, *sized(more, "0.02")], [*priced, *same], [], 1),
                ("another size and another stop", [*mine, *changed(sized(more, "0.003"), "OrderInitialized", "-S", trigger_price="90.0")], [*priced, *same], [], 1),
                ("a stop set from that fill, and a later trade the run alone made", [*mine, *more],
                 changed(priced, "OrderInitialized", "-S", trigger_price="94.9"), [], 1),
                ("a later stop set from its own fill", [*mine, *more],
                 [*priced, *changed(changed(same, "OrderFilled", "-E", last_px="99.9"), "OrderInitialized", "-S", trigger_price="94.9")], [], 0),
                ("a later stop further off than its fill", [*mine, *more],
                 [*priced, *changed(changed(same, "OrderFilled", "-E", last_px="99.9"), "OrderInitialized", "-S", trigger_price="94.0")], [], 1),
                ("a later exit moved by three times its fill, which another decision can do too: read by hand", [*mine, *more],
                 [*priced, *changed(changed(same, "OrderFilled", "-E", last_px="99.9"), "OrderInitialized", "-S", trigger_price="94.7")], [], 0),
                ("an exit filled much later, and what the replay did meanwhile", late, [*priced, *trade("S", "R-2", "0.00004", at=12)], [], 0)):
            with self.subTest(name), tempfile.TemporaryDirectory() as root:
                self.root = Path(root)
                pack = Pack(self.root, minutes=40)
                out = self.root / "runs" / pack.run_id / "out"
                with gzip.open(out / "evidence" / "reports-9" / "order_events.jsonl.gz", "wt") as stream:
                    stream.writelines(json.dumps(event) + "\n" for event in run)
                whole = (out / "events.jsonl").read_text().split("\n")[:-1]  # without the torn line
                (out / "events.jsonl").write_text("".join(line + "\n" for line in [*whole, *map(json.dumps, journal)]))
                self.compared(pack, replay)
                self.assertEqual((len(self.found["unexplained"]), self.found["summary"]["by_hand"], self.found["measures"]["unclear"]),
                                 (told, *[int("by hand" in name)] * 2))

    def test_an_order_to_read_by_hand_counts_when_it_was_decided_not_when_its_trade_began(self):
        """#6944: a stop moved days after its entry belongs to the week it was moved in."""
        rows = [{"role": role, "side": "BUY", "class": kind, "stage": stage, "run": {"order": role, "init_ns": at, "fill": None, "qty": None}, "replay": None}
                for role, kind, stage, at in (("entry", "price", "fill", 2), ("stop", "price", "decision", 50), ("target", "same", None, 60))]
        found = {"groups": [{"at_ns": 2, "by_hand": True, "cause": "unexplained", "stage": "fill", "orders": rows}], "equity": {"run": [], "replay": []}}
        self.assertEqual([compare.measures(found, [], *week)["unclear"] for week in ((0, 40), (40, 80))], [0, 1])

    def test_a_decision_on_the_windows_last_bar_is_compared_though_it_reached_the_run_after_its_close(self):
        """The window ends at the last bar's close; Live decides on that bar when it arrives, after the close, the
        replay at it. Its fill up to the next close counts with it, and a fill the venue made in the window that reached
        the run after it counts too."""
        pack = Pack(self.root)
        last = close_of(pack.minutes - 1)
        reports = self.root / "runs" / pack.run_id / "out" / "evidence" / "reports-9" / "order_events.jsonl.gz"
        decided = [order("L2-E", "ENTRY", "BUY", last + 150 * 10**6), fill("L2-E", last + 400 * 10**6, "100.0", "BUY", "P-2",
                                                                       "0.00004")]
        with gzip.open(reports, "wt") as stream:
            stream.writelines(json.dumps(event) + "\n" for event in [*pack.orders, *decided])
        replay = [*trade("R", "R-1", "0.00004"), order("R2-E", "ENTRY", "BUY", last),
                  fill("R2-E", last, "100.0", "BUY", "R-2", "0.00004")]
        _, result = self.compared(pack, replay_events=replay)
        self.assertEqual((result["summary"]["same"], result["summary"]["groups"]), (2, 2))
        # An earlier order the venue filled in the last minute, its fill received after the window's end.
        shutil.rmtree(self.root / "out")
        late = [order("L3-E", "ENTRY", "BUY", close_of(pack.minutes - 3)),
                fill("L3-E", last - 50 * 10**6, "100.0", "BUY", "P-3", "0.00004") | {"ts_init": last + 100 * 10**6}]
        with gzip.open(reports, "wt") as stream:
            stream.writelines(json.dumps(event) + "\n" for event in [*pack.orders, *late])
        replay = [*trade("R", "R-1", "0.00004"), order("R3-E", "ENTRY", "BUY", close_of(pack.minutes - 3)),
                  fill("R3-E", last, "100.0", "BUY", "R-3", "0.00004")]
        _, result = self.compared(pack, replay_events=replay)
        self.assertEqual((result["summary"]["same"], result["summary"]["groups"]), (2, 2))

    def test_a_cut_keeps_what_the_journal_says_of_the_decisions_on_the_windows_last_bar(self):
        """#7053: the day's last decision is journalled after the cut, and so is what the gate did with it."""
        pack = Pack(self.root)
        cut = START + 12 * MINUTE
        directory = self.root / "runs" / pack.run_id / "out"
        reports = directory / "evidence" / "reports-9" / "order_events.jsonl.gz"
        journal = (directory / "events.jsonl").read_text().removesuffix('{"torn')
        replay = [*trade("R", "R-1", "0.00004"), order("R2-E", "ENTRY", "BUY", cut - 10**6)]

        def found(*rows):
            entry = [order("L2-E", "ENTRY", "BUY", cut + second // 10), {"type": "OrderDenied", "client_order_id": "L2-E", "instrument_id": BTC, "ts_event": cut + second}]
            with gzip.open(reports, "wt") as stream:
                stream.writelines(json.dumps(event) + "\n" for event in [*pack.orders, *entry])
            (directory / "events.jsonl").write_text(journal + "".join(json.dumps(row) + "\n" for row in rows))
            shutil.rmtree(self.root / "out", ignore_errors=True)
            group = self.compared(pack, replay_events=replay, until=cut)[1]["groups"][1]
            return any(row.get("refused_alone") for row in group["orders"])

        second = 10**9
        denied = {"event": "entry_denied", "client_order_id": "L2-E", "ts_init": cut + second // 10, "observed_ns": cut + second}
        self.assertEqual((found(), found(denied)), (True, False))
        entry = order("L2-E", "ENTRY", "BUY", cut + second // 10)
        withdrawn = {"event": "entry_cancel_requested", "client_order_id": "L2-E", "reason": "disconnected", "observed_ns": cut + 5 * second}
        # Of the minute after the cut it takes nothing else: not what was done with an earlier entry, nor later.
        whole = compare.read_pack(self.root / "runs" / pack.run_id)
        rows = [withdrawn | {"client_order_id": "L-E"}, denied | {"observed_ns": cut + MINUTE},
                {"event": "minute_result", "minute_ns": cut, "observed_ns": cut + second, "result": "9"}, withdrawn, denied]
        self.assertEqual(compare.cut({**whole, "events": rows, "orders": [entry]}, cut)["events"], [withdrawn, denied])

    def test_binances_settlement_of_a_delisted_contract_is_named(self):
        delisted = close_of(5)  # the run's order comes minutes after it, the replay's then
        closed = {**order("77", "", "SELL", close_of(8), price="98.0"), "tags": None, "reduce_only": True}
        settled = [*trade("L", "P-1", "0.00004")[:3], closed, fill("77", close_of(8), "98.0", "SELL", "P-1", "0.00008")]
        theirs = trade("R", "R-1", "0.00004")[:3]
        expiry = {**closed, "client_order_id": "EXPIRY", "ts_init": delisted, "ts_event": delisted}
        replays = {"its own order": [*theirs, expiry, fill("EXPIRY", delisted, "98.5", "SELL", "R-1", "0.00008")],
                   "no close": theirs}
        pack = Pack(self.root, reports=False)
        path = self.root / "runs" / pack.run_id / "out" / "events.jsonl"
        kept = [row for line in path.read_text().splitlines()[:-1] if (row := json.loads(line))["event"] != "order"]
        symbol = closed["instrument_id"].split("-")[0]
        (path.parent / "settlement-account-1.json").write_text(json.dumps({
            "symbols": {symbol: {"instrument": {"deliveryDate": delisted // 10**6}}},
            "settlements": {symbol: [{"orderId": 77}]}}))
        for name, replayed in replays.items():
            for journalled, cause in ((True, "settlement"), (False, "unexplained")):
                with self.subTest(replay=name, journalled=journalled):
                    rows = [*kept, *({"event": "order", "native": event} for event in settled)]
                    rows += [{"event": "contract_settled", "symbol": symbol, "observation": "settlement-account-1.json"}] if journalled else []
                    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
                    shutil.rmtree(self.root / "out", ignore_errors=True)
                    [group] = self.compared(pack, replayed)[1]["groups"]
                    self.assertEqual(group["cause"], cause)

    def test_a_contract_delisted_in_the_run_is_compared_to_its_delisting(self):
        """#6983: the market never holds a later minute, so no later day of the run was compared."""
        when = close_of(6) + 10**6
        # the last minute the market holds, whether the run's own later minutes have volume, the bars compared (None: refused)
        for scheduled, holds, quiet, live in ((when, when, True, 7), (when, None, True, 7),
                                              (when, when, False, None),  # postponed, which is not journalled: it trades on
                                              (None, when, True, None)):  # withdrawn
            with self.subTest(scheduled=scheduled, holds=holds, quiet=quiet), tempfile.TemporaryDirectory() as root:
                self.root, self.holds = Path(root), holds
                pack = Pack(self.root)
                out = self.root / "runs" / pack.run_id / "out"
                rows = [{"event": "delisting_scheduled", "symbol": "BTCUSDT", "ts_event": START, "observed_ns": START + 1,
                         "scheduled_ms": ms} for ms in (when // 10**6, scheduled and scheduled // 10**6)]
                lines = (out / "events.jsonl").read_text().split("\n")
                (out / "events.jsonl").write_text("\n".join([*lines[:-1], *map(json.dumps, rows), lines[-1]]))
                market = [json.loads(line) for line in (out / "evidence" / "market.jsonl").read_text().splitlines()]
                (out / "evidence" / "market.jsonl").write_text("".join(json.dumps(
                    {**row, "volume": "0.000"} if quiet and row["kind"] == "bar" and row["ts_event"] > when else row) + "\n"
                    for row in market))
                if live is None:
                    self.assertEqual(refused(self.compared, pack).code, "COMPARE_UNCOVERED")
                    continue
                bars = self.compared(pack)[1]["inputs"]["BTCUSDT"]["bars"]
                self.assertEqual((bars["live"], bars["archive"]), (live, live))

    def test_an_unreadable_settlement_read_fails_the_comparison(self):
        """LIVE_COMPARE_EMPTY would have the daily comparison pass the start over (live.daily)."""
        pack = {"out": self.root, "events": [{"event": "contract_settled", "symbol": "XRPUSDT", "observation": "s.json"}]}
        for text in (None, '{"symbols": {', '{"symbols": {"XRPUSDT": {"instrument": {}}}, "settlements": {"XRPUSDT": []}}'):
            if text is not None:
                (self.root / "s.json").write_text(text)
            with self.subTest(text=text):
                self.assertEqual(refused(compare.delisted, pack, error=LiveRefusal).code, "LIVE_RECORD_UNAVAILABLE")

    def test_a_difference_before_the_settlement_is_not_named_after_it(self):
        group = {"orders": [{"run": {"order": "L-E", "init_ns": 0, "fill": None}, "replay": None},
                            {"run": {"order": "77", "init_ns": 10 * MINUTE, "fill": None}, "replay": None}]}
        self.assertFalse(causes._settled({**group, "first": 0}, {"77": 8 * MINUTE}))
        self.assertTrue(causes._settled({**group, "first": 1}, {"77": 8 * MINUTE}))

    def test_the_entries_the_gate_changed_are_read_from_the_journal(self):
        events = [{"event": "entry_released", "client_order_id": "O-1"},
                  {"event": "entry_cancel_requested", "client_order_id": "O-2", "reason": "disconnected"},
                  {"event": "entry_cancel_requested", "client_order_id": "O-3", "reason": "stop"},
                  {"event": "entry_refused", "client_order_id": "O-4", "ts_init": 5, "held_ns": 1},
                  {"event": "entry_refused", "client_order_id": "O-5", "ts_init": 6, "held_ns": None},
                  {"event": "entry_denied", "client_order_id": "O-6", "reasons": ["bars_missing"]},
                  {"event": "entry_held", "client_order_id": "O-1"}, {"event": "entry_held", "client_order_id": "O-4"},
                  {"event": "entry_held", "client_order_id": "O-7"}]  # its source cancelled it while it was held
        self.assertEqual(compare.gate(events), {"released": ["O-1"], "withdrawn": ["O-2", "O-7"], "denied": ["O-6"],
                                                "sent": ["O-2", "O-3"]})

    def test_an_entry_refused_as_the_run_ended_explains_no_other_decision_of_the_replays(self):
        """#7057: the journal names no contract of it, so it explained what the replay alone decided on any within a minute."""
        pack = Pack(self.root)
        last = close_of(pack.minutes - 1)
        with (self.root / "runs" / pack.run_id / "out" / "events.jsonl").open("r+") as stream:
            text = stream.read().removesuffix('{"torn')
            stream.seek(0)
            stream.truncate()
            stream.write(text + json.dumps({"event": "entry_refused", "client_order_id": "L2-E", "ts_init": last, "held_ns": 10**9,
                                            "observed_ns": last + 11 * 10**8}) + "\n")
        for at, judged in ((last, ("window_end", False)), (last - MINUTE, ("unexplained", True))):  # its own decision, and one before it
            with self.subTest(at=at):
                shutil.rmtree(self.root / "out", ignore_errors=True)
                _, result = self.compared(pack, replay_events=[*trade("R", "R-1", "0.00004"), order("R2-E", "ENTRY", "BUY", at),
                                                               fill("R2-E", at, "100.0", "BUY", "R-2", "0.00004")])
                self.assertEqual((result["groups"][1]["cause"], result["groups"][1]["look_ahead_suspect"]), judged)

    def test_a_longer_kline_that_never_came_is_an_input_the_comparison_names(self):
        kind, stamp = "BTCUSDT-PERP.BINANCE-5-MINUTE-LAST-EXTERNAL", 300 * 10**9 - 10**6
        rows = compare.never_came([
            {"event": "kline_missing", "bar_type": kind, "missing_ns": stamp, "observed_ns": 360 * 10**9},
            {"event": "entries_closed", "reason": "bars_missing", "bar_type": kind, "observed_ns": 1}])
        run = shared.run_record(rows, events=[])
        # A Paper run's two rows of one kline, missing and then come (#6704), are one kline.
        paper = shared.run_record([{"kind": "kline_missing", "bar_type": kind, "missing_ns": stamp, "wall_ns": 359 * 10**9}], events=[])
        self.assertEqual(shared.late_aggregates([*paper["late_aggregates"], *run["late_aggregates"]], 0, 300 * 10**9),
                         {"BTCUSDT": [(300 * 10**9, kind, 60 * 10**9)]})

    def test_a_kline_read_from_rest_is_an_input_the_comparison_names_whatever_its_period(self):
        """#6704: with the side connection down too, nothing else says that it came late."""
        kinds = [f"BTCUSDT-PERP.BINANCE-{period}-MINUTE-LAST-EXTERNAL" for period in (1, 5)]
        run = shared.run_record(compare.never_came([{"event": "klines_fetched", "close_ns": 300 * 10**9, "bar_types": kinds,
                                                     "unread": ["not this one"], "observed_ns": 316 * 10**9}]), events=[])
        self.assertEqual(shared.late_aggregates(run["late_aggregates"], 0, 300 * 10**9),
                         {"BTCUSDT": [(300 * 10**9, kind, 16 * 10**9) for kind in kinds]})

    def test_a_pack_that_agrees_with_its_replay_is_the_same_from_bars_to_equity(self):
        _, result = self.compared(Pack(self.root))
        summary = result["summary"]
        self.assertEqual({key: summary[key] for key in ("groups", "same", "missing_bars", "late_bars", "differing_bars",
                                                        "warmup_differs", "terms_differ", "look_ahead_suspects")},
                         {"groups": 1, "same": 1, "missing_bars": 0, "late_bars": 0, "differing_bars": 0,
                          "warmup_differs": 0, "terms_differ": 0, "look_ahead_suspects": 0})
        self.assertEqual(result["inputs"]["BTCUSDT"]["bars"]["live"], 12)  # the hourly aggregation is no minute
        self.assertTrue(result["inputs"]["BTCUSDT"]["warmup"]["same"])
        [group] = result["groups"]
        self.assertEqual([row["role"] for row in group["orders"]], ["entry", "stop", "target"])
        self.assertEqual(result["equity"]["run"][0], [START, "57.5"])
        self.assertEqual(Decimal(summary["equity_max_difference"]), 0)
        self.assertEqual((result["environment"], result["note"]), ("live", None))

    def test_an_order_refused_on_one_side_alone_is_told_with_the_unexplained_decisions(self):
        """#7054: Live's daily comparison counts and tells this list, and the group of a stop Binance alone refused is the same."""
        pack = Pack(self.root)
        reports = self.root / "runs" / pack.run_id / "out" / "evidence" / "reports-9" / "order_events.jsonl.gz"
        for kind, told in (("OrderRejected", ["same"]), ("OrderCanceled", [])):
            with self.subTest(kind):
                ended = {"type": kind, "client_order_id": "L-S", "instrument_id": BTC, "ts_event": close_of(3) + 10**6}
                with gzip.open(reports, "wt") as stream:
                    stream.writelines(json.dumps(event) + "\n" for event in [*pack.orders, ended])
                shutil.rmtree(self.root / "out", ignore_errors=True)
                _, result = self.compared(pack)
                self.assertEqual([row["class"] for row in self.found["unexplained"]], told)
                self.assertEqual([row["at_ns"] for row in self.found["unexplained"]], [close_of(3) + 10**6] * len(told))
                self.assertEqual(rerun.divergence({**result, "summary": {}}) is not None, bool(told))

    def test_what_is_told_of_a_trade_is_dated_when_it_came_about_not_at_the_entry(self):
        """#7054: dated at the entry, a stop refused or an exit decided otherwise on a later day was never told."""
        pack = Pack(self.root)
        reports = self.root / "runs" / pack.run_id / "out" / "evidence" / "reports-9" / "order_events.jsonl.gz"
        entry, stop, target = [pack.orders[0], pack.orders[1] | {"last_px": "99.9"}], pack.orders[2], pack.orders[3]  # at another price, as in Live

        def refused(at):
            return {"type": "OrderRejected", "client_order_id": "L-S", "instrument_id": BTC, "ts_event": close_of(at)}
        other = trade("R", "R-1", "0.00004")[:2]
        kept = order("R-S", "STOP_LOSS", "SELL", close_of(3), price=None, trigger="95.0", kind="STOP_MARKET")
        for run, replay, dated in (([stop, refused(7)], [*other, kept], [7]),  # refused at its trigger, long after it was sent
                                   ([target | {"ts_init": close_of(7)}], other, [8]),  # an exit of its own, a minute after it (#7102)
                                   # the same after a stop that only moved with the entry's fill, which is nothing to tell (#6944)
                                   ([stop | {"trigger_price": "94.9"}, target | {"ts_init": close_of(7)}], [*other, kept], [8]),
                                   ([target | {"ts_init": close_of(5)}, stop, refused(8)], [*other, kept], [6, 8])):  # both
            with self.subTest(dated=dated):
                shutil.rmtree(self.root / "out", ignore_errors=True)
                with gzip.open(reports, "wt") as stream:
                    stream.writelines(json.dumps(event) + "\n" for event in [*entry, *run])
                self.compared(pack, replay_events=replay)
                self.assertEqual([row["at_ns"] for row in self.found["unexplained"]], [close_of(at) for at in dated])

    def test_an_exit_of_the_replays_alone_on_a_days_last_bar_is_told_the_next_day_and_once(self):
        """#7102: the day reads it as its window's end, and dated by its decision it was too early for the next."""
        pack = Pack(self.root)
        reports = self.root / "runs" / pack.run_id / "out" / "evidence" / "reports-9" / "order_events.jsonl.gz"
        cut = START + 6 * MINUTE
        exit_ = order("R-T", "TAKE_PROFIT", "SELL", cut - 10**6, price="110.0")
        later = pack.orders[3] | {"ts_init": cut + 3 * MINUTE}  # the run's own exit, which pairs with the replay's the next day
        both = pack.orders[3] | {"ts_init": cut + 10**9, "price": "120.0"}  # its exit of the same bar, at another price
        stop = order("R-S", "STOP_LOSS", "SELL", cut + 10 * 10**9, price=None, trigger="95.0", kind="STOP_MARKET")  # no day 1 can see it
        sized = pack.orders[3] | {"ts_init": cut + 10**9, "price": "110.0"}
        for entry, run, more, days in ((pack.orders[:2], [], [], (0, 1)), (pack.orders[:2], [later], [], (0, 1)),
                                       (pack.orders[:2], [both], [], (1, 0)), (pack.orders[:2], [both], [stop], (1, 0)),
                                       # Parted at the entry first, so the day does not read it as its window's end.
                                       ([pack.orders[0] | {"price": "99.0"}, pack.orders[1]], [sized], [], (1, 0)),
                                       # After a fill at another price the day reads it by hand.
                                       ([pack.orders[0], pack.orders[1] | {"last_px": "99.9"}], [], [], (0, 1))):
            with self.subTest(days=days, run=len(run), more=len(more), entry=entry[1]['last_px']):
                with gzip.open(reports, "wt") as stream:
                    stream.writelines(json.dumps(event) + "\n" for event in [*entry, *run])
                told = []
                for since, until in ((0, cut), (cut, START + 12 * MINUTE)):
                    shutil.rmtree(self.root / "out", ignore_errors=True)
                    self.compared(pack, replay_events=[*trade("R", "R-1", "0.00004")[:2], exit_, *(more if until > cut else [])], until=until)
                    told.append(sum(since <= row["at_ns"] < until for row in self.found["unexplained"]))
                self.assertEqual(tuple(told), days)

    def test_a_comparison_puts_comparison_json_in_place_durably(self):
        pack = Pack(self.root)
        durable.assert_durable_replace(self, self.root / "out" / "comparison.json", lambda: self.compared(pack))

    def test_a_demo_runs_comparison_says_it_is_no_evidence_of_consistency(self):
        _, result = self.compared(Pack(self.root, environment="demo"))
        self.assertEqual((result["environment"], result["note"]), ("demo", compare.DEMO_NOTE))
        self.assertEqual(result["summary"]["same"], 1)  # the comparison itself runs as for a live run

    def test_the_terms_are_those_binance_gave_at_the_start(self):
        """#6931: a later start loads what Binance changed since the run was armed; the replay trades on the manifest's."""
        manifest = {"market": {"terms": {"BTCUSDT": {"price_increment": "0.10", "max_quantity": "9"}, "ETHUSDT": {"price_increment": "0.1"}}}}
        row = {"filters": [{"filterType": "PRICE_FILTER", "tickSize": "0.01"}, {"filterType": "LOT_SIZE", "stepSize": "0.001"}]}
        self.assertEqual(compare._terms(manifest, {"symbols": {"BTCUSDT": {"instrument": row}, "ETHUSDT": {}}}), {
            "BTCUSDT": {"price_increment": "0.01", "size_increment": "0.001", "min_notional": None, "max_quantity": "9"},
            "ETHUSDT": {"price_increment": "0.1"}})

    def test_the_accounts_fee_rates_explain_a_fee_difference(self):
        _, result = self.compared(Pack(self.root, maker="0.00018"))
        [group] = result["groups"]
        self.assertEqual((group["stage"], group["cause"], group["look_ahead_suspect"]), ("fee", "contract_terms", False))
        self.assertEqual(group["evidence"]["terms"], ["maker: run 0.00018, replay 0.0002"])

    def test_the_newest_reports_hold_the_runs_orders_and_without_any_the_journal_does(self):
        _, result = self.compared(Pack(self.root))
        self.assertEqual(result["summary"]["run_orders"], 3)
        other = self.root / "other"
        pack = Pack(other, reports=False)
        self.assertEqual(len(compare.read_pack(other / "runs" / pack.run_id)["orders"]), len(pack.orders))

    def test_a_process_that_began_after_the_newest_reports_has_its_orders_from_the_journal(self):
        pack = Pack(self.root)
        restart(pack)
        evidence = self.root / "runs" / pack.run_id / "out" / "evidence"
        shutil.rmtree(evidence / f"reports-{RESTART + 13 * MINUTE}")  # the third process runs on, or was killed
        (evidence / f"reports-{START + 16 * MINUTE}").mkdir()  # the second one stopped
        with gzip.open(evidence / f"reports-{START + 16 * MINUTE}" / "order_events.jsonl.gz", "wt") as stream:
            stream.writelines(json.dumps(event) + "\n" for event in pack.orders)
        whole = compare.read_pack(self.root / "runs" / pack.run_id)
        self.assertEqual(len(whole["orders"]), len(pack.orders) * 2)  # each once
        told_late = next(event for event in pack.orders if event["type"] == "OrderFilled")  # to the third process (#6578)
        with (evidence.parent / "events.jsonl").open("a") as stream:
            stream.write(json.dumps({"event": "order", "observed_ns": RESTART + 20 * MINUTE, "native": told_late}) + "\n")
        self.assertEqual(compare.read_pack(self.root / "runs" / pack.run_id)["orders"], whole["orders"])
        second, _ = compare.segment(whole, 2)
        self.assertEqual({event["client_order_id"] for event in second["orders"]}, {"M-E", "M-S", "M-T"})

    def test_a_segment_of_one_whole_minute_is_compared_and_one_without_any_is_refused(self):
        """#7058: the daily comparison passes an empty segment over, orders of its only minute included."""
        pack = Pack(self.root)
        given, _ = self.compared(pack, until=START + MINUTE)
        self.assertEqual((given["start"], given["end"]), (START, START + MINUTE))
        with self.assertRaises(Refusal) as caught:
            self.compared(pack, until=START + MINUTE - 10**6)
        self.assertEqual(caught.exception.code, "LIVE_COMPARE_EMPTY")

    def test_a_pack_whose_source_changed_or_that_never_warmed_is_refused(self):
        for given, code in (({"source": b"changed"}, "LIVE_IDENTITY_CHANGED"), ({"warmed": False}, "LIVE_COMPARE_EMPTY")):
            with self.subTest(code), tempfile.TemporaryDirectory() as name:
                Pack(Path(name), **given)
                self.assertEqual(refused(compare.compare, Path(name), "trial-1", {}, None, Path(name) / "out",
                                         error=(LiveRefusal, Refusal)).code, code)

    def test_a_restarted_run_compares_each_trading_start_on_its_own(self):
        pack = Pack(self.root)
        restart(pack)
        given, result = self.compared(pack)
        self.assertEqual(result["segment"], {"number": 2, "of": 2})  # the held start never traded
        self.assertEqual((given["start"], given["end"], given["balance"]),
                         (RESTART, close_of(31) + 10**6, "58"))
        self.assertEqual(result["summary"]["run_orders"], 3)  # the M orders only
        self.assertEqual(result["inputs"]["BTCUSDT"]["bars"]["live"], 12)
        self.assertTrue(result["inputs"]["BTCUSDT"]["warmup"]["same"])
        self.assertEqual(result["equity"]["run"][0], [RESTART, "58"])  # the inherited 0.5 is in the wallet already
        whole = compare.read_pack(self.root / "runs" / pack.run_id)
        first, _ = compare.segment(whole, 1)
        self.assertEqual(compare.window(first), (START, close_of(11) + 10**6))
        self.assertEqual(compare.wallet(first)[0], "57.5")
        self.assertEqual({event["client_order_id"] for event in first["orders"]}, {"L-E", "L-S", "L-T"})
        self.assertEqual(refused(compare.segment, whole, 3).code, "LIVE_COMPARE_EMPTY")

    def test_a_contract_delisted_for_good_before_a_start_is_not_replayed(self):
        """It had no instance in that start (engine.live_settlement.traded), and the archive has no minutes of it."""
        for delivery, warmed, replayed in ((START // 10**6, False, ["BTCUSDT"]),
                                           (START // 10**6, True, ["BTCUSDT", "ETHUSDT"]),  # after it was built
                                           (RESTART // 10**6 + 1, False, ["BTCUSDT", "ETHUSDT"])):
            with self.subTest(delivery=delivery, warmed=warmed), tempfile.TemporaryDirectory() as root:
                self.root = Path(root)
                pack = Pack(self.root)
                restart(pack)
                directory = self.root / "runs" / pack.run_id
                for name, change in (
                        ("inputs/manifest.json", lambda value: value["symbols"].append("ETHUSDT")),
                        ("out/connected-account-3.json", lambda value, when=delivery: value["symbols"].update(
                            ETHUSDT={"instrument": {"status": "SETTLING", "deliveryDate": when}}))):
                    value = json.loads((directory / name).read_text())
                    change(value)
                    (directory / name).write_text(json.dumps(value))
                if warmed:
                    with (directory / "out" / "evidence" / "market.jsonl").open("a") as stream:
                        stream.write(json.dumps({**warmup_row((17, 18, 19), RESTART + 10**8),
                                                 "instrument_id": "ETHUSDT-PERP.BINANCE"}) + "\n")
                self.assertEqual(self.compared(pack)[0]["symbols"], replayed)

    def test_the_measures_sum_fills_fees_equity_and_holds_in_their_window(self):
        groups = [
            {"at_ns": 10, "orders": [
                row("entry", "BUY", view("0.002", ("0.002", "100.1", "0.05")), view("0.002", ("0.002", "100", "0.04")),
                    10.0),
                row("stop", "SELL", view("0.002", None), view("0.002", None)),
                row("target", "SELL", view("0.002", ("0.002", "101", "0.05")), view("0.002", ("0.002", "101.05", "0.04")),
                    -5.0)]},
            {"at_ns": 20, "orders": [row("entry", "BUY", view("0.002", None), view("0.002", ("0.002", "100", "0.04")))]},
            {"at_ns": 30, "orders": [row("entry", "SELL", view("0.002", ("0.001", "100", "0.02")),
                                         view("0.002", ("0.002", "100", "0.04")), 0.0)]},
            {"at_ns": 100, "orders": [row("entry", "BUY", view("0.002", None), view("0.002", ("0.002", "100", "1")))]}]
        equity = {"run": [[0, "100"], [10, "101"], [40, "103"], [100, "110"]],
                  "replay": [[0, "100"], [40, "104"], [100, "104"]]}
        events = [{"event": "entry_held", "ts_init": 20}, {"event": "entry_released", "ts_init": 20, "held_ns": 5 * 10**9},
                  {"event": "entry_held", "ts_init": 30}, {"event": "entry_refused", "ts_init": 30, "held_ns": 60 * 10**9},
                  {"event": "entry_refused", "ts_init": 30, "held_ns": None}, {"event": "entry_held", "ts_init": 100}]
        found = compare.measures({"groups": groups, "equity": equity}, events, 0, 50)
        self.assertEqual(found, {"groups": 3, "entries_unfilled": 1, "partial_fills": 1, "fills_paired": 3,
                                 "fills_apart": 0, "unclear": 0, "adverse_slippage_bps": 5.0,
                                 "fees": {"run": "0.12", "replay": "0.16", "difference": "-0.04"},
                                 "equity_change": {"run": "3", "replay": "4", "difference": "-1"},
                                 "holds": {"held": 2, "held_ns": [5 * 10**9, 60 * 10**9], "held_ns_median": 5 * 10**9,
                                           "held_ns_p90": 60 * 10**9, "ended_runs": 1}})
        self.assertEqual(compare.measures({"groups": groups, "equity": equity}, events)["groups"], 4)
        # #5461: orders sent at other times differ by the market's move, which is no slippage. A stop priced off each
        # side's own entry fill has another trigger, and its slippage counts.
        apart = row("stop", "SELL", view("0.002", ("0.002", "95", "0.05")), view("0.002", ("0.002", "103", "0.04")), -776.7)
        for stage, kind, count in (("decision", "time", 3), ("decision", "type", 3), ("decision", "quantity", 4),
                                   ("decision", "price", 4), ("fill", "time", 4), ("fill", "price", 4)):
            with self.subTest(stage=stage, kind=kind):
                added = {"at_ns": 40, "orders": [{**apart, "stage": stage, "class": kind}]}
                read = compare.measures({"groups": [*groups, added], "equity": equity}, events, 0, 50)
                self.assertEqual((read["fills_paired"], read["fills_apart"], read["adverse_slippage_bps"] == 5.0),
                                 (count, 4 - count, count == 3))
        # A held entry denied at a missing bar ended its hold too; it ended no run.
        denied = events + [{"event": "entry_held", "ts_init": 40},
                           {"event": "entry_denied", "ts_init": 40, "held_ns": 9 * 10**9}]
        holds = compare.measures({"groups": groups, "equity": equity}, denied, 0, 50)["holds"]
        self.assertEqual((holds["held"], holds["held_ns"], holds["ended_runs"]),
                         (3, [5 * 10**9, 9 * 10**9, 60 * 10**9], 1))
        self.assertEqual(compare.measures({"groups": None, "equity": {"run": [], "replay": []}}, [])["fees"],
                         {"run": "0", "replay": "0", "difference": "0"})

    def test_every_contracts_minute_bars_and_commission_are_the_runs(self):
        eth = "ETHUSDT-PERP.BINANCE"
        pack = {"manifest": {"symbols": ["BTCUSDT", "ETHUSDT"]}, "events": [{"event": "warmup", "at_ns": START}],
                "market": [bar_row(0), {**bar_row(4), "instrument_id": eth}]}
        self.assertEqual(compare.window(pack), (START, close_of(4) + 10**6))
        self.assertEqual([line["ts_event"] for line in compare.journal(pack, START) if line["kind"] == "bar"],
                         [close_of(0), close_of(4)])
        rates = lambda maker: {"commission": {"makerCommissionRate": maker, "takerCommissionRate": "0.0005"}}
        self.assertEqual(compare._fees({"symbols": {"BTCUSDT": rates("0.0002"), "ETHUSDT": rates("0.00018")}},
                                       ["BTCUSDT", "ETHUSDT"]),
                         {"BTCUSDT": {"maker": "0.0002", "taker": "0.0005"},
                          "ETHUSDT": {"maker": "0.00018", "taker": "0.0005"}})

    def test_the_funding_journal_holds_each_positions_latest_closes_as_the_whole_sorted_journal_does(self):
        eth = "ETHUSDT-PERP.BINANCE"
        position = lambda at, iid, kind, qty: {"event": "position", "observed_ns": at, "native": {
            "type": kind, "instrument_id": iid, "position_id": iid, "side": "LONG", "quantity": qty, "signed_qty": 1.0}}
        # The host's clock stepped back: a bar written after another carries an earlier wall_ns.
        market = [bar_row(0), {**bar_row(5), "wall_ns": close_of(2)}, bar_row(3), {**bar_row(1), "instrument_id": eth},
                  bar_row(7), {**bar_row(9), "instrument_id": eth}]
        events = [position(close_of(3) + 3 * 10**8, BTC, "PositionOpened", "0.002"),
                  position(close_of(1) + 3 * 10**8, eth, "PositionOpened", "0.01"),
                  position(close_of(7) + 3 * 10**8, BTC, "PositionClosed", "0")]
        whole = [{"kind": "started", "input_start_ns": START}] + [line for _, line in sorted(
            [(row["wall_ns"], row) for row in market]
            + [(row["observed_ns"], {**row["native"], "kind": "position"}) for row in events], key=lambda item: item[0])]
        due = {BTC: [close_of(i) for i in range(10)], eth: [close_of(i) for i in range(10)]}
        held = lambda lines: compare.run_journal.Reading.of(lines).positions.held_at(due)
        lines = compare.journal({"market": market, "events": events}, START)
        self.assertEqual(held(lines), held(whole))
        # Of the bars it holds each contract's latest close before each position event, not every bar.
        self.assertEqual([(line["instrument_id"], line["ts_event"]) for line in lines if line["kind"] == "bar"],
                         [(BTC, close_of(0)), (eth, close_of(1)), (BTC, close_of(5)), (BTC, close_of(7)),
                          (eth, close_of(9))])

    def test_the_measures_window_is_read_in_utc(self):
        self.assertEqual([compare.instant(text) for text in ("2026-11-11", "2026-11-11T00:01:00Z",
                                                             "2026-11-11T08:01:00+08:00")],
                         [START, START + MINUTE, START + MINUTE])

    def test_live_compare_attributes_mark_rounding_only_for_precision_delta(self):
        """#3660: price-precision mark rounding deltas are attributed as mark_rounding while an extra 0.01 USDT delta stays unexplained."""
        xrp = "XRPUSDT-PERP.BINANCE"
        xrp_terms = {"price_increment": "0.0001", "size_increment": "0.1", "min_notional": "5"}
        directory = self.root / "runs" / "trial-xrp"
        (directory / "inputs").mkdir(parents=True)
        evidence = directory / "out" / "evidence"
        evidence.mkdir(parents=True)
        manifest = {"run_id": "trial-xrp", "candidate": {"strategy_id": "s", "revision": 1},
                    "source": {"source_sha256": hashlib.sha256(SOURCE).hexdigest(), "entry_class": "S"},
                    "runtime": {"image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "e" * 64},
                    "symbols": ["XRPUSDT"], "config": {"environment": "live", "leverage": "5"},
                    "market": {"market_day": "2026-11-10", "terms": {"XRPUSDT": xrp_terms}}}
        (directory / "inputs" / "manifest.json").write_text(json.dumps(manifest))
        (directory / "inputs" / "strategy.py").write_bytes(SOURCE)
        account = {"observed_ns": START - 10**9, "account": {"assets": [{"asset": "USDT", "walletBalance": "100000"}]},
                   "symbols": {"XRPUSDT": {"commission": {"makerCommissionRate": "0.0002",
                                                          "takerCommissionRate": "0.0005"}}}}
        (directory / "out" / "connected-account-1.json").write_text(json.dumps(account))

        def xrp_orders(prefix: str, position: str) -> list[dict]:
            return [order(f"{prefix}-E", "ENTRY", "SELL", START + MINUTE, qty="21413.2", price="0.9340")
                    | {"instrument_id": xrp},
                    fill(f"{prefix}-E", START + MINUTE, "0.9340", "SELL", position, "0", qty="21413.2")
                    | {"instrument_id": xrp}]

        # Minute 0: flat before entry (segment() treats the first minute_result as the inherited baseline).
        # Minute 1: archive MARK close 0.93241752 -> rounded 0.9324 -> exact Nautilus rounding delta = 0.37515926 USDT.
        # Minute 2: archive MARK close 0.93314173 -> rounded 0.9331 -> exact delta = 0.89357284; add +0.01 USDT -> unexplained.
        # Minute 3: result is None -> omitted from equity.
        # observed_ns is the host clock, 50 ms behind or 2 s ahead of the venue here: taken is the minute's end.
        events = [{"event": "started", "observation": "connected-account-1.json", "observed_ns": START - 10**9},
                  {"event": "warmup", "at_ns": START},
                  *({"event": "order", "native": event} for event in xrp_orders("L", "P-1")),
                  {"event": "minute_result", "minute_ns": START, "observed_ns": START + MINUTE + 10**8, "result": "0"},
                  {"event": "minute_result", "minute_ns": START + MINUTE, "observed_ns": START + 2 * MINUTE - 5 * 10**7,
                   "result": "0.37515926"},
                  {"event": "minute_result", "minute_ns": START + 2 * MINUTE, "observed_ns": START + 3 * MINUTE + 2 * 10**9,
                   "result": "0.90357284"},
                  {"event": "minute_result", "minute_ns": START + 3 * MINUTE, "observed_ns": START + 4 * MINUTE + 10**8,
                   "result": None}]
        (directory / "out" / "events.jsonl").write_text("".join(json.dumps(row) + "\n" for row in events))
        market = [{"kind": "warmup", "wall_ns": START + 10**8, "instrument_id": xrp, "period": "1-MINUTE",
                   **rerun.digest((close_of(i), "0.9340", "0.9350", "0.9320", "0.9340", "10.0") for i in (-3, -2, -1))},
                  *({"kind": "bar", "wall_ns": close_of(i) + 10**8, "instrument_id": xrp, "ts_event": close_of(i),
                     "ts_init": close_of(i), "open": "0.9340", "high": "0.9350", "low": "0.9320", "close": "0.9320",
                     "volume": "10.0"} for i in range(4))]
        (evidence / "market.jsonl").write_text("".join(json.dumps(row) + "\n" for row in market))

        pack = compare.read_pack(directory)
        built = compare.parts(pack, "100000", account, [])
        self.assertEqual([minute for minute, _ in built["equity"]], [START, START + MINUTE, START + 2 * MINUTE])
        self.assertNotIn("taken", built, "the minute's end")
        self.assertTrue(built["venue_fills"], "its exchanged stops are read as one")
        # A host clock behind the venue moves no fill out of its minute: an entry both sides filled 20 ms before
        # minute 1's end leaves minute 1's unrelated 0.5 USDT difference unexplained, not fill_timing.
        fills = {side: {"order": f"{side}-E", "fill": {"ts_ns": START + 2 * MINUTE - 2 * 10**7, "qty": "21413.2",
                                                      "px": "0.9340", "commission": "0"}} for side in ("run", "replay")}
        compared = [{"instrument": xrp, "side": "SELL", "class": "same",
                     "orders": [{"role": "ENTRY", "side": "SELL", **fills}]}]
        self.assertEqual([item["cause"] for item in equity.equity_differences(
            [(START + MINUTE, Decimal("100000.5"))], {START + MINUTE: Decimal("100000")}, compared,
            {}, (), {"XRPUSDT": {START + MINUTE: Decimal("0.93241752")}}.get, {"XRPUSDT": [(0, 4)]})],
            ["unexplained"])

        mark_closes = {0: "0.9340", 1: "0.93241752", 2: "0.93314173", 3: "0.93302071"}

        def replayed(market, market_day, source, entry_class, image_ref, symbols, start, end, leverage, balance,
                     output, name, timeout, received, memory=None, terms_day=None, held=None, settlements=None, notices=None,
                     flags=None):
            reports = Path(output) / "reports"
            reports.mkdir(parents=True)
            with (reports / "account.csv").open("w", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["ts_event", "total"])
                writer.writerow(["2026-11-11 00:00:00+00:00", balance])
            return {"status": "passed", "problems": [], "path": str(output)}, xrp_orders("R", "R-1"), reports

        def stored(market, day, symbol, price_type, interval, start, end, limit, funding=True):
            first = (int(datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp()) * 10**9 - START) // MINUTE
            last = (int(datetime.fromisoformat(end.replace("Z", "+00:00")).timestamp()) * 10**9 - START) // MINUTE
            rows = [[(close_of(i) + 10**6 - MINUTE) // 10**6, close_of(i) // 10**6,
                     "0.9340", "0.9350", "0.9320", mark_closes.get(i, "0.9320") if price_type == "MARK" else "0.9320",
                     "10.0"] for i in range(first, last)]
            return {"market_day": "2026-11-11", "bars": {"rows": rows}}

        def whole(output: str) -> dict:
            with mock.patch.object(rerun, "replay", side_effect=replayed), \
                    mock.patch("market.read.stored_bars", side_effect=stored), \
                    mock.patch("market.files.open_market"), \
                    mock.patch("market.instrument.terms", return_value=xrp_terms), \
                    mock.patch.object(compare.run_journal, "published_settlements", return_value={}):
                return json.loads(Path(compare.compare(self.root, "trial-xrp", {}, None, self.root / output)["path"]).read_text())
        result = whole("out-xrp")
        self.assertEqual([(item["minute_ns"], item["cause"]) for item in result["equity"]["differences"]],
                         [(START + 2 * MINUTE, "unexplained"), (START + MINUTE, "mark_rounding")])
        self.assertEqual(result["summary"]["equity_unexplained_minutes"], 1)
        # Bars that show two precisions name none: no rounding is taken for the marks'.
        (evidence / "market.jsonl").write_text("".join(json.dumps(row) + "\n" for row in [
            *market[:-1], market[-1] | {"close": "0.93200"}]))
        self.assertEqual([item["cause"] for item in whole("out-two")["equity"]["differences"]], ["unexplained"] * 2)
