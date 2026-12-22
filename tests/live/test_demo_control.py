"""A workstation's Demo-only Live control (authority.Local, deploy/live_demo.py): fake key values, isolated roots and a
fake Docker only."""

from contextlib import redirect_stdout
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from decimal import Decimal

from deploy import live_configuration, live_demo
from deploy.durable import durable_json
from engine.live_errors import LiveRefusal
from live import authority, control, credentials, demo_probe, inventory, runs, state
from tests.helpers import refused

RUNTIME = "ghcr.io/qoeop/trade-runtime@sha256:" + "a" * 64
SERVICE = "ghcr.io/qoeop/trade-service@sha256:" + "b" * 64
KEY, SECRET = "fake-demo-key", "fake-demo-secret"


def prepared(root: Path, run_id: str, environment: str) -> None:
    directory = root / "runs" / run_id
    for name in ("inputs", "out"):
        state.private_directory(directory / name)
    source, universe = b"class Example: pass\n", b"{}"
    state.write_new(directory / "inputs/strategy.py", source)
    state.write_new(directory / "inputs/universe.json", universe)
    manifest = {"format": runs.MANIFEST_FORMAT, "run_id": run_id, "research_at": "a" * 32,
                "source": {"entry_class": "Example", "source_sha256": hashlib.sha256(source).hexdigest()},
                "universe_sha256": hashlib.sha256(universe).hexdigest(), "symbols": ["ETHUSDT"],
                "config": {"environment": environment}}
    state.write_new(directory / "inputs/manifest.json", state.encode(manifest))
    state.append(directory / "lifecycle.jsonl", "prepared", run_id, credential_ref="a" * 32)


class LocalAuthorityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ld-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name).resolve()
        self.file = live_demo.install(self.work / "live-demo", {"TRADE_DATA": str(self.work),
                                                               "TRADE_RUNTIME_IMAGE": RUNTIME}, lambda: None)
        self.scope = authority.from_file(self.file, None)
        self.root = self.scope.root
        clear = patch.object(inventory, "require_clear", lambda root: None)
        clear.start()
        self.addCleanup(clear.stop)

    def execute(self, action, body, target=None):
        return control.execute(self.scope.config, action, target, body)

    def code(self, answer):
        return answer[1].get("error", {}).get("code")

    def test_only_the_snapshot_of_its_own_directory_and_no_release_state_gives_authority(self):
        self.assertIsInstance(self.scope, authority.Local)
        self.assertEqual(self.root, self.work / "live-demo" / "root")
        copy = self.work / "configuration.json"
        copy.write_bytes(self.file.read_bytes())
        self.assertEqual(refused(lambda: authority.from_file(copy, None), error=LiveRefusal).code,
                         "LIVE_RELEASE_UNAVAILABLE")
        with patch.object(live_configuration, "RELEASE_STATE", self.work):
            self.assertEqual(refused(lambda: authority.from_file(self.file, None), error=LiveRefusal).code,
                             "LIVE_RELEASE_UNAVAILABLE")
        release = state.read(self.file)
        release["format"] = live_configuration.CONTROL
        durable_json(self.file, release)
        self.assertEqual(refused(lambda: authority.retained(self.scope.config, None), error=LiveRefusal).code,
                         "LIVE_RELEASE_UNAVAILABLE")

    def test_live_keys_runs_and_launches_are_refused_before_any_effect(self):
        before = sorted(str(path) for path in self.root.rglob("*"))
        answer = self.execute("credential_save", {"request_id": "save-live-key", "environment": "live",
                                                  "api_key": KEY, "api_secret": SECRET})
        self.assertEqual(self.code(answer), "LIVE_DEMO_ONLY")
        prepare = {"request_id": "prepare-live-run", "run_id": "live-run", "candidate": "example@1",
                   "symbols": ["ETHUSDT"], "credential_ref": "c" * 32,
                   "config": {"environment": "live", "duration_seconds": None, "leverage": "3", "drawdown_brake": "0.1"}}
        with patch.object(runs, "stage", side_effect=AssertionError("prepared")):
            self.assertEqual(self.code(self.execute("prepare", prepare)), "LIVE_DEMO_ONLY")
        self.assertEqual(before, sorted(str(path) for path in self.root.rglob("*")))
        prepared(self.root, "live-run", "live")
        with patch.object(runs, "launch_locked", side_effect=AssertionError("launched")):
            for action in ("preflight", "reconcile"):
                self.assertEqual(self.code(self.execute(action, {"request_id": f"{action}-live-run"}, "live-run")),
                                 "LIVE_DEMO_ONLY")

    def test_a_new_effect_needs_a_clear_inventory_and_maintenance_does_not(self):
        checked = []

        def busy(root):
            checked.append(root)
            raise LiveRefusal("LIVE_RUN_CONFLICT", "a foreign container is running")

        with patch.object(inventory, "require_clear", busy):
            self.assertEqual(refused(lambda: self.scope.admit_locked(self.root), error=LiveRefusal).code,
                             "LIVE_RUN_CONFLICT")
            self.assertEqual(checked, [self.root])
            self.scope.admit_locked(self.root, maintenance=True)
            self.assertEqual(checked, [self.root])
            before = sorted(str(path) for path in self.root.rglob("*"))
            answer = self.execute("credential_save", {"request_id": "save-busy", "environment": "demo",
                                                      "api_key": KEY, "api_secret": SECRET})
            self.assertEqual(self.code(answer), "LIVE_RUN_CONFLICT")
            self.assertEqual(before, sorted(str(path) for path in self.root.rglob("*")))

    def test_a_demo_key_is_saved_as_the_page_saves_one(self):
        answer = self.execute("credential_save", {"request_id": "save-demo-key", "environment": "demo",
                                                  "api_key": KEY, "api_secret": SECRET})
        self.assertEqual(answer[0], 200, answer)
        listing = control.listing(self.scope.config)
        self.assertEqual(listing["credentials"]["live"], [])
        self.assertEqual([row["selected"] for row in listing["credentials"]["demo"]], [True])


