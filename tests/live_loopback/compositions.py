"""Seeded compositions of the loopback's faults, each with a kill in the middle of a trade and a start again from the same
native cache (#5205). Opt-in: the name is not `test_*.py`, so neither quality nor the execution image's check
(check-native-runtime.py) discovers it; each seed takes minutes of wall clock. A start again needs the image's Redis, so
run them inside the execution image, as that check runs the Live restart tests (one seed per process, several at once):

    docker run --rm -v "$PWD":/w:ro --tmpfs /tmp:rw,exec,size=2g -w /w -e PYTHONPATH=/opt/trade:/w -e PYTHONSAFEPATH=1 \\
        -e PYTHONDONTWRITEBYTECODE=1 \\
        ghcr.io/qoeop/trade-runtime:exec-main python -m unittest tests.live_loopback.compositions.Compositions.test_seed_1

A seed chooses the trade the kill falls in (an entry, a close, the venue's stop), the faults (a user-stream disconnect,
an order or algo POST whose answer is lost or that never arrived, a lost stop cancel, a ban that outlasts the kill) and
the kill's delay. The start again is what the paired control does after a kill: a start that hands back its slot
(exit 3, the ban) is started again once the ban is over; a start holding an open position (live/README.md, Restarts)
ends once its stop fills, or, with none at Binance, once the user closes it there. The run then enters once more and
is stopped. The run directory sits on a tmpfs: the native cache's one-second health probe (appendfsync always) times
out on a loaded workstation's disk. Every seed must end with nothing resting at the venue, the run's journalled
position equal to the venue's, and no client order ID posted twice.

Seeds 1, 2, 4, 8 (#5248), 9 (#5249) and 3 (#5250) failed when this was written, each a Live defect or a venue fake's
fault kept here as its regression case; every seed passes since those fixes.
"""

from collections import Counter
from decimal import Decimal
import random
import time
import unittest

from engine.live_stop import ENDED_EVENTS
from tests.live_loopback.harness import SYMBOL, TERMS, Loopback, needs_redis

SEEDS = range(1, 10)  # seed 10 drew seed 6's trade and faults again
FAULTS = ("disconnect", "unknown_submit", "lost_cancel", "ban")
SUBMIT = {"order": "/fapi/v1/order", "algo": "/fapi/v1/algoOrder"}
UNKNOWN = {"code": -1007, "msg": "Timeout waiting for response from backend server. Send status unknown; "
                                 "execution status unknown."}
BAN = "/fapi/v1/time"  # every signed product read takes the venue's time first; Nautilus does not read it
BAN_SECONDS = 30  # a start again that meets the ban waits it out in its process, then hands its slot back


def plan(seed: int) -> dict:
    rng = random.Random(seed)
    return {"trade": rng.choice(("entry", "close", "stop")),
            "faults": sorted(rng.sample(FAULTS, rng.randint(1, 3))),
            "submit": (rng.choice(tuple(SUBMIT)), rng.choice(("lost", "unsent"))),
            "delay": round(rng.uniform(0, 4), 1)}


def journalled_position(run) -> Decimal:
    """The run's net position as its journal shows it: each native position's latest signed quantity, or what Binance
    still held of it where the run journalled it closed outside the run (`venue_closed`)."""
    latest: dict[str, Decimal] = {}
    for row in run.events():
        native = row.get("native") or {}
        if row.get("event") == "position" and native.get("type") in ("PositionOpened", "PositionChanged",
                                                                     "PositionClosed"):
            latest[native["position_id"]] = Decimal(str(native.get("signed_qty", 0)))
        elif row.get("event") == "venue_closed" and row["position_id"] in latest:
            latest[row["position_id"]] = Decimal(row["venue"]).copy_sign(latest[row["position_id"]])
    return sum(latest.values(), Decimal(0))


def venue_position(run) -> Decimal:
    return run.venue.position(SYMBOL, "LONG") + run.venue.position(SYMBOL, "SHORT")


def ended(run) -> bool:
    return any(row.get("event") in ENDED_EVENTS for row in run.events())


