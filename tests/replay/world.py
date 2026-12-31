"""A replay world for the replay and run-storage tests: the registration world (throwaway Dolt service,
research line, candidates, fake market) plus a stand-in runtime whose "containers" are local Python
processes acting as runner, auditor and fingerprint stage (failing when `fingerprint` is None) on the host
side of the mounts, and a clean throwaway Git checkout as the product checkout. No Docker, never the
active ledger.

The stand-in runner writes a small native report set for its --symbols: one closed long cycle on the
first symbol (buy 1 at 100, sell at 110, 0.1 commission each side), daily returns compounding to the
final equity (`scenario["returns"]` sets the trade-window days, cycling), an empty exposure table
(flat at every bar close; `scenario["held_notional"]` holds the cycle open over that many daily bar
closes at those gross notionals) and order events. `scenario` bends it.
"""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

from engine import config as engine_config
from registration import seams as registration_seams
from replay import entry, room, seams
from replay.unrecorded import Unrecorded
from tests.registration.world import FakeMarket, World, config, inspect_stand_in, months_rows
from tests.ledger.dolt import IDENTITY, MARKET_DAY


BUILD_REVISION = "c" * 40
DEFAULT_FINGERPRINT = {"fills": {"rows": 2, "sha256": "0" * 64}}

RUNNER = r'''
import gzip, json, sys
from datetime import datetime, timezone
from pathlib import Path
spec = json.loads(sys.argv[1])
mounts, argv, scenario = spec["mounts"], spec["argv"], spec["scenario"]

def option(name, many=False):
    if name not in argv:
        return None
    index = argv.index(name) + 1
    if not many:
        return argv[index]
    found = []
    while index < len(argv) and not argv[index].startswith("--"):
        found.append(argv[index]); index += 1
    return found

def ns(text):
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()) * 10**9

def iso(value):
    return datetime.fromtimestamp(value // 10**9, timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f+00:00")

if spec["module"] == "fingerprint":
    if spec["fingerprint"] is None:
        sys.exit(3)  # a fingerprint stage that fails
    Path(mounts["/reports"], "fingerprint.json").write_text(json.dumps(spec["fingerprint"]))
    sys.exit(0)

if spec["module"] == "audit":
    out = Path(mounts["/reports"])
    (out / "audit.json").write_text(json.dumps({"passed": scenario.get("audit_passed", True),
        "findings": scenario.get("findings", []), "native_economics": {
            "reported_realized_pnl_usdt": "9.80000000", "fill_commissions_usdt": "0.20000000",
            "reported_funding_usdt": "0", "final_balance_usdt": "100009.80000000"}}))
    sys.exit(scenario.get("audit_exit", 0))

out = Path(mounts["/reports"])
start, end = option("--start"), option("--end")
trade_start = option("--trade-start") or start
symbols = option("--symbols", many=True)
# Every replay passes the execution binding; the stand-in reads it with the runner's own field set
# (engine.config.execution_metadata), so a replay path that omits or misnames it fails here as in the image.
from engine.config import EXECUTION_BINDING_FIELDS, key_difference
named = option("--execution-binding")
execution = Path(mounts["/strategy"]) / Path(named).name if named else None
binding = json.loads(execution.read_text()) if execution and execution.is_file() else None
if binding is None or set(binding) != EXECUTION_BINDING_FIELDS:
    sys.stderr.write("EXECUTION_BINDING_MISMATCH: " + (key_difference(binding, EXECUTION_BINDING_FIELDS)
                                                       if binding is not None else "no execution binding") + "\n")
    sys.exit(1)
if scenario.get("skip_reports"):
    sys.exit(scenario.get("native_exit", 1))
first, t0 = symbols[0], ns(trade_start)
iid = first + "-PERP.BINANCE"
held = scenario.get("held_notional", [])  # gross notional at each daily bar close the position stays open over
buy, sell = t0 + 3600 * 10**9, t0 + len(held) * 86400 * 10**9 + 7200 * 10**9
tag = repr(["plan:%s-1" % iid])
orders = [
    {"client_order_id": "O-1", "instrument_id": iid, "side": "BUY", "type": "LIMIT", "status": "FILLED", "filled_qty": "1",
     "ts_init": str(buy - 60 * 10**9), "ts_last": str(buy), "tags": tag, "parent_order_id": "", "is_reduce_only": "False"},
    {"client_order_id": "O-2", "instrument_id": iid, "side": "SELL", "type": "LIMIT", "status": "FILLED", "filled_qty": "1",
     "ts_init": str(buy - 60 * 10**9), "ts_last": str(sell), "tags": tag, "parent_order_id": "O-1", "is_reduce_only": "True"}]
fills = [
    {"client_order_id": "O-1", "instrument_id": iid, "order_side": "BUY", "last_qty": "1", "last_px": "100",
     "liquidity_side": "MAKER", "event_id": "E-1", "ts_event": iso(buy), "commission": "0.10000000 USDT"},
    {"client_order_id": "O-2", "instrument_id": iid, "order_side": "SELL", "last_qty": "1", "last_px": "110",
     "liquidity_side": "TAKER", "event_id": "E-2", "ts_event": iso(sell), "commission": "0.10000000 USDT"}]
events = [{"event_id": f["event_id"], "order_side": f["order_side"], "last_qty": f["last_qty"], "last_px": f["last_px"],
           "ts_event": buy if f["event_id"] == "E-1" else sell} for f in fills]
realized = scenario.get("realized", "9.80000000")
positions = [{"position_id": iid + "-P", "events": repr(events), "adjustments": "[]", "instrument_id": iid,
              "opening_order_id": "O-1", "closing_order_id": "O-2", "entry": "BUY", "side": "FLAT", "multiplier": "1",
              "is_inverse": "False", "ts_opened": iso(buy), "ts_last": str(sell), "ts_closed": iso(sell),
              "realized_pnl": realized + " USDT", "commissions": repr(["0.20000000 USDT"]), "is_snapshot": "False"}]
account = [{"ts_event": iso(ns(start)), "total": "100000.00000000", "locked": "0", "margins": "[]"},
           {"ts_event": iso(buy), "total": "99999.90000000", "locked": "100", "margins": "[{'initial': '100'}]"},
           {"ts_event": iso(sell), "total": "100009.80000000", "locked": "0", "margins": "[]"}]
day = 86400 * 10**9
daily = scenario.get("returns")  # the trade-window daily returns; the final equity compounds them
returns = [(ts, 0.0 if ts < t0 else (0.000098 if ts == t0 else 0.0)) for ts in range(ns(start), ns(end), day)]
final = "100009.80000000"
if daily is not None:
    trade = [ts for ts, _ in returns if ts >= t0]
    returns = [(ts, 0.0) for ts, _ in returns if ts < t0] + [(ts, daily[k % len(daily)]) for k, ts in enumerate(trade)]
    growth = 1.0
    for _, value in returns:
        growth *= 1 + value
    final = "%.8f" % (100000 * growth)

def table(name, rows):
    with (out / name).open("w", newline="") as stream:
        import csv
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)

table("orders.csv", orders); table("fills.csv", fills); table("positions.csv", positions); table("account.csv", account)
table("fill_volumes.csv", [{"event_id": event, "instrument_id": iid, "ts_event_ns": at, "bar_ts_open_ns": at,
                            "bar_volume": ""} for event, at in (("E-1", buy), ("E-2", sell))])
(out / "returns_series.csv").write_text("ts_event_ns,native_return\n" + "".join(f"{ts},{value!r}\n" for ts, value in returns))
(out / "exposures.csv.gz").write_bytes(b"not gzip" if scenario.get("corrupt_exposures") else
                                       gzip.compress(("ts_event_ns,position_id,notional_value,unrealized_pnl\n" + "".join(
                                           f"{t0 + (k + 1) * day - 10**6},{iid}-P,{value} USDT,0 USDT\n"
                                           for k, value in enumerate(held))).encode()))
(out / "order_events.jsonl.gz").write_bytes(gzip.compress(b"".join(
    json.dumps({"client_order_id": o["client_order_id"], "type": "OrderInitialized"}).encode() + b"\n" for o in orders)))
summary = {"source_sha256": option("--strategy-sha256"), "integrity_passed": True, "integrity_findings": [],
           "starting_balance_usdt": "100000", "final_equity_usdt": final, "closed_trades": 1,
           "data_interval_minutes": 1440, "input_start_utc": start, "period_start_utc": trade_start,
           "period_end_utc": end, "market_day": option("--market-day"),
           "per_coin": [{"instrument": s + "-PERP.BINANCE", "counts": {"last": 1, "mark": 1, "funding": 0}} for s in symbols]}
summary.update(runtime_identity=binding["runtime_identity"], effective_config_sha256=binding["effective_config_sha256"])
summary.update(scenario.get("summary", {}))
(out / "summary.json").write_text(json.dumps(summary))
if scenario.get("runtime_failures"):
    (out / "runtime_failures.jsonl").write_text(scenario["runtime_failures"])
if scenario.get("tamper_export"):
    Path(mounts["/inputs/market"], first, "bars.parquet").write_bytes(b"changed during the replay")
sys.exit(scenario.get("native_exit", 0))
'''


