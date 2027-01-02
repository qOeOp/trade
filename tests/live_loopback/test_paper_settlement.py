"""The Paper runner on the loopback venue when Binance delists a contract it holds a position in (#6390): while the run
runs, and while it is paused and resumed after. The venue gives what Binance's public feed gives: a SETTLING contract at
its deliveryDate, then trades at one price, off the contract's tick, that agrees with its index."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import gzip
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from crosscheck import run_journal
from tests.live_loopback.clock import CLOCK, PRELOAD, limit, window
from tests.live_loopback.harness import ROOT, TERMS, needs_redis
from tests.live_loopback.probe_source import SOURCE
from tests.live_loopback.venue import Venue, now_ms

HELD, OTHER = "BTCUSDT", "ETHUSDT"
IID, OTHER_IID = f"{HELD}-PERP.BINANCE", f"{OTHER}-PERP.BINANCE"
PRICE = "75321.13"  # off the venue's tick, 0.10, at the contract's precision
RECOVERABLE = SOURCE.replace("class Probe(Strategy):\n", '''class Probe(Strategy):
    PAPER_RECOVERY = 1

    def on_save(self):
        return {}

    def on_load(self, state):
        pass

''', 1).replace("        self.subscribe_bars(self.bar_type)\n", '''        self.subscribe_bars(self.bar_type)
        self.subscribe_instrument_status(self.iid)

    def on_instrument_status(self, status):
        print(f"probe status {status.instrument_id} {status.action.name}", flush=True)
''', 1)

# The same with a state: every minute's bar the source was handed, over its resumes.
REMEMBERING = RECOVERABLE.replace("        return {}\n\n    def on_load(self, state):\n        pass\n", '''        return {"seen": " ".join(map(str, self.seen)).encode()}

    def on_load(self, state):
        self.seen = [int(value) for value in state["seen"].decode().split()]
''', 1).replace("        self.limited = False\n", "        self.limited = False\n        self.seen = []\n", 1).replace(
    "    def on_bar(self, bar):\n", '''    def on_bar(self, bar):
        self.seen.append(bar.ts_event)
        print("probe seen", self.iid, *self.seen, flush=True)
''', 1)

# The same with one: the entry it waits for the end of, and while it does it enters no more.
WAITING = RECOVERABLE.replace("        return {}\n\n    def on_load(self, state):\n        pass\n", '''        return {"pending": str(self.pending or "").encode()}

    def on_load(self, state):
        self.pending = state["pending"].decode() or None
        print("probe loaded", self.iid, self.pending, flush=True)
''', 1).replace("        self.limited = False\n", "        self.limited = False\n        self.pending = None\n", 1).replace(
    "            self.submit_order(order)\n            if code == 6:", '''            print("probe refuses" if self.pending else "probe enters", self.iid, flush=True)
            if self.pending:
                return
            self.pending = str(order.client_order_id)
            self.submit_order(order)
            if code == 6:''', 1).replace("    def on_order_event(self, event):\n", '''    def on_order_event(self, event):
        if type(event).__name__ in ("OrderFilled", "OrderCanceled") and str(event.client_order_id) == self.pending:
            self.pending = None
''', 1)


class Exchange(Venue):
    """The venue with the public reads a settlement's price comes from; `priced` once it answered the last of them."""
    priced = False
    before_kline = staticmethod(lambda: None)  # runs before each minute's kline goes out

    def _kline(self, symbol, start_ms, bar, *longer) -> None:
        self.before_kline()
        super()._kline(symbol, start_ms, bar, *longer)

    def answer(self, method: str, path: str, params: dict):
        if path == "/fapi/v1/indexPriceKlines":
            first = int(params["startTime"])
            return 200, [[first + n * 60_000, "75300", "75400", "75250", "75320", "0", first + n * 60_000 + 59_999]
                         for n in range(int(params["limit"]))]
        if path == "/fapi/v1/aggTrades":
            at, self.priced = self.delivery[params["symbol"]], True
            return 200, [{"a": n, "p": "75999.90" if n < 3 else PRICE, "q": "1", "T": at + n, "m": True} for n in range(60)]
        return super().answer(method, path, params)