class FakeDocker(live_demo.Docker):
    """Records every docker argv and stdin; answers the control's socket requests."""

    def __init__(self, answers):
        self.calls, self.answers = [], list(answers)
        super().__init__(run=self.fake)

    def fake(self, argv, input=None, **kwargs):
        self.calls.append((argv, input))
        out = json.dumps(self.answers.pop(0)) if argv[1:3] == ["exec", "-i"] else ""
        return subprocess.CompletedProcess(argv, 0, out.encode() if input is not None else out, b"")


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ld-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name).resolve()
        self.file = live_demo.install(self.work / "live-demo", {"TRADE_DATA": str(self.work),
                                                               "TRADE_RUNTIME_IMAGE": RUNTIME}, lambda: None)

    def test_the_control_of_an_older_snapshot_is_removed_before_the_snapshot_changes(self):
        values = {"TRADE_DATA": str(self.work), "TRADE_RUNTIME_IMAGE": RUNTIME}
        retired = []

        def retire():
            retired.append(json.loads(self.file.read_text())["runtime"])  # the snapshot is still the old one

        self.assertEqual(live_demo.install(self.work / "live-demo", values, retire), self.file)
        self.assertEqual(retired, [])
        newer = {**values, "TRADE_RUNTIME_IMAGE": RUNTIME[:-1] + "c"}
        write = live_demo.durable_json

        def interrupted(path, value, **kwargs):
            if path == self.file:
                raise OSError("interrupted")  # after the old control was retired, before the snapshot changed
            write(path, value, **kwargs)

        with patch.object(live_demo, "durable_json", side_effect=interrupted), self.assertRaises(OSError):
            live_demo.install(self.work / "live-demo", newer, retire)
        self.assertEqual(live_demo.install(self.work / "live-demo", newer, retire), self.file)
        self.assertEqual(retired, [RUNTIME, RUNTIME], "a retry after an interruption retires again")
        self.assertEqual(live_demo.install(self.work / "live-demo", newer, retire), self.file)
        self.assertEqual(len(retired), 2)
        docker = FakeDocker([])
        live_demo.remove(docker, "n")
        self.assertEqual([argv[1] for argv, _ in docker.calls], ["container", "stop", "rm"])

    def test_the_env_file_is_the_one_the_services_run_from(self):
        """The setup container keeps it in $TRADE_DATA/deploy/.env; the checkout holds none (#6016)."""
        env = self.work / "deploy" / ".env"
        env.parent.mkdir()
        env.write_text(f"TRADE_DATA={self.work}\nTRADE_SERVICE_IMAGE={SERVICE}\n")
        prefix = "com.docker.compose.project."
        labels = {}

        def run(argv, **kwargs):
            if argv[1:3] != ["container", "inspect"] or "trade-ide-ledger-1" not in argv:
                return subprocess.CompletedProcess(argv, 0, "", "")
            return subprocess.CompletedProcess(argv, 0 if labels else 1, json.dumps([{"Config": {"Labels": labels}}]),
                                               "No such container: trade-ide-ledger-1")

        with patch.object(live_demo, "main_checkout", return_value=self.work / "checkout"), \
                redirect_stdout(io.StringIO()) as said:
            for found in ({f"{prefix}environment_file": str(env)},
                          {f"{prefix}environment_file": "", f"{prefix}working_dir": str(env.parent)}):
                labels = found
                self.assertEqual(live_demo.main(["down"], live_demo.Docker(run=run)), 0)
            self.assertEqual(said.getvalue().count('"removed"'), 2)
            labels = {}
            with self.assertRaisesRegex(RuntimeError, "No such container"):
                live_demo.main(["down"], live_demo.Docker(run=run))

    def test_only_the_two_demo_names_are_read(self):
        keys = Path("/nonexistent/.env")  # only named in messages: the launcher reads the file, demo_key parses it
        text = (f"BINANCE_API_KEY=production-key\n# BINANCE_API_SECRET=production-secret\n"
                f"BINANCE_DEMO_API_KEY={KEY}\nexport BINANCE_DEMO_API_SECRET='{SECRET}'\n")
        self.assertEqual(live_demo.demo_key(text, keys), (KEY, SECRET))
        text = "BINANCE_API_KEY=production-key\nBINANCE_API_SECRET=production-secret\n"
        message = str(refused(lambda: live_demo.demo_key(text, keys), error=RuntimeError))
        self.assertNotIn("production", message)

    def test_the_key_reaches_only_the_controls_stdin(self):
        listing = {"credentials": {"live": [], "demo": []}}
        docker = FakeDocker([{"status": 200, "body": {"ok": True, "data": {"credential_ref": "d" * 32}}}])
        saved = live_demo.save_key(docker, "trade-live-demo-test", self.file, listing, (KEY, SECRET))
        self.assertEqual(saved, {"key": "saved", "credential_ref": "d" * 32})
        (argv, body), = docker.calls
        self.assertEqual(argv[-2:], ["POST", "/api/live/credentials"])
        self.assertNotIn(KEY, " ".join(argv))
        self.assertEqual({k: v for k, v in json.loads(body).items() if k != "request_id"},
                         {"environment": "demo", "api_key": KEY, "api_secret": SECRET})
        run = live_demo.run_args("trade-live-demo-test", SERVICE, self.file)
        self.assertFalse(any(KEY in item or SECRET in item for item in run))
        self.assertNotIn(str(self.file.parent / "root") + ",readonly", " ".join(run))

    def test_a_selected_version_holding_the_key_is_kept_and_a_busy_one_too(self):
        with state.existing(self.work / "live-demo/root", exclusive=True) as root:
            credentials.save_locked(root, "demo", "e" * 32, KEY, SECRET)  # as the control's credential_save
            listing = {"credentials": credentials.listing_locked(root)}
        docker = FakeDocker([])
        self.assertEqual(live_demo.save_key(docker, "n", self.file, listing, (KEY, SECRET)),
                         {"key": "unchanged", "credential_ref": "e" * 32})
        self.assertEqual(docker.calls, [])
        busy = {"status": 409, "body": {"ok": False, "error": {"code": "LIVE_CREDENTIAL_BUSY"}}}
        docker = FakeDocker([busy])
        self.assertEqual(live_demo.save_key(docker, "n", self.file, listing, ("other-key", SECRET))["key"], "kept")


