"""The product's runner of 0.9.10 with the loopback venue in its own process: Binance's addresses are replaced here."""
import json, sys, threading, time
from pathlib import Path


def bars(venue, started):
    journal = Path("/reports/events.jsonl")
    while True:
        rows = [json.loads(x) for x in journal.read_bytes().split(b"\n")[:-1]] if journal.exists() else []
        at = next((r["at_ns"] for r in rows if r.get("event") == "warmup" and r.get("observed_ns", 0) >= started), None)
        if at is not None and time.time_ns() > at + 1_000_000_000:
            break
        time.sleep(0.2)
    venue.bar("BTCUSDT", 76000, volume=2)
    print("loopback: entry bar planned", flush=True)


def run():
    from tests.live_loopback import runner
    from tests.live_loopback.venue import Venue
    argv = sys.argv[1:]
    at = argv.index("--manifest") + 1
    manifest = json.loads(Path(argv[at]).read_text())
    manifest["config"].pop("proxy_url", None)  # the venue is this process's own; nothing leaves the container
    Path("/tmp/manifest.json").write_text(json.dumps(manifest)); argv[at] = "/tmp/manifest.json"
    venue = Venue(api_key="loopback-key", api_secret="loopback-secret", wallet="100", leverage=50,
                  symbols={"BTCUSDT": {"price": "76000", "tick": "0.10", "step": "0.001", "min_notional": "50"}}).start()
    threading.Thread(target=bars, args=(venue, time.time_ns()), daemon=True).start()
    return runner.main(["--http", venue.http_origin, "--ws", venue.ws_origin, "--environment", "live", "--", *argv])