class PaperRun:
    def __init__(self, source: str = RECOVERABLE):
        self.temp = tempfile.TemporaryDirectory(prefix="paper-loopback-")
        self.root = Path(self.temp.name)
        self.output, inputs = self.root / "out", self.root / "inputs"
        self.output.mkdir()
        inputs.mkdir()
        symbols = {symbol: dict(TERMS) for symbol in (HELD, OTHER)}
        self.venue = Exchange(api_key="-", api_secret="-", symbols=symbols)
        # The product holds a resume that crosses a funding settlement; at 00:00, 08:00 and 16:00 UTC these would (#6646).
        self.venue.funding_from = now_ms() + 3_600_000
        self.source = source.encode()
        (inputs / "strategy.py").write_bytes(self.source)
        (inputs / "recovery.json").write_text(json.dumps({"identity": "a" * 64}))
        day = datetime.now(UTC).date().isoformat()
        (inputs / "universe.json").write_text(json.dumps({
            "market_day": day, "membership": {symbol: [[0, 9_999_999_999_999_999_999]] for symbol in symbols}}))
        (inputs / "terms.json").write_text(json.dumps({symbol: {
            "price_increment": TERMS["tick"], "size_increment": TERMS["step"], "min_notional": TERMS["min_notional"]}
            for symbol in symbols}))
        self.command = [
            sys.executable, "-m", "tests.live_loopback.paper_runner", "--http", self.venue.http_origin, "--ws", self.venue.ws_origin,
            "--clock", os.environ.get(CLOCK, ""), "--", "--strategy-file", str(inputs / "strategy.py"), "--strategy-class", "Probe", "--strategy-sha256",
            hashlib.sha256(self.source).hexdigest(), "--symbols", *symbols, "--universe", str(inputs / "universe.json"),
            "--output", str(self.output), "--maker-fee", "0.0002", "--taker-fee", "0.0005", "--leverage", "5",
            "--terms", str(inputs / "terms.json")]
        self.row = {"paper_id": 1, "symbols": list(symbols), "market_day": day, "source_sha256": hashlib.sha256(self.source).hexdigest(),
                    "config": {"leverage": "5", "fees": {"maker": "0.0002", "taker": "0.0005"}}}
        self.process: subprocess.Popen | None = None
        self.log = (self.root / "runner.out").open("w")

    def __enter__(self) -> PaperRun:
        self.venue.start()
        return self

    def __exit__(self, *exc) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.kill()
            self.process.wait()
        self.log.close()
        self.venue.close()
        self.temp.cleanup()

    def start(self, fail: str | None = None) -> None:
        """`fail`: as in harness.Loopback.start."""
        at = self.command.index("--")
        command = self.command if fail is None else [*self.command[:at], "--fail", fail, str(self.root / "fail"), *self.command[at:]]
        clean = {key: value for key, value in os.environ.items() if key in ("PATH", "HOME", "TMPDIR", "LANG", CLOCK, PRELOAD)}
        self.process = subprocess.Popen(command, cwd=ROOT, stdout=self.log, stderr=subprocess.STDOUT,
                                        env=clean)  # the runner refuses a caller's exchange credentials

    def lines(self, kind: str | None = None, **fields) -> list[dict]:
        path = self.output / "events.jsonl"
        found = run_journal.journal_lines(path.read_bytes())[0] if path.is_file() else []
        return [line for line in found if (kind is None or line["kind"] == kind)
                and all(line.get(key) == value for key, value in fields.items())]

    def said(self) -> str:
        return (self.root / "runner.out").read_text(errors="replace")

    def wait(self, condition, what: str, timeout: float | None = None):
        """`timeout` as in harness.Loopback.wait."""
        deadline = time.monotonic() + limit(timeout, 200)
        while time.monotonic() < deadline:
            if found := condition():
                return found
            if self.process.poll() is not None:
                break
            time.sleep(0.2)
        raise AssertionError(f"no {what} (exit {self.process.poll()})\n{self.said()[-4000:]}\n"
                             f"{json.dumps([line for line in self.lines() if line['kind'] not in ('bar', 'kline_events')][-12:], indent=1)}")

    def hold(self) -> None:
        """A position with its stop in both contracts, and a resting entry in the one to be delisted."""
        at = self.wait(lambda: self.lines("waiting"), "input start")[0]["until_ns"]
        self.wait(lambda: time.time_ns() > at + 1_000_000_000, "warm-up")
        for symbol in (HELD, OTHER):
            self.venue.bar(symbol, TERMS["price"], volume=2)
        self.wait(lambda: len(self.lines("order", type="OrderAccepted")) >= 4, "both stops")
        self.venue.bar(HELD, TERMS["price"], volume=7)
        self.wait(lambda: len(self.lines("order", type="OrderAccepted")) >= 5, "the resting entry")

    def delist(self) -> int:
        at = now_ms()
        self.venue.set_symbol(HELD, status="SETTLING", delivery=at)
        return at

    def pause(self) -> None:
        self.process.send_signal(signal.SIGTERM)
        self.end()

    def end(self) -> None:
        if self.process.wait(limit(None, 120)) != 0:
            raise AssertionError(self.said()[-4000:])

    def resume(self) -> None:
        before = len(self.lines("resumed"))
        self.start()
        self.wait(lambda: len(self.lines("resumed")) > before, "resumed")
        bars = len(self.lines("bar", instrument_id=OTHER_IID))
        self.wait(lambda: len(self.lines("bar", instrument_id=OTHER_IID)) > bars, "a bar after the resume")