class SocketHandler(BaseHTTPRequestHandler):
    def address_string(self):
        return "socket"

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        answer = json.dumps({"ok": True, "data": {"path": self.path, "body": json.loads(body)}}).encode()
        self.send_response(201)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)


class UnixServer(HTTPServer):
    address_family = socket.AF_UNIX

    def server_bind(self):
        self.socket.bind(self.server_address)


class RequestTests(unittest.TestCase):
    def test_the_in_container_request_needs_only_the_standard_library(self):
        temporary = tempfile.TemporaryDirectory(prefix="ld-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        path = str(Path(temporary.name) / "control.sock")
        server = UnixServer(path, SocketHandler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.handle_request, daemon=True).start()
        # No site-packages (the editable install's .pth), outside the checkout: it runs in any version's image.
        result = subprocess.run([sys.executable, "-I", "-S", "-c", live_demo.REQUEST, path, "POST", "/api/live/x"],
                                cwd=temporary.name, input=b'{"a": 1}', capture_output=True, check=True, timeout=60)
        self.assertEqual(json.loads(result.stdout), {"status": 201, "body": {"ok": True, "data": {
            "path": "/api/live/x", "body": {"a": 1}}}})


    def test_the_control_is_ready_once_its_listing_answers_ok_and_refused_when_it_never_does(self):
        answers = [RuntimeError("no socket yet"), {"status": 200, "body": {"ok": False}},
                   {"status": 200, "body": {"ok": True, "data": {"credentials": {}}}}]

        def request(*_args):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        with patch.object(live_demo, "request", side_effect=request), patch("deploy.release_host.time.sleep"):
            self.assertEqual(live_demo.ready(None, "c", Path("/x")), {"credentials": {}})
        with patch.object(live_demo, "request", return_value={"status": 502, "body": {}}), \
                patch.object(live_demo, "READY_SECONDS", 0), \
                self.assertRaisesRegex(RuntimeError, "did not answer in 0 s; see `docker logs c`"):
            live_demo.ready(None, "c", Path("/x"))

class FakeVenue:
    """Binance Demo Trading for the probe: MEMEUSDT-like terms, fills every limit at once, refuses a MARKET order and a
    STOP_MARKET above the market cap (-4005) and triggers any other stop at its first read."""

    TERMS = {"symbols": [{"symbol": "MEMEUSDT", "filters": [
        {"filterType": "LOT_SIZE", "maxQty": "10000000", "stepSize": "1"},
        {"filterType": "MARKET_LOT_SIZE", "maxQty": "100000", "stepSize": "1"},
        {"filterType": "PRICE_FILTER", "tickSize": "0.0000001"}]}]}

    def __init__(self, mark="0.00028"):
        self.mark, self.position, self.sent = mark, Decimal(0), []

    def get(self, path, **params):
        return {"/fapi/v1/exchangeInfo": self.TERMS, "/fapi/v1/premiumIndex": {"markPrice": self.mark},
                "/fapi/v1/ticker/price": {"price": self.mark}, "/fapi/v1/accountConfig": {"dualSidePosition": False},
                "/fapi/v3/positionRisk": [{"positionAmt": str(self.position)}], "/fapi/v1/openOrders": [],
                "/fapi/v1/openAlgoOrders": [], "/fapi/v1/order": {"status": "FILLED"},
                "/fapi/v1/algoOrder": {"algoStatus": "FINISHED", "actualOrderId": ""}}[path]

    def send(self, method, path, params):
        self.sent.append((method, path, params))
        if params.get("type") in ("MARKET", "STOP_MARKET") and Decimal(params["quantity"]) > 100000:
            return {"sent": {}, "status": 400, "answer": {"code": -4005, "msg": "Quantity greater than max quantity."}}
        if path == "/fapi/v1/order":
            self.position += Decimal(params["quantity"]) * (1 if params["side"] == "BUY" else -1)
            return {"sent": {}, "status": 200, "answer": {"orderId": len(self.sent), "status": "FILLED"}}
        return {"sent": {}, "status": 200, "answer": {"algoId": 7}}


class DemoProbeTests(unittest.TestCase):
    def test_any_other_environment_is_refused_before_the_key_or_the_venue(self):
        with patch.object(demo_probe, "DemoOrders", side_effect=AssertionError("sent")), \
                patch.object(authority, "local", side_effect=AssertionError("locked")):
            for environment in ("live", "testnet", ""):
                self.assertEqual(refused(lambda: demo_probe.probe(Path("/nonexistent"), environment, "MEMEUSDT",
                                                                  "150000"), error=LiveRefusal).code, "LIVE_DEMO_ONLY")

    def test_a_quantity_over_the_ceiling_or_within_the_market_cap_sends_nothing(self):
        for mark, quantity in (("0.001", "150000"), ("0.00028", "100000"), ("0.00028", "150000.5")):
            venue = FakeVenue(mark)
            self.assertEqual(refused(lambda: demo_probe.run(venue, "MEMEUSDT", Decimal(quantity)),
                                     error=LiveRefusal).code, "LIVE_DEMO_PROBE")
            self.assertEqual(venue.sent, [])

    def test_every_exit_is_reduce_only_and_the_account_ends_flat(self):
        venue = FakeVenue()
        result = demo_probe.run(venue, "MEMEUSDT", Decimal(150000), sleep=lambda seconds: None)
        orders = [(params.get("type"), params.get("reduceOnly")) for method, path, params in venue.sent
                  if method == "POST"]
        self.assertEqual(orders, [("LIMIT", None), ("MARKET", "true"), ("STOP_MARKET", "true"),
                                  ("TRAILING_STOP_MARKET", "true"), ("LIMIT", "true")])
        self.assertEqual(result["steps"][-1], {"step": "cleanup", "position": "0"})

    def test_a_stop_left_working_is_cancelled_before_the_trailing_stop(self):
        venue, answers, ticks = FakeVenue(), FakeVenue.get, iter(range(0, 10**6, 100))
        venue.get = lambda path, **params: ({"algoStatus": "NEW"} if path == "/fapi/v1/algoOrder"
                                            else answers(venue, path, **params))
        sent = venue.send
        venue.send = lambda method, path, params: ({"sent": {}, "status": 200, "answer": {"algoId": 7}}
                                                   if params.get("type") == "STOP_MARKET" else sent(method, path, params))
        demo_probe.run(venue, "MEMEUSDT", Decimal(150000), sleep=lambda seconds: None, clock=lambda: next(ticks))
        calls = [(method, params.get("type")) for method, path, params in venue.sent]
        self.assertEqual(calls[calls.index(("DELETE", None)) + 1], ("POST", "TRAILING_STOP_MARKET"))

    def test_a_failure_after_an_order_keeps_every_step_sent(self):
        venue = FakeVenue()
        answers = venue.get

        def get(path, **params):
            if path == "/fapi/v1/order":
                raise LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "Binance GET /fapi/v1/order returned HTTP 400")
            return answers(path, **params)
        venue.get = get
        venue.send = lambda method, path, params: (venue.sent.append((method, path, params)) or
                                                   {"sent": {"path": path}, "status": 200, "answer": {"orderId": 1}})
        steps = demo_probe.run(venue, "MEMEUSDT", Decimal(150000), sleep=lambda seconds: None)["steps"]
        self.assertEqual(steps[0]["sent"], {"path": "/fapi/v1/order"})
        self.assertEqual(steps[1], {"step": "failure", "failure": {
            "code": "LIVE_ACCOUNT_UNAVAILABLE", "message": "Binance GET /fapi/v1/order returned HTTP 400"}})
        self.assertEqual([path for _, path, _ in venue.sent][-2:], ["/fapi/v1/algoOpenOrders", "/fapi/v1/allOpenOrders"])


