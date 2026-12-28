"""Replay a strategy source on synthetic markets shaped like the ones that broke earlier sources (the cases in
cases/*.json) and report, per case, whether the native replay and audit catch a defect of the source.

    uv run --frozen python .agents/skills/research-round/assets/scenarios.py SOURCE.py --class ENTRY [--out FILE]
        [--metrics] [--kline-flow] [--premium-index] [--index-price] [--window-days N] [--history-days N]

or over the MCP service, by replay_analyze with this file as its script, an inputs directory holding the source and
cases/, and the arguments `/work/inputs/SOURCE.py --class ENTRY --case-dir /work/inputs/cases --out /reports/x.json`.

The markets are random walks written with the product's own writers (market.export, market.instrument); no real
market data is read. The rows of a signal-data flag (the replay's own) are made up too: a kline's taker buys from where
its minutes close in their range, the index price from the LAST close and the premium, the rest noise no case moves.
They show that the source runs, never that its signal is any good. A calm pass runs first; each case then edits the
calm market from a minute the calm pass gives (a position open with its stop, the first entry fill, the minute with
most positions open) and runs again. Every replay is `engine.run` and every audit `engine.audit`, each in its own
process under a timeout, so the fill model, order rules and audit are the replay's own. The `denied` generator edits no
price: it has Nautilus deny each position's first stop, and a later one that moves it, never the one sent after a denied
one (DENY).

Output: one JSON file (default /tmp/scenarios-<sha8>.json, work directory /tmp/scenarios-<sha8>-*) with each case's status: `caught` (a code the case counts),
`clean`, `not_exercised` (the case's condition or anchor did not occur, or with signal data the calm pass filled no
entry; `reason` says which), `not_covered` (the source reads what these markets do not hold; `reason` names it) or
`error` (the replay or audit did not finish; `reason`). Advice only: it writes nothing but its work directory and the output file."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

import numpy as np
import pyarrow as pa

# The checkout this file lies in; in replay analyze's container (a copy at /work/script.py), the runtime's code root,
# its working directory.
REPO = next((path for path in Path(__file__).resolve().parents if (path / "engine").is_dir()), Path.cwd())
sys.path.insert(0, str(REPO))

from engine.tracks import FLAGS  # noqa: E402
from engine.warmup import PERIODS  # noqa: E402
from market import instrument, lifecycle, writers  # noqa: E402

CASES = Path(__file__).resolve().parent / "cases"  # --case-dir for a copy without them beside it
MIN, HOUR, DAY = 60_000, 3_600_000, 86_400_000
T = int(dt.datetime(2025, 3, 3, tzinfo=dt.UTC).timestamp() * 1000)  # a synthetic date: nothing real is read
PRICE_TICK, PRICE_PRECISION, SIZE_PRECISION = 10**4, 4, 3  # 0.0001 at the writers' PRICE_SCALE 8; 0.001 sizes
TERMS = {"price_increment": "0.0001", "size_increment": "0.001", "max_quantity": None, "max_market_quantity": None,
         "min_quantity": None, "min_notional": None, "max_price": None, "min_price": None, "terms_source": "inferred",
         "observed_at": 0}
MARKET_DAY = "2026-12-01"
KLINES = {period: minutes for period, minutes in PERIODS.items() if minutes > 1}
SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT",
           "LTCUSDT", "DOTUSDT", "TRXUSDT", "ATOMUSDT", "NEARUSDT", "AAVEUSDT", "UNIUSDT"]
# engine.run with stops denied, as a spent submit limit denies them: an order handed to an execution client that does not
# exist gets its native OrderDenied when that limit's comes, after the callback that sent it. The contract's later orders
# of that timestamp are denied too; other contracts' orders change nothing.
DENY = """import sys
from nautilus_trader.model import ClientId
from nautilus_trader.trading import Strategy
from engine import order_rules
from engine.run import main

stops, spent = {}, {}  # position: its last stop's (timestamp, quantity, denied); contract: when its last denied one was sent


