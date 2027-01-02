"""0.9.10's own code prepares and starts one run on the loopback image. Stand-ins: the image probe, the material the
workstation would send, the Paper check, and the key's permission read (all four need Binance or a passed candidate)."""
import hashlib, json, os, sys
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
sys.path.append(os.environ["LOOP"])
from deploy.durable import durable_json
from deploy.live_configuration import EXECUTION, CONTROL, READER, ROOT
from deploy.release_host import WEB, route_config
from live import admission, authority, configuration, credentials, key, release, runs, state
from tests.live_loopback.probe_source import SOURCE
run_id, image, revision = sys.argv[1:4]; ref = "a" * 32
home = authority.STATE; web = WEB + revision; root = home / ROOT
file = home / "live" / revision / "configuration.json"
scope = authority.from_file(file, release.Binding(home, web))
with scope.mutation() as locked:
    credentials.save_locked(locked, "live", ref, "loopback-key", "loopback-secret")
    path = credentials.prepare_path_locked(locked, "live", ref)
universe = json.dumps({"membership": {"BTCUSDT": [[0, 9999999999999999999]]}}).encode()
sha = hashlib.sha256(SOURCE.encode()).hexdigest()
identity = {"image_ref": image, "image_digest": image.split("@")[1], "platform": "linux/" + {"x86_64": "amd64", "aarch64": "arm64"}[os.uname().machine], "runtime_contract": runs.RUNTIME_CONTRACT if hasattr(runs, "RUNTIME_CONTRACT") else __import__("engine.config", fromlist=["x"]).RUNTIME_CONTRACT}
material = {"research_at": "a" * 32, "candidate": {"strategy_id": "loopback-probe", "revision": 1},
            "source": {"entry_class": "Probe", "source_sha256": sha}, "source_text": SOURCE,
            "market": {"market_day": datetime.now(UTC).date().isoformat(), "terms": {"BTCUSDT": {"price_increment": "0.10", "size_increment": "0.001", "min_notional": "50"}}},
            "evidence": [{"trial_id": 1, "starting_balance_usdt": "100", "image_ref": image}]}
settings = dict(environment="live", drawdown_brake="0.15", duration_seconds=None, leverage="50")
with patch.object(runs, "probe", lambda *a: admission.Probe(identity, {}, [])), patch.object(key, "require_limits", lambda *a, **k: None):
    staging = runs.stage(root, run_id, universe, ["BTCUSDT"], path, image, lambda _: material, credential_ref=ref, request_id="prepare-" + run_id, **settings)
    with scope.mutation() as locked:
        runs.publish_locked(locked, run_id, staging, path)
        print(runs.launch_locked(locked, run_id, credentials.run_path_locked(locked, run_id, "run"), "run", request_id="start-" + run_id, reconciled=lambda m: None))