@needs_redis
class RecorderFaultTests(unittest.TestCase):
    """#6934: Nautilus logs an exception of the recorder's own and goes on, and the run traded on unrecorded."""

    def ended_by(self, method: str) -> PaperRun:
        with PaperRun() as run:
            run.start(f"engine.paper_recorder:Recorder.{method}")
            run.hold()
            (run.root / "fail").touch()
            run.end()
            summary = json.loads((run.output / "summary.json").read_bytes())
            self.assertEqual(summary["stop_reason"], "PAPER_RECORDER_FAILED")
            [receipt] = [json.loads(line) for line in (run.output / "runtime_failures.jsonl").read_text().splitlines()]
            self.assertEqual(receipt["message"], f"injected in {method}")
            self.assertEqual(len(summary["positions_at_stop"]), 2)  # as any stop of Paper: left open
            self.assertEqual([line["reason"] for line in run.lines("stop_requested")], ["PAPER_RECORDER_FAILED"])
            self.assertEqual(len(run.lines("order", type="OrderCanceled")), 3)  # both stops and the resting entry
            return run

    def test_a_data_callback_that_fails_stops_the_run_with_a_receipt(self):
        self.ended_by("_snapshot")  # at a minute's first MARK

    def test_a_timer_that_keeps_failing_still_ends_the_run(self):
        self.ended_by("_protection")  # each second, the stop sequence's seconds too

    def test_an_exception_in_the_strategy_ends_the_run(self):
        """The owner, 2027-01-02: what a Paper run does after one says nothing about Live, which ends."""
        with PaperRun(RECOVERABLE.replace("        if code in (2, 4,", '''        if code == 10:
            raise RuntimeError("the probe fails")
        if code in (2, 4,''', 1)) as run:
            run.start()
            run.hold()
            run.venue.bar(HELD, TERMS["price"], volume=10)
            run.end()
            summary = json.loads((run.output / "summary.json").read_bytes())
            self.assertEqual((summary["stop_reason"], summary["runtime_failures"]), ("PAPER_STRATEGY_FAILED", 1))
            self.assertEqual(len(summary["positions_at_stop"]), 2)
            self.assertEqual(len(run.lines("order", type="OrderCanceled")), 3)