class Denying(Strategy):
    def submit_order(self, order, position_id=None, client_id=None, params=None):
        at, contract = order_rules.strategy_ns(self), str(order.instrument_id)
        if order.is_reduce_only and order.order_type.name in order_rules.STOP_TYPES:
            sent, quantity, denied = stops.get(str(position_id), (None, order.quantity, False))
            if sent != at:
                denied = not denied and order.quantity == quantity
            stops[str(position_id)] = at, order.quantity, denied
            if denied:
                spent[contract] = at
        if spent.get(contract) == at:
            client_id = ClientId("DENIED")
        return Strategy.submit_order(self, order, position_id=position_id, client_id=client_id, params=params)


def submit_held(self, submitted_ns, order, position_id=None, client_id=None, params=None):
    if self._runner_orders_allowed(order, position_id, client_id, params, submitted_ns):
        Denying.submit_order(self, order, position_id, client_id, params)


order_rules.OrderRules._runner_submit_held = submit_held
order_rules.Strategy = Denying  # close_position sends its order through this name
main(sys.argv[1:])
"""


# --- markets ---

def walks(symbols, first_ms, end_ms, seed):
    """{symbol: float arrays over the minutes [first_ms, end_ms)}: geometric random walks, daily volatility 2-4%, a
    drift per contract (half up, half down) so ranks and trends exist, a few million USDT a minute, constant funding."""
    rng = np.random.default_rng(seed)
    n = (end_ms - first_ms) // MIN
    out = {}
    for symbol in symbols:
        drift = rng.choice([-1, 1]) * rng.uniform(0.001, 0.006) / 1440
        sigma = rng.uniform(0.022, 0.04) / np.sqrt(1440)
        level = rng.uniform(20, 200)
        close = level * np.exp(np.cumsum(drift + sigma * rng.standard_normal(n)))
        open_ = np.concatenate([[level], close[:-1]])
        wiggle = sigma * np.abs(rng.standard_normal(n)) * 0.6
        out[symbol] = {"ts_open": first_ms + np.arange(n, dtype=np.int64) * MIN, "open": open_, "close": close,
                       "high": np.maximum(open_, close) * (1 + wiggle),
                       "low": np.minimum(open_, close) * (1 - wiggle * rng.uniform(0.3, 1.0, n)),
                       "volume": rng.uniform(1.5e6, 4e6) / close * rng.uniform(0.5, 1.5, n),
                       "funding": float(np.round(rng.uniform(-0.0012, 0.0015), 6))}
    return out


def index(path, at_ms):
    return int((at_ms - path["ts_open"][0]) // MIN)


def rescale(path, start, scale):
    for name in ("open", "high", "low", "close"):
        path[name][start:] *= scale


def gap(path, at_ms, factor):
    """The minute at `at_ms` moves the close by `factor` from the previous close in one bar (three times the volume);
    every later minute is the calm path scaled by the same factor, so the market is calm again after it."""
    i = index(path, at_ms)
    prev = path["close"][i - 1]
    rescale(path, i + 1, prev * factor / path["close"][i])
    path["open"][i], path["close"][i] = prev, prev * factor
    path["high"][i], path["low"][i] = max(prev, prev * factor) * 1.0005, min(prev, prev * factor) * 0.9995
    path["volume"][i] *= 3


def thin(path, at_ms, minutes, rng):
    """`minutes` minutes from `at_ms` trade 1-5 units each; after the first (which keeps its prices) about half stay
    flat at the previous close and the others move a little. The calm path then resumes from where they ended."""
    i = index(path, at_ms)
    path["volume"][i] = float(rng.integers(1, 6))
    prev = path["close"][i]
    for j in range(i + 1, i + minutes):
        if rng.random() < 0.5:
            o = h = low = c = prev
        else:
            c = prev * (1 + rng.normal(0, 0.0006))
            o, h, low = prev, max(prev, c) * (1 + abs(rng.normal(0, 0.0002))), min(prev, c) * (1 - abs(rng.normal(0, 0.0002)))
        path["open"][j], path["high"][j], path["low"][j], path["close"][j] = o, h, low, c
        path["volume"][j] = float(rng.integers(1, 6))
        prev = c
    rescale(path, i + minutes, prev / path["open"][i + minutes])


def integers(path):
    """The writers' integer bars: prices on the tick at scale 8, volumes on the size step at scale 4, OHLC ordered."""
    ticks = {name: np.maximum(np.round(path[name] * 10**8 / PRICE_TICK), 1).astype(np.int64)
             for name in ("open", "high", "low", "close")}
    return {"ts_open": path["ts_open"], "open": ticks["open"] * PRICE_TICK, "close": ticks["close"] * PRICE_TICK,
            "high": np.maximum.reduce([ticks["open"], ticks["high"], ticks["close"]]) * PRICE_TICK,
            "low": np.minimum.reduce([ticks["open"], ticks["low"], ticks["close"]]) * PRICE_TICK,
            "volume": np.maximum(np.round(path["volume"] * 1000), 1).astype(np.int64) * 10}