class HedgeVenue(FakeVenue):
    """FakeVenue in Hedge mode: one row per leg (`legs`), takes every stop and triggers none."""

    legs = ("LONG", "SHORT")

    def get(self, path, **params):
        if path == "/fapi/v1/accountConfig":
            return {"dualSidePosition": True}
        if path == "/fapi/v3/positionRisk":
            return [{"positionSide": "LONG", "positionAmt": str(self.position)},
                    {"positionSide": "SHORT", "positionAmt": "-10" if self.legs == ("LONG", "SHORT", "held") else "0"}]
        if path == "/fapi/v1/algoOrder":
            return {"algoStatus": "NEW"}
        return super().get(path, **params)

    def send(self, method, path, params):
        answer = super().send(method, path, params)
        return {**answer, "answer": {**answer["answer"], "algoId": len(self.sent)}} if "algoId" in answer["answer"] else answer


class HedgeLegProbeTests(unittest.TestCase):
    def test_a_one_way_account_a_held_leg_or_an_order_over_the_cap_or_ceiling_sends_nothing(self):
        held = HedgeVenue()
        held.legs = ("LONG", "SHORT", "held")  # LONG 0 and SHORT -10: flat in net, not on the contract
        for venue, quantity in ((FakeVenue(), "1000"), (held, "1000"), (HedgeVenue(), "40000"),
                                (HedgeVenue("0.002"), "30000")):
            self.assertEqual(refused(lambda: demo_probe.run_hedge(venue, "MEMEUSDT", Decimal(quantity)),
                                     error=LiveRefusal).code, "LIVE_DEMO_PROBE")
            self.assertEqual(venue.sent, [])

    def test_every_close_names_the_long_leg_and_the_account_ends_flat(self):
        venue, ticks = HedgeVenue(), iter(range(10**6))
        result = demo_probe.run_hedge(venue, "MEMEUSDT", Decimal(30000), sleep=lambda seconds: None,
                                      clock=lambda: next(ticks))
        calls = [(method, params.get("type"), params.get("side"), params.get("positionSide"), params.get("quantity"),
                  params.get("reduceOnly")) for method, path, params in venue.sent if method == "POST" or "algoId" in params]
        self.assertEqual(calls, [("POST", "LIMIT", "BUY", "LONG", "60000", None),
                                 ("POST", "STOP_MARKET", "SELL", "LONG", "60000", None),
                                 ("POST", "MARKET", "SELL", "LONG", "30000", None),
                                 ("POST", "STOP_MARKET", "SELL", "LONG", "90000", None),
                                 ("DELETE", None, None, None, None, None),
                                 ("POST", "LIMIT", "SELL", "LONG", "30000", None)])
        self.assertEqual(result["steps"][-1], {"step": "cleanup", "position": "0"})

if __name__ == "__main__":
    unittest.main()
