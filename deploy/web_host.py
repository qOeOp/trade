"""The release host's Web containers: their profiles, creation, probes, health and warm-up, and the probe of the
execution interface the release reads its committed version through. The Docker boundary is DockerHost's."""

import json
from pathlib import Path

from .durable import durable_json
from .refusals import ReaderFailure
from .release_host import (BACKEND, EXEC, EXEC_SOCKET, FRONTEND, MARKET_STATUS, PROBE_SECONDS, READERS, UNPRIVILEGED,
                           WARM_SECONDS, WEB, DockerHost, answered, contained, revision, until_ready)


# Only selected public response facts cross the probe boundary. Never print a nonce, cookie or key. A reader that
# does not answer 200 gives its HTTP status, or the class of the error that stopped the read, never its body. `host`
# is a Web's (port 8765), or the execution interface's socket (a path).
PROBE = """import http.client,json,socket,sys
path,domain,host=sys.argv[1:]
class Unix(http.client.HTTPConnection):
 def connect(self):
  self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM); self.sock.settimeout(15); self.sock.connect(host)
c=Unix("exec",timeout=15) if host.startswith("/") else http.client.HTTPConnection(host,8765,timeout=15)
try:
 c.request("GET",path,headers={"Host":domain})
 with c.getresponse() as r:
  d=json.load(r) if r.status==200 else None
 if r.status!=200: out={"status":r.status}
 else:
  if path=="/api/lines": out={"status":r.status,"lines":len(d["lines"]) if isinstance(d.get("lines"),list) else None}
  elif path=="/api/paper/runs": out={"status":r.status,"starting":len(d.get("starting",[])),"runs":[{"id":x["paper_id"],"candidate":x["candidate"],"state":x["state"],"containers":len(x.get("containers",[])),"last":x.get("readings",{}).get("last_bar_ns"),"start":x.get("readings",{}).get("input_start_ns"),"recovery":(x.get("recovery") or {}).get("code"),"unprotected":[u.get("position_id") for u in x.get("unprotected") or []],**{k:(x.get("seal") or {}).get(k) for k in ("stop_reason","stopped_ns","reasons")},"parity":{k:(x.get("parity") or {}).get(k) for k in ("state","boundary","reason","failures")}} for x in d["runs"]]}
  elif path=="/api/about": l=d.get("ledger"); out={"status":r.status,"version":d.get("version"),"ledger":l and {k:l.get(k) for k in ("unpublished","behind_seconds","diverged")}}
  else: out={"status":r.status,"ok":d.get("ok",True)}
except Exception as e:
 out={"status":None,"error":type(e).__name__}
finally:
 c.close()
print(json.dumps(out))
"""


class WebHost(DockerHost):
    def prepare(self) -> None:
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        profiles = self.state / "profiles"
        durable_json(
            profiles / "research.json",
            {"name": "research", "holds": "research", "kind": None, "database": "research", "service": "/run/trade/ledger-readers"},
        )
        # Live admission reads the Paper runs through it (live/reconcile.py); the readers volume holds each
        # database's reader account.
        durable_json(
            profiles / "paper.json",
            {"name": "paper", "holds": "paper", "kind": None, "database": "paper", "service": "/run/trade/ledger-readers"},
        )

    def create(self, name: str, image: str, live_socket: Path | None = None) -> None:
        """A release's Web. The release host runs no research: it stays on the workstation
        (docs/plans/remote-execution-plane-only-20261207.zh.md)."""
        revision(name, WEB)
        self.discard_failed(name, WEB)
        # One old and one candidate Web process.
        args = [
            "create",
            "--name",
            name,
            *contained("1536m", "1.5"),
            "--network",
            BACKEND,
            *UNPRIVILEGED,
            # Reader service.json is 0600 under the service UID.
            # Retain the existing IDE DAC override; every research mount stays read-only.
            "--cap-add",
            "DAC_OVERRIDE",
            "--oom-score-adj",
            "500",
            "--env",
            "TRADE_DOLT_HOST=ledger",
            "--mount",
            f"type=bind,src={self.state / 'profiles'},dst=/run/trade/ledgers,readonly",
            "--mount",
            f"type=volume,src={READERS},dst=/run/trade/ledger-readers,readonly",
        ]
        if live_socket is not None:
            args += ["--mount", f"type=bind,src={live_socket},dst=/run/trade-live,readonly"]
        args += [
            f"--mount=type=volume,src={MARKET_STATUS},dst=/run/trade/market-import,readonly",
            image,
            "--paper=http://paper-router:8767",
            "--market-import=/run/trade/market-import/market-import/status.json",
            "--research=http://ledger:8769",
            f"--allow-host={self.config.domain}",
            # Research is read in the workstation IDE: this Web refuses the graph and its reads, serves Paper, Live
            # and the version picker's line list, and its entrypoint does not start the Market overview
            # (docs/plans/remote-execution-plane-only-20261207.zh.md).
            "--execution-plane",
        ]
        if live_socket is not None:
            args += ["--live-socket=/run/trade-live/control.sock", "--live-router=ide-router"]
        self.docker(*args)
        self.docker("network", "connect", FRONTEND, name)

    def probe(self, name: str, path: str, routed: bool = False) -> dict:
        return json.loads(
            self.docker(
                "exec",
                name,
                "python3",
                "-c",
                PROBE,
                path,
                self.config.domain,
                "ide-router" if routed else "127.0.0.1",
                timeout=25,
            )
        )

    def exec_probe(self, path: str) -> dict:
        """`probe`'s facts at `path` read through the execution interface (EXEC), as the trade-exec account reads it:
        the committed release's Live control and the Paper router, with no Web. One that is not running is named, as
        remote/README.md (Execution over SSH) says to start it once."""
        if self.follower(EXEC) is None:
            raise ReaderFailure("execution interface", path, "not running")
        return json.loads(self.docker("exec", EXEC, "python3", "-c", PROBE, path, "exec", EXEC_SOCKET, timeout=25))

    def exec_health(self, live: bool = True) -> None:
        """The committed release through the execution interface: Paper's health and, unless `live` is False, the Live
        listing: a caller holding the Live account lock (Live barrier) would wait on itself there, since the listing
        reads under that lock (live/state.py reading)."""
        for path in ("/api/paper/health", *(["/api/live"] if live else [])):
            value = self.exec_probe(path)
            if value.get("status") != 200 or not value.get("ok", True):
                raise ReaderFailure("execution interface", path, answered(value) if value.get("status") != 200
                                    else "not ok")

    def health(self, name: str, paper: bool = True) -> None:
        """The Web `name` read in its own container. `paper` False leaves out /api/paper/health: a candidate Web the
        release starts while the previous Paper controller still serves (0.x keeps no compatibility between versions,
        Release.apply). /api/lines shows the Web reads the research mirror its version picker lists (it serves no
        research graph to warm)."""
        for path in [*(["/api/paper/health"] if paper else []), "/api/lines"]:
            value = self.probe(name, path)
            if value.get("status") != 200:
                raise ReaderFailure("Web", path, answered(value))
            if not (value["lines"] is not None if path == "/api/lines" else value.get("ok", True)):
                raise ReaderFailure("Web", path, "not ok")

    def warm(self, name: str, protected: dict, paper: bool = True) -> None:
        def guard() -> None:
            self.ensure_protected(protected)
            if not self.inspect(name)["running"]:
                raise RuntimeError("candidate stopped before readiness")

        until_ready(lambda: self.health(name, paper=paper), WARM_SECONDS, PROBE_SECONDS, guard,
                    (RuntimeError, ValueError, KeyError))