def klines(bars, minutes):
    bucket = bars["ts_open"] // (minutes * MIN)
    first = np.unique(bucket, return_index=True)[1]
    last = np.r_[first[1:], len(bucket)] - 1
    whole = (last - first + 1) == minutes
    out = {"ts_open": bucket[first] * minutes * MIN, "open": bars["open"][first], "close": bars["close"][last],
           "high": np.maximum.reduceat(bars["high"], first), "low": np.minimum.reduceat(bars["low"], first),
           **{name: np.add.reduceat(bars[name], first) for name in ("volume", *FLOW) if name in bars}}
    return {name: values[whole] for name, values in out.items()}


FLOW = ("count", "quote_volume", "taker_buy_volume", "taker_buy_quote_volume")


def flow(bars):
    """FLOW of integer minutes, which klines() sums: takers bought the share of a minute's volume at which its close lies
    in its range, half of a flat one's; quote volumes at the volumes' scale 4, a trade per 1,000 USDT."""
    span = bars["high"] - bars["low"]
    share = np.where(span > 0, (bars["close"] - bars["low"]) / np.maximum(span, 1), 0.5)
    quote = bars["close"] / 10**8 * bars["volume"]
    return {"count": (quote / 10**7).astype(np.int64) + 1, "quote_volume": quote.astype(np.int64),
            "taker_buy_volume": (bars["volume"] * share).astype(np.int64),
            "taker_buy_quote_volume": (quote * share).astype(np.int64)}