class Market(FakeMarket):
    """The fake market with the one exported piece in each receipt, as market.export_episode writes it."""

    def export_catalogs(self, commit, symbols, start_ns, end_ns, episodes, lifecycle_files, fresh, *, root=None, tracks=(),
                        split_halts=True, terms_day=None, settlements=None, notices=None, bars=None):
        done = super().export_catalogs(commit, symbols, start_ns, end_ns, episodes, lifecycle_files, fresh, root=root)
        counts = dict.fromkeys((name for name in tracks if name != "quote"), 1)
        for symbol, receipt in done["receipts"].items():
            receipt["pieces"] = [{"index": None, "instrument_id": f"{symbol}-PERP.BINANCE", "catalog_dir": "", **receipt["pieces"][0],
                                  **({"counts": counts} if counts else {})}]
            (Path(done["root"]) / symbol / "export.json").write_text(json.dumps(receipt))
        return done


def inspect(identity, runner_argv, inputs, *_):
    """The stand-in probe, hashing its configuration as the image does (engine.config.config_sha256)."""
    found = inspect_stand_in(identity, runner_argv, inputs)
    return {**found, "effective_config_sha256": engine_config.config_sha256(found["effective_config"])}


def windowed_stand_in(identity, runner_argv, inputs, *_):
    """The stand-in probe reporting the window the runner was given (the fixtures' reports January whatever ran, so
    a history run over another window is invalid: COVERAGE_MISMATCH)."""
    at = {name: runner_argv[runner_argv.index(name) + 1] for name in ("--start", "--trade-start", "--end")}
    return {"runtime_contract": identity["runtime_contract"], "effective_config": config(
        symbols=inputs["symbols"], root=str(inputs["root"]), start=at["--start"], trade_start=at["--trade-start"],
        end=at["--end"])}


