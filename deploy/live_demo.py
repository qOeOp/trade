"""A workstation's Demo-only Live control: Binance Demo Trading with the Demo key the main checkout's `.env` names
(live/README.md, Demo; docs/plans/live-demo-local-control-20261129.zh.md).

    python3 -m deploy.live_demo up                         # start the control, save the .env Demo key
    python3 -m deploy.live_demo request GET /api/live      # the Live page's HTTP API; a POST body on stdin
    python3 -m deploy.live_demo down                       # stop and remove the control; its root and runs stay
    python3 -m deploy.live_demo probe MEMEUSDT 150000      # the reduce-only order probe (live.demo_probe)
    python3 -m deploy.live_demo probe DOGEUSDT 60 --kind hedge-leg  # a Hedge closing stop beyond its leg

The control is the release host's `live serve` on the service image the workstation's compose runs, without a release
binding: its own snapshot, root and socket under `$TRADE_DATA/live-demo` (authority.Local), and it admits only `demo`
(LIVE_DEMO_ONLY). `up` reads only BINANCE_DEMO_API_KEY and BINANCE_DEMO_API_SECRET from the key file and hands them to
the control's `credential_save` of `demo` on stdin, the path the Live page's save takes: never argv, the Docker
environment, a log or the output. A selected Demo version already holding that key is kept.
"""

import argparse
from collections.abc import Callable
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

from .live_configuration import LOCAL, READER, RUNTIME, SOCKET_CLIENT, local_snapshot
from .images import env_line
from .durable import durable_json
from .live_host import CONTROL_RUNTIME
from .release_host import READERS, until_ready
from .update import LEDGER, NETWORK, Docker, read_env
from .web_host import reader_profiles


NAME = "trade-live-demo"
NAMES = ("BINANCE_DEMO_API_KEY", "BINANCE_DEMO_API_SECRET")
READY_SECONDS = 180
# Run in the control's container: one request to its socket, the body from stdin.
REQUEST = (SOCKET_CLIENT + "body=sys.stdin.buffer.read();"
           "c.request(sys.argv[2],sys.argv[3],body=body,headers={'Content-Type':'application/json'});"
           "r=c.getresponse();sys.stdout.write(json.dumps({'status':r.status,'body':json.loads(r.read())}))")


def main_checkout() -> Path:
    """The main checkout (a worktree's too), whose `.env` names the Demo key."""
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=Path(__file__).parent,
                            capture_output=True, text=True, check=True).stdout.strip()
    return Path(common).parent


def compose_env(docker: Docker) -> Path:
    """The env file the workstation's services were started from, as compose labels the ledger's container: the setup
    container's `$TRADE_DATA/deploy/.env`, or another a compose command named (deploy/README.md)."""
    named = docker("inspect", "--format", '{{index .Config.Labels "com.docker.compose.project.environment_file"}}',
                   LEDGER, check=False).strip()
    if not named:
        raise RuntimeError(f"no container {LEDGER} names the deployment's env file: start the services, or name it "
                           "with --env")
    return Path(named)


def demo_key(text: str, source: Path) -> tuple[str, str]:
    """The two Demo names of `source`'s `text` alone; no other line's value is kept, a production key's included."""
    found: dict[str, str] = {}
    for line in text.splitlines():
        name, value = env_line(line) or ("", "")
        if name not in NAMES:
            continue
        if name in found:
            raise RuntimeError(f"{source} names {name} twice")
        found[name] = value
    if any(not found.get(name) for name in NAMES):
        raise RuntimeError(f"{source} names no nonempty {' and '.join(NAMES)}")
    return found[NAMES[0]], found[NAMES[1]]


