"""The host of the control service's container in test_aged_service, run inside that container: what a long Paper run
left there, Docker and Binance. HOME (TMPDIR) holds what the test gave: the run's row.json, its strategy.py, image.json.

    aged_host write DIRECTORY           a pool's run of DAYS days, its journal and inputs, and the market it is compared on
    aged_host paused|ended DIRECTORY    what its runner leaves when it pauses, or ends
    aged_host binance                   fapi.binance.com, which settled nothing
    aged_host docker ...                Docker's answers about the run's two containers (containers.json); what was asked
                                        is added to asked.jsonl
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import gzip
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import ssl
import sys
import time

HOME = Path(os.environ.get("TMPDIR", "/aged"))
NO_CONTAINER = "no container runs here"
DAYS, ACCOUNT_STATES = (int(value) for value in os.environ.get("AGED", "0 0").split())
MINUTE, EIGHT_HOURS = 60 * 10**9, 8 * 3_600_000  # ns, ms
BAR = ('{{"kind": "bar", "wall_ns": {wall}, "instrument_id": "{symbol}-PERP.BINANCE", "ts_event": {close}, "ts_init": {init}, '
       '"open": "100.0", "high": "100.0", "low": "100.0", "close": "100.0", "volume": "5.000"}}\n')


def given(name: str) -> dict:
    return json.loads((HOME / name).read_bytes())


def write(directory: Path) -> None:
    from paper import recovery
    row, out, inputs = given("row.json"), directory / "out", directory / "inputs"
    for path in (out / "reports", inputs, directory / "egress"):
        path.mkdir(parents=True)
    now = time.time_ns() // MINUTE * MINUTE
    start = now - DAYS * 1440 * MINUTE
    with (out / "events.jsonl").open("w", encoding="utf-8") as journal:
        def line(kind: str, wall: int, **fields) -> None:
            journal.write(json.dumps({"kind": kind, "wall_ns": wall, **fields}) + "\n")
        line("started", start, source_sha256=row["source_sha256"], symbols=row["symbols"], input_start_ns=start,
             recovery_declared=True)
        line("waiting", start, until_ns=start)
        for minute in range(start + MINUTE, now + 1, MINUTE):
            close = minute - 10**6  # as Binance stamps it
            line("kline_events", close + 2 * 10**8, ts_event=close, sent_ms=[[symbol, 40] for symbol in row["symbols"]])
            journal.writelines(BAR.format(wall=close + 3 * 10**8, symbol=symbol, close=close, init=close + 10**8)
                               for symbol in row["symbols"])
            line("snapshot", close + 4 * 10**8, minute_ns=minute - MINUTE, balance_total="100000.00000000 USDT",
                 balance_free="100000.00000000 USDT", unrealized_pnl="0")
    (out / "account.spool").write_bytes(b"a state of the account, as engine.paper_account writes it\n" * ACCOUNT_STATES)
    (inputs / "strategy.py").write_bytes((HOME / "strategy.py").read_bytes())
    (inputs / "universe.json").write_text(json.dumps({"membership": {symbol: [[0, 2**62]] for symbol in row["symbols"]}}))
    (inputs / "terms.json").write_text("{}")
    recovery.bind(row, directory, terms=True)  # as a run another computer prepared: compared with these terms
    market(row["symbols"], start // 10**6, now // 10**6)


def market(symbols: list[str], start: int, end: int) -> None:
    import numpy as np
    from shared import clock
    from tests.market import directory
    profile = {"root": str(HOME / "market")}
    Path(profile["root"]).mkdir()
    opens = np.arange(start, end, 60_000, dtype=np.int64)
    price = np.full(len(opens), 100 * 10**8, np.int64)
    bars = {"ts_open": opens, "open": price, "high": price, "low": price, "close": price}
    first = clock.ms_day(start).replace(day=1)
    months = [first, clock.next_month(first), clock.next_month(clock.next_month(first))]
    for n in range(0, len(symbols), 20):
        part = symbols[n:n + 20]
        directory.seed(profile, month=f"{first:%Y-%m}", through=str(clock.ms_day(end) + timedelta(days=1)),
                       terms=[(symbol, {"price_increment": "0.1", "size_increment": "0.001"}) for symbol in part],
                       bars={(symbol, kind): {**bars, "volume": np.full(len(opens), volume, np.int64)}
                             for symbol in part for kind, volume in (("LAST", 5 * 10**8), ("MARK", 0))},
                       funding={symbol: [(at, Decimal("0.0001")) for at in range(start - start % EIGHT_HOURS, end, EIGHT_HOURS)]
                                for symbol in part},
                       members=[(month, symbol) for month in months for symbol in symbols] if n == 0 else [])


def paused(directory: Path) -> None:
    from engine import paper_checkpoint
    cache = directory / "cache.rdb"
    cache.write_bytes(b"the native cache")
    paper_checkpoint.publish(directory / "out", json.loads((directory / "inputs/recovery.json").read_bytes())["identity"], cache)
    ran(False)


def ended(directory: Path) -> None:
    """The summary and native reports of a run its STOP file ended: every state its account had, and no order."""
    from engine.load import strategy_id
    row, out = given("row.json"), directory / "out"
    with (out / "events.jsonl").open("rb") as journal:
        start = json.loads(journal.readline())["input_start_ns"]
        journal.seek(-4096, 2)
        stopped = json.loads(journal.read().splitlines()[-1])["wall_ns"]
    (out / "STOP").touch()
    (out / "summary.json").write_text(json.dumps({
        "identity": {"source_sha256": row["source_sha256"]}, "stop_reason": "STOP_FILE", "runtime_failures": 0,
        "account": {"starting_balance_usdt": "100000", "default_leverage": "3"}, "started_ns": start,
        "stopped_ns": stopped, "balance_total": "100000.00000000 USDT", "positions_at_stop": [],
        "instances": {symbol: {"strategy_id": strategy_id(symbol), "input_start_ns": start} for symbol in row["symbols"]}}))
    for name in ("orders", "fills", "positions"):
        (out / "reports" / f"{name}.csv").write_text("ts_event\n")
    with gzip.open(out / "reports" / "order_events.jsonl.gz", "wb"):
        pass
    with (out / "reports" / "account.csv").open("w", encoding="utf-8") as account:
        account.write("ts_event,account_id,currency,base_currency,total,locked,free,margins,info\n")
        for n in range(ACCOUNT_STATES):
            at = datetime.fromtimestamp(stopped // 10**9 - ACCOUNT_STATES + n, UTC)
            account.write(f"{at},BINANCE-001,USDT,USDT,100000.00000000,0.00000000,100000.00000000,[],{{}}\n")
    ran(False)


def save(found: dict) -> None:
    temporary = HOME / f"containers.{os.getpid()}"
    temporary.write_text(json.dumps(found))
    temporary.replace(HOME / "containers.json")


def ran(running: bool) -> None:
    found = given("containers.json")
    next(item for name, item in found.items() if name.endswith("-runner"))["running"] = running
    save(found)


def docker(argv: list[str]) -> int:
    from runtime.container import DECLARED_WARMUP
    with (HOME / "asked.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(argv) + "\n")
    found, command = given("containers.json"), " ".join(argv[:2]) if argv[0] in ("container", "image", "network") else argv[0]
    wanted = [argv[i + 1].removeprefix("label=") for i, value in enumerate(argv) if value == "--filter"]
    if command == "ps":
        for name, item in found.items():
            labels = ",".join(f"{key}={value}" for key, value in item["labels"].items())
            if all(item["running"] if want == "status=running" else want in labels.split(",") for want in wanted):
                print(json.dumps({"Names": name, "State": "running" if item["running"] else "exited", "Labels": labels}))
        return 0
    if command == "image inspect":
        print((HOME / "image.json").read_text())
        return 0
    if command == "run" and DECLARED_WARMUP in argv:
        print(json.dumps({"METRICS": "5-MINUTE"}))
        return 0
    named = [name for name in argv if name in found]
    for name in named:
        item = found[name]
        if command == "container inspect":
            print(f"/{name} {item['memory'] * 2**20}")
        elif command == "stats":
            print(f"{name} 300MiB / {item['memory']}MiB")
        elif command == "inspect":
            print(json.dumps({"{{json .State}}": {"Running": item["running"], "ExitCode": 0, "OOMKilled": False},
                              "{{json .Config}}": {"Image": item["image"]},
                              "{{.State.Running}}": item["running"]}[argv[argv.index("--format") + 1]]))
        elif command == "start":
            item["running"] = True
        elif command == "rm":
            del found[name]
    if command in ("start", "rm"):
        save(found)
    if command == "run":
        print(NO_CONTAINER, file=sys.stderr)  # a replay's stage is a container of its own, with its own limit
    return 0 if named or command in ("rm", "network rm") else 1


class Binance(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"[]")

    def log_message(self, *_):
        pass


def binance() -> None:
    server = HTTPServer(("127.0.0.1", 443), Binance)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(HOME / "binance.pem")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.serve_forever()


if __name__ == "__main__":
    if sys.argv[1] == "docker":
        sys.exit(docker(sys.argv[2:]))
    {"write": write, "paused": paused, "ended": ended, "binance": binance}[sys.argv[1]](*map(Path, sys.argv[2:]))
