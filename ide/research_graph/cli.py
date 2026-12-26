"""Command line: serve research graphs."""
from __future__ import annotations

import argparse
import ipaddress
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.parse import urlsplit


def loopback(host: str | None) -> bool:
    """Whether a host name or address is this machine's loopback."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ide.py", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("serve", help="serve a ledger's research graph as a page that follows the ledger")
    command.add_argument("--ledger", required=True, help="ledger profile the product reads (a reader-only profile)")
    command.add_argument("--market", help="market profile the IDE reads: the Runs page's daily bars, the Market page's held contracts and "
                         "the market days the History page's tests are planned on (default: the active one)")
    command.add_argument("--product", default=str(Path(__file__).resolve().parents[2]),
                         help="product checkout whose command line is run (default: this one)")
    command.add_argument("--host", default="127.0.0.1", help="address to listen on")
    command.add_argument("--port", type=int, default=8765)
    command.add_argument("--allow-host", action="append", default=[], dest="hosts",
                         help="Host header a page may use (default: 127.0.0.1:PORT and localhost:PORT); repeatable")
    command.add_argument("--paper", help="URL of the paper daemon (python -m cli.main paper serve) that /api/paper/ "
                                         "requests go to")
    command.add_argument("--research", help="internal research mirror controller (`ledger mirror`) whose head the page "
                                            "follows, in place of a product read per poll")
    command.add_argument("--setup", help="URL of `ledger service run --setup`, for a deployment's first start")
    command.add_argument("--live-socket", type=Path, help="private Unix socket of the operator's Live controller")
    command.add_argument("--live-router", help="trusted login router's Docker DNS name for Live TCP-peer checks")
    command.add_argument("--overview", help="URL of the Market page's data service (ide/overview) that /api/overview/ GETs go to")
    command.add_argument("--market-import", help="status file of the market-import service (market follow) that "
                                                 "/api/market-import answers")
    command.add_argument("--execution-plane", action="store_true",
                         help="serve Paper, Live, the line list and its recommendations only: the research graph and the "
                              "reads behind it answer RESEARCH_ON_WORKSTATION (the release host)")
    command.add_argument("--remote", type=Path,
                         help="where remote machines are registered, a directory each (host.json, known_hosts, "
                              "id_ed25519): /api/exec/remote/<machine>/live and /paper go there over SSH, and "
                              "/api/exec/machines lists them")
    command.add_argument("--live-admission", type=Path,
                         help="socket of this computer's research-only Live control (deploy/compose.yaml live): "
                              "remote Live's candidate reads and a run's material (the workstation)")
    command.add_argument("--dev-assets", help="URL of a Vite dev server of ide/web on loopback (npm run dev): the page and "
                                             "its modules come from it, with hot updates; serve must be on loopback too")
    command = sub.add_parser("exec", help="serve the release host's execution interface for the trade-exec SSH account's "
                                          "forced command (deploy/remote/exec-gateway): Paper and the committed "
                                          "release's Live only")
    command.add_argument("--socket", type=Path, required=True, help="its Unix socket")
    command.add_argument("--release-state", type=Path, required=True,
                         help="the release state whose committed route names the Live control (router/active.json)")
    command.add_argument("--paper", help="URL of the Paper router")
    args = parser.parse_args(argv)
    if args.command == "exec":
        from . import exec_listener
        exec_listener.serve(args.socket, args.release_state, args.paper)
        return 0
    from . import serve
    if args.dev_assets and not (loopback(args.host) and urlsplit(args.dev_assets).scheme == "http"
                                and loopback(urlsplit(args.dev_assets).hostname)):
        parser.error("--dev-assets takes an http URL on loopback, and needs --host on loopback")
    product = Path(args.product)
    build = subprocess.run(["git", "-C", str(product), "rev-parse", "HEAD"], capture_output=True, text=True,
                           check=True).stdout.strip()
    version = tomllib.loads((product / "pyproject.toml").read_text())["project"]["version"]
    serve.serve(serve.Product(product, args.ledger, args.market), build, args.host, args.port, args.hosts, serve.Options(
        paper=args.paper, market_import=Path(args.market_import) if args.market_import else None,
        overview=args.overview, research=args.research, setup=args.setup, live_socket=args.live_socket,
        live_router=args.live_router, version=version, dev_assets=args.dev_assets, execution=args.execution_plane,
        remote=args.remote, admission=args.live_admission))
    return 0


if __name__ == "__main__":
    sys.exit(main())