@needs_redis
class PaperPauseTests(unittest.TestCase):
    def test_a_bar_that_closes_as_a_pause_stops_the_node_fills_nothing_the_journal_lacks(self):
        """#6582: a node that matches on after its recorder stopped fills a stop no journal line and no source hears of."""
        with PaperRun() as run:
            run.start()
            run.hold()
            run.wait(lambda: now_ms() % 60_000 < 40_000, "time left in the minute")
            run.venue.bar(HELD, Decimal(TERMS["price"]) * Decimal("0.97"), volume=1)  # through the stop, 1% below
            close = (now_ms() // 60_000 + 1) * 60_000
            run.wait(lambda: now_ms() > close - 5_000, "the minute's last seconds")
            run.pause()
            self.assertLess(run.lines("stopping")[0]["wall_ns"], close * 10**6, "the pause stops the node before the bar")
            events = gzip.decompress((run.output / "reports/order_events.jsonl.gz").read_bytes()).splitlines()
            self.assertEqual(sum(json.loads(event)["type"] == "OrderFilled" for event in events),
                             len(run.lines("order", type="OrderFilled")))

    def test_an_entry_waiting_as_a_pause_comes_ends_for_its_source(self):
        """#6839: dropped untold, it stayed pending in the source's saved state and the source never entered again."""
        with PaperRun(WAITING) as run:
            run.start()
            run.hold()
            run.venue.hang("GET", "/fapi/v1/exchangeInfo", 4.0, times=50)
            entered = run.said().count(f"probe enters {OTHER_IID}")
            run.venue.bar(OTHER, TERMS["price"], volume=2)
            run.wait(lambda: run.said().count(f"probe enters {OTHER_IID}") > entered, "the entry")
            run.pause()
            run.venue.clear_faults()
            [unsent] = run.lines("entry_not_sent", instrument_id=OTHER_IID)
            self.assertEqual((unsent["reason"], [event["type"] for event in run.lines("order", client_order_id=unsent["client_order_id"])]),
                             ("the run is stopping", ["OrderInitialized", "OrderCanceled"]))
            run.resume()
            run.wait(lambda: f"probe loaded {OTHER_IID} None" in run.said(), "the source's state")
            run.venue.bar(OTHER, TERMS["price"], volume=2)
            run.wait(lambda: run.said().count(f"probe enters {OTHER_IID}") > entered + 1, "the next entry")

    def paused_at(self, offset_ms: int, late: bool = False) -> None:
        """A pause asked `offset_ms` from a minute's close leaves a checkpoint, and over the resume the source has every
        journalled bar once. `late`: the close's bars go out as the journal says the node stops, or 3 seconds after."""
        with PaperRun(REMEMBERING) as run:
            run.start()
            run.hold()
            run.wait(lambda: 10_000 < now_ms() % 60_000 < 40_000, "time left in the minute")
            close = (now_ms() // 60_000 + 1) * 60_000

            def held():
                while late and now_ms() < close + 3_000 and not run.lines("stopping"):
                    time.sleep(0.005)
            run.venue.before_kline = held
            time.sleep((close + offset_ms - now_ms()) / 1000)
            run.pause()
            asked, stopped = run.lines("stop_requested")[0]["wall_ns"], run.lines("stopping")[0]["wall_ns"]
            self.assertEqual(run.lines("refusal"), [], (asked - close * 10**6, stopped - close * 10**6))
            self.assertLess(stopped - asked, 10 * 10**9)
            if late:  # they came within the pause, not in the interruption
                self.assertEqual([line["ts_event"] for line in run.lines("bar")][-2:], [close * 10**6 - 10**6] * 2)
            run.resume()
            live = run.lines("waiting")[0]["until_ns"]  # a bar closing by then is the warm-up's

            def bars(iid: str) -> list[int]:
                return [line["ts_event"] for line in run.lines("bar", instrument_id=iid) if line["ts_event"] > live]

            def seen(iid: str) -> list[int]:
                said = [line for line in run.said().splitlines() if line.startswith(f"probe seen {iid} ")]
                return [int(value) for value in said[-1].split()[3:]]
            for iid in (IID, OTHER_IID):
                run.wait(lambda iid=iid: seen(iid) == bars(iid), "the source's bars, each once", 60)
                self.assertGreater(seen(iid)[-1], close * 10**6)

    def test_a_pause_at_a_minutes_close_waits_for_its_bars_and_can_resume(self):
        """#6637: a bar that came between the stop and the node's next look at it stayed held, and refused the checkpoint."""
        self.paused_at(-800, late=True)


@needs_redis
class PaperNoticeTests(unittest.TestCase):
    """Binance schedules a delisting a week ahead: no entry goes out on that contract from the read on. The source follows no
    status, so nothing but the pool's end stops it."""

    def not_sent(self, run: PaperRun, count: int) -> None:
        run.venue.bar(HELD, TERMS["price"], volume=2)
        run.wait(lambda: len(run.lines("entry_not_sent", code="PAPER_NOT_A_MEMBER", instrument_id=IID)) == count, f"unsent entry {count}")

    def noticed(self, run: PaperRun) -> None:
        run.start()
        run.hold()
        run.venue.set_symbol(HELD, delivery=now_ms() + 7 * 86_400_000)
        run.wait(lambda: run.lines("delisting_scheduled", symbol=HELD), "the scheduled delisting", 60)
        self.not_sent(run, 1)

    def test_no_entry_goes_out_and_exits_and_other_contracts_go_on(self):
        with PaperRun(SOURCE) as run:
            self.noticed(run)
            run.venue.bar(OTHER, TERMS["price"], volume=2)
            run.wait(lambda: len(run.lines("position", type="PositionOpened", instrument_id=OTHER_IID)) == 2, "another entry")
            run.venue.bar(HELD, TERMS["price"], volume=3)
            run.wait(lambda: run.lines("position", type="PositionClosed", instrument_id=IID), "the exit")
            self.assertEqual(len(run.lines("position", type="PositionOpened", instrument_id=IID)), 1)
            self.assertEqual((run.lines("refusal"), run.lines("instrument_status")), ([], []))
            [unsent] = run.lines("entry_not_sent")  # it ended for its source, and the audit takes that outside the pool (#6814)
            self.assertEqual([line["type"] for line in run.lines("order", client_order_id=unsent["client_order_id"])],
                             ["OrderInitialized", "OrderCanceled"])
            (run.output / "STOP").touch()
            run.end()
            audited = run_journal.audit(run.row, run.output, run_journal.JournalFile(run.output / "events.jsonl"),
                                        json.loads((run.output / "summary.json").read_bytes()))
            self.assertEqual((audited["findings"], audited["passed"]), ([], True), audited)

    def test_a_resumed_run_sends_none_either(self):
        with PaperRun(RECOVERABLE) as run:
            self.noticed(run)
            run.pause()
            run.resume()
            self.not_sent(run, 2)
            self.assertEqual(len(run.lines("position", type="PositionOpened", instrument_id=IID)), 1)


@needs_redis
class PaperBanTests(unittest.TestCase):
    def test_an_entry_during_a_ban_is_not_sent_and_the_run_goes_on(self):
        """#6748: a 429 with ten seconds left ended the run (TERMS_CHANGED), whatever the terms were."""
        with PaperRun(RECOVERABLE) as run:
            run.start()
            run.hold()
            run.venue.fail("GET", "/fapi/v1/exchangeInfo", 429, times=10_000, headers={"Retry-After": "10"})
            run.venue.bar(OTHER, TERMS["price"], volume=2)
            [unread] = run.wait(lambda: run.lines("entry_not_sent", code="PAPER_TERMS_UNREAD"), "the unsent entry")
            run.wait(lambda: run.lines("order", type="OrderCanceled", client_order_id=unread["client_order_id"]), "its native end")
            self.assertIn(f"probe order OrderCanceled {unread['client_order_id']}", run.said())
            run.venue.clear_faults()
            run.pause()
            run.resume()  # the entry's end is in the state a resume loads
            run.venue.bar(OTHER, TERMS["price"], volume=2)
            run.wait(lambda: len(run.lines("position", type="PositionOpened", instrument_id=OTHER_IID)) == 2, "the next entry")
            self.assertEqual((run.lines("refusal"), run.lines("order", type="OrderDenied")), ([], []))
            (run.output / "STOP").touch()
            run.end()


@needs_redis
class PaperSettlementTests(unittest.TestCase):
    def check_settled(self, run: PaperRun, at: int) -> None:
        """The position closed at exactly the trades' price, the stop and the entry canceled, the other contract's
        position held, and the journal naming the settlement."""
        line = run.wait(lambda: run.lines("settlement"), "settlement")[0]
        self.assertIsNotNone(line["price"], (line, run.lines("order", type="OrderRejected"), run.lines("order", type="OrderDenied")))
        self.assertEqual({key: line[key] for key in ("instrument_id", "price", "inferred", "termination_ns", "trades")},
                         {"instrument_id": IID, "price": PRICE, "inferred": True, "termination_ns": at * 10**6, "trades": 57})
        fill = [event for event in run.lines("order", type="OrderFilled", instrument_id=IID)
                if event["client_order_id"].startswith("EXPIRATION-")]
        self.assertEqual([(event["last_px"], event["last_qty"], event["commission"].split()[0]) for event in fill],
                         [(PRICE, "0.002", f"{Decimal(PRICE) * Decimal('0.002') * Decimal('0.0005'):.8f}")])
        self.assertEqual(len(run.lines("order", type="OrderCanceled", instrument_id=IID)), 2)
        self.assertEqual(len(run.lines("position", type="PositionClosed", instrument_id=IID)), 1)
        self.assertEqual(run.lines("position", type="PositionClosed", instrument_id=OTHER_IID), [])

    def check_goes_on(self, run: PaperRun, *, resume: bool) -> None:
        """The run, or its next one (`resume`), settles nothing again and still trades; the audit of the sealed reports
        passes. Each of the two processes since the delisting gives the source one CLOSE, as one PRE_CLOSE."""
        def closes() -> int:
            return run.said().splitlines().count(f"probe status {IID} CLOSE")
        if resume:
            run.pause()
            run.start()  # not resume(): the entry below comes on the first bar after it, a minute sooner
            run.wait(lambda: closes() == 2, "the resumed source's status")
        time.sleep(window(15))
        self.assertEqual(len(run.lines("settlement")), 1)
        self.assertEqual(run.lines("refusal"), [])
        run.venue.bar(OTHER, TERMS["price"], volume=2)
        run.wait(lambda: len(run.lines("position", type="PositionOpened", instrument_id=OTHER_IID)) == 2, "another entry")
        (run.output / "STOP").touch()
        run.end()
        self.assertEqual(closes(), 2)
        summary = json.loads((run.output / "summary.json").read_bytes())
        self.assertEqual([item["position_id"].count("-") > 0 for item in summary["positions_at_stop"]], [True, True])
        lines = run_journal.JournalFile(run.output / "events.jsonl")
        audited = run_journal.audit(run.row, run.output, lines, summary)
        self.assertEqual((audited["findings"], audited["passed"]), ([], True), audited)
        sealed = run_journal.readings(run.row, lines, 0, summary, 0, b"", audited=audited)
        self.assertEqual((sealed["status"], sealed["reasons"]), ("complete", []))
        self.assertTrue([text for text in sealed["limitations"] if HELD in text and PRICE in text], sealed["limitations"])

    def test_a_contract_delisted_while_the_run_runs(self):
        """And paused as it closes the position, which it closes once."""
        with PaperRun() as run:
            run.start()
            run.hold()
            at = run.delist()
            run.wait(lambda: run.venue.priced, "a read of the price")
            time.sleep(1.5)  # the closing begins within a second of the answer and takes two more
            run.pause()
            self.assertEqual(len(run.lines("settlement")), 1, "the pause waited for the closing")
            run.resume()
            self.check_settled(run, at)
            self.check_goes_on(run, resume=False)

    def test_a_contract_delisted_while_the_run_is_down(self):
        with PaperRun() as run:
            run.start()
            run.hold()
            run.pause()
            at = run.delist()
            run.resume()
            self.check_settled(run, at)
            self.check_goes_on(run, resume=True)


if __name__ == "__main__":
    unittest.main()