def install(directory: Path, values: dict[str, str], retire: Callable[[], None]) -> Path:
    """The control's snapshot, reader profiles, socket directory and custody root with its account lock (created once,
    never repaired); returns the snapshot. Before the snapshot changes it calls `retire`, which removes the control of
    the old one (it would refuse every effect: authority.Local), so no control ever runs against a snapshot it did
    not start with, an interrupted update's retry included (#5020)."""
    if not directory.is_absolute() or directory.resolve() != directory:
        raise RuntimeError(f"{directory} must be an absolute path without symlinks")
    runtime, market = values.get("TRADE_RUNTIME_IMAGE", ""), Path(values["TRADE_DATA"]) / "market"
    if not RUNTIME.fullmatch(runtime):
        raise RuntimeError("the env file names no TRADE_RUNTIME_IMAGE by digest (deploy/README.md, Image versions)")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    root, socket = directory / "root", directory / "socket"
    if not os.path.lexists(root):
        staged = directory / "root.new"
        staged.mkdir(mode=0o700)
        os.close(os.open(staged / "account.lock", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
        os.rename(staged, root)
    socket.mkdir(mode=0o700, exist_ok=True)
    reader_profiles(directory / "profiles")  # as the release host's Web has them
    value = {"format": LOCAL, "root": str(root), "research_ledger": str(directory / READER),
             "market_root": str(market), "runtime": runtime, "socket": str(socket / "control.sock")}
    file = directory / "configuration.json"
    if not file.exists() or json.loads(file.read_text()) != value:
        retire()
        durable_json(file, value, mode=0o600)
    local_snapshot(file)
    return file


def command(file: Path) -> list[str]:
    return ["python", "-m", "cli.main", "live", "serve", "--configuration", str(file)]


def run_args(name: str, service: str, file: Path) -> list[str]:
    """The release host's Live control container (deploy/live_host.py common), on this snapshot's own paths."""
    value = local_snapshot(file)
    directory, root, market = file.parent, Path(value["root"]), Path(value["market_root"])
    socket = Path(value["socket"]).parent
    return ["run", "-d", "--name", name, "--init", "--restart", "unless-stopped", "--memory", "768m",
            "--cpus", "0.75", "--user", "0:0", *CONTROL_RUNTIME, "--network", NETWORK,
            "--mount", f"type=bind,src={directory},dst={directory},readonly",
            "--mount", f"type=bind,src={root},dst={root}",
            # A volume: a Unix socket on a Docker Desktop host directory refuses its chmod (live/serve.py listener).
            "--mount", f"type=volume,src={name}-socket,dst={socket}",
            "--mount", f"type=volume,src={READERS},dst=/run/trade/ledger-readers,readonly",
            "--mount", f"type=bind,src={market},dst={market},readonly",
            service, *command(file)]


def remove(docker: Docker, name: str) -> None:
    """Stop and remove the control `name`, if any; its runs stay in the root for the next control's maintenance."""
    if docker.result("container", "inspect", name).returncode == 0:
        docker("stop", "--time", "30", name)
        docker("rm", name)


def start(docker: Docker, name: str, service: str, file: Path) -> None:
    """Keep a control of this image and command (`install` removed one of an older snapshot); replace any other."""
    found = docker.inspect("container", [name]) if docker.result("container", "inspect", name).returncode == 0 else []
    if found:
        item = found[0]
        if item["Config"]["Image"] == service and item["Config"]["Cmd"] == command(file):
            if not item["State"]["Running"]:
                docker("start", name)
            return
        remove(docker, name)
    # The socket's volume private (0700), as the listener requires of its directory.
    docker("run", "--rm", "--user", "0:0", "--mount", f"type=volume,src={name}-socket,dst=/socket",
           "--entrypoint", "chmod", service, "0700", "/socket")
    docker(*run_args(name, service, file))


def request(docker: Docker, name: str, file: Path, method: str, path: str, body: bytes = b"") -> dict:
    """One request to the control's socket, made inside its container: {status, body}."""
    socket = local_snapshot(file)["socket"]
    result = docker.run(["docker", "exec", "-i", name, "python", "-c", REQUEST, socket, method, path],
                        input=body, capture_output=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"the Demo control did not answer {method} {path}")
    return json.loads(result.stdout)


def ready(docker: Docker, name: str, file: Path) -> dict:
    def listing() -> dict:
        answer = request(docker, name, file, "GET", "/api/live")
        if answer["status"] != 200 or answer["body"]["ok"] is not True:
            raise RuntimeError("not ready")
        return answer["body"]["data"]

    try:
        return until_ready(listing, READY_SECONDS, 3, errors=(RuntimeError, ValueError, KeyError))
    except (RuntimeError, ValueError, KeyError):
        raise RuntimeError(f"the Demo control did not answer in {READY_SECONDS} s; see `docker logs {name}`") from None


def save_key(docker: Docker, name: str, file: Path, listing: dict, key: tuple[str, str]) -> dict:
    """The Demo key as the selected `demo` version: kept when the selected one already holds it, else saved as the
    Live page saves one. The values reach only the control's stdin and are never returned."""
    selected = next((row for row in listing["credentials"]["demo"] if row["selected"] and row["available"]), None)
    if selected is not None:
        stored = Path(local_snapshot(file)["root"]) / "credentials" / "demo" / (selected["credential_ref"] + ".json")
        if json.loads(stored.read_bytes()) == {"api_key": key[0], "api_secret": key[1]}:
            return {"key": "unchanged", "credential_ref": selected["credential_ref"]}
    body = {"request_id": "demo-env-" + secrets.token_hex(8), "environment": "demo",
            "api_key": key[0], "api_secret": key[1]}
    answer = request(docker, name, file, "POST", "/api/live/credentials", json.dumps(body).encode())
    if answer["body"].get("ok") is True:
        return {"key": "saved", "credential_ref": answer["body"]["data"]["credential_ref"]}
    code = answer["body"].get("error", {}).get("code")
    if code == "LIVE_CREDENTIAL_BUSY" and selected is not None:  # a run still holds the selected version
        return {"key": "kept", "credential_ref": selected["credential_ref"], "code": code}
    raise RuntimeError(f"the Demo control refused the .env Demo key ({code})")


def probe(docker: Docker, name: str, file: Path, symbol: str, quantity: str, kind: str = "market-cap") -> tuple[dict, int]:
    """`live demo-probe` in the control's container, on its own snapshot and selected Demo key: its JSON result, or
    its refusal, and its exit status."""
    result = docker.result("exec", name, "python", "-m", "cli.main", "live", "demo-probe", "--configuration", str(file),
                           "--environment", "demo", "--symbol", symbol, "--quantity", quantity, "--kind", kind)
    try:
        return json.loads(result.stdout if result.returncode == 0 else result.stderr), result.returncode
    except ValueError:
        raise RuntimeError(f"the Demo control ran no probe; see `docker logs {name}`") from None


def main(argv: list[str] | None = None, docker: Docker | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m deploy.live_demo", description=__doc__.split("\n\n")[0])
    parser.add_argument("action", choices=("up", "request", "down", "probe"))
    parser.add_argument("method", nargs="?", help="request: GET or POST; probe: the symbol")
    parser.add_argument("path", nargs="?", help="request: the API path, such as /api/live; probe: the quantity")
    parser.add_argument("--env", type=Path, help="the compose env file (default: the one the services run from)")
    parser.add_argument("--keys", type=Path, help="the file naming the Demo key (default: the main checkout's .env)")
    parser.add_argument("--state", type=Path, help="the control's directory (default: $TRADE_DATA/live-demo)")
    parser.add_argument("--name", default=NAME, help=f"the control's container (default: {NAME})")
    parser.add_argument("--kind", choices=("market-cap", "hedge-leg"), default="market-cap",
                        help="probe: which order probe (live.demo_probe)")
    args = parser.parse_args(argv)
    docker = docker or Docker()
    env = args.env or compose_env(docker)
    values = read_env(env)
    if not values.get("TRADE_DATA") or not values.get("TRADE_SERVICE_IMAGE"):
        raise RuntimeError(f"{env} names no TRADE_DATA or TRADE_SERVICE_IMAGE (deploy/README.md)")
    directory = args.state or Path(values["TRADE_DATA"]) / "live-demo"
    file = directory / "configuration.json"
    if args.action == "down":
        remove(docker, args.name)
        docker("volume", "rm", "--force", args.name + "-socket")
        print(json.dumps({"name": args.name, "state": "removed"}))
        return 0
    if args.action == "request":
        if args.method not in ("GET", "POST") or not args.path or not args.path.startswith("/api/live"):
            parser.error("request takes GET or POST and a /api/live path")
        body = sys.stdin.buffer.read() if args.method == "POST" else b""
        answer = request(docker, args.name, file, args.method, args.path, body)
        print(json.dumps(answer))
        return 0 if answer["body"].get("ok") is True else 1
    if args.action == "probe":
        if not args.method or not args.path:
            parser.error("probe takes a symbol and a quantity")
        found, code = probe(docker, args.name, file, args.method, args.path, args.kind)
        print(json.dumps(found))
        return code
    keys = args.keys or main_checkout() / ".env"
    key = demo_key(keys.read_text(), keys)  # before anything starts: a missing key starts nothing
    file = install(directory, values, lambda: remove(docker, args.name))
    start(docker, args.name, values["TRADE_SERVICE_IMAGE"], file)
    saved = save_key(docker, args.name, file, ready(docker, args.name, file), key)
    print(json.dumps({"name": args.name, "configuration": str(file), **saved}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(f"live_demo: {exc}", file=sys.stderr)
        sys.exit(1)