@needs_redis
class Compositions(unittest.TestCase):
    def compose(self, seed: int) -> None:
        found = plan(seed)
        started = time.monotonic()
        with Loopback(wallet="1000") as run:
            self.context = f"seed {seed} ({run.manifest['run_id']}): {found}"
            print(self.context, flush=True)
            run.start()
            self.trade(run, found)
            run.process.kill()
            run.process.wait()
            time.sleep(3)  # its Redis child goes with it
            run.venue.mute_user_streams(False)
            self.started_again(run)
            for _ in range(2):
                if ended(run) or not run.named("resuming")[-1].get("held"):
                    break
                self.hold_ended(run)
                self.started_again(run)
            if not ended(run):
                self.entered_again(run)
                run.wait(lambda: journalled_position(run) == venue_position(run), timeout=90,
                         what=f"the journal's position at the venue's ({self.context})")
                run.stop()
            self.assertIn(run.wait_exit(300), (0, 1), f"{self.context}\n{run.log()[-3000:]}")
            self.check(run)
        print(f"seed {seed}: passed in {time.monotonic() - started:.0f} s", flush=True)

    def trade(self, run, found: dict) -> None:
        """The seed's trade with its faults, up to the moment of the kill."""
        venue = run.venue
        if found["trade"] == "entry":
            run.ready()
        else:
            run.enter()
        before = len(venue.requests)
        if "unknown_submit" in found["faults"]:
            kind, outcome = found["submit"]
            if outcome == "lost":
                venue.lose("POST", SUBMIT[kind])
            else:
                venue.fail("POST", SUBMIT[kind], 503, UNKNOWN)
        if "lost_cancel" in found["faults"]:
            venue.lose("DELETE", "/fapi/v1/algoOrder")
        if "disconnect" in found["faults"]:
            venue.mute_user_streams()
            venue.drop_user_streams()
        if found["trade"] == "stop":
            venue.bar(SYMBOL, "75000", low="74000")
            run.wait(lambda: venue_position(run) == 0, what=f"the stop's fill ({self.context})")
        else:
            venue.bar(SYMBOL, TERMS["price"], volume=2 if found["trade"] == "entry" else 3)
            run.wait(lambda: any(row[:2] == ("POST", "/fapi/v1/order") for row in venue.requests[before:]),
                     what=f"the {found['trade']}'s order ({self.context})")
        if "ban" in found["faults"]:
            venue.fail("GET", BAN, 418, {"code": -1003, "msg": "Way too many requests."}, times=10_000,
                       headers={"Retry-After": str(BAN_SECONDS)})
        time.sleep(found["delay"])

    def started_again(self, run) -> None:
        """As the paired control: a start that hands its slot back (exit 3, no event, once it has waited out the ban it
        met) is started again; the venue's ban has ended by then. At most four launches an hour."""
        for _ in range(3):
            before = len(run.events())
            run.start()
            run.wait(lambda: run.process.poll() is not None or len(run.events()) > before, timeout=180,
                     what=f"the start again ({self.context})")
            if run.process.poll() is None or run.process.returncode != 3 or len(run.events()) > before:
                return
            with run.venue.lock:
                run.venue.faults[:] = [fault for fault in run.venue.faults if fault["path"] != BAN]
        self.fail(f"the start again kept handing its slot back ({self.context})")

    def hold_ended(self, run) -> None:
        """A start again holding an open position waits for the account to be flat: the position's stop fills at the
        venue, or, with none there, the user closes it at Binance. The start then ends (exit 3) for the next to trade."""
        venue = run.venue
        if venue.open_algos():
            venue.trade_at(SYMBOL, "74000")
        else:
            for side, close in (("LONG", "SELL"), ("SHORT", "BUY")):
                if held := venue.position(SYMBOL, side):
                    venue.external_fill(SYMBOL, close, side, abs(held))
        self.assertEqual(run.wait_exit(180), 3, f"the hold did not end ({self.context})\n{run.log()[-3000:]}")

    def entered_again(self, run) -> None:
        """Once the start again has warmed up, one more entry; it may be denied while the start's checks hold entries."""
        warm = run.wait(lambda: run.named("warmup")[1:] or ended(run), timeout=240,
                        what=f"the start again's warm-up ({self.context})")
        if warm is True:
            return
        while time.time_ns() < warm[-1]["at_ns"] + 1_000_000_000:
            time.sleep(0.1)
        algos, rows = len(run.venue.open_algos()), len(run.events())
        run.venue.bar(SYMBOL, run.venue.last[SYMBOL], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) > algos or ended(run) or any(
            row.get("event") in ("entry_denied", "entry_refused", "entries_closed") for row in run.events()[rows:]),
                 timeout=150, what=f"the entry again or its denial ({self.context})")

    def check(self, run) -> None:
        venue = run.venue
        self.assertTrue(ended(run), f"no ending event ({self.context})")
        self.assertEqual((venue.open_orders(), venue.open_algos()), ([], []), f"resting at the venue ({self.context})")
        self.assertEqual(journalled_position(run), venue_position(run), f"positions differ ({self.context})")
        twice = sorted(client for client, count in Counter(venue.submitted).items() if count > 1)
        self.assertEqual(twice, [], f"posted twice ({self.context})")
        self.assertEqual(venue.errors, [], self.context)


for _seed in SEEDS:
    setattr(Compositions, f"test_seed_{_seed}", lambda self, seed=_seed: self.compose(seed))


if __name__ == "__main__":
    unittest.main()