def stand_in(mounts, module, argv, name, scenario: dict, fingerprint: dict | None) -> tuple[dict, list[str]]:
    """The spec of a stand-in container and the local process that plays it."""
    kind = "audit" if module.endswith("audit") else "fingerprint" if module.endswith("compare") else "runner"
    spec = {"module": kind, "mounts": {target: str(host) for host, target, _ in mounts}, "argv": list(argv),
            "scenario": scenario, "fingerprint": fingerprint, "name": name}
    return spec, [sys.executable, "-c", RUNNER, json.dumps(spec), *argv]


class ReplayWorld(World):
    """The registration world with a stand-in runtime; `scenario` steers the next stand-in replay."""

    def __init__(self, name: str = "replay"):
        super().__init__(name)
        try:
            self.market = Market({MARKET_DAY: months_rows()})
            self.scenario: dict = {}
            self.fingerprint = DEFAULT_FINGERPRINT  # None: the fingerprint stage fails
            self.commands: list[dict] = []
            self.stopped: list[str] = []
            # A stand-in CI build: tests/replay/test_entry.py checks explorations and prechecks with the real check.
            self._inspect = registration_seams.use(
                resolve_runtime=lambda reference: {**IDENTITY, "build_revision": BUILD_REVISION},
                inspect_runtime=inspect, require_ci_build=lambda identity, inspection: BUILD_REVISION,
                declared_warmup=lambda identity, source, entry_class: {})
            self._inspect.__enter__()
            # Room for one replay at a time, never Docker's own answer (replay.room).
            self._replay = seams.use(container_command=self.command, stop=self.stopped.append,
                                     inputs=lambda identity, host, stage: host, memory=lambda _: (0, 0, 0, 0))
            self._replay.__enter__()
            self._root = patch.object(entry, "WORK_ROOT", str(self.tmp))
            self._root.start()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        for name in ("_root",):
            if getattr(self, name, None) is not None:
                getattr(self, name).stop()
        for name in ("_replay", "_inspect"):
            if getattr(self, name, None) is not None:
                getattr(self, name).__exit__(None, None, None)
        super().close()

    def command(self, identity, mounts, module, argv, name, memory=None, held=None):
        spec, command = stand_in(mounts, module, argv, name, self.scenario, self.fingerprint)
        self.commands.append({**spec, "memory": memory, "held": held})
        return command

    def output(self, name: str) -> Path:
        return self.tmp / name

    @contextlib.contextmanager
    def probed(self):
        """The bytes this world's replays held in the room (replay.room) at each identity probe run inside."""
        held, inner = [], registration_seams.current.inspect_runtime
        self.said: list = []  # the reservation each probe's container is to say (#6265)

        def probe(*args):
            held.append(room.Reservations(self.profile, seams.current.memory).held())
            self.said.append(args[4])
            return inner(*args)
        with registration_seams.use(inspect_runtime=probe):
            yield held

    def strategy_file(self, data: bytes, name: str = "draft.py") -> Path:
        path = self.tmp / name
        path.write_bytes(data)
        return path


def unrecorded(**given) -> Unrecorded:
    """A replay that is no trial, of nothing but what `given` names."""
    return Unrecorded(**{"market": {}, "at": None, "source": b"", "entry_class": "S", "runtime": "image", "argv": [],
                               "name": "compare", **given})


def registered_grid(world: World, tags: list[str]) -> tuple[int, list[str]]:
    """Publish root candidates, precheck and review each, and register them as one grid; returns the
    registration ID and the refs."""
    refs, reviews = [], {}
    for tag in tags:
        published = world.publish(tag, parent=None)
        refs.append(published["candidate"])
        reviews[published["candidate"]] = world.prechecked(published["source"])
    return world.register(world.body(refs, reviews))["registration_id"], refs