def write_signal(root: Path, iid: str, bars, funding: float, tracks, window, seed) -> dict:
    """The 5-minute rows of `tracks` that the window delivers, and their counts. The draws depend on `seed` alone, so a
    case's rows before its minute are the calm market's."""
    s, _, e = window
    rng, opens = np.random.default_rng(seed), np.arange(s, e - 10 * MIN, 5 * MIN)
    months = sorted({dt.datetime.fromtimestamp(at / 1000, dt.UTC).date().replace(day=1) for at in range(s, e, DAY)})
    moves = np.exp(np.cumsum(rng.normal(0, 0.002, (4, len(opens))), axis=1))
    premium = np.where(rng.random(len(opens)) < 0.3, 0, funding + rng.normal(0, 0.0005, len(opens)))
    last = bars["close"][(opens + 4 * MIN - bars["ts_open"][0]) // MIN]  # of the minute closing with the 5 minutes
    counts = {}
    if "metrics" in tracks:
        rows = [(int(at), Decimal(f"{interest * 10**6:.3f}"), *(Decimal(f"{ratio:.8f}") for ratio in ratios))
                for at, interest, *ratios in zip(opens, *moves, strict=True)]
        counts["metrics"] = writers.write_metrics(root, iid, rows, months)
    for name, closes in (("premium_index", premium * 10**8), ("index_price", last / (1 + premium))):
        if name in tracks:
            counts[name] = writers.write_index_klines(root, name, iid, opens, np.round(closes).astype(np.int64), months)
    return counts


def write_market(root: Path, paths: dict, window, tracks=(), seed=0) -> None:
    """A market root as market.export lays one out (export.json and a Catalog per contract), its membership file and
    the run's input-coverage.json: minutes, MARK, funding and the 5-minute rows of `tracks` over the window, Binance
    klines, with `kline_flow` their taker buys, over the whole span."""
    from nautilus_trader.model import InstrumentId
    from nautilus_trader.persistence import ParquetDataCatalog
    from engine.config import utc_text
    s, t, e = window
    receipts = {}
    for number, (symbol, path) in enumerate(paths.items()):
        target = root / "market" / symbol
        target.mkdir(parents=True)
        store = ParquetDataCatalog(str(target))
        native = lifecycle.native_symbol(symbol, None)
        store.write_instruments([instrument.build_instrument(symbol, TERMS, PRICE_PRECISION, native, on_grid=True)[0]])
        iid = InstrumentId.from_str(native)
        every = integers(path)
        keep = (every["ts_open"] >= s) & (every["ts_open"] < e)
        minutes = {name: values[keep] for name, values in every.items()}
        settle = [(at, Decimal(str(path["funding"]))) for at in range(s - s % (8 * HOUR), e, 8 * HOUR) if at >= s]
        counts = {"last": writers.write_bars(store, f"{iid}-1-MINUTE-LAST-EXTERNAL", minutes, MIN, PRICE_PRECISION, SIZE_PRECISION),
                  "mark": writers.write_marks(store, iid, minutes, MIN, PRICE_PRECISION),
                  "funding": writers.write_funding(target, str(iid), settle), "instrument_close": 0, "instrument_status": 0}
        counts |= write_signal(target, str(iid), every, path["funding"], tracks, window, [seed, number])
        if "kline_flow" in tracks:
            every |= flow(every)
            counts["kline_flow"] = 0
        for period, size in KLINES.items():
            made = klines(every, size)
            made = {name: values[made["ts_open"] + size * MIN <= e] for name, values in made.items()}
            writers.write_bars(store, f"{iid}-{period}-LAST-EXTERNAL", made, size * MIN, PRICE_PRECISION, SIZE_PRECISION)
            if "kline_flow" in tracks:
                rows = pa.table({name: writers.decimals(made[name], 4) if "quote" in name else made[name]
                                 for name in ("ts_open", *FLOW)})
                counts["kline_flow"] += writers.write_kline_flow(target, f"{iid}-{period}-LAST-EXTERNAL", made, rows,
                                                                 size * MIN, PRICE_PRECISION, SIZE_PRECISION)
        piece = {"index": None, "instrument_id": str(iid), "catalog_dir": "", "counts": counts, "episode": None,
                 "first_bar_ns": int((minutes["ts_open"][0] + MIN - 1) * 10**6),
                 "last_bar_ns": int((minutes["ts_open"][-1] + MIN - 1) * 10**6), "missing_minutes": 0}
        receipts[symbol] = {"format": "market-coverage-v1", "symbol": symbol, "market_day": MARKET_DAY, "timeframe": "1m",
                            "start_ns": s * 10**6, "end_ns": e * 10**6, "pieces": [piece],
                            "historical_terms": "CURRENT_SNAPSHOT_APPROXIMATION", "terms_observed_at": 0,
                            "assumed": dict(instrument.ASSUMED)}
        (target / "export.json").write_text(json.dumps(receipts[symbol]))
    membership = {"market_day": MARKET_DAY, "membership": {symbol: [[s * 10**6, e * 10**6]] for symbol in paths}}
    (root / "membership.json").write_text(json.dumps(membership))
    (root / "run").mkdir()
    (root / "run" / "input-coverage.json").write_text(json.dumps({
        "format": "execution-input-coverage-v1", "export_receipts": receipts, "membership": membership,
        "input_identity": {"lifecycle_bundle": None, "market_day": MARKET_DAY},
        "effective_config": {"start": utc_text(s * 10**6), "trade_start": utc_text(t * 10**6), "end": utc_text(e * 10**6)}}))


# --- replay and audit ---

def utc(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(argv, timeout, log: Path) -> tuple[int, str]:
    try:
        with open(log, "w") as err:
            code = subprocess.run(argv, cwd=REPO, stdout=subprocess.DEVNULL, stderr=err, timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        code = 124
    return code, log.read_text(errors="replace")


def replay(root: Path, source: Path, entry: str, sha: str, window, deny: bool, timeout: int, tracks=()) -> dict:
    """engine.run, then engine.audit on its reports: the codes of the audit's and the summary's findings."""
    s, t, e = window
    reports = root / "run" / "reports"
    symbols = sorted(p.name for p in (root / "market").iterdir())
    code, text = run([sys.executable, *(["-c", DENY] if deny else ["-m", "engine.run"]), "--market-root", str(root / "market"), "--market-day", MARKET_DAY,
                      "--universe", str(root / "membership.json"), "--symbols", *symbols, "--start", utc(s),
                      "--trade-start", utc(t), "--end", utc(e), "--starting-balance", "100000", "--leverage", "3",
                      "--strategy-file", str(source), "--strategy-class", entry, "--strategy-sha256", sha,
                      "--output", str(reports), *(FLAGS[name] for name in tracks)], timeout, root / "run.err")
    out = {}
    if code:
        found = re.findall(r"^(?:\w+\.)*Refusal: ([A-Z_]+)|^([A-Z][A-Z_]{3,}): ", text, re.M)
        out["refusal"] = next((a or b for a, b in reversed(found)), None) or ("TIMEOUT" if code == 124 else f"EXIT_{code}")
        if out["refusal"] != "INTEGRITY_FINDINGS":
            out["reason"] = (text.strip().splitlines() or [""])[-1][:600]
    if not (reports / "summary.json").exists():
        return out
    code, text = run([sys.executable, "-m", "engine.audit", "--run", str(reports), "--output", str(root / "audit.json")],
                     timeout, root / "audit.err")
    if not (root / "audit.json").exists():
        return {**out, "reason": "audit: " + (text.strip().splitlines() or [""])[-1][:400]}
    findings = json.loads((root / "audit.json").read_text())["findings"]
    findings += json.loads((reports / "summary.json").read_text()).get("integrity_findings") or []
    return {**out, "audited": True, "findings": findings, "codes": sorted({item.split(":", 1)[0] for item in findings})}


def ns_ms(text: str) -> int | None:
    if not text:
        return None
    return int(text) // 10**6 if text.isdigit() else int(dt.datetime.fromisoformat(text).timestamp() * 1000)


def facts(reports: Path) -> dict:
    """What the calm pass did: positions (instrument, side, opened, closed ms), reduce-only stops (instrument, type,
    trigger, submitted, ended ms, status), and the first entry fill (ms)."""
    ends = {}
    with gzip.open(reports / "order_events.jsonl.gz", "rt") as f:
        for line in f:
            event = json.loads(line)
            if event.get("type") in ("OrderFilled", "OrderCanceled", "OrderExpired", "OrderRejected", "OrderDenied"):
                ends.setdefault(event["client_order_id"], []).append((event["type"], int(event["ts_event"]) // 10**6))
    stops, fills = [], []
    with open(reports / "positions.csv") as f:
        positions = [(row["instrument_id"], {"BUY": "LONG", "SELL": "SHORT"}[row["entry"]], ns_ms(row["ts_opened"]),
                      ns_ms(row["ts_closed"])) for row in csv.DictReader(f)]
    with open(reports / "orders.csv") as f:
        for row in csv.DictReader(f):
            at = [ms for _, ms in ends.get(row["client_order_id"], [])]
            if row["is_reduce_only"] == "True" and row["trigger_price"]:
                stops.append({"instrument": row["instrument_id"], "type": row["type"], "trigger": float(row["trigger_price"]),
                              "submitted": int(row["ts_init"]) // 10**6, "ended": min(at) if at else None,
                              "status": row["status"]})
            elif row["is_reduce_only"] == "False" and float(row["filled_qty"] or 0) > 0:
                fills += [ms for kind, ms in ends.get(row["client_order_id"], []) if kind == "OrderFilled"]
    return {"positions": positions, "stops": stops, "first_fill": min(fills) if fills else None}


def holds(found: dict, condition: str) -> bool:
    """A case's `applies_if`: what the source did in the calm pass."""
    stops, positions = found["stops"], found["positions"]
    if condition == "stops":
        return bool(stops)
    if condition == "positions_together":
        return any(sum(1 for p in positions if p[2] <= at < (p[3] or 2**62)) >= 2 for _, _, at, _ in positions)
    if condition == "entries":
        return found["first_fill"] is not None
    raise ValueError(f"unknown applies_if {condition!r}")


def working_stop(stops, iid, at, through):
    live = [s for s in stops if s["instrument"] == iid and s["submitted"] <= at and (s["ended"] is None or s["ended"] > through)]
    return live[-1] if live else None


def legs(found, paths, at, hold):
    """The positions open from an hour before `at` through `hold` after it, each with its working stop's distance
    from the close before `at` (5% without one)."""
    out = []
    for iid, side, opened, closed in found["positions"]:
        symbol = iid.split("-")[0]
        if symbol not in paths or opened > at - HOUR or (closed is not None and closed <= at + hold):
            continue
        price = float(paths[symbol]["close"][index(paths[symbol], at) - 1])
        stop = working_stop(found["stops"], iid, at, at + hold)
        out.append({"instrument": iid, "symbol": symbol, "side": side,
                    "distance": abs(price - stop["trigger"]) / price if stop else 0.05, "stop": bool(stop)})
    return out


def factor(side, distance, k):
    """The close's factor that moves `k` stop distances against `side`; a long falls at most 95% (then k is less)."""
    return max(1 - k * distance, 0.05) if side == "LONG" else 1 + k * distance


def edits(case, found, paths, window):
    """(anchor, edit function) for a case, or (None, reason) when the calm pass gives it no minute."""
    params, hold, last = case["params"], 31 * MIN, window[2] - 2 * HOUR
    kind = case["generator"]
    if kind == "denied":
        return {}, lambda paths, rng: None
    if kind == "thin_minutes":
        if found["first_fill"] is None:
            return None, "no entry filled in the calm pass"
        at = found["first_fill"] // MIN * MIN
        return {"at": utc(at)}, lambda paths, rng: [thin(path, at, params["minutes"], rng) for path in paths.values()]
    starts = sorted({(opened // MIN + 61) * MIN for _, _, opened, _ in found["positions"]})
    starts = [at for at in starts if window[1] < at < last]
    if kind == "gap":
        for at in starts:
            found_legs = [leg for leg in legs(found, paths, at, hold) if leg["stop"]]
            if found_legs:
                leg = found_legs[0]
                move = factor(leg["side"], leg["distance"], params["k"])
                return ({"at": utc(at), "instrument": leg["instrument"], "side": leg["side"],
                         "stop_distance": round(leg["distance"], 5), "k": round(abs(move - 1) / leg["distance"], 2)},
                        lambda paths, rng, symbol=leg["symbol"], at=at, move=move: gap(paths[symbol], at, move))
        return None, "no position held with a working stop from an hour before to 31 minutes after a minute"
    if kind == "simultaneous":
        best = max(((at, legs(found, paths, at, hold)) for at in starts), key=lambda item: len(item[1]), default=None)
        if best is None or len(best[1]) < params["min_legs"]:
            return None, f"fewer than {params['min_legs']} positions held together"
        at, chosen = best[0], best[1][:params["max_legs"]]
        moves = [(leg["symbol"], factor(leg["side"], leg["distance"], params["k"])) for leg in chosen]
        return ({"at": utc(at), "instruments": [leg["instrument"] for leg in chosen]},
                lambda paths, rng: [gap(paths[symbol], at, move) for symbol, move in moves])
    raise ValueError(f"unknown generator {kind!r}")


def status(case, result, found=None) -> tuple[str, str | None]:
    if result.get("refusal") == "TRADES_NOT_SERVED":
        return "not_covered", "the source reads trades (TradeTick), which the synthetic markets do not hold"
    if set(result.get("codes", ())) & set(case["counted"]):
        return "caught", None
    if not result.get("audited") or result.get("refusal") not in (None, "INTEGRITY_FINDINGS"):
        reason = result.get("reason") or result.get("refusal")
        if result.get("refusal") == "WARMUP_INSUFFICIENT":
            reason += ("; the synthetic markets hold 1-MINUTE bars and funding from --window-days before trading starts, "
                       "longer klines from --history-days before it: give more")
        return "error", reason
    if case["generator"] == "denied" and found is not None and not any(
            stop["status"] == "DENIED" for stop in found["stops"]):
        return "not_exercised", "no stop was denied"
    return "clean", None


def cases(ids=None) -> list[dict]:
    """The cases with these ids, or every one not retired."""
    every = [json.loads(path.read_text()) for path in sorted(CASES.glob("*.json"))]
    unknown = set(ids or ()) - {case["id"] for case in every}
    if unknown:
        raise SystemExit(f"no case has the id {', '.join(sorted(unknown))}")
    return [case for case in every if (case["id"] in ids if ids else not case.get("retired"))]


def counted_findings(result, counted):
    return [item for item in result.get("findings", []) if item.split(":", 1)[0] in counted][:4]


def scan(source: Path, entry: str, chosen: list[dict], work: Path, symbols=SYMBOLS, days=7, history_days=70, seed=11,
         timeout=600, tracks=(), window_days=3) -> dict:
    """The report of `source` on the calm market and on each case in `chosen`; each pass's run directory stays under
    `work` (its market removed)."""
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    window = (T - window_days * DAY, T, T + days * DAY)
    first = T - max(history_days, window_days) * DAY
    report = {"source": str(source), "sha256": sha, "entry_class": entry, "symbols": list(symbols),
              "window": [utc(at) for at in window], "seed": seed, "cases": []}
    if tracks:
        report["synthetic_signal_data"] = list(tracks)
    write_market(work / "calm", walks(symbols, first, window[2], seed), window, tracks, seed)
    calm = replay(work / "calm", source, entry, sha, window, False, timeout, tracks)
    shutil.rmtree(work / "calm" / "market")
    reports = work / "calm" / "run" / "reports"
    found = facts(reports) if (reports / "orders.csv").exists() else None
    every = sorted({code for case in chosen for code in case["counted"]})
    state, reason = status({"generator": "calm", "counted": every}, calm)
    if tracks and state == "clean" and found is not None and found["first_fill"] is None:
        state, reason = "not_exercised", "no entry filled: the source's signal never triggered on the synthetic signal data"
    report["calm"] = {"status": state, "reason": reason, "codes": calm.get("codes", []),
                      "locators": counted_findings(calm, every)}
    for case in chosen:
        entry_report = {"id": case["id"], "origin": case["origin"]}
        report["cases"].append(entry_report)
        if state == "not_covered":
            entry_report.update(status=state, reason=reason)
            continue
        if found is None:
            entry_report.update(status="error", reason="the calm pass wrote no reports: " + str(calm.get("reason") or calm.get("refusal")))
            continue
        if not all(holds(found, condition) for condition in case["applies_if"]):
            entry_report.update(status="not_exercised",
                                reason="in the calm pass the source did not show: " + ", ".join(case["applies_if"]))
            continue
        paths = walks(symbols, first, window[2], seed)
        anchor, edit = edits(case, found, paths, window)
        if anchor is None:
            entry_report.update(status="not_exercised", reason=edit)
            continue
        edit(paths, np.random.default_rng(seed + 1000))
        root = work / case["id"]
        write_market(root, paths, window, tracks, seed)
        result = replay(root, source, entry, sha, window, case["generator"] == "denied", timeout, tracks)
        shutil.rmtree(root / "market")
        shocked = root / "run" / "reports"
        state, reason = status(case, result, facts(shocked) if (shocked / "orders.csv").exists() else None)
        entry_report.update(status=state, reason=reason, anchor=anchor, codes=result.get("codes", []),
                            locators=counted_findings(result, case["counted"]))
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("--class", dest="entry", required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--cases", nargs="*", help="case ids (default: every case not retired)")
    parser.add_argument("--case-dir", type=Path, help="the cases directory (default: cases/ beside this file)")
    parser.add_argument("--symbols", nargs="*", default=SYMBOLS)
    parser.add_argument("--days", type=int, default=7, help="trading days")
    parser.add_argument("--history-days", type=int, default=70, help="days of klines before trading starts")
    parser.add_argument("--window-days", type=int, default=3, help="days of minutes and funding before trading starts")
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--timeout", type=int, default=600, help="seconds a replay or audit may take")
    for name, flag in FLAGS.items():
        parser.add_argument(flag, action="append_const", const=name, dest="tracks", help="serve it, made up")
    args = parser.parse_args(argv)
    if args.case_dir is not None:
        global CASES
        CASES = args.case_dir
    source = args.source.resolve()
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    work = Path(tempfile.mkdtemp(prefix=f"scenarios-{sha[:8]}-", dir="/tmp"))
    out = args.out or Path("/tmp") / f"scenarios-{sha[:8]}.json"
    try:
        report = scan(source, args.entry, cases(args.cases), work, args.symbols, args.days, args.history_days,
                      args.seed, args.timeout, tuple(dict.fromkeys(args.tracks or ())), args.window_days)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps({"out": str(out), **({"synthetic_signal_data": args.tracks} if args.tracks else {}),
                      "calm": report["calm"]["status"],
                      **{case["id"]: case["status"] for case in report["cases"]}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
